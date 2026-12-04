"""C5 owner-attested local media ingress. PNG/PCM WAV only; no markup or URLs.

Originals stay read-only. Receipts and bytes are immutable, separately addressed;
an interrupted write leaves an unreferenced blob, never a valid partial receipt.
Local filesystem/trusted operator boundary, not a hostile filesystem sandbox.
"""
from __future__ import annotations

import base64
import binascii
import io
import stat
import struct
import wave
import zlib
from pathlib import Path
from typing import Any

from .config import AetherError
from .project_schema import canonical, decode, digest, fields, ident, sha, text
from .project_store import ProjectStore, read_limited, write_new
from . import schema as S

MAX_ASSET = 8 * 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024
MAX_RECEIPTS = 128
LICENSES = {"MIT", "CC0-1.0", "CC-BY-4.0", "LicenseRef-Owner-Permission"}


def _safe(path: Path) -> None:
    # Junctions are reparse points too on Python 3.11/Windows.
    if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) &
                             getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
        raise AetherError("ASSET_UNSAFE_LINK")


def provenance(value: Any) -> dict:
    fields(value, "asset_id author license rights source_note", "asset provenance")
    ident(value["asset_id"], "asset ID")
    for k in ("author", "source_note"):
        text(value[k], k, 1024)
    text(value["license"], "license", 128)
    text(value["rights"], "rights", 128)
    if value["license"] not in LICENSES or value["rights"] not in ("original", "permission"):
        raise AetherError("ASSET_RIGHTS_UNKNOWN")
    # Attestation is supplied by the operator, never inferred from file contents
    # or a model. The receipt is evidence of this statement, not legal clearance.
    canonical(value)
    return value


def _png(raw: bytes) -> dict:
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AetherError("ASSET_INVALID_PNG")
    offset, compressed, header, ended = 8, bytearray(), None, False
    while offset < len(raw):
        if offset + 12 > len(raw):
            raise AetherError("ASSET_TRUNCATED_PNG")
        length = int.from_bytes(raw[offset:offset+4], "big")
        kind = raw[offset+4:offset+8]
        end = offset+12+length
        if end > len(raw) or length > MAX_ASSET:
            raise AetherError("ASSET_TRUNCATED_PNG")
        data = raw[offset+8:end-4]
        if zlib.crc32(kind+data) != int.from_bytes(raw[end-4:end], "big"):
            raise AetherError("ASSET_PNG_CRC")
        if kind == b"IHDR" and offset == 8 and length == 13:
            w, h, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", data)
            if not (1 <= w <= 4096 and 1 <= h <= 4096 and w*h <= 4_194_304 and
                    depth == 8 and color in (0, 2, 4, 6) and (compression, filtering, interlace) == (0, 0, 0)):
                raise AetherError("ASSET_PNG_PROFILE_UNSUPPORTED")
            header = (w, h, {0:1, 2:3, 4:2, 6:4}[color])
        elif kind == b"IDAT" and header is not None and not ended:
            compressed.extend(data)
        elif kind == b"IEND" and length == 0 and header is not None and compressed:
            ended = True
            if end != len(raw):
                raise AetherError("ASSET_TRAILING_CONTENT")
        else:
            # Reject metadata, animation and unrecognized payloads, not just SVG.
            raise AetherError("ASSET_PNG_CHUNK_UNSUPPORTED")
        offset = end
    if not ended or header is None:
        raise AetherError("ASSET_TRUNCATED_PNG")
    w, h, channels = header
    expected = h * (1+w*channels)
    try:
        decoder = zlib.decompressobj()
        pixels = decoder.decompress(bytes(compressed), expected+1)
        if len(pixels) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise AetherError("ASSET_PNG_DECODE_LIMIT")
    except zlib.error:
        raise AetherError("ASSET_INVALID_PNG") from None
    if any(pixels[i] > 4 for i in range(0, expected, 1+w*channels)):
        raise AetherError("ASSET_PNG_FILTER")
    return {"width":w, "height":h, "channels":channels}


