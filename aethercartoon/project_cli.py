"""Additive local C1 project CLI. No provider or rendering side effects."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .config import AetherError, load_lock
from .project_schema import decode, MAX_BYTES
from .project_store import ProjectStore, read_limited


def register(parser):
    sub = parser.add_subparsers(dest="project_command", required=True)
    from .narrative_cli import register as register_plan, register_review, register_commit, register_measure
    register_plan(sub.add_parser("plan", help="narrative plan proposal (offline by default)"))
    register_review(sub.add_parser("plan-revise",help="create a separate manual proposal revision"))
    register_commit(sub.add_parser("plan-commit",help="commit reviewed authored plan; approval separate"))
    register_measure(sub.add_parser("voice-measure",help="measure existing local PCM WAV"))
    from .series_cli import register as register_series
    register_series(sub.add_parser("series",help="local immutable series and continuity"))
    from .cast_cli import register as register_cast
    register_cast(sub.add_parser("cast",help="pinned local ACE casting and identity locks"))
    from .asset_cli import register as register_assets
    register_assets(sub.add_parser("asset",help="owner-attested local media ingress"))
    from .shot_cli import register as register_shots
    register_shots(sub.add_parser("shots",help="local shot planning and actual compiled framing checks"))
    for name in ("init", "inspect", "validate", "commit", "approve", "export", "import", "runs", "run-create", "run-advance", "migrate-screenplay", "restore-screenplay"):
        p = sub.add_parser(name)
        p.add_argument("root", type=Path)
        if name == "init":
            p.add_argument("--id")
        elif name == "commit":
            p.add_argument("artifacts", type=Path, nargs="+")
            p.add_argument("--expected-head", required=True, help="exact SHA-256 or 'none' for first revision")
        elif name == "approve":
            p.add_argument("revision")
            p.add_argument("artifact")
            p.add_argument("--policy", required=True)
            p.add_argument("--reviewer", required=True)
            p.add_argument("--reason", required=True)
            p.add_argument("--reject", action="store_true")
        elif name == "export":
            p.add_argument("destination", type=Path)
        elif name == "import":
            p.add_argument("source", type=Path)
        elif name == "run-create":
            p.add_argument("run_id")
            p.add_argument("episode_id")
            p.add_argument("revision")
            p.add_argument("artifact")
            p.add_argument("--policy", required=True)
        elif name == "run-advance":
            p.add_argument("run_id")
            p.add_argument("expected_seq", type=int)
            p.add_argument("target", choices=("PLANNED","VALIDATED","APPROVED","QUEUED","BLOCKED","FAILED","CANCELLED"))
            p.add_argument("operation")
            p.add_argument("evidence")
        elif name == "migrate-screenplay":
            p.add_argument("source", type=Path)
            p.add_argument("destination", type=Path)
            p.add_argument("--id", required=True)
            p.add_argument("--revision", type=int, required=True)
        elif name == "restore-screenplay":
            p.add_argument("source", type=Path)
            p.add_argument("destination", type=Path)
        p.set_defaults(fn=execute)


def execute(a):
    try:
        if a.project_command == "init":
            result = ProjectStore.init(a.root, a.id).inspect()
        elif a.project_command == "import":
            result = ProjectStore.import_bundle(a.source, a.root).inspect()
        else:
            store = ProjectStore(a.root)
            if a.project_command in ("runs","run-create","run-advance"):
                from . import project_jobs as J
                if a.project_command == "runs":
                    result = J.inspect(store)
                elif a.project_command == "run-create":
                    result = J.create(store,a.run_id,a.episode_id,a.revision,a.artifact,a.policy)
                else:
                    result = J.advance(store,a.run_id,a.expected_seq,a.target,a.operation,a.evidence)
            elif a.project_command in ("migrate-screenplay","restore-screenplay"):
                from . import project_migration as M
                result = {"sha256": M.migrate(a.source,a.destination,store.project_id,a.id,a.revision) if a.project_command == "migrate-screenplay" else M.restore(a.source,a.destination)}
            elif a.project_command == "inspect":
                result = store.inspect()
            elif a.project_command == "validate":
                result = store.validate()
            elif a.project_command == "commit":
                result = {"head": store.commit([decode(read_limited(p, MAX_BYTES)) for p in a.artifacts],
                                               None if a.expected_head == "none" else a.expected_head)}
            elif a.project_command == "approve":
                result = store.approve(a.revision, a.artifact, a.policy, a.reviewer, a.reason, not a.reject)
            elif a.project_command == "export":
                result = {"sha256": store.export(a.destination, load_lock())}
            else:
                raise AetherError("unknown project command")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (OSError, sqlite3.Error) as e:
        raise AetherError("project operation failed: " + type(e).__name__ + ": " + str(e)) from e


def main():
    parser = argparse.ArgumentParser(prog="python -m aethercartoon.project_cli")
    register(parser)
    try:
        return execute(parser.parse_args())
    except AetherError as e:
        print("error:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
