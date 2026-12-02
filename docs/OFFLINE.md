# Offline production: what is enforced, where, and what is not claimed

## Platform boundary (A6 / G6)

| Platform | Boundary | Status |
|---|---|---|
| Linux x86-64 (qualified on GitHub `ubuntu-24.04`) | **Enforced**: the production runs in a fresh network namespace that has only loopback (`scripts/ci/netns-run.sh`: `unshare --net` + `setpriv` back to the calling user). No interface or route leaves the namespace; the DNS stub is unreachable. | Qualified by the `offline isolation enforced` CI job |
| Windows | **None applied.** Enforcing it would need an owner decision (a VM, a disabled adapter, or narrowly scoped firewall rules). The CI job samples the production's TCP connections and UDP endpoints instead (`scripts/offline_probe.ps1`). | **UNVERIFIED**: monitoring only, not offline certification. Owner decision (2026-12-01, A9): Windows offline production is **unsupported** for certification |
| macOS / ARM | not supported in Campaign A | — |

## What the Linux qualification proves

1. **Positive control**: outside the namespace, the intentional probe (`scripts/ci/net_probe.py`) reaches
   the network by DNS, TCP (1.1.1.1:443, 8.8.8.8:53), a UDP DNS query, HTTPS from Python (proxies ignored)
   and HTTPS from Node `fetch`. If it cannot, the job fails: the probe would prove nothing.
2. Inside the namespace every one of those attempts is **blocked** (an error before any reply; a timeout
   would count as inconclusive and fail), and loopback works.
3. A real two-scene film (`tests/fixtures/a4/acceptance.screenplay.json`) is produced with `--offline` from
   **cold** caches inside the namespace (fresh speech, compile, render and HyperFrames caches; the runtime
   was provisioned beforehand), and passes `verify`.
4. An online cold reference of the same screenplay is compared: speech WAVs and compiled compositions must
   be byte-identical, the film audio PCM identical, and the video within PSNR >= 40 dB (min) / 45 dB (mean).
   First qualification run: the two films were byte-identical.

## What `--offline` itself does (any platform)

- refuses any composition that references a network resource (`aethercartoon/offline_audit.py`: HTML
  attributes incl. srcset/poster, CSS `url()`/`@import`, JS fetch/XHR/WebSocket/imports), checked after a
  fresh compile and again right before any render, including compositions reused from cache;
- never provisions anything (install commands refuse to download in offline mode);
- keeps the v0.1 environment hints (`npm_config_offline`, dead `HTTP(S)_PROXY`, `HF_HUB_OFFLINE`).
  **These are hints, not isolation**: A6 reproduced that DNS, raw TCP, UDP, direct HTTPS and Node `fetch`
  all reach the internet with exactly that environment (AC-10).

Without `--offline` the same audit runs; a network reference is logged and the film is marked not
release-qualified.

## Not claimed

- That arbitrary JavaScript in a composition is sandboxed. The static audit cannot see URLs built at run
  time; on Linux the namespace is what stops them.
- Windows offline enforcement (above).
- Any authoring UI (AC-20). The character studio of the pinned character-skill-build
  (`studio/index.html`, served by `tools/serve.py`) loads GSAP 3.12.2 from cdnjs and fonts from Google
  Fonts (inspected at commit `59e01db2`); the HyperFrames Studio of the optional source checkout is a dev
  server. Neither is part of offline production or its certification. Production uses the compiler's
  generated compositions (vendored GSAP, no CDN; audited) and the locked CLI renderer.
- That provisioning works offline: provisioning is the one online step (see `docs/PROVISIONING.md`).

## Reproduce

```bash
bash scripts/ci/netns-run.sh python3 scripts/ci/net_probe.py --node                 # all external: blocked
AETHER_INTEGRATION=1 .venv/bin/python -m pytest -q tests/test_offline_isolation.py -k linux
```

## Windows monitor attribution (A9 / NEW-A9-01)

Main CI on `c86acfa` reported `ffmpeg[4084] -> 34.54.185.247:443` and a wildcard UDP socket for "ffmpeg". The A6
monitor remembered every PID it had seen in the job's tree and queried sockets for all of them on every later sample.
Windows reuses PIDs, so once the pipeline's ffmpeg had exited, an unrelated process that got the same PID was reported
under ffmpeg's name (reproduced with the A6 logic on synthetic snapshots: `docs/campaign-a/evidence/A9-repro-offline-attrib.ps1`).
The monitor now attributes a socket only to a LIVE member of the job's tree in that sample, identified by PID +
creation time, and only if that identity still holds after the socket query (`scripts/offline_attrib.ps1`,
`tests/test_offline_attrib.py`, with a positive control: a live child's external connection is still reported). This
removes a false alarm. It does not turn monitoring into enforcement: sampling can still miss short-lived sockets,
and (A9 review) a socket whose process exits between the socket query and the identity re-check is now dropped
instead of reported; the A6 monitor would have reported it (under a possibly reused name).
