# Campaign A — AetherCartoonStudio production-core hardening

**Specification:** A-1.0 | **Target:** v0.2.0 release candidate | **Status:** proposed, not executed

Repository: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio

Baseline commit: `6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb` (v0.1.0, initial audit anchor). Never assume it is still HEAD. This document proposes new work, not completed evidence. Read `AGENTS.md` and `CLAUDE.md` before executing. All release numbers below are milestone labels; do not create release tags until the owner approves. Do not edit either dependency fork during this campaign.

## 0. Mission and scope

Deliver a dependable offline-first, CPU-capable, screenplay-to-film engine that can be used repeatedly, unattended, and eventually by the future English character engine. Harden existing functionality first; no GUI, new character presets, AI screenplay generator, cloud services, paid dependencies, GPU rewrite, or upstream modernization. Preserve the ability to render the existing examples and the dependency boundaries. The production renderer at baseline is **npm HyperFrames 0.9.52**, not the optional HyperFrames source fork. Upstream character engine is invoked through `tools/scene.py`; its rig bundle, GSAP, cue generator and tools remain read-only inputs.

Baseline recorded by Claude, not independently replicated: 69.8-second two-scene 1080p/30 FPS film, 2094 frames, 13 lines, nine reported passing checks, 39 reported tests including opt-in end-to-end, 3.9 s warm-cache verification. HyperFrames source test report: 36 failures attributed to Windows symlink privileges, POSIX command dependency and resource contention; do not declare these resolved. The TCP polling evidence was useful but insufficient to prove offline enforcement. Source inspection established structural deficiencies; reproduce them before claiming a repair.

### Evidence and acceptance levels

- **Observed:** actual command/result in this campaign, tied to tested SHA and effective dependency inputs.
- **Inherited:** older recorded result; may motivate a test, but cannot certify a changed version.
- **Static:** a source-level defect or suspected hazard; distinguish confirmed logical counterexample from experimentally reproduced failure.
- **Gate status:** PASS, FAIL, UNVERIFIED, NOT_APPLICABLE, BLOCKED. An unsupported optional mode can be N/A only with documented applicability; required modes cannot silently skip.
- **Exit levels:** local developer checks, candidate CI, real E2E, adversarial qualification, release qualification. Keep separate; never claim commercial/enterprise/SOTA readiness.

## 1. Baseline recovery and finding register

Check current branch, dirty files, remotes, HEAD, ancestors, dependency pins, tools and existing output. Do not modify the user's dependencies to reproduce. Use isolated temporary workspaces, exact dependency materialization for release runs, and safe test fixtures. Save the original source and evidence links. Run baseline tests before code changes, including actual opt-in integration if the installed local tools and models allow it. Record skips and exact failures; missing tools are blockers, not passes. Preserve original evidence under `reports/reference-run/`. Add `docs/campaign-a/STATE.md` and evidence summaries without overwriting existing reports.

| ID | Source-level finding / risk | Priority | Owner milestone |
|---|---|---|---|
| AC-01 | No committed CI workflow at audit anchor | P0 | A1 |
| AC-02 | Cache identity omits bytes of referenced assets | P0 | A2 |
| AC-03 | Fixed temporary names / shared build directories permit concurrent collision | P0 | A3 |
| AC-04 | Dirty upstream source changes behavior without changing HEAD | P0 | A2 |
| AC-05 | ffprobe-readable media or present WAV/JSON is trusted without integrity | P0 | A2–A3 |
| AC-06 | `--force` does not bypass speech cache although documented as all-stage bypass | P1 | A2 |
| AC-07 | Mouth cue files can pass without rendered mouth correspondence | P1 | A4–A5 |
| AC-08 | RMS-based speech checks accept unrelated audio | P1 | A4 |
| AC-09 | Silent films fail unconditional speech/lip checks; music/SFX invalidate blanket silence assumption | P1 | A4 |
| AC-10 | TCP polling and proxy variables do not enforce isolation | P1 | A6 |
| AC-11 | Runtime pins are warnings or incomplete; CLI and source fork differ | P1 | A2–A6 |
| AC-12 | Type coercion, malformed nested structures, invalid numbers and unconfined paths | P1 | A1–A2 |
| AC-13 | SRT comparison omits expected end times | P1 | A4 |
| AC-14 | Verification decodes entire audio into RAM; subprocess logs buffered | P2 | A7 |
| AC-15 | No validated GPU path; keep CPU as required path | P2 | A7 (measure only; defer implementation) |
| AC-16 | Duration computed from rendered parts rather than authored timeline can mask truncation | P1 | A4 |
| AC-17 | Output manifests use local absolute paths and are not portable by default | P1 | A3 |
| AC-18 | Old successful sidecars can survive failed/changed production; optional stale SRT/poster | P1 | A3 |
| AC-19 | Single integration test may reuse a shared warm cache instead of proving a fresh render | P1 | A1/A9 |
| AC-20 | Studio is CDN-dependent; no implication that the authoring UI is offline | Scope limit | A6 |

