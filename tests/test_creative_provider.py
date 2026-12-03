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
