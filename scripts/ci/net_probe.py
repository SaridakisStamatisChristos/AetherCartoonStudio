"""Intentional external network probe (A6 / AC-10). Stdlib only; prints one JSON object.

Each attempt is reported as "reached", "blocked" (an error before any reply) or "inconclusive" (a timeout: no proof
either way). Run it OUTSIDE the isolation boundary as the positive control (it must reach the network, otherwise the
probe proves nothing) and INSIDE (every external attempt must be "blocked"; loopback must work).

    python scripts/ci/net_probe.py [--node]
"""
import json
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import urllib.error
import urllib.request

TIMEOUT = 5.0
HOST = "example.com"
TCP_V4 = [("1.1.1.1", 443), ("8.8.8.8", 53)]
UDP_DNS = ("8.8.8.8", 53)


TLS_REACHED = ("CERT", "UNABLE_TO_VERIFY", "SELF_SIGNED", "DEPTH_ZERO", "ERR_TLS", "ERR_SSL")


def _classify(fn):
    """A TLS failure means a TCP connection and a handshake with *something* happened: that is "reached"."""
    try:
        return "reached" if fn() else "blocked"
    except socket.timeout:
        return "inconclusive"
    except ssl.SSLError:
        return "reached"
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ssl.SSLError):
            return "reached"
        return "inconclusive" if "timed out" in str(exc).lower() else "blocked"
    except (OSError, ValueError) as exc:
        if "timed out" in str(exc).lower():
            return "inconclusive"
        return "blocked"


def dns():
    return bool(socket.getaddrinfo(HOST, 443, proto=socket.IPPROTO_TCP))


def tcp(addr):
    def go():
        with socket.create_connection(addr, timeout=TIMEOUT):
            return True
    return go


def udp_dns():
    q = struct.pack(">HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0) + b"".join(
        bytes([len(p)]) + p.encode() for p in HOST.split(".")) + b"\0" + struct.pack(">HH", 1, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(TIMEOUT)
        s.sendto(q, UDP_DNS)
        data, _ = s.recvfrom(512)
        return data[:2] == q[:2]


def https_python():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # direct: proxies are not isolation
    with opener.open(f"https://{HOST}/", timeout=TIMEOUT) as r:
        return r.status < 600


def https_node():
    node = shutil.which("node")
    if not node:
        raise OSError("node missing")
    js = (f"fetch('https://{HOST}/',{{signal:AbortSignal.timeout({int(TIMEOUT * 1000)})}})"
          ".then(r=>{console.log('STATUS',r.status)}).catch(e=>{console.log('ERR',e.name,String(e.cause&&e.cause.code||e.message))})")
    out = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=TIMEOUT * 4).stdout
    if "STATUS" in out:
        return True
    if "TimeoutError" in out:
        raise socket.timeout()
    if any(code in out for code in TLS_REACHED):
        raise ssl.SSLError(out.strip())
    return False


def loopback():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    t = threading.Thread(target=lambda: srv.accept()[0].sendall(b"ok"), daemon=True)
    t.start()
    with socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT) as c:
        ok = c.recv(2) == b"ok"
    srv.close()
    return ok


def main() -> int:
    res = {"dns": _classify(dns)}
    for host, port in TCP_V4:
        res[f"tcp:{host}:{port}"] = _classify(tcp((host, port)))
    res["udp-dns:8.8.8.8:53"] = _classify(udp_dns)
    res["https-python"] = _classify(https_python)
    if "--node" in sys.argv:
        res["https-node-fetch"] = _classify(https_node)
    res["loopback"] = _classify(loopback)
    external = {k: v for k, v in res.items() if k != "loopback"}
    res["_summary"] = {"all_external_blocked": all(v == "blocked" for v in external.values()),
                       "any_external_reached": any(v == "reached" for v in external.values()),
                       "loopback_ok": res["loopback"] == "reached"}
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