Priorities here are sequencing decisions, not CVSS or measured impact. New findings get stable IDs, evidence, owner and disposition. If a finding is already fixed at current HEAD, revalidate and close rather than duplicate work.

## 2. Target contracts and architecture

Suggested modules (adapt to actual code; avoid pointless splitting): `screenplay.py` (strict plan and compatibility), `assets.py` (asset resolution and fingerprints), `provenance.py` (effective dependency identity), `cache.py` (validated objects), `locking.py` (per-key locks), `workspace.py` (run/scratch/output lifecycle), `pipeline.py` (orchestration only), `tts.py` (local voice), `media.py` (probe/timing/stream checks), `verify.py` plus focused validators (independent oracles), `offline.py` (capability and policy). Keep one clear CLI. Document schemas for manifest, cache metadata, verification report, and checkpoint. Proposed names are not mandatory if existing modules suffice.

```mermaid
flowchart TD
  A[Screenplay + library + asset bytes] --> B[Strict validation and canonical plan]
  P[Verified dependency provenance] --> B
  B --> C[Content-addressed speech]
  C --> D[Read-only character compiler]
  D --> E[Local HyperFrames render]
  E --> F[Normalize media]
  F --> G[Assemble transitions and subtitles]
  B --> H[Independent expected plan and timing]
  C --> H
  G --> I[Independent acceptance checks]
  H --> I
  I -->|Pass| J[Publish coherent verified generation]
  I -->|Fail| K[Keep prior valid output / quarantine candidate]
```

### Required stage semantics

1. Validate inputs and dependency policy before expensive work. Resolve and snapshot referenced asset bytes, stable identity, tool fingerprints, effective configuration and a request hash. The build is a function of those inputs, not an assumption that file paths are immutable.
2. Each stage has versioned canonical key, declared upstream dependencies, validated immutable output and digest metadata. Never rely only on a short key without checking full hash and schema. Different stage versions invalidate downstream dependent keys. Effective output-affecting values only; do not over-invalidate on labels or operational metadata unless justified. Record non-deterministic factors.
3. Cache writes are transactional per key. A failed stage never publishes a success marker. Use per-run scratch and unique temp names. On recovery verify outputs and dependencies; quarantine corrupt entries and rebuild only affected descendants. A stable key is not proof of bit-identical rendering across browser or encoder platforms.
4. Release mode requires verified pins, clean dependency content or an explicitly recorded immutable snapshot and real independent checks. Development mode may allow unpinned inputs only by explicit opt-in and must record actual fingerprints, mark output non-release-qualified, and separate caches as necessary.
5. Producer and verifier share a versioned schema, but not the same expected-output derivation. Expected duration comes from authored/compiled timeline and actual source speech durations before rendering; independent calculation converts to frame/sample boundaries. Rendered stream durations are observations, not the sole oracle.
6. Existing `produce`, `batch`, `doctor`, `verify`, `tts`, `voices`, `cast` remain. Preserve current flags. Clearly define `--force` as bypass read caches on all production stages including speech; publish validated new results safely. `--dry-run` currently synthesizes speech and compiles; retain/document this (or add a distinct pure plan-only option, not a breaking silent change). `--no-verify` may produce an explicitly unverified development artifact only, not a verified publication.

## 3. Milestones in dependency order

### A1 / v0.1.1 — Baseline, CI, input validation foundations

