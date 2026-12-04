"""Independent tiny media fixtures; ingress, corruption and portable recovery."""
import copy
import io
import struct
import wave
import zlib
from concurrent.futures import ThreadPoolExecutor

import pytest

from aethercartoon.config import AetherError
from aethercartoon.project_assets import AssetStore, inspect_media, validate_portable
from aethercartoon.project_store import ProjectStore
from aethercartoon.project_schema import canonical, decode


def chunk(kind, raw):
    return struct.pack(">I", len(raw))+kind+raw+struct.pack(">I", zlib.crc32(kind+raw))


def png(pixels=b"\0\xff\0\0", width=1, height=1):
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR", struct.pack(">IIBBBBB", width,height,8,2,0,0,0))+
            chunk(b"IDAT", zlib.compress(pixels))+chunk(b"IEND", b""))


def wav():
    result=io.BytesIO()
    with wave.open(result,"wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(8000)
        f.writeframes(struct.pack("<h",1000)*800)
    return result.getvalue()


def metadata():
    return {"asset_id":"red-pixel","author":"Fixture author","license":"CC0-1.0",
            "rights":"original","source_note":"Authored tiny test fixture"}


def test_original_copy_dedup_portable_project_and_tamper(tmp_path):
    original=tmp_path/"original.png"
    original.write_bytes(png())
    p=ProjectStore.init(tmp_path/"p","demo")
    store=AssetStore(p)
    receipt=store.ingest(original,tmp_path,metadata())
    assert original.read_bytes()==png()
    assert store.ingest(original,tmp_path,metadata())==receipt
    key=receipt["receipt_sha256"]
    row,path=store.resolve(key)
    assert row["media"]=={"width":1,"height":1,"channels":3}
    assert path.read_bytes()==png()
    bundle=tmp_path/"bundle.json"
    p.export(bundle,{})
    restored=ProjectStore.import_bundle(bundle,tmp_path/"restored")
    assert AssetStore(restored).resolve(key)[1].read_bytes()==png()
    # Original and all earlier generations remain intact on corrupt import.
    value=decode(bundle.read_bytes(),32*1024*1024)
    value["media_assets"][0]["chunks"][0]="AAAA"
    bad=tmp_path/"bad.json";bad.write_bytes(canonical(value))
    with pytest.raises(AetherError,match="ASSET_CORRUPT"):
        ProjectStore.import_bundle(bad,tmp_path/"rejected")
    assert not (tmp_path/"rejected").exists()
    path.write_bytes(b"corrupt")
    with pytest.raises(AetherError,match="ASSET_CORRUPT"):
        store.resolve(key)
    assert original.read_bytes()==png()


def test_pcm_fixture_and_no_markup_metadata_or_polyglot():
    assert inspect_media(wav(),"wav")=={"sample_rate":8000,"channels":1,"sample_width":2,"frames":800}
    for raw,kind in [(b'<svg onload="evil()"/>',"png"),(png()+b"<script>","png"),
                     (png(pixels=b"\5\0\0\0"),"png"),(png(pixels=b"\0"*1000000),"png"),
                     (png(width=999999),"png"),(png()[:-1],"png"),(b"RIFF", "wav"),
                     (wav()+b"<script>","wav"),(b"data:image/png", "svg")]:
        with pytest.raises(AetherError):
            inspect_media(raw,kind)
    raw=png()
    malicious=raw[:-12]+chunk(b"tEXt",b"script\0evil()")+raw[-12:]
    with pytest.raises(AetherError,match="CHUNK_UNSUPPORTED"):
        inspect_media(malicious,"png")
    corrupt=bytearray(raw);corrupt[45]^=1
    with pytest.raises(AetherError,match="CRC"):
        inspect_media(bytes(corrupt),"png")


def test_root_rights_and_symlink_boundaries(tmp_path):
    p=ProjectStore.init(tmp_path/"p","demo")
    store=AssetStore(p)
    allowed=tmp_path/"allowed";allowed.mkdir()
    original=tmp_path/"outside.png";original.write_bytes(png())
    with pytest.raises(AetherError,match="OUTSIDE_ROOT"):
        store.ingest(original,allowed,metadata())
    with pytest.raises(AetherError,match="OUTSIDE_ROOT"):
        store.ingest(allowed/".."/"outside.png",allowed,metadata())
    for key,value in [("license","unknown"),("rights","model-says-ok")]:
        m=metadata();m[key]=value
        with pytest.raises(AetherError,match="RIGHTS_UNKNOWN"):
            store.ingest(original,tmp_path,m)
    # Windows normal users need privilege for symlinks. The platform guard is
    # also covered by a deterministic mocked reparse-point test below.
    link=allowed/"linked.png"
    try:
        link.symlink_to(original)
    except OSError:
        return
    with pytest.raises(AetherError,match="UNSAFE_LINK"):
        store.ingest(link,allowed,metadata())


def test_missing_blob_receipt_and_parallel_publication(tmp_path):
    p=ProjectStore.init(tmp_path/"p","demo")
    original=tmp_path/"original.png";original.write_bytes(png())
    def ingest(_):
        return AssetStore(p).ingest(original,tmp_path,metadata())
    with ThreadPoolExecutor(4) as pool:
        receipts=list(pool.map(ingest,range(8)))
    assert all(r==receipts[0] for r in receipts)
    assets=AssetStore(p)
    key=receipts[0]["receipt_sha256"]
    row,path=assets.resolve(key)
    path.unlink()
    with pytest.raises(AetherError):
        assets.resolve(key)
    # Ingest recovers an interrupted/missing blob with exactly matching bytes.
    assert ingest(0)==receipts[0]
    portable=assets.portable()
    with pytest.raises(AetherError,match="RECEIPT_CORRUPT"):
        validate_portable(portable*2,"demo")
    changed=copy.deepcopy(portable);changed[0]["receipt"]["provenance"]["author"]="wrong"
    with pytest.raises(AetherError,match="RECEIPT_CORRUPT"):
        validate_portable(changed,"demo")
    # Equal-valued JSON booleans cannot masquerade as measured integers.
    changed=copy.deepcopy(portable)
    changed[0]["receipt"]["media"]["width"]=True
    from aethercartoon.project_schema import sha
    changed[0]["receipt_sha256"]=sha(canonical(changed[0]["receipt"]))
    with pytest.raises(AetherError,match="ASSET_CORRUPT"):
        validate_portable(changed,"demo")


def test_reparse_guard(monkeypatch,tmp_path):
    from aethercartoon import project_assets as module
    original=tmp_path/"reparse";original.write_bytes(b"x")
    real=type(original).lstat
    class Attributes:
        st_file_attributes=1024
        st_mode=0o100644
    monkeypatch.setattr(module.stat,"FILE_ATTRIBUTE_REPARSE_POINT",1024,raising=False)
    monkeypatch.setattr(type(original),"lstat",lambda self: Attributes() if self==original else real(self))
    with pytest.raises(AetherError,match="UNSAFE_LINK"):
        module._safe(original)