def _wav(raw: bytes) -> dict:
    if len(raw) < 44 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE" or int.from_bytes(raw[4:8], "little")+8 != len(raw):
        raise AetherError("ASSET_INVALID_WAV")
    offset, chunks = 12, []
    while offset < len(raw):
        if offset+8 > len(raw):
            raise AetherError("ASSET_INVALID_WAV")
        kind = raw[offset:offset+4]
        n = int.from_bytes(raw[offset+4:offset+8], "little")
        if offset+8+n+(n%2) > len(raw):
            raise AetherError("ASSET_INVALID_WAV")
        chunks.append((kind, n))
        offset += 8+n+(n%2)
    if [k for k, _ in chunks] != [b"fmt ", b"data"] or chunks[0][1] != 16:
        raise AetherError("ASSET_WAV_PROFILE_UNSUPPORTED")
    try:
        with wave.open(io.BytesIO(raw), "rb") as f:
            rate, channels, width, frames = f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes()
            if not (8000 <= rate <= 96000 and channels in (1, 2) and width in (1, 2, 3, 4) and
                    0 < frames <= 30*rate and frames*channels*width == chunks[1][1]):
                raise AetherError("ASSET_WAV_PROFILE_UNSUPPORTED")
            if len(f.readframes(frames)) != frames*channels*width:
                raise AetherError("ASSET_INVALID_WAV")
    except (wave.Error, EOFError):
        raise AetherError("ASSET_INVALID_WAV") from None
    return {"sample_rate":rate, "channels":channels, "sample_width":width, "frames":frames}


def inspect_media(raw: bytes, kind: str) -> dict:
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= MAX_ASSET:
        raise AetherError("ASSET_SIZE_LIMIT")
    if kind == "png":
        return _png(raw)
    if kind == "wav":
        return _wav(raw)
    raise AetherError("ASSET_TYPE_UNSUPPORTED")


class AssetStore:
    def __init__(self, project: ProjectStore):
        self.project = project
        self.root = project.root / "media-assets"
        self.blobs = self.root / "blobs"
        self.receipts = self.root / "receipts"
        for path in (self.root, self.blobs, self.receipts):
            _safe(path)

    def _directories(self) -> None:
        for path in (self.root, self.blobs, self.receipts):
            _safe(path)
            path.mkdir(exist_ok=True)

    def ingest(self, source: Path, allowed_root: Path, metadata: dict) -> dict:
        provenance(metadata)
        allowed_root = Path(allowed_root).absolute()
        source = Path(source).absolute()
        try:
            relative = source.relative_to(allowed_root)
        except ValueError:
            raise AetherError("ASSET_OUTSIDE_ROOT") from None
        if any(part in (".", "..") for part in relative.parts):
            raise AetherError("ASSET_OUTSIDE_ROOT")
        current = allowed_root
        _safe(current)
        for part in relative.parts:
            current = current / part
            _safe(current)
        if source.resolve().is_relative_to(allowed_root.resolve()) is False:
            raise AetherError("ASSET_OUTSIDE_ROOT")
        kind = source.suffix[1:].lower()
        raw = read_limited(source, MAX_ASSET)
        measured = inspect_media(raw, kind)
        receipt = {"schema_version":1, "project_id":self.project.project_id, "kind":kind,
                   "sha256":sha(raw), "bytes":len(raw), "media":measured, "provenance":metadata}
        self._publish(receipt, raw)
        return {"receipt_sha256":sha(canonical(receipt)), "receipt":receipt}

    def _publish(self, receipt: dict, raw: bytes) -> None:
        self._check(receipt, raw)
        self._directories()
        write_new(self.blobs / (receipt["sha256"]+"."+receipt["kind"]), raw)
        write_new(self.receipts / sha(canonical(receipt)), canonical(receipt))

    def _check(self, receipt: dict, raw: bytes) -> None:
        check_receipt(receipt, raw, self.project.project_id)

    def resolve(self, key: str) -> tuple[dict, Path]:
        digest(key, "asset receipt digest")
        for path in (self.root, self.blobs, self.receipts, self.receipts/key):
            _safe(path)
        encoded = read_limited(self.receipts/key, 16384)
        receipt = decode(encoded)
        fields(receipt, "schema_version project_id kind sha256 bytes media provenance", "asset receipt")
        if sha(encoded) != key or canonical(receipt) != encoded:
            raise AetherError("ASSET_RECEIPT_CORRUPT")
        digest(receipt["sha256"], "asset digest")
        if receipt["kind"] not in ("png", "wav"):
            raise AetherError("ASSET_TYPE_UNSUPPORTED")
        path = self.blobs/(receipt["sha256"]+"."+receipt["kind"])
        _safe(path)
        self._check(receipt, read_limited(path, MAX_ASSET))
        return receipt, path

    def portable(self) -> list[dict]:
        if not self.root.exists():
            return []
        for path in (self.root, self.blobs, self.receipts):
            _safe(path)
        keys = sorted(p.name for p in self.receipts.iterdir())
        if len(keys) > MAX_RECEIPTS:
            raise AetherError("ASSET_COUNT_LIMIT")
        total, result = 0, []
        for key in keys:
            receipt, path = self.resolve(key)
            raw = read_limited(path, MAX_ASSET)
            total += len(raw)
            if total > MAX_TOTAL:
                raise AetherError("ASSET_TOTAL_LIMIT")
            result.append({"receipt_sha256":key, "receipt":receipt,
                           "chunks":[base64.b64encode(raw[i:i+524288]).decode("ascii") for i in range(0, len(raw), 524288)]})
        return result

    def restore(self, entries: list[dict]) -> None:
        for receipt, raw in validate_portable(entries, self.project.project_id):
            self._publish(receipt, raw)