**Implement:** Add GitHub Actions for Windows and Ubuntu, with Python 3.11 and Node 22 pinned to tested versions or recorded resolved patch versions, minimum permissions (`contents: read`), bounded timeouts and action versions pinned to reviewed immutable SHAs. Unit jobs are dependency-light, use isolated tmp roots and cannot require model weights. A real CPU integration job must explicitly provision pinned dependencies and run an opt-in E2E on the candidate SHA; required release job must fail on skip/missing artifact. Install only documented dependencies. If Linux is not yet runnable, bring the platform up via wrapper changes (not upstream edits), or mark Linux gate blocked and do not claim support. Start with a PR smoke E2E small fixture; longer tests in separate manual/release jobs. Capture JUnit, logs and sanitized manifest/verify reports; bounded retention. Avoid public large artifacts unless deliberately approved. Protect against fork PR credential exposure; no privileged `pull_request_target` execution of contributor code. Run matrix without fail-fast hiding other failures. Add reproducible install command or tested CI provisioning for Linux; do not assume Windows script is portable.

Validate screenplay and library at ingress: top-level objects, nested list/object types, IDs and uniqueness, positive finite dimensions and transition values, even sizes, aspect ratio, bounded canvas and frame rates, poster range, booleans (no string coercion), text type and length, voices/language/speed, unknown keys, duplicate JSON object keys if practical. Validate optional `together` structure and nested action/asset references according to actual upstream contract. Make `batch` isolate malformed inputs and return nonzero while continuing valid jobs. Preserve accepted valid baseline semantics. Reject or normalize zero-length fade explicitly; test both. Define safe path rules in A2, avoid premature side effects. Add helpful errors with field paths and no traceback for expected user errors.

**Required regressions:** baseline two examples parse; wrong root type, null, arrays in scalar positions, booleans as numbers, NaN/Inf, zero canvas height, duplicate IDs, bad character voice, malformed nested `together`, traversal-like IDs, collision from normalized IDs, invalid poster, unsupported transition, invalid JSON. Cold E2E must use unique cache/build/output and assert real renderer and TTS were invoked; warm repetition must assert reuse. Compare unit test collection with prior baseline and account for every skip. Record real upstream test failures separately; do not alter upstream.

**Gate G1:** baseline behavior recovered; permanent CI present; both required unit jobs pass; cold/warm smoke job passes in each claimed platform; malformed inputs are rejected predictably; no dependencies modified. If CI cannot run due to repo access/quota, preserve branch and mark gate blocked, no green claim. A1 is foundation, not full production assurance.

### A2 / v0.1.2 — Content-addressed inputs, cache integrity, dependency identity

**Implement:** Inventory all actual upstream file-reference fields (backgrounds, images/cutouts, props, audio, sounds, music, nested sets and any other supported asset path), including relative base semantics. Do not blindly copy `src` paths into a different directory; resolve relative to the screenplay/library as documented, snapshot referenced bytes into a run-owned asset tree with collision-safe filenames and rewrite paths for the compiler. Reject unsupported external URL references in offline mode; define local trust boundary and explicit allowed roots. Handle symlinks/junctions, Windows case folding/reserved names, path traversal and absolute paths; prevent writes outside owned directories. For trusted local assets allow explicit documented additional roots; reject unexpected path types. Do not allow arbitrary JS/HTML inputs from untrusted screenplay content without explicit opt-in and stated risk. Inventory uncovered asset fields; if unable to fingerprint, fail closed for strict cache mode rather than silently reusing.

Fingerprint upstream character content affecting builds: actual commit, dirty/untracked relevant source, config files, built bundle bytes, vendor GSAP, compiler and cues tools. Strict mode uses a clean verified immutable dependency snapshot; reject dirty or mismatched dependencies without resetting user work. Development mode must fingerprint effective files (or disable reuse if incomplete). Pin executable HyperFrames distribution and dependency graph as practical; npm version is not a full transitive lock, prefer local exact package lock/integrity and verified offline provisioning. Include actual encoder/browser/FFprobe and relevant flags in render/normalize keys. Include TTS engine/package/runtime, model and voices hashes, actual language/speed (no lossy rounding collisions), cue method/version and Rhubarb availability where relevant. Explicit schema and engine stage versions rather than only package version. Record tool changes without pretending all platforms render bit-identically.

