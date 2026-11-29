"""End-to-end: examples/films/hello.screenplay.json -> real Kokoro speech, scene.py, HyperFrames render, FFmpeg, verify.

Slow (about a minute on CPU) and needs the full installation, so it is opt-in:
    $env:AETHER_INTEGRATION = '1'; python -m pytest tests/test_integration.py -q
A second produce of the same screenplay must reuse every cached stage.
"""
import os
from pathlib import Path

import pytest

from aethercartoon import screenplay
from aethercartoon.config import Settings
from aethercartoon.pipeline import Producer
from aethercartoon.verify import verify_film

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(os.environ.get("AETHER_INTEGRATION") != "1", reason="set AETHER_INTEGRATION=1 to run")


def test_hello_film_end_to_end(tmp_path):
    s = Settings()
    plan = screenplay.load(ROOT / "examples" / "films" / "hello.screenplay.json", s)
    manifest = Producer(s).produce(plan, tmp_path / "hello")
    report = verify_film(tmp_path / "hello", plan.library)
    assert report["pass"], {k: v for k, v in report["checks"].items() if not v["pass"]}
    assert report["checks"]["format"]["width"] == 1280 and report["checks"]["format"]["fps"] == 24
    assert len(manifest["output"]["lines"]) == 2

    again = Producer(s).produce(screenplay.load(ROOT / "examples" / "films" / "hello.screenplay.json", s), tmp_path / "hello")
    reused = again["scenes"][0]["reused"]
    assert reused == {"compile": True, "render": True, "normalize": True}
    assert all(sp["cached"] for sp in again["scenes"][0]["speech"])
