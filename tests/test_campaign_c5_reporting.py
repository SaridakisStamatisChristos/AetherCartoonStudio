"""Narrow reporting tests only; mocked data is never film acceptance evidence."""
import json
import sys

import pytest

from aethercartoon.config import AetherError
from scripts.campaign_c import c5_qualify as Q


def test_failed_completed_film_keeps_actual_count_and_failure_status(tmp_path,monkeypatch):
    work=tmp_path/"qualification"
    monkeypatch.setattr(sys,"argv",["c5_qualify",str(work),"--render"])
    monkeypatch.setattr(Q,"native_checks",lambda settings:(None,[],None,{"native":"PASS"}))
    private="PRIVATE_SOURCE_SENTINEL"
    monkeypatch.setattr(Q,"media_checks",lambda *args:{"rendered_films":1,"media_status":"FAIL",
        "publication_state":"failed","verification":{"status":"FAIL","checks":{
            "mouth":{"status":"FAIL","details":private},"decode":{"status":"PASS"}}}})
    with pytest.raises(AetherError,match="C5_FILM_NOT_VERIFIED"):
        Q.main()
    raw=(work/"c5-evidence.json").read_text(encoding="utf-8")
    report=json.loads(raw)
    assert report["rendered_films"]==1
    assert report["media_status"]==report["verification_status"]=="FAIL"
    assert report["verification_checks"]=={"mouth":"FAIL","decode":"PASS"}
    assert private not in raw
    assert private in (work/"verification-private.json").read_text(encoding="utf-8")


def test_early_failure_has_no_invented_completed_film_or_raw_error(tmp_path,monkeypatch):
    work=tmp_path/"qualification"
    monkeypatch.setattr(sys,"argv",["c5_qualify",str(work),"--render"])
    monkeypatch.setattr(Q,"native_checks",lambda settings:(None,[],None,{"native":"PASS"}))
    def fail(*args):
        raise AetherError("PRIVATE_ERROR_SENTINEL")
    monkeypatch.setattr(Q,"media_checks",fail)
    with pytest.raises(AetherError,match="PRIVATE_ERROR_SENTINEL"):
        Q.main()
    raw=(work/"c5-evidence.json").read_text(encoding="utf-8")
    report=json.loads(raw)
    assert report["rendered_films"]==0 and report["media_status"]=="FAIL"
    assert "PRIVATE_ERROR_SENTINEL" not in raw