Replace `media_ok` as sole trust predicate. On publish verify full media decode, expected stream metadata/frame count/duration and checksum. On cache hit compare checksum and metadata against validated record; revalidate if policy or inputs changed. Validate WAV header/sample count/rate/channels/finite/non-silent when expected, matching metadata and digest. Verify composition required files/assets and file hashes; reject corrupt JSON/stamps gracefully. Use full cryptographic digests or store full digest beside shortened path and check collision. Recheck source snapshot before publish or stage from immutable bytes to avoid TOCTOU. Hash caching must not rely solely on size/mtime for strict verification. Cache invalidation should be selective: changed line invalidates only its speech and affected scene descendants, changed background only dependent scenes, changed encoder only stages it affects. `--force` truly redoes speech/compile/render/normalize/assemble without trusting cached stage output; verify separately.

**Regressions:** same filename different bytes (also same size/mtime), changed library/config/dist/dirty source, changed tool or cue backend, corrupt/truncated media with valid header, corrupt metadata, missing composition asset, missing WAV, speed precision collision, cache key full-hash collision simulation, symlink escape, file changed during production, `--force` call count, no unnecessary rebuild on unrelated file. Explicit audio assets: either fully support with provenance/verification or reject clearly until supported; do not silently omit from verifier. Strict-vs-dev pin policy fixtures.

**Gate G2:** positive selective reuse and all stale/corrupt counterexamples rejected; strict provenance matches observed execution; user forks unchanged; CI and E2E pass. Store manifest schema examples and key dependency table.

### A3 / v0.1.3 — Concurrency, transactional publication, recovery

**Implement:** Introduce per-job unique workspace and per-cache-key process-safe lock (Windows/Linux), bounded wait/diagnostic, safe stale-lock handling tied to ownership/OS mechanism. Avoid lock deletion by unrelated processes; document local filesystem assumptions. Acquire locks in explicit ordering or never hold multiple; recheck cache after lock acquisition. Each temp file unique to attempt; never glob-delete another process's partials. Same logical output must serialize or reject with clear conflict (including two paths resolving to same output), and film ID collisions in batch cannot overwrite silently. Maintain private candidate generation until verifier passes. Prefer immutable generation directories and atomic pointer/manifest publication; preserve previous valid generation, including coherent MP4/SRT/poster/report. If fixed legacy `outputs/<id>/film.mp4` path requires Windows-friendly compatibility, implement a locked publication protocol with recovery journal and explicitly documented consistency guarantees; do not claim multi-file rename is atomic. Consumers should read a committed generation manifest/pointer. Unverified/failed results must be labeled separate, never replace verified output. Remove obsolete optional sidecars only within newly owned generation, not user files. Portability: relative paths within artifact/workspace roots, schema version, hashes; `verify` should resolve exact library snapshot rather than current mutable default. Support v0.1 manifests explicitly if safe, otherwise offer migration with clear diagnostics.

Cancellation: supervise subprocesses, set explicit stage-specific timeouts, process-group/job-object or documented process-tree cleanup; never kill unrelated processes. Preserve logs, clean only own scratch, no stale success stamps. Resume from earliest invalid stage. Add `status`/`cache inspect` if useful; any cache prune must be opt-in, dry-run by default, protect active jobs and valid outputs. No destructive maintenance against real user cache during tests.

**Fault matrix:** two simultaneous same-film jobs; different films sharing speech/render cache; same output different inputs; killed writer before/after each stage publication boundary; failed lock acquisition; disk full/permission error simulation; stale lock; restart with half-written cache/manifest; verification failure with prior valid film; optional poster/subtitles toggled; copy artifact to new root; process timeout cleanup; failed batch item isolation. Use isolated subprocess tests, never destructive host-wide failure injection. Test recovery against coherent artifact digests, not just file existence.

**Gate G3:** no corruption or mixed publication under concurrent tests, prior good output survives failure, interrupted job resumes correctly, portable verification works, lock/timeouts bounded and no orphan processes within tested scenarios. Windows and Linux CI with real two-scene render smoke.

### A4 / v0.1.4 — Independent audiovisual acceptance

**Implement:** Replace broad heuristic claims with specific, falsifiable checks and explicit applicability. Construct expected schedule from validated screenplay, independently observed compiler timeline and source WAV sample lengths, before video rendering. Validate compiled dialogue count, text, actor, start/end, cue source, scene duration, intended overlap and subtitle policy against plan. Compute expected film frame count and audio duration from scene schedules using rational FPS and explicit rounding/transition rules; record codec tolerance (e.g. at most one video frame per documented quantization boundary and codec delay/padding where measured). Never derive all expectations solely from rendered part duration. Use ffprobe stream metadata plus decoded frame counts and timestamps when required, reject unexpected truncation or duplicate/frozen output under intended motion. Test frame rate independently of header `r_frame_rate` and detect invalid timing.

