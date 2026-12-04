"""C1 immutable content store and transactional revision/approval index."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone

from .config import AetherError
from .project_schema import Artifact, canonical, decode, digest, ident, sha, MAX_BYTES, VERSION
from . import schema as S

MAX_REVISIONS = 4096
MAX_OBJECTS = 8192
MAX_BUNDLE = 32 * 1024 * 1024
DB = "project.sqlite3"
DDL = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE revisions (number INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL, parent TEXT REFERENCES revisions(digest), body BLOB NOT NULL);
CREATE TABLE approvals (revision TEXT NOT NULL REFERENCES revisions(digest), artifact TEXT NOT NULL, policy TEXT NOT NULL, body BLOB NOT NULL,
    PRIMARY KEY(revision, artifact, policy));
CREATE TABLE events (seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, body BLOB NOT NULL);
CREATE TABLE runs (id TEXT PRIMARY KEY, revision TEXT NOT NULL REFERENCES revisions(digest), body BLOB NOT NULL);
CREATE TABLE run_steps (run_id TEXT NOT NULL REFERENCES runs(id), seq INTEGER NOT NULL, operation TEXT NOT NULL UNIQUE, body BLOB NOT NULL, PRIMARY KEY(run_id,seq));
PRAGMA user_version=1;
"""


def read_limited(path, limit):
    if path.is_symlink() or not path.is_file():
        raise AetherError("missing or unsafe project file")
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise AetherError("project file exceeds size limit")
    return raw


