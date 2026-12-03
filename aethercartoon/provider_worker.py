"""Private subprocess entry point for bounded C2 HTTP I/O."""
from __future__ import annotations
import base64
import json
import sys
from .provider_http import ENDPOINTS, real_transport


def main():
    try:
        raw=sys.stdin.buffer.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:
            return 1
        v=json.loads(raw)
        host,port=v["host"],v["port"]
        if v["local"] is True:
            if host!="127.0.0.1" or type(port) is not int or not 1<=port<=65535 or v["path"]!="/v1/chat/completions":
                return 1
        elif v["local"] is not False or (host,port) not in ENDPOINTS.values():
            return 1
        status,retry,body=real_transport(host,port,v["path"],v["headers"],
                                        base64.b64decode(v["body"],validate=True),v["timeout"],v["local"])
        sys.stdout.write(json.dumps({"status":status,"retry_after":retry,"body":base64.b64encode(body).decode("ascii")},separators=(",",":")))
        return 0
    except Exception:
        return 1  # no exception text, URLs, credentials or response body in diagnostics


if __name__=="__main__":
    sys.exit(main())