Audio: independently decode source clips and final audio to a common sample rate; align expected intervals accounting for codec padding, mixing gain, transitions and overlap; compare normalized cross-correlation or robust spectral features against correct clips and negative controls (wrong voice/line, swapped clip, shifted audio, unrelated tone). Define and calibrate thresholds on labeled positive/negative fixtures with holdout fixtures; avoid thresholds that admit negatives. RMS remains an audibility metric only. For music and SFX, verify expected mix/stems or mark source isolation limitations honestly; no universal digital-silence requirement. Distinguish no-dialogue, offscreen narrator, speaking characters, simultaneous dialogue and intentional quiet. If semantic speech recognition is desired, make it an optional local ASR check with pinned model/license and confidence/error reporting; do not make a cloud API mandatory. Acoustic matching validates correspondence to the source recording, not word intelligibility. Silent films can pass with dialogue/lip-specific gates N/A and expected silence or sound effects verified.

Subtitles: compare full text, actor association where supported, count, ordering, both start and end, valid bounds and transition offsets; use declared millisecond rounding tolerance. Handle multiline text and simultaneous speech explicitly. When disabled, verify absence in the newly published generation; do not reuse old subtitle files. Captions burned into the film are distinct from SRT; check representative rendered captions using deterministic DOM state plus frame samples, or mark visual legibility unverified.

Visual checks: sample actual rendered frames at deterministic points; distinguish camera motion, character motion and intentionally static shots. Use expected action intervals, region-of-interest and visible-actor metadata where available. Character continuity includes rig/config/asset fingerprint and voice identity; clothing changes permitted when authored. Verify actor-specific DOM/rig identity and representative frame evidence, not substring search. Do not equate exact pixel equality across platforms with identity. For visible speech, select frames covering open/closed cue times, inspect rendered mouth ROI (e.g. mapped landmarks/DOM bounding boxes or instrumented isolated render of the same scene), test alignment to source audio. If mouth region is occluded/out of view or too small, mark rendered visual validation N/A or UNVERIFIED as appropriate; never certify exact lips from cue files alone. Retain structural cue validation as a separate gate.

**Negative controls:** wrong/swap/shifted dialogue, added tone, muted audio, wrong subtitle end, missing subtitle, truncated scene, frozen actor with moving camera, stale or valid-but-unused cues, wrong actor/voice, changed rig config, incorrect frame count/fps, quiet scene, narrator-only scene, music/SFX, simultaneous or overlapping dialogue, missing/corrupt manifest, invalid timestamp and intentional static shot. Use real small media fixtures and independent known schedules; add mutation tests demonstrating the relevant gate fails. Existing A Day Out remains valid. Do not use subjective aesthetic checks as hard binary technical gates unless acceptance criteria are defined.

**Gate G4:** positive fixtures pass; representative negatives fail for the intended reason; every gate reports its actual scope, evidence and applicability. No false PASS for wrong audio or disconnected visual mouth under supported visible-speech fixtures. Independent reviewer checks oracle, threshold calibration, holdout and residual cases. Real multi-scene run passes, including subtitle and dialogue alignment.

### A5 / v0.1.5 — Phoneme-aware local lip synchronization

**Implement:** Integrate free Rhubarb as an optional local tool using the existing character compiler's supported cue interface; inspect exact pinned upstream capabilities before designing adapter. Prefer explicit `auto`, `rhubarb`, `spectral`, and `amplitude` only where supported, and record actual selected backend. Verify binary provenance, version, license and platform support; use checksum-verified installer/download instructions, never silently fetch binaries during offline production. `rhubarb` strict mode fails clearly if missing or invalid; `auto` may fall back only with explicit manifest/report and cache identity; do not silently label fallback phoneme-based. Use transcript-assisted input where supported, validated WAV, language/recognizer configuration and timestamps. Keep known mouth shape mapping and ensure contiguous/monotonic cues, bounds, finite values, closing pose, pauses and duration. Preserve spectral fallback without mandatory extra dependency. Do not modify the upstream repo; adapt at integration boundary. If the pinned upstream does not expose a suitable hook, build a wrapper in AetherCartoonStudio or defer that exact feature with evidence and mark gate blocked; no fork edits.

