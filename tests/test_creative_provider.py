import json
import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import pytest

from aethercartoon.creative_provider import Creative, Ledger, Limits, Profile, ProviderError, Request, Replay
from aethercartoon.config import AetherError

SCHEMA={"type":"object","properties":{"action":{"type":"string","enum":["walk","idle"]}},
        "required":["action"],"additionalProperties":False}
REQ=Request("run-a","op-a","outline","approved-model","v1",{"story":"a walk"},{"actions":["walk","idle"]},100)
LIMIT=Limits(5,50000,500,2,300)


def fixture(provider="openai", content='{"action":"walk"}'):
    if provider=="gemini":
        v={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":content}]}}],
           "usageMetadata":{"promptTokenCount":50,"candidatesTokenCount":12,"thoughtsTokenCount":3,"totalTokenCount":65}}
    elif provider=="anthropic":
        v={"stop_reason":"end_turn","content":[{"type":"text","text":content}],
           "usage":{"input_tokens":50,"output_tokens":15}}
    else:
        v={"choices":[{"finish_reason":"stop","message":{"content":content}}],
           "usage":{"prompt_tokens":50,"completion_tokens":15}}
    return 200,None,json.dumps(v).encode()


def setup(tmp_path,monkeypatch,provider="openai",transport=None,limits=LIMIT):
    for k in ("GEMINI_API_KEY","OPENAI_API_KEY","ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k,"sentinel-key")
    p=Profile(provider,("approved-model",),True,True,True,True,10000,5)
    ledger=Ledger(tmp_path/"usage.sqlite")
    return Creative(p,ledger,limits,limits,transport or (lambda *a:fixture(provider))),ledger


def test_replay_socket_denied(monkeypatch):
    def nope(*args,**kwargs):
        raise AssertionError("network used")
    monkeypatch.setattr(socket,"socket",nope)
    r=Replay({REQ.identity(SCHEMA):b'{"action":"walk"}'})
    assert r.generate_structured(REQ,SCHEMA)=={"action":"walk"}
    assert r.usage()["network_requests"]==0
    with pytest.raises(ProviderError,match="REPLAY_MISS"):
        r.generate_structured(replace(REQ,operation="op-b"),SCHEMA)


@pytest.mark.parametrize("provider",["gemini","openai","anthropic","local"])
def test_adapter_contract(tmp_path,monkeypatch,provider):
    calls=[]
    def transport(host,port,path,headers,body,timeout,local):
        calls.append((host,path,json.loads(body)))
        assert "sentinel-key" not in body.decode()
        return fixture(provider)
    c,l=setup(tmp_path,monkeypatch,provider,transport)
    assert c.generate_structured(REQ,SCHEMA,offline=False)=={"action":"walk"}
    assert c.generate_structured(REQ,SCHEMA,offline=False)=={"action":"walk"}
    assert len(calls)==1
    assert l.usage()[0]["output_actual"]==15
    assert "sentinel-key" not in (tmp_path/"usage.sqlite").read_bytes().decode("latin1")
    assert "a walk" not in (tmp_path/"usage.sqlite").read_bytes().decode("latin1")


def test_offline_optin_and_unknown_model(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:pytest.fail("network"))
    for req,offline in ((REQ,True),(replace(REQ,model="unknown"),False)):
        with pytest.raises(ProviderError):
            c.generate_structured(req,SCHEMA,offline=offline)
    c.profile=replace(c.profile,allow_billable=False)
    with pytest.raises(ProviderError):
        c.generate_structured(REQ,SCHEMA,offline=False)
    assert l.usage()==[]


@pytest.mark.parametrize("content",['{"action":"walk","action":"idle"}','{"action":"fly"}','{"action":"walk","url":"https://evil"}','{','\x60\x60\x60json\n{"action":"walk"}\n\x60\x60\x60'])
def test_bad_structured_output(tmp_path,monkeypatch,content):
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:fixture(content=content))
    with pytest.raises(ProviderError,match="INVALID_RESPONSE"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    assert l.usage()[0]["state"]=="INVALID_RESPONSE"


def test_ambiguous_never_resends(tmp_path,monkeypatch):
    def timeout(*a):
        raise TimeoutError("sentinel-key")
    c,l=setup(tmp_path,monkeypatch,transport=timeout)
    with pytest.raises(ProviderError,match="UNKNOWN"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    with pytest.raises(ProviderError,match="UNRECONCILED"):
        c.generate_structured(replace(REQ,operation="op-b"),SCHEMA,offline=False)
    assert l.usage()[0]["input_actual"] is None
    assert l.usage()[0]["input_reserved"]==10000


def test_retry_after_and_request_cap(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:(429,"120",b""))
    with pytest.raises(ProviderError,match="RATE_LIMIT"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    with pytest.raises(ProviderError,match="RETRY_AFTER"):
        c.generate_structured(replace(REQ,operation="op-b"),SCHEMA,offline=False,retry_of="op-a")


def test_parallel_reservations_fail_closed(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch,limits=Limits(1,10000,100,0,60))
    def attempt(i):
        try:
            c.generate_structured(replace(REQ,operation="op-"+str(i)),SCHEMA,offline=False)
            return True
        except ProviderError:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt,range(8)))==1
    assert len(l.usage())==1


def test_recover_pending(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch)
    l.reserve(c.profile,REQ,"1"*64,LIMIT,LIMIT)
    assert Ledger(l.path).recover()==1
    assert l.usage()[0]["state"]=="UNKNOWN"
    with pytest.raises(ProviderError,match="UNRECONCILED"):
        c.generate_structured(replace(REQ,operation="op-b"),SCHEMA,offline=False)


def test_refusal_and_over_budget(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:(200,None,b'{"choices":[{"finish_reason":"stop","message":{"refusal":"no"}}]}'))
    with pytest.raises(ProviderError,match="REFUSAL"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    c.transport=lambda *a:(200,None,b'{"choices":[{"finish_reason":"stop","message":{"content":"{\\"action\\":\\"walk\\"}"}}],"usage":{"prompt_tokens":50,"completion_tokens":101}}')
    with pytest.raises(ProviderError,match="OVER_BUDGET"):
        c.generate_structured(replace(REQ,operation="op-b"),SCHEMA,offline=False)


def test_cancel_before_dispatch(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:pytest.fail("network"))
    with pytest.raises(ProviderError,match="CANCELLED"):
        c.generate_structured(REQ,SCHEMA,offline=False,cancellation=lambda:True)
    assert l.usage()==[]


def test_policy_is_pinned_across_reopen(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch)
    c.generate_structured(REQ,SCHEMA,offline=False)
    other=Creative(c.profile,Ledger(l.path),replace(LIMIT,requests=6),LIMIT,c.transport)
    with pytest.raises(ProviderError,match="POLICY_CHANGED"):
        other.generate_structured(replace(REQ,operation="op-b"),SCHEMA,offline=False)
    assert len(l.usage())==1


def test_request_budget_denies_before_dispatch(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:pytest.fail("network"))
    with pytest.raises(ProviderError,match="REQUEST_BUDGET"):
        c.generate_structured(REQ,SCHEMA,offline=False,budget=replace(LIMIT,input_tokens=999))
    assert l.usage()==[]


def test_bounded_corrections_no_raw_rejected_output(tmp_path,monkeypatch):
    # Freeze UTC time so same-second correction cannot depend on runner speed.
    from aethercartoon import creative_provider as C
    monkeypatch.setattr(C.time,"time",lambda:1_800_000_000.1)
    monkeypatch.setattr(C.time,"time_ns",lambda:1_800_000_000_100_000_000)
    sent=[]
    def transport(*args):
        sent.append(json.loads(args[4]))
        return fixture(content='{"action":"BAD_SENTINEL"}')
    limits=Limits(10,100000,1000,8,300)
    c,l=setup(tmp_path,monkeypatch,transport=transport,limits=limits)
    for i,previous in enumerate([None,"op-a","op-b"]):
        req=replace(REQ,operation=["op-a","op-b","op-c"][i])
        with pytest.raises(ProviderError,match="INVALID_RESPONSE"):
            c.generate_structured(req,SCHEMA,offline=False,retry_of=previous,correction=previous is not None)
    with pytest.raises(ProviderError,match="STAGE_RETRY_LIMIT"):
        c.generate_structured(replace(REQ,operation="op-d"),SCHEMA,offline=False,retry_of="op-c",correction=True)
    assert len(sent)==3
    assert "correction" in json.loads(sent[1]["messages"][1]["content"])
    assert "BAD_SENTINEL" not in json.dumps(sent)


def test_transient_retry_and_no_branching(tmp_path,monkeypatch):
    from aethercartoon import creative_provider as C
    monkeypatch.setattr(C.time,"time",lambda:1_800_000_000.1)
    monkeypatch.setattr(C.time,"time_ns",lambda:1_800_000_000_100_000_000)
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:(429,"0",b""))
    with pytest.raises(ProviderError,match="RATE_LIMIT"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    with pytest.raises(ProviderError,match="RATE_LIMIT"):
        c.generate_structured(replace(REQ,operation="op-b"),SCHEMA,offline=False,retry_of="op-a")
    with pytest.raises(ProviderError,match="RETRY_ALREADY_USED"):
        c.generate_structured(replace(REQ,operation="op-c"),SCHEMA,offline=False,retry_of="op-a")


def test_unknown_reconciliation_keeps_reservation(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:(503,None,b""))
    with pytest.raises(ProviderError,match="UNKNOWN"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    with pytest.raises(ProviderError,match="RECONCILIATION_DENIED"):
        l.reconcile("openai","op-a","1"*64)
    l.reconcile("openai","op-a","1"*64,confirmed=True)
    assert l.usage()[0]["state"]=="RECONCILED"
    assert l.usage()[0]["input_actual"] is None
    assert l.usage()[0]["input_reserved"]==10000
    with pytest.raises(ProviderError,match="EXISTING_RECONCILED"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    c.transport=lambda *a:fixture()
    assert c.generate_structured(replace(REQ,operation="op-b"),SCHEMA,offline=False)=={"action":"walk"}


def test_manual_no_network(monkeypatch):
    from aethercartoon.creative_provider import Manual
    monkeypatch.setattr(socket,"socket",lambda *a,**k:pytest.fail("network"))
    assert Manual(b'{"action":"idle"}').generate_structured(REQ,SCHEMA)=={"action":"idle"}
    with pytest.raises(AetherError):
        Manual(b'{"action":"fly"}').generate_structured(REQ,SCHEMA)


def test_subprocess_hard_deadline_no_network():
    from aethercartoon.provider_http import bounded_transport
    import sys,time
    start=time.monotonic()
    with pytest.raises(ProviderError,match="UNKNOWN"):
        bounded_transport("127.0.0.1",1,"/v1/chat/completions",{},b"{}",1,True,
                          command=[sys.executable,"-c","import sys,time; sys.stdin.buffer.read(); time.sleep(20)"])
    assert time.monotonic()-start<5


def test_config_template_and_explicit_enable(tmp_path):
    from aethercartoon.provider_config import template,load
    path=tmp_path/"profile.json"
    cfg=template("gemini")
    path.write_text(json.dumps(cfg),encoding="utf-8")
    assert not load(path)[0].enabled
    cfg["profile"]["enabled"]=True
    path.write_text(json.dumps(cfg),encoding="utf-8")
    with pytest.raises(AetherError):
        load(path)
    cfg["profile"].update(models=["owner-selected"],allow_external=True,allow_billable=True,input_ceiling=10000)
    cfg["run_limits"]["input_tokens"]=10000
    cfg["day_limits"]["input_tokens"]=10000
    path.write_text(json.dumps(cfg),encoding="utf-8")
    assert load(path)[0].enabled


@pytest.mark.parametrize("measured_seconds,accounted_seconds", [(0.0,0),(0.8,1)])
def test_retry_after_exact_completion_deadline_persisted(tmp_path,monkeypatch,measured_seconds,accounted_seconds):
    from types import SimpleNamespace
    from aethercartoon import creative_provider as C
    # Freeze BOTH clocks, independently. Exercise a coarse clock that reports
    # zero elapsed (observed on Windows) and a positive fractional duration.
    # Patch only this module's clock reference, not the global time module.
    base=1_800_000_000_000_000_000
    clock=[base+100_000_000]
    monotonic_clock=[100.0]
    monkeypatch.setattr(C,"time",SimpleNamespace(
        time=lambda:clock[0]/1_000_000_000,
        time_ns=lambda:clock[0],
        monotonic=lambda:monotonic_clock[0],
    ))
    c,l=setup(tmp_path,monkeypatch)
    def rate_limited(*args):
        clock[0]=base+900_000_000
        monotonic_clock[0]=100.0+measured_seconds
        return 429,"2",b""
    c.transport=rate_limited
    with pytest.raises(ProviderError,match="RATE_LIMIT"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    assert l.usage()[0]["elapsed"]==accounted_seconds
    # Reopen the ledger: deadline must survive the process boundary.
    c.ledger=Ledger(l.path)
    c.transport=lambda *args:fixture()
    retry=replace(REQ,operation="op-b")
    clock[0]=base+2_899_999_999
    with pytest.raises(ProviderError,match="RETRY_AFTER"):
        c.generate_structured(retry,SCHEMA,offline=False,retry_of="op-a")
    assert len(l.usage())==1
    clock[0]=base+2_900_000_000
    assert c.generate_structured(retry,SCHEMA,offline=False,retry_of="op-a")=={"action":"walk"}


def test_missing_legacy_positive_deadline_fails_closed(tmp_path,monkeypatch):
    c,l=setup(tmp_path,monkeypatch,transport=lambda *a:(429,"1",b""))
    with pytest.raises(ProviderError,match="RATE_LIMIT"):
        c.generate_structured(REQ,SCHEMA,offline=False)
    with l.tx() as db:
        db.execute("DELETE FROM retry_deadlines")
    with pytest.raises(ProviderError,match="RETRY_DEADLINE_UNVERIFIED"):
        c.generate_structured(replace(REQ,operation="op-b"),SCHEMA,offline=False,retry_of="op-a")
    assert len(l.usage())==1