def sync_dir(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write_new(path, raw):
    """Publish without replacing an existing object, after flushing all bytes."""
    fd, temp = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if read_limited(path, max(len(raw), MAX_BYTES)) != raw:
                raise AetherError("existing file differs; refusing overwrite")
        sync_dir(path.parent)
    finally:
        os.unlink(temp)


def utc():
    return datetime.now(timezone.utc).isoformat()


class ProjectStore:
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.objects = self.root / "objects"
        self.db = self.root / DB
        if any(p.is_symlink() for p in (self.root, self.objects, self.db)) or not self.objects.is_dir() or not self.db.is_file():
            raise AetherError("not a safe initialized project root")
        with self.transaction(False) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
                raise AetherError("unsupported project store version")
            self.project_id = ident(self.meta(db, "project_id"), "project_id")

    @classmethod
    def init(cls, root, project_id=None):
        root = Path(root).absolute()
        pid = ident(project_id or ("p-" + uuid.uuid4().hex), "project_id")
        # Never overwrite existing user data. On failure retain the incomplete root.
        root.mkdir(parents=False, exist_ok=False)
        (root / "objects").mkdir()
        db = sqlite3.connect(root / DB)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.executescript(DDL)
            with db:
                db.executemany("INSERT INTO meta VALUES (?,?)", [("project_id", pid), ("head", "")])
        finally:
            db.close()
        sync_dir(root)
        sync_dir(root.parent)
        return cls(root)

    @contextmanager
    def transaction(self, write=True):
        if self.db.is_symlink() or not self.db.is_file() or self.objects.is_symlink():
            raise AetherError("unsafe project root")
        db = sqlite3.connect(self.db, timeout=15, isolation_level=None)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def meta(db, key):
        row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row is None:
            raise AetherError("missing project metadata")
        return row[0]

    def _object(self, key):
        digest(key, "object digest")
        raw = read_limited(self.objects / key, MAX_BYTES)
        if sha(raw) != key:
            raise AetherError("corrupt content object " + key)
        art = Artifact.parse(decode(raw))
        if art.raw != raw or art.project_id != self.project_id:
            raise AetherError("wrong project or noncanonical content")
        return art

    def _revision(self, db, key):
        row = db.execute("SELECT number,parent,body FROM revisions WHERE digest=?", (key,)).fetchone()
        if row is None:
            raise AetherError("dangling revision")
        raw = bytes(row[2])
        obj = decode(raw)
        S.obj(obj, "revision", allowed={"schema_version", "project_id", "number", "parent", "artifacts"}, required={"schema_version", "project_id", "number", "parent", "artifacts"})
        if sha(raw) != key or canonical(obj) != raw or obj["schema_version"] != VERSION or obj["project_id"] != self.project_id or obj["number"] != row[0] or obj["parent"] != row[1]:
            raise AetherError("corrupt revision")
        S.obj(obj["artifacts"], "artifacts")
        for aid, h in obj["artifacts"].items():
            digest(h, aid)
            art = self._object(h)
            if aid != art.kind + ":" + art.artifact_id or art.revision > row[0]:
                raise AetherError("artifact identity mismatch")
        return obj

    def _event(self, db, kind, value):
        db.execute("INSERT INTO events(kind,body) VALUES (?,?)", (kind, canonical(value)))

    def commit(self, values, expected_head):
        """CAS: prepare objects before publishing a single new immutable revision."""
        if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 512:
            raise AetherError("commit needs 1..512 artifacts")
        arts = [Artifact.parse(v) for v in values]
        if not arts or len(arts) > 512:
            raise AetherError("commit needs 1..512 artifacts")
        if len({(a.kind, a.artifact_id) for a in arts}) != len(arts):
            raise AetherError("duplicate artifact identity")
        with self.transaction() as db:
            head = self.meta(db, "head") or None
            if expected_head != head:
                raise AetherError("stale revision: inspect and explicitly rebase")
            prior = self._revision(db, head) if head else None
            number = prior["number"] + 1 if prior else 1
            if number > MAX_REVISIONS:
                raise AetherError("revision limit exceeded")
            mapping = dict(prior["artifacts"]) if prior else {}
            for a in arts:
                if a.project_id != self.project_id or a.revision != number:
                    raise AetherError("artifact project/revision mismatch")
                write_new(self.objects / a.sha256, a.raw)
                self._object(a.sha256)
                mapping[a.kind + ":" + a.artifact_id] = a.sha256
            if len(mapping) > MAX_OBJECTS:
                raise AetherError("object limit exceeded")
            record = {"schema_version": VERSION, "project_id": self.project_id, "number": number,
                      "parent": head, "artifacts": mapping}
            raw = canonical(record)
            key = sha(raw)
            db.execute("INSERT INTO revisions VALUES (?,?,?,?)", (number, key, head, raw))
            self._event(db, "REVISION", {"revision": key, "parent": head})
            db.execute("UPDATE meta SET value=? WHERE key='head'", (key,))
            return key

    def approve(self, revision, artifact, policy, reviewer, reason, accepted=True):
        digest(revision, "revision")
        digest(artifact, "artifact")
        for v in (policy, reviewer, reason):
            S.string(v, "approval", min_len=1, max_len=2000)
        S.boolean(accepted, "accepted")
        with self.transaction() as db:
            if self.meta(db, "head") != revision:
                raise AetherError("stale approval")
            record = self._revision(db, revision)
            if artifact not in record["artifacts"].values():
                raise AetherError("artifact not in revision")
            status = "accepted" if accepted else "rejected"
            value = {"revision": revision, "artifact_sha256": artifact, "policy_version": policy,
                     "reviewer": reviewer, "reason": reason, "status": status}
            existing = db.execute("SELECT body FROM approvals WHERE revision=? AND artifact=? AND policy=?",
                                  (revision, artifact, policy)).fetchone()
            if existing:
                prior = decode(bytes(existing[0]))
                if {k:v for k,v in prior.items() if k != "timestamp"} != value:
                    raise AetherError("approval already decided; create a superseding revision")
                return prior
            value["timestamp"] = utc()
            raw = canonical(value)
            db.execute("INSERT INTO approvals VALUES (?,?,?,?)", (revision, artifact, policy, raw))
            self._event(db, "APPROVAL", value)
            return value

    def inspect(self):
        with self.transaction(False) as db:
            head = self.meta(db, "head") or None
            record = self._revision(db, head) if head else None
            approvals = [decode(bytes(r[0])) for r in db.execute("SELECT body FROM approvals WHERE revision=? ORDER BY artifact,policy", (head,))]
            return {"project_id": self.project_id, "head": head, "revision": record, "approvals": approvals}

    def _snapshot(self, db):
        chain = []
        objects = {}
        parent = None
        prior_mapping = {}
        for number, key in db.execute("SELECT number,digest FROM revisions ORDER BY number"):
            r = self._revision(db, key)
            if number != len(chain) + 1 or r["parent"] != parent:
                raise AetherError("broken revision chain")
            if not set(prior_mapping) <= set(r["artifacts"]):
                raise AetherError("revision deleted an immutable artifact identity")
            for aid, h in r["artifacts"].items():
                if prior_mapping.get(aid) != h and self._object(h).revision != number:
                    raise AetherError("artifact revision rollback or future insertion")
            prior_mapping = r["artifacts"]
            chain.append({"digest": key, "body": r})
            parent = key
            for h in r["artifacts"].values():
                if h not in objects:
                    if len(objects) >= MAX_OBJECTS:
                        raise AetherError("object count exceeds portable limit")
                    objects[h] = decode(self._object(h).raw)
        if (self.meta(db, "head") or None) != parent:
            raise AetherError("head is not the final revision")
        approvals = []
        for rev, artifact, policy, raw in db.execute("SELECT revision,artifact,policy,body FROM approvals ORDER BY revision,artifact,policy"):
            value = decode(bytes(raw))
            self._validate_approval(value, rev, artifact, policy, chain)
            approvals.append(value)
        return chain, objects, approvals

    @staticmethod
    def _validate_approval(value, rev, artifact, policy, chain):
        keys = {"revision", "artifact_sha256", "policy_version", "reviewer", "reason", "status", "timestamp"}
        S.obj(value, "approval", allowed=keys, required=keys)
        if (value["revision"], value["artifact_sha256"], value["policy_version"]) != (rev, artifact, policy):
            raise AetherError("approval index mismatch")
        if value["status"] not in ("accepted", "rejected") or not any(
            x["digest"] == rev and artifact in x["body"]["artifacts"].values() for x in chain
        ):
            raise AetherError("approval refers to unknown revision/artifact")
        for k in ("policy_version", "reviewer", "reason", "timestamp"):
            S.string(value[k], k, min_len=1, max_len=2000)

    def validate(self):
        with self.transaction(False) as db:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise AetherError("SQLite integrity check failed")
            chain, objects, approvals = self._snapshot(db)
            from .project_jobs import snapshot as job_snapshot
            jobs, steps = job_snapshot(self, db)
            from .project_assets import AssetStore
            media = AssetStore(self).portable()
            orphan = sorted(p.name for p in self.objects.iterdir() if p.name not in objects)
            return {"project_id": self.project_id, "revisions": len(chain), "objects": len(objects),
                    "approvals": len(approvals), "runs": len(jobs), "run_steps": len(steps), "orphans": orphan,
                    "media_assets": len(media), "status": "VALID"}

    def export(self, destination, dependencies):
        destination = Path(destination).absolute()
        if destination.exists() or destination.is_symlink():
            raise AetherError("export destination exists")
        with self.transaction(False) as db:
            chain, objects, approvals = self._snapshot(db)
            from .project_jobs import snapshot as job_snapshot
            runs, steps = job_snapshot(self, db)
            events = [{"kind": k, "body": decode(bytes(raw))} for k, raw in db.execute("SELECT kind,body FROM events ORDER BY seq")]
            bundle = {"format": "aether-project", "schema_version": VERSION, "project_id": self.project_id,
                      "dependencies": dependencies, "revisions": chain, "objects": objects, "approvals": approvals,
                      "runs": runs, "run_steps": steps, "events": events}
            from .project_assets import AssetStore
            media = AssetStore(self).portable()
            if media:
                bundle["media_assets"] = media
            raw = canonical(bundle, MAX_BUNDLE)
        write_new(destination, raw)
        return sha(raw)

    @classmethod
    def import_bundle(cls, source, root):
        # No archive extraction, arbitrary paths, executable files or overwrite.
        source_raw = read_limited(Path(source), MAX_BUNDLE)
        bundle = decode(source_raw, MAX_BUNDLE)
        keys = {"format", "schema_version", "project_id", "dependencies", "revisions", "objects", "approvals"}
        S.obj(bundle, "bundle", allowed=keys | {"runs", "run_steps", "events", "media_assets"}, required=keys)
        present = set(bundle) & {"runs", "run_steps", "events"}
        if present and present != {"runs", "run_steps", "events"}:
            raise AetherError("incomplete portable ledger")
        if bundle["format"] != "aether-project" or type(bundle["schema_version"]) is not int or bundle["schema_version"] != VERSION:
            raise AetherError("unsupported bundle format/version")
        pid = ident(bundle["project_id"], "project_id")
        from .project_assets import validate_portable as validate_media, AssetStore
        validate_media(bundle.get("media_assets", []), pid)
        S.obj(bundle["dependencies"], "dependencies")
        objects = S.obj(bundle["objects"], "objects")
        if len(objects) > MAX_OBJECTS:
            raise AetherError("object limit exceeded")
        parsed = {}
        for h, obj in objects.items():
            digest(h, "object hash")
            art = Artifact.parse(obj)
            if h != art.sha256 or art.project_id != pid:
                raise AetherError("bundle content hash or project mismatch")
            parsed[h] = art
        chain = S.arr(bundle["revisions"], "revisions", max_len=MAX_REVISIONS)
        previous = None
        prior_mapping = {}
        used = set()
        for i, row in enumerate(chain, 1):
            S.obj(row, "revision entry", allowed={"digest","body"}, required={"digest","body"})
            key, body = row["digest"], row["body"]
            digest(key, "revision digest")
            rkeys = {"schema_version","project_id","number","parent","artifacts"}
            S.obj(body, "revision body", allowed=rkeys, required=rkeys)
            if sha(canonical(body)) != key or body["schema_version"] != VERSION or body["project_id"] != pid or body["number"] != i or body["parent"] != previous:
                raise AetherError("invalid revision chain")
            mapping = S.obj(body["artifacts"], "artifacts")
            if not set(prior_mapping) <= set(mapping) or len(mapping) > MAX_OBJECTS:
                raise AetherError("artifact deletion or oversized revision")
            for aid, h in mapping.items():
                digest(h, "artifact digest")
                art = parsed.get(h)
                if art is None or aid != art.kind + ":" + art.artifact_id or art.revision > i:
                    raise AetherError("missing or invalid artifact identity")
                if prior_mapping.get(aid) != h and art.revision != i:
                    raise AetherError("artifact revision rollback or future insertion")
                used.add(h)
            prior_mapping = mapping
            previous = key
        if used != set(parsed):
            raise AetherError("unreferenced bundle objects")
        approvals = S.arr(bundle["approvals"], "approvals", max_len=MAX_OBJECTS)
        seen = set()
        for a in approvals:
            S.obj(a, "approval", required={"revision","artifact_sha256","policy_version"})
            k = (digest(a["revision"], "revision"), digest(a["artifact_sha256"], "artifact"), S.string(a["policy_version"], "policy", min_len=1, max_len=2000))
            cls._validate_approval(a, *k, chain)
            if k in seen:
                raise AetherError("duplicate approval")
            seen.add(k)
        from .project_jobs import validate_portable
        runs = bundle.get("runs", [])
        steps = bundle.get("run_steps", [])
        events = bundle.get("events", [])
        validate_portable(runs, steps, chain, approvals)
        S.arr(events, "events", max_len=MAX_OBJECTS * 4)
        for event in events:
            S.obj(event, "event", allowed={"kind", "body"}, required={"kind", "body"})
            S.string(event["kind"], "event.kind", min_len=1, max_len=64)
            S.obj(event["body"], "event.body")
        store = cls.init(root, pid)
        AssetStore(store).restore(bundle.get("media_assets", []))
        with store.transaction() as db:
            for art in parsed.values():
                write_new(store.objects / art.sha256, art.raw)
                store._object(art.sha256)
            for row in chain:
                b = row["body"]
                db.execute("INSERT INTO revisions VALUES (?,?,?,?)", (b["number"], row["digest"], b["parent"], canonical(b)))
            for a in approvals:
                db.execute("INSERT INTO approvals VALUES (?,?,?,?)", (a["revision"], a["artifact_sha256"], a["policy_version"], canonical(a)))
            db.execute("UPDATE meta SET value=? WHERE key='head'", (previous or "",))
            for event in events:
                store._event(db, event["kind"], event["body"])
            for run in runs:
                db.execute("INSERT INTO runs VALUES (?,?,?)", (run["id"], run["revision"], canonical(run)))
            for step in steps:
                db.execute("INSERT INTO run_steps VALUES (?,?,?,?)", (step["run_id"], step["seq"], step["operation"], canonical(step)))
            db.execute("INSERT INTO meta VALUES (?,?)", ("import_source_sha256", sha(source_raw)))
            db.execute("INSERT INTO meta VALUES (?,?)", ("import_head", previous or ""))
            db.execute("INSERT INTO meta VALUES (?,?)", ("imported_runs", canonical([r["id"] for r in runs]).decode("utf-8")))
        # Preserve the exact source for explicit legacy-bundle upgrade; no rewrite.
        if not present:
            write_new(store.root / "import-original.json", source_raw)
        store.validate()
        return store