**Tests:** English male/female voices, short and long lines, plosives and vowels, silence, punctuation, non-ASCII text where accepted, malformed cue files, missing Rhubarb, forced backend selection, backend cache invalidation, multiple simultaneous speakers. Compare rendered mouth timing with audio and cues, use independent frame checks from G4. Character visual samples at fixed timestamps plus a short human review for known phrases. Measure quality against spectral using the same sample set; do not claim perfect phoneme accuracy or guaranteed perceptual superiority.

**Gate G5:** supported backend(s) pass structural/visual tests; Rhubarb works locally on declared supported platform(s), no network/API dependency; selected backend and fallback visible. If unavailable, retain stable spectral behavior but do not claim this milestone completed.

### A6 / v0.1.6 — Reproducible provisioning and enforced offline production

**Implement:** separate online provisioning from offline production. `doctor` checks real minimum/tool versions, exact resolved pins/integrity, model files, Chrome executable, installed renderer, cue capability, FFmpeg codecs and dependency snapshot; fail in strict mode on mismatch, no background installs. Use immutable dependency lock with verified artifact hashes and actual resolved dependency graph where practical; do not invoke unpinned `npx` fetching during offline mode. Provide reproducible Windows installer and Linux provisioning instructions/script with tested exact paths. Check every native command exit in PowerShell (`$LASTEXITCODE` or safe helper), do not hide failed `pip`, `git`, `bun` or `npm`; use local paths that work with spaces and Unicode. Keep existing working installations untouched unless explicit repair authorized. Optional source checkout is not production renderer; verify it separately, do not automatically build it for every install. Do not modify upstream dependency worktrees. Inventory licenses (MIT, Apache 2.0, GSAP separate terms, FFmpeg build, eSpeak/phonemizer etc.) and actual transitive dependencies; distinguish using independent executables from distribution obligations. No automatic relicense. Review installer/distribution posture and document open legal issues.

Offline design: local copies of all assets/GSAP/font/model/browser dependencies; inspect compiled HTML/CSS/JS resource paths and external requests, deny nonlocal fetches where browser/HTTP controls permit. Enforce isolation with a documented, tested OS boundary for the release E2E: e.g. provisioned Linux container/network namespace with networking disabled or controlled Windows network isolation (VM/network adapter disabled by owner, or narrowly scoped process rules approved explicitly). Keep loopback where the renderer needs it. Do not disable the user's host network, change firewall globally or install drivers without specific approval. If isolation is not available, run monitoring (including DNS/UDP when feasible) and mark isolation gate UNVERIFIED; proxy env and sampled TCP alone are not proof. Test with an intentional external request in a disposable sandbox and ensure it cannot connect; verify the same local film works while isolated. A local authoring studio with CDN dependencies is not part of offline production certification. Avoid claiming arbitrary malicious screenplay JavaScript is sandboxed by these controls.

**Tests:** missing/mismatched model, cache-warmed renderer with network absent, missing browser or codec, unpinned dirty fork, bad installer return codes, paths with spaces, fresh checkout with no prior cache, external asset/CSS URL rejection, cached composition re-audit, intentional DNS/HTTP/UDP probe according to isolation boundary. Exercise fresh and warm offline runs and compare artifacts to online reference within declared tolerances.

**Gate G6:** real cold-cache film after provisioning succeeds under enforced isolation on the qualified platform, external probe blocked, toolchain/provenance report complete. Document exact platform boundary; if Windows isolation remains untested, say so and do not claim Windows offline-enforced certification. All prior checks still pass.

### A7 / v0.1.7 — CPU performance and bounded resources

**Implement:** instrument stages with wall and CPU time, peak RSS (process tree where possible), disk usage, cache hits/misses, rendered frames and encoder/browser settings. Measure before optimizing. Stream decoded audio verification or bounded chunks/windows, avoid full-film PCM arrays; bound subprocess stdout/stderr (stream to logs plus small tail), avoid loading entire frame sequences or massive contact sheets into RAM, bound manifest/fixture size and validation resource limits. Limit jobs and threads, avoid oversubscription, document default safe worker count. Profile source compilation, screenshot/frame capture, encoding and verification separately. Investigate draft rendering at native lower canvas size only if layout/geometry is preserved; current output-only scaling may still render 1080p internally. Benchmark stage-specific effects with equivalent outputs; do not reduce frame count, quality or test coverage to claim speed. Optional GPU evaluation is a measured experiment only; CPU remains mandatory and no GPU implementation required for A exit.

