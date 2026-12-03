"""C2 fixed-endpoint REST adapters; no SDK, redirects, proxy or model-selected URL."""
from __future__ import annotations

import http.client
import json
import os
import ssl
import time

from .creative_provider import ProviderError, SYSTEM, MAX_REPLY
from .project_schema import canonical, decode
from . import schema as S

ENDPOINTS = {
    "gemini":("generativelanguage.googleapis.com",443),
    "openai":("api.openai.com",443),
    "anthropic":("api.anthropic.com",443),
}
KEYS={"gemini":"GEMINI_API_KEY","openai":"OPENAI_API_KEY","anthropic":"ANTHROPIC_API_KEY"}


def payload(profile,req,schema,pack):
    prompt=pack.decode("utf-8")
    if profile.provider=="gemini":
        return "/v1beta/models/"+req.model+":generateContent", {
            "systemInstruction":{"parts":[{"text":SYSTEM}]},"contents":[{"role":"user","parts":[{"text":prompt}]}],
            "generationConfig":{"candidateCount":1,"maxOutputTokens":req.output_tokens,
                                "responseMimeType":"application/json","responseJsonSchema":schema}}
    if profile.provider=="anthropic":
        return "/v1/messages",{"model":req.model,"max_tokens":req.output_tokens,"system":SYSTEM,
                               "messages":[{"role":"user","content":prompt}],
                               "output_config":{"format":{"type":"json_schema","schema":schema}}}
    # Local adapter uses a configured loopback OpenAI-compatible endpoint.
    return "/v1/chat/completions",{"model":req.model,"max_completion_tokens":req.output_tokens,
                                  "messages":[{"role":"system","content":SYSTEM},{"role":"user","content":prompt}],
                                  "response_format":{"type":"json_schema","json_schema":{"name":"creative_result","strict":True,"schema":schema}},
                                  "stream":False}


def real_transport(host,port,path,headers,body,timeout,local):
    conn=(http.client.HTTPConnection(host,port,timeout=timeout) if local else
          http.client.HTTPSConnection(host,port,timeout=timeout,context=ssl.create_default_context()))
    start=time.monotonic()
    try:
        conn.request("POST",path,body=body,headers=headers)
        response=conn.getresponse()
        # Do not log provider error bodies or follow Location redirects.
        if response.status!=200:
            return response.status,response.getheader("Retry-After"),b""
        parts=[]
        total=0
        while True:
            if time.monotonic()-start>timeout:
                raise ProviderError("UNKNOWN")
            if conn.sock is not None:
                conn.sock.settimeout(max(0.1,timeout-(time.monotonic()-start)))
            chunk=response.read1(min(65536,MAX_REPLY+1-total))
            if not chunk:
                break
            total+=len(chunk)
            if total>MAX_REPLY:
                raise ProviderError("UNKNOWN")
            parts.append(chunk)
        return response.status,None,b"".join(parts)
    finally:
        conn.close()


def tokens(v):
    return S.integer(v,"provider token usage",lo=0,hi=10**9)


def parse_response(provider,raw):
    response=decode(raw,MAX_REPLY)
    try:
        if provider=="gemini":
            if response.get("promptFeedback",{}).get("blockReason"):
                raise ProviderError("REFUSAL")
            candidates=response["candidates"]
            if len(candidates)!=1:
                raise ProviderError("REFUSAL")
            candidate=candidates[0]
            finish=candidate["finishReason"]
            if finish!="STOP":
                raise ProviderError("TRUNCATED" if finish=="MAX_TOKENS" else "REFUSAL")
            parts=candidate["content"]["parts"]
            text="".join(p["text"] for p in parts if not p.get("thought",False))
            u=response["usageMetadata"]
            usage={"input":tokens(u["promptTokenCount"]),
                   "output":tokens(u["candidatesTokenCount"])+tokens(u.get("thoughtsTokenCount",0)),
                   "cached":tokens(u["cachedContentTokenCount"]) if "cachedContentTokenCount" in u else None}
            if tokens(u["totalTokenCount"])!=usage["input"]+usage["output"] or u.get("toolUsePromptTokenCount",0):
                raise ProviderError("UNKNOWN")
        elif provider=="anthropic":
            finish=response["stop_reason"]
            if finish!="end_turn":
                raise ProviderError("TRUNCATED" if finish=="max_tokens" else "REFUSAL")
            text="".join(p["text"] for p in response["content"] if p["type"]=="text")
            u=response["usage"]
            cached=tokens(u.get("cache_read_input_tokens",0))
            usage={"input":tokens(u["input_tokens"])+cached+tokens(u.get("cache_creation_input_tokens",0)),
                   "output":tokens(u["output_tokens"]),"cached":cached if "cache_read_input_tokens" in u else None}
        else:
            choices=response["choices"]
            if len(choices)!=1:
                raise ProviderError("UNKNOWN")
            c=choices[0]
            if c["message"].get("refusal"):
                raise ProviderError("REFUSAL")
            if c["finish_reason"]!="stop":
                raise ProviderError("TRUNCATED" if c["finish_reason"]=="length" else "REFUSAL")
            text=c["message"]["content"]
            u=response["usage"]
            details=u.get("prompt_tokens_details") or {}
            usage={"input":tokens(u["prompt_tokens"]),"output":tokens(u["completion_tokens"]),
                   "cached":tokens(details["cached_tokens"]) if "cached_tokens" in details else None}
        if not isinstance(text,str) or not text:
            raise ProviderError("UNKNOWN")
        return text.encode("utf-8"),usage
    except (KeyError,TypeError,AttributeError,ValueError,UnicodeError):
        raise ProviderError("UNKNOWN") from None


def generate(profile,req,schema,pack,transport=None):
    path,body=payload(profile,req,schema,pack)
    local=profile.provider=="local"
    headers={"Content-Type":"application/json","Accept":"application/json"}
    if local:
        host,port="127.0.0.1",profile.local_port
    else:
        host,port=ENDPOINTS[profile.provider]
        key=os.environ.get(KEYS[profile.provider])
        if not key or len(key)>4096 or any(ord(c)<33 or ord(c)>126 for c in key):
            raise ProviderError("MISSING_KEY")
        if profile.provider=="gemini":
            headers["x-goog-api-key"]=key
        elif profile.provider=="anthropic":
            headers.update({"x-api-key":key,"anthropic-version":"2023-06-01"})
        else:
            headers["Authorization"]="Bearer "+key
    status,retry_after,raw=(transport or real_transport)(host,port,path,headers,canonical(body),profile.timeout,local)
    if status==429:
        # HTTP-date or malformed values require manual reconciliation instead of guessing.
        if retry_after is not None and (not retry_after.isascii() or not retry_after.isdigit() or len(retry_after)>6):
            raise ProviderError("UNKNOWN")
        raise ProviderError("RATE_LIMIT",int(retry_after or "0"))
    if status!=200:
        raise ProviderError("HTTP_REJECTED" if status in (400,401,403,404,422) else "UNKNOWN")
    return parse_response(profile.provider,raw)
