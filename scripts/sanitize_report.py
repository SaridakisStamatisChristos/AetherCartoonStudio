"""Copy a report replacing machine-specific absolute paths with <repo> and ~ (for committing evidence).

    python scripts/sanitize_report.py SRC DST
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()


def variants(p: Path):
    s = str(p)
    return [s.replace("\\", "\\\\"), s, s.replace("\\", "/")]


def main(src, dst):
    text = Path(src).read_text(encoding="utf-8")
    for old in variants(ROOT):
        text = text.replace(old, "<repo>")
    for old in variants(HOME):
        text = text.replace(old, "~")
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    Path(dst).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