**Benchmarks:** same machine/versions, fixed fixture hashes, same quality/size/FPS, separate cold and warm cache runs, three repeats where practical, median + spread and wall/CPU/RSS/disk. Compare old/new on the same workload or mark incomparable. 1-minute reference and 5-minute scalable fixture first. Resource targets proposed: verifier memory grows with bounded window/chunk size rather than film duration; peak memory <= baseline for same workload or explain justified tradeoff. No arbitrary speedup threshold. Test high dialogue density, silence, transitions, multiple speakers, Unicode paths and worker oversubscription. Limit retained logs/contact sheets and document long-film disk needs.

**Gate G7:** bounded-memory behavior supported by code and measured workload; no correctness regression; reproducible baseline and candidate benchmark report. Speedup claims require equivalent workload and independent validation. Record actual CPU and usable RAM; do not infer mini-PC performance from one laptop.

### A8 / v0.1.8 — Long-form production and batch qualification

**Implement:** run a reproducible fixture generator producing 1, 5, 10 and 30-minute representative multi-scene screenplays with dialogue, narrator, recurring cast, silence, camera changes, transitions, SFX and subtitles. Duration targets approximate; record actual authored/compiled durations, no looping a rendered MP4 to fake long-form production. Include a variety of unique speech/actions and some intentional reuse; report scene count and unique/cached proportions. Validate continuous frame/sample schedule, subtitle offsets, character identity, bounded memory/disk and full decode. Run cold 1/5/10/30-minute qualification on owner machine or suitable CPU runner with adequate budget; keep long jobs opt-in/release-only with explicit timeout, checkpoint and evidence. Test warm re-run, edit one early and late line, change asset, interrupt mid-film, resume, batch with one invalid screenplay and concurrent jobs under controlled resource limits. If 30-minute execution is blocked, report exact limitation, no release-ready claim or substitute extrapolation. Do not upload movies publicly; use hashed local evidence and sanitized small reports unless authorized.

**Owner amendment (2026-12-01):** the 5-, 10- and 30-minute qualification runs are removed from G8 for now (deferred, not done: "they will take time of development without adding anything genuine"). G8 is assessed on the 1- and 2-minute fixtures; no claim is made for longer films.

**Gate G8:** each duration fixture actually renders and passes applicable gates on CPU; memory/disk/timing data recorded; resume and batch tests pass without corrupt outputs. A 60-minute film is optional exploratory evidence, not required. No runtime guarantee based on extrapolation.

### A9 / v0.1.9 — Adversarial release qualification

**Implement:** freeze candidate revision and dependency set. Run fresh isolated provisioning, full unit/integration matrix, all previous regression/fault tests, independent oracle checks, offline isolated E2E and long-form evidence tied to candidate. Rerun affected evidence if source/dependency/environment changed; use compatibility justification only for unaffected evidence. Introduce targeted mutation operators for cache input omissions, lock bypass, false success, stale artifacts, timestamp shifts, missing audio, wrong actor, suppressed verifier failure and offline network attempt. Report detected, survived, invalid/equivalent (with proof or bounded rationale) and unresolved mutants; no target percentage gaming. High-risk survivors that violate required invariants block release. Review threat model for trusted local input, path escape, secret leakage, arbitrary asset execution, supply-chain and data privacy. Scan dependencies with reproducible tools where available; unresolved security/license findings remain explicit. Review README/CLI/manifest schemas and migration/backward compatibility. No code change in upstream forks, no license change. Remove only generated test scratch owned by campaign; retain rollback evidence.

**Gate G9:** required checks are green for exact SHA, independent reviewer verifies evidence/limits and negative controls, no unresolved P0/P1 contract violations in required scope, no hidden skips, no misleading claims. If a P1 optional capability is deferred, document it as unsupported and obtain explicit owner acceptance before release; never waive hard local/verification/recovery invariants. Remaining P2 risks documented. Reopen exact affected milestone if any gate fails.

### A10 / v0.2.0 — Candidate handoff and release decision

Do not tag, merge, or begin Campaign B without owner approval. Prepare release notes, changelog, versioned schemas, installation instructions, test evidence index, dependency manifest/SBOM/notices, reproducible example commands, migration/rollback notes and explicit platform support matrix. Mark verified outputs separately from development/unverified outputs. Recommend the release only if G1–G9 pass; otherwise preserve candidate and list blockers. Capture current dependency contract for future ACE fork: character definitions, actions, cue shape mapping, timeline, assets, language-independent API and compatibility tests. Freeze a reference fixture suite to serve as differential oracle for Campaign B. New character engine work is a separate successor campaign.