def check_receipt(receipt: dict, raw: bytes, project_id: str) -> None:
    fields(receipt, "schema_version project_id kind sha256 bytes media provenance", "asset receipt")
    if type(receipt["schema_version"]) is not int or receipt["schema_version"] != 1 or receipt["project_id"] != project_id:
        raise AetherError("ASSET_RECEIPT_VERSION_OR_PROJECT")
    digest(receipt["sha256"], "asset digest")
    provenance(receipt["provenance"])
    S.integer(receipt["bytes"], "asset bytes", lo=1, hi=MAX_ASSET)
    if (sha(raw) != receipt["sha256"] or len(raw) != receipt["bytes"] or
            canonical(inspect_media(raw, receipt["kind"])) != canonical(receipt["media"])):
        raise AetherError("ASSET_CORRUPT")


def validate_portable(entries: list[dict], project_id: str) -> list[tuple[dict, bytes]]:
    S.arr(entries, "portable assets", max_len=MAX_RECEIPTS)
    total, seen, validated = 0, set(), []
    for entry in entries:
        fields(entry, "receipt_sha256 receipt chunks", "portable asset")
        key = digest(entry["receipt_sha256"], "receipt digest")
        if key in seen or sha(canonical(entry["receipt"])) != key:
            raise AetherError("ASSET_RECEIPT_CORRUPT")
        seen.add(key)
        chunks = S.arr(entry["chunks"], "asset chunks", min_len=1, max_len=16)
        try:
            decoded = []
            for chunk in chunks:
                S.string(chunk, "asset chunk", min_len=1, max_len=699052)
                decoded.append(base64.b64decode(chunk, validate=True))
            raw = b"".join(decoded)
        except (ValueError, binascii.Error):
            raise AetherError("ASSET_INVALID_ENCODING") from None
        total += len(raw)
        if total > MAX_TOTAL:
            raise AetherError("ASSET_TOTAL_LIMIT")
        check_receipt(entry["receipt"], raw, project_id)
        validated.append((entry["receipt"], raw))
    return validated
