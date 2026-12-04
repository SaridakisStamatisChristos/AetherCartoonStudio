"""C4 append-only series history, atomic branch pointers, explicit forks.

Stored separately from C1 and media. Every accepted episode binds the previous
snapshot, immutable genesis, explicit reviewer and exact proposal bytes.
"""
from __future__ import annotations
from pathlib import Path
import sqlite3
from contextlib import contextmanager
from .config import AetherError
from .project_schema import canonical,decode,sha,digest,ident,text,MAX_BYTES
from .project_store import write_new,read_limited,sync_dir
from .canon import snapshot,diff,context_slice
from .canon_history import project_episode,verify_bundle

MAX_EPISODES=1024
MAX_BRANCHES=128


class Series:
    def __init__(self,root):
        self.root=Path(root).absolute()
        self.db=self.root/"series.sqlite3"
        self.genesis=decode(read_limited(self.root/"genesis.json",MAX_BYTES))
        if self.root.is_symlink() or self.db.is_symlink() or not self.db.is_file():
            raise AetherError("unsafe or missing series root")
        self.base=snapshot(self.genesis)
        with self.tx(False) as db:
            if db.execute("PRAGMA user_version").fetchone()[0]!=1:
                raise AetherError("unsupported series database")
            row=db.execute("SELECT value FROM meta WHERE key='genesis'").fetchone()
            if row is None or row[0]!=sha(canonical(self.genesis)):
                raise AetherError("series genesis changed")

    @classmethod
    def init(cls,root,genesis):
        base=snapshot(genesis)
        root=Path(root).absolute()
        root.mkdir(exist_ok=False)
        write_new(root/"genesis.json",canonical(genesis))
        db=sqlite3.connect(root/"series.sqlite3")
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.executescript("""
                CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE episodes(digest TEXT PRIMARY KEY,parent TEXT REFERENCES episodes(digest),
                     episode_id TEXT NOT NULL,body BLOB NOT NULL);
                CREATE TABLE branches(id TEXT PRIMARY KEY,head TEXT REFERENCES episodes(digest),body BLOB NOT NULL);
                PRAGMA user_version=1;
            """)
            with db:
                db.execute("INSERT INTO meta VALUES ('genesis',?)",(sha(canonical(genesis)),))
                db.execute("INSERT INTO branches VALUES ('main',NULL,?)",(canonical({"origin_branch":None,"origin_head":None,"reason":"initial series"}),))
        finally:
            db.close()
        sync_dir(root)
        sync_dir(root.parent)
        return cls(root)

    @contextmanager
    def tx(self,write=True):
        if self.root.is_symlink() or self.db.is_symlink() or not self.db.is_file():
            raise AetherError("unsafe series database")
        db=sqlite3.connect(self.db,timeout=15,isolation_level=None)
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

    def _head(self,db,branch):
        ident(branch,"branch")
        row=db.execute("SELECT head FROM branches WHERE id=?",(branch,)).fetchone()
        if row is None:
            raise AetherError("unknown series branch")
        return row[0]

    def _episode(self,db,key):
        digest(key,"episode revision")
        row=db.execute("SELECT parent,episode_id,body FROM episodes WHERE digest=?",(key,)).fetchone()
        if row is None:
            raise AetherError("missing episode revision")
        raw=bytes(row[2])
        v=decode(raw)
        if sha(raw)!=key or canonical(v)!=raw or v["parent"]!=row[0] or v["episode"]["id"]!=row[1] or v["genesis_sha256"]!=self.base["genesis_sha256"]:
            raise AetherError("corrupt episode revision")
        return v

    def _chain(self,db,head):
        chain=[]
        seen=set()
        while head is not None:
            if head in seen or len(chain)>=MAX_EPISODES:
                raise AetherError("episode chain cycle or limit")
            seen.add(head)
            v=self._episode(db,head)
            chain.append((head,v))
            head=v["parent"]
        chain.reverse()
        current=self.base
        ids=set()
        history=[]
        for key,v in chain:
            if v["episode"]["id"] in ids:
                raise AetherError("duplicate episode identity on branch")
            ids.add(v["episode"]["id"])
            if v["review"]["proposal_sha256"]!=sha(canonical(v["episode"])):
                raise AetherError("episode review digest mismatch")
            actual=project_episode(self.genesis,current,v["episode"],history)
            if actual!=v["result"]:
                raise AetherError("stored canon projection does not reproduce")
            current=actual["snapshot"]
            history.append((key,v))
        return chain,current

    def inspect(self,branch="main"):
        with self.tx(False) as db:
            head=self._head(db,branch)
            chain,current=self._chain(db,head)
            return {"series_id":self.genesis["series_id"],"branch":branch,"head":head,
                    "snapshot":current,"snapshot_sha256":sha(canonical(current)),
                    "episodes":[{"revision":k,"id":v["episode"]["id"],"warnings":v["result"]["warnings"]} for k,v in chain]}

    def preview(self,branch,episode):
        with self.tx(False) as db:
            head=self._head(db,branch)
            chain,current=self._chain(db,head)
            result=project_episode(self.genesis,current,episode,chain)
            return {"head":head,"proposal_sha256":sha(canonical(episode)),"result":result,
                    "diff":diff(current,result["snapshot"])}

    def context(self,branch,*,cast,locations,facts,objects):
        """Summary is taken from the accepted head, not arbitrary supplied text."""
        with self.tx(False) as db:
            head=self._head(db,branch)
            chain,current=self._chain(db,head)
            summary=chain[-1][1]["episode"]["summary"] if chain else "No accepted episodes."
            result=context_slice(self.genesis,current,cast=cast,locations=locations,facts=facts,
                                 objects=objects,summary=summary)
            result["summary_source_revision"]=head
            result["summary_sha256"]=sha(canonical(summary))
            canonical(result,128*1024)
            return result

    def append(self,branch,episode,expected_head,expected_proposal,reviewer,reason,*,project_store=None):
        """One transaction: reproject, append, then CAS head. No media access."""
        digest(expected_proposal,"reviewed episode proposal")
        if sha(canonical(episode))!=expected_proposal:
            raise AetherError("episode proposal changed after review")
        text(reviewer,"reviewer",256)
        text(reason,"reason",2000)
        if "project_link" in episode:
            if project_store is None:
                raise AetherError("PLAN_LOCAL_SOURCE_REQUIRED")
            from .canon_project import verify_local_link
            verify_local_link(project_store,episode)
        elif project_store is not None:
            raise AetherError("PLAN_LINK_REQUIRED")
        with self.tx() as db:
            head=self._head(db,branch)
            if head!=expected_head:
                raise AetherError("stale series branch")
            chain,current=self._chain(db,head)
            if len(chain)>=MAX_EPISODES or db.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]>=MAX_EPISODES:
                raise AetherError("episode revision limit")
            result=project_episode(self.genesis,current,episode,chain)
            if any(v["episode"]["id"]==episode["id"] for _,v in chain):
                raise AetherError("episode already exists on branch; fork before retcon")
            record={"schema_version":1,"genesis_sha256":self.base["genesis_sha256"],"parent":head,
                    "episode":episode,"result":result,"review":{"reviewer":reviewer,"reason":reason,
                    "proposal_sha256":expected_proposal}}
            raw=canonical(record)
            key=sha(raw)
            row=db.execute("SELECT body FROM episodes WHERE digest=?",(key,)).fetchone()
            if row is None:
                db.execute("INSERT INTO episodes VALUES (?,?,?,?)",(key,head,episode["id"],raw))
            elif bytes(row[0])!=raw:
                raise AetherError("episode digest conflict")
            self._publish(db,branch,key)
            return key

    def _publish(self,db,branch,key):
        db.execute("UPDATE branches SET head=? WHERE id=?",(key,branch))

    def fork(self,source,new_branch,expected_source_head,at,reason):
        """Fork at an ancestor (or genesis); flag original downstream revisions."""
        ident(new_branch,"branch")
        text(reason,"retcon reason",2000)
        with self.tx() as db:
            head=self._head(db,source)
            if head!=expected_source_head:
                raise AetherError("stale source branch")
            chain,_=self._chain(db,head)
            revisions=[k for k,_ in chain]
            if at is not None and at not in revisions:
                raise AetherError("fork point is not on source branch")
            if db.execute("SELECT 1 FROM branches WHERE id=?",(new_branch,)).fetchone():
                raise AetherError("branch already exists")
            if db.execute("SELECT COUNT(*) FROM branches").fetchone()[0]>=MAX_BRANCHES:
                raise AetherError("branch limit")
            index=revisions.index(at)+1 if at else 0
            info={"origin_branch":source,"origin_head":head,"reason":reason,
                  "affected":[{"revision":k,"id":v["episode"]["id"],"status":"REVIEW_REQUIRED"} for k,v in chain[index:]]}
            db.execute("INSERT INTO branches VALUES (?,?,?)",(new_branch,at,canonical(info)))
            return info

    def bible(self,branch,project_id,revision,artifact_id):
        from .canon_project import bible_artifact
        with self.tx(False) as db:
            head=self._head(db,branch)
            chain,current=self._chain(db,head)
            return bible_artifact(self.genesis,current,project_id=project_id,revision=revision,
                                  artifact_id=artifact_id,canon_revision=len(chain)+1,series_head=head)

    def export(self,branch,destination):
        with self.tx(False) as db:
            head=self._head(db,branch)
            chain,current=self._chain(db,head)
            row=db.execute("SELECT body FROM branches WHERE id=?",(branch,)).fetchone()
            result={"schema_version":1,"genesis":self.genesis,"branch":branch,"branch_provenance":decode(bytes(row[0])),
                    "head":head,"episodes":[{"digest":k,"body":v} for k,v in chain],"end_snapshot":current}
            verify_bundle(result)
            raw=canonical(result,32*1024*1024)
            write_new(Path(destination),raw)
            return sha(raw)