## 4. Permanent testing matrix

| Test family | Routine PR | Release qualification |
|---|---|---|
| Schema, parser, paths, cache, locking, verification unit/negative | Windows + Linux | Same, clean install |
| Real CPU smoke, isolated cache/output | Windows + Linux where supported | Required each claimed platform |
| Actual two-scene film, recurring characters | Candidate integration | Required, real audio and frame checks |
| Failure injection, concurrent jobs and cancellation | Fast subset | Full fault matrix |
| Offline isolation and blocked external probe | Where supported | Required, exact platform boundary |
| Long films 1/5/10/30 min | Optional local/manual | Required CPU qualification |
| Dependency/license/provenance, manifests | Required | Required, artifact-linked |
| Upstream source tests | Read-only optional reference | Report known failures; do not equate with integration CI |

Use stable fixture seeds and independent expected data. CI artifacts include sanitized reports, exact candidate commit, dependency fingerprint and actual commands. On Windows, tests requiring symlink privileges must be genuinely executed in a suitable environment or marked unsupported/blocked; do not delete them to get green. No requirement to repair upstream test failures in A, but any that invalidate our integration contract block the relevant gate. Keep test matrix manageable, not all long jobs on every commit.

## 5. Campaign checkpoint and reporting template

Create `docs/campaign-a/STATE.md` with:

```yaml
campaign: ACS-A-1.0
lifecycle: ACTIVE # ACTIVE / BLOCKED / QUALIFIED / CLOSED
branch: <observed>
head: <observed>
parent: <observed>
baseline: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb
last_accepted_milestone: none
active_milestone: A1
requirements: [INV-01, INV-02, INV-03, INV-04, INV-05, INV-06, INV-07, INV-08, INV-09, INV-10]
gates: {} # each status, tested revision, environment, evidence link and limitation
findings: {} # ID, static/reproduced/repaired/verified, regression and evidence
operations: [] # pending/in-flight/succeeded/failed/unknown; reconcile unknown before retry
next_action: <smallest unmet gate>
blockers: []
rollback: <safe recovery without resetting user changes>
```

This is a template, not an actual execution record. Keep it compact. Evidence file naming: `A1-<shortsha>-<date>-<run-id>.md` or machine-readable JSON. Record command, exit, duration, SHA and dependency fingerprint, test counts including skips, expected/observed results, artifact hashes, oracle provenance, environment, remaining limitations. Store raw logs outside Git or as CI artifacts. Checkpoint updates can follow tested code commits; identify tested code SHA separately from documentation-only checkpoint SHA. Never treat a changed head as tested without checking diff and applicability.

## 6. Execution command and Git policy

Begin in the existing AetherCartoonStudio workspace. Confirm state and read instructions. Create a non-destructive campaign branch, e.g. `campaign-a/a1-ci-baseline`; if branch exists, reconcile before using. Work through milestones in order and make a PR per milestone (or justified dependency group). For a longer local campaign before merge, branch from accepted candidate commits; state dependencies explicitly and do not inadvertently overwrite main. User approval required to merge. Keep main usable. If credentials/branch protection prevent pushing, produce local commit and report. Never create PRs against upstream originals.

First target: A1 with baseline evidence, CI and strict input foundations. Reproduce AC-01/12/19, not all of A2 in the first patch. Continue autonomously only within approved scope and satisfied prerequisite gates. Do not keep reading whole repos, repeat old work or pursue unrelated enhancements. A phase with blocked required CI must not be presented as complete.

## 7. Definition of done and boundary to Campaign B

All required G1–G9 PASS for the release candidate with revision-bound evidence, valid existing films, CPU local production, cache correctness, safe concurrent and interrupted operation, independent audiovisual checks, enforced offline qualification, long-film runs, maintainable CI, accurate documentation and no unauthorized changes. No mandatory paid services or LLM calls. Upstream forks still unchanged, no license decisions made for owner. Release candidate can be recommended but not merged/tagged automatically. Only after owner approves do we start English UI/internal localization and original character creation in the character fork. This specification does not grant authorization for those modifications.
