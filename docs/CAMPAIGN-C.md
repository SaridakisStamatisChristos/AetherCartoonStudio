# Campaign C — Autonomous AetherCartoonStudio

**Specification v1.0 | Prepared 2026-11-29 | PLANNED, NOT ACTIVATED**

## 0. Executive contract

Transform the accepted local production engine (Campaign A) and English-first Aether Character Engine (Campaign B) into an integrated autonomous animated filmmaking platform. A user supplies a concept, script, lesson, or existing episode bible; the system plans, casts, directs, compiles, renders, verifies and assembles a real animated film. A creative model is optional and confined to the planning boundary. Scripted production, manual editing, replay and local rendering retain their zero-model-call and offline guarantees. Do not rebuild A or B, or claim to offer photorealistic generative video: the supported style is the actual ACE animation vocabulary, parametric characters, local sets, actions, camera, lighting and audio.

**Write scope:** `SaridakisStamatisChristos/AetherCartoonStudio` only. **Read-only:** owner character fork/accepted ACE successor, HyperFrames fork, and original upstreams. Campaign A10 and B12 must be owner-accepted before implementation; their exact final revisions, schemas, API capabilities, test counts and known limits are currently unknown. Do not infer completion from a calendar date, green PR or handoff without checking. This specification is additive to accepted instructions, not a license to weaken them. No automatic merge, tag, repository rename, licensing change, cloud deployment, public upload or spending authorization. The owner selects release version after qualification. C14 is the terminal milestone.

### 0.1 Known baseline and design assumptions

The original v0.1 Studio uses Python `aethercartoon/` with `screenplay.py`, `pipeline.py`, `tts.py`, `verify.py`, `config.py`, `cli.py`, `util.py`, Windows scripts, `library/characters.json` and a pinned local HyperFrames CLI. A implements CI, validation, transactional caching, concurrency/recovery, stronger verification, Rhubarb, enforced offline and 1/5/10/30-minute qualification. B implements English migration, parity and original character/asset/action registries. These are campaign targets, not verified current capabilities. Read actual post-A/B code before selecting paths or data formats. Reuse A's transaction/locking and evidence systems and B's registries. Preserve the existing `produce` command and existing screenplay schema via compatibility adapters. Treat all names in this spec as proposed additive contracts; record deviations with a migration ADR and equivalent gates.

Default interface: CLI first, then loopback graphical studio. Proposed implementation: Python director package + durable project store using SQLite for transactional indexes and filesystem immutable content objects; use existing framework/storage if equivalent and justified. UI may be vanilla web or existing frontend tooling, not a rewrite for novelty. CPU baseline, Windows and Linux where A/B support them. English first; no promise of every language or voice backend. No GPU requirement or mandatory new AI model downloads. Existing Kokoro/Rhubarb/A pipeline remains authoritative for audio; actual provider and supported languages come from accepted contracts.

### 0.2 Success criteria

1. Concept -> schema-valid screenplay -> actual A-compatible production -> verified local MP4, SRT and manifest, with a durable provenance chain. Creative planning can use opt-in Gemini, configured local provider, deterministic fixtures or authored plans. Manual mode and replay work without any provider.
2. A 30-minute film is assembled from substantive scenes with narrative continuity and correct actual runtime, and episodes share consistent versioned identities and canon. No repetition/looping to fake duration. Long runs are release qualification, not every PR.
3. Every provider request is bounded, auditable and optional. Zero surprise charges; explicit owner approval for any potential billable operation. No automatic claims about free quota, model names, or pricing. A quota outage pauses safely; approved local plan replay never calls a model.
4. Independent narrative/editorial evaluation is separate from objective schema and rendered-media gates. No assertion that a technically valid film is necessarily good art.
5. A user can create/edit a project, choose cast and style, inspect plans, preview, render, cancel/resume, watch verified film and export a portable project locally from one studio. Scripted command-line operation remains fully supported.

## 1. Architecture and trust boundaries

```
Brief / existing screenplay / episode bible
           |
    validated production brief + project revision
           |
  Optional creative provider (Gemini / local / replay / manual)
           | structured, untrusted proposal only
  Story planner -> continuity ledger -> screenplay editor
           |
  Cast / assets -> deterministic shot + acting constraints
           |
  Canonical, reviewed/auto-policy-accepted creative plan
           |
  Schema validation + compiler -> existing A screenplay
           |
  ACE + Kokoro/Rhubarb + HyperFrames + FFmpeg (local)
           |
  A media gates + C editorial gates -> verified artifacts
```

Separate creative proposal and deterministic execution. The planner sees a bounded allowlisted capability catalog and relevant story context, not arbitrary tools or filesystem access. It emits data only; the resolver/compiler maps approved symbolic IDs into A/B contracts. Treat scripts, imported docs, provider responses, asset metadata and previously generated artifacts as untrusted. Never execute embedded JS, Python, shell, SVG scripts, arbitrary callbacks or URLs selected by an LLM. No credentials in creative inputs. Existing ACE developer-authored code is a pinned dependency, not an open LLM execution surface. Manual users may import assets through an explicitly validated local import path, not through model-directed downloads.

Use three distinct acceptance classes: `PLAN_VALID` (structure/constraints), `EDITORIAL_ACCEPTED` (explicit human review or recorded policy/rubric pass, not a guarantee of taste), `MEDIA_VERIFIED` (A acceptance checks with independent evidence). A film may be technical success but editorially unreviewed; preserve the distinction in UI and CLI. Never label an unverified draft as final.

## 2. Milestone graph

C0 -> C1 -> C2 -> C3 -> C4 -> C5 -> C6 -> C7 -> C8 -> C9 -> C10 -> C11 -> C12 -> C13 -> C14. Some isolated UI work can proceed after stable contracts, but do not integrate before prerequisites or merge dependent work without reconciliation. One reviewable PR per milestone or small dependency-ordered group. No automatic merges.

| ID | Deliverable | Required exit evidence |
|---|---|---|
| C0 | Accepted A/B compatibility baseline | Exact dependency pins, old/new films, no regressions |
| C1 | Project schemas, store and identity | Validated round trips, migration, crash/recovery tests |
| C2 | Provider interface, replay and quota controls | Zero-network deterministic tests; bounded provider failures |
| C3 | Story planner, screenplay and lesson/story modes | Valid structured plans and independent editorial fixtures |
| C4 | Story bible, continuity and episodic state | Cross-scene/episode contradiction detection and revision tests |
| C5 | Casting, assets, voice and environment planner | Resolved capability IDs; stable identities; original provenance |
| C6 | Cinematography and shot planner | Geometric/temporal feasibility and actual rendered fixtures |
| C7 | Acting, choreography, speech timing and staging | Character feasibility, lip-sync and action conflict tests |
| C8 | Deterministic screenplay compiler | Real A-compatible films; precise diagnostics and negative cases |
| C9 | Autonomous production orchestrator | End-to-end, resume, replay, quota and invalidation proof |
| C10 | Editorial and audiovisual QA | Independent rubric, corrupted fixture detection, measured outcomes |
| C11 | Local graphical filmmaking studio | Browser E2E and real backend workflow, security gates |
| C12 | Long-form, batch and episodic production | Real 1/5/10/30-minute productions and 3-episode suite |
| C13 | Adversarial review and qualification | Mutation/fault tests, regression, supply chain and privacy |
| C14 | Integrated candidate release and handoff | Exact candidate evidence, reproducibility, owner decision |

## 3. C0 — Recovery and integration baseline

Recover actual A10 and B12 approval, main/head/parent, tested SHA, release evidence, dependency fingerprints and source contracts. Inspect git status, branches, untracked data and active work before change. Fetch read-only; do not reset or rewrite history. Resolve divergence explicitly. Inventory A's public CLI, schemas, verification, cache and asset rules; B's actual character, prop, environment, animation, camera and schema registries; HyperFrames runtime and toolchain. Record supported capabilities versus aspirational B targets. Verify license and notices, including the actual vendored GSAP terms and any restriction on commercial visual animation builders; do not assume MIT covers dependencies. Commercial distribution remains an unresolved release boundary unless reviewed.

Run accepted A baseline fixtures with current pinned dependencies, then in isolated workspace with B's accepted candidate. Preserve old pin until compatibility passes. Compare canonical cast, events, durations, mouth cues, scene order, sampled geometry/frames, subtitles and audio; use independently captured expectations and A's own media checks. Record tool versions, source/asset hashes, platform, seeds and all existing known failures. If B changes public contracts, write an additive adapter and migration, never silently change user scripts. Re-run A's affected gates, including offline where supported. Baseline evidence is read-only and revision-bound, not inherited blindly.

**Gate C0:** both predecessors accepted; integration proven for exact versions; old scripts and no-provider production remain valid; baseline and capability inventory committed to campaign evidence; incompatibility blocks C1 until resolved. If A/B incomplete, prepare the report but no implementation.

## 4. C1 — Canonical project model and durable state

Define versioned JSON schemas and typed internal objects. Use canonical JSON/digest rules, finite numeric values, explicit units and immutable IDs. Validation rejects unknown mandatory fields, duplicate IDs, wrong types, path traversal, out-of-bounds times, cyclic references and invalid Unicode/encoding. Unknown extension fields may survive only in a named extension namespace with no execution semantics. Migrations preserve original input bytes and are reversible or explicitly export a separate upgraded copy. Stable identity is not a display name.

Proposed artifacts (names are adaptable to existing contracts):

| Artifact | Required fields |
|---|---|
| `brief.json` | project ID, revision, concept, genre, audience, language, duration range, aspect, FPS, style, constraints, source/provenance, mode, provider policy |
| `bible.json` | canonical cast IDs and versions, setting, timeline, relationships, facts, world rules, unresolved threads, canon revision |
| `outline.json` | acts, beats, scene goals, narrative order, dependencies, estimated seconds |
| `scene-plan.json` | scene ID, location/time, cast, beats, dialogue, actions, shots, entering/exiting world state, estimated duration, asset refs |
| `cast.json` | stable story character -> ACE character version/digest + voice/language/speed profile, wardrobe state |
| `shot-plan.json` | shot IDs, target subjects, framing, time range, transition, constraints and rationale |
| `screenplay.json` | actual accepted A schema, fully resolved local references and compiler version |
| `approval.json` | artifact hash, policy version, status, reason, reviewer/source, timestamp |
| `run.json` | revision, stage digests, provider/prompt metadata, usage ledger, dependency set, status, output hashes, verification |

Separate authored project objects from generated work and cache. Use SQLite transactions for job index, revision pointers, event ledger, idempotency keys and approvals if no equivalent existing store. Store immutable content-addressed artifacts in a safe project root. Promote a pointer only after object writes are durable and hashes validate; transaction recovery detects orphan blobs and dangling pointers, never deletes user data. Define state machine: DRAFT -> PLANNED -> VALIDATED -> APPROVED -> QUEUED -> RENDERING -> MEDIA_VERIFIED -> COMPLETE, with BLOCKED/FAILED/CANCELLED and explicit superseding revisions. Approval binds the exact digest, invalidated on material edit. No in-place canon edits or mutation of released episode artifacts. Distinguish project, episode, scene, shot, production run and provider attempt IDs.

Expose CLI `project init`, `project validate`, `project inspect`, `project export`, `project import` (proposed). Export portable project with relative paths, schema version, dependency manifest and content hashes; never include credentials or massive model weights by default. Import size/file count limits, reject path escape, symlinks, archive bombs, executable payloads; do not overwrite existing project unless explicitly authorized. Keep earlier `produce` unaffected.

Tests: empty/malformed/huge inputs, duplicate IDs, Unicode and Windows path aliases, invalid transitions, conflicting revisions, unknown schemas, missing artifact, corrupt object, concurrent approval, crash at write/pointer boundaries, portable export/import across machines, stale approval. Prove migrations do not lose extension fields or silently change old films.

**Gate C1:** schemas, CLI, state transitions and recovery pass positive/negative tests on supported platforms, exact revision and artifacts independently auditable. No provider needed.

## 5. C2 — Optional creative providers and hard budgets

Implement a small interface (adapt to existing stack): `capabilities`, `generate_structured(request, schema, budget, cancellation)`, `usage`, `health`. Providers: manual/import (no network), deterministic recorded fixture/replay (no network), Gemini opt-in API, optional local adapter (e.g. configured loopback server or local inference command fixed by trusted configuration). Local model is not a requirement; no heavyweight inference or installation unless owner chooses. No Claude dependency for film operation. Use current official provider documentation when implementing Gemini; verify supported API, model IDs, structured outputs, timeout/retry and usage semantics at implementation time. Pin SDK versions; do not hardcode a supposedly free model or quota. Runtime listing only after explicit network authorization. No automatic fallback to paid or external service. No invented provider output or usage.

Creative request contains task class, schema version, bounded relevant context, allowlisted capabilities, prompt version/hash, approved model/options, per-request limits and idempotency record. Use strict JSON parse + schema + semantic validation; reject truncation or duplicate keys; bounded repair attempts with precise validation errors and minimal context. Do not strip arbitrary Markdown into success or fabricate missing fields. Handle model refusal/safety response, HTTP errors, 429/Retry-After, timeout, network loss, malformed JSON, unsupported schema, quota and cancellation. Never bypass safeguards or quota. On ambiguous timeout where provider may have processed a request, mark attempt UNKNOWN, reconcile usage if available, reserve conservatively and require explicit retry policy; no blind repeated spending. Persist raw response only if opt-in, local and redacted; default persist validated structured output and digests, response metadata, error classification and usage.

Implement persistent per-run/day/provider budget ledger. Require explicit provider enablement plus configured maximum request count, input/output token budget, retry count, elapsed time, allowed model IDs and allowed external network mode. Proposed default live profile only after opt-in: at most 2 corrective attempts per stage, at most 3 transient retries under global cap, finite request timeouts; no infinite loops. Actual limits must be validated against provider behavior and owner's quota. Reserve worst-case budget before request and release unused capacity on confirmed result; if pricing or billable behavior unknown, block any operation requiring guaranteed zero spending. No quota evasion, multiple account rotation, undisclosed API keys or credentials logging. Store keys in environment or OS credential store, never in project JSON. External-provider planning sends only the selected story material; explain data egress before opt-in. Redact prompts/paths/keys in telemetry and evidence. Offline mode forces no external adapter and denies attempts before sockets open; local loopback policy separately documented. `produce`, `replay`, `validate`, `inspect`, and offline rendering cannot instantiate a network provider.

Prompt context strategy: per-stage compact system contract, schema, relevant capability slice, scene-local brief + selected canon facts + bounded recap. Maintain structured state rather than repasting entire screenplay or repo. Hash prompts and context packs; track tokens in/out, cached tokens only when reported, request count, wall time and reason. Distinguish estimates from billed tokens, record pricing source/date only if owner requests cost estimates. Replays bypass provider; report saved requests as estimates unless measured.

Tests: fake transport for success, 429, 5xx, timeout, cancellation, quota, refusal, malformed JSON, unknown model/action, token limit, parallel budget reservation, retry after crash, key leakage sentinel, malicious prompt contents, no fallback to paid. Network-denied test proves zero provider requests in deterministic paths. Optional live Gemini smoke only with owner opt-in and known billing boundary; cannot be a routine PR requirement or claim without actual result.

**Gate C2:** deterministic provider tests pass; no-network and budget negative controls pass; live provider integration clearly labels tested/unverified status, no assumption of free quota. Record owner-controlled configuration template with no keys.

## 6. C3 — Narrative planning, screenwriting and modes

Build staged planner: validated brief -> theme/logline -> story outline -> act/scene beat graph -> dialogue/action proposal -> editorial repair. Inputs include duration range, intended audience, language, style, age suitability, cast limits, scene complexity and educational versus fictional mode. Support short clips, dialogue/sketch, educational lesson, narrative short and long-form episode; modes share schema and deterministic compiler, not separate incompatible pipelines. Accept an existing screenplay unchanged through A or import it into a project without requiring a model. Provide deterministic fixture planner for CI and simple template-driven offline drafts; explicitly distinguish it from creative AI.

Outline schema records each scene's goal, conflict or teaching objective, change in state, entry/exit conditions, speaker list, required assets, estimated dialogue duration and shot intent. Scene planner emits concise natural dialogue, actions drawn only from supplied registry, stage directions as structured intent, no arbitrary JS. Enforce max scene count and turn size, no unreachable references, unresolved contradictions, impossible action requests or unbounded model recursion. Dialogue pacing estimate uses measured local voice profiles from A; after Kokoro synthesis reconcile actual durations. Target film length is a range, not a promise; revise plans through bounded edits, never truncate required dialogue or time-stretch beyond approved tolerances to fake success. Support a no-dialogue sequence and narrator as separate modes. Preserve explicit user constraints and distinguish factual lesson claims from fiction; educational mode requires source notes for substantive claims and a review flag if no reliable evidence supplied. No autonomous web access from creative output.

Use prompt templates versioned per task, JSON schemas with examples and held-out evaluation cases. Produce alternatives only when requested or bounded editorial repair needed. Separate story generation from plan acceptance, allow manual edit or a defined auto-policy for non-sensitive low-risk creative choices. A human edit supersedes earlier proposal and invalidates affected approvals. Never override owner-approved canon or constraints to satisfy model output. Add CLI `plan` with staged status and `--provider`, `--offline`, `--budget-profile`, `--review-mode`; exact interface finalized against existing CLI.

Tests: five fixture genres (educational, comedy, dialogue, adventure, historical fiction), short and long scene count, dialogue-free, narrator, duration mismatch, invalid scene references, contradictory requirements, prompt injection, refusal, over-budget repairs, user edit retention, import existing film. Use independently authored rubrics and expected facts; do not score own output as gold.

**Gate C3:** each mode yields semantically valid plans or actionable failure; no renderer invoked before valid plan; independent sample review for actual model outputs if authorized. Quality and structured correctness reported separately.

## 7. C4 — Canonical continuity and episodic production

Implement entity and event ledger with stable IDs for characters, places, objects, relationships, knowledge, injuries/costumes/held props, story facts and chronology. Define preconditions, effects and explicit changes per scene; state projection is deterministic and event-sourced. Distinguish objective story facts, character beliefs, narrator claims and planned future events. Support deliberate flashbacks, simultaneous scenes and non-linear presentation through separate story-time and presentation-time fields. Unknown state is explicit, never filled by inference without approval. Use immutable bible revisions and episode end-state snapshots. Record episode dependencies and reject stale branches; changing a previous episode creates a revision branch and flags affected episodes, not silently retconning released content.

Continuity checker detects missing introductions, duplicate identities, appearance/voice drift, possession contradictions, impossible travel/chronology under explicit story rules, characters referencing unknown facts, unexplained setting changes, unresolved threads and action/state incompatibility. Some checks are hard constraints; artistic ambiguity or foreshadowing is an editorial warning, not forced rewrite. Record reason and evidence for exceptions (e.g. intentional costume change). Retrieve only relevant cast/location/fact slices plus episode summary for model context; immutable canonical facts override generated prose. Keep derived summaries linked to source revision and regenerate on change. Never rely solely on vector similarity or LLM memory; exact identity joins and explicit state are primary. Optional search index derived from canon, rebuildable.

Implement series project, episode creation from accepted prior end state, continuity diff and canon export. Add an intentional fork/retcon workflow that preserves original. Test three episodes with recurring character and object, two simultaneous scenes, flashback, costume change, deliberate unreliable narrator, missing fact, stale episode, unknown cast, duplicate event and interrupted update. Mutate facts and expect deterministic contradiction checks to fire. Test long story context remains bounded by scene-relevant selections, no full-history repaste.

**Gate C4:** episode revisions and transitions consistent, independent continuity oracle catches planted contradictions, accepted canon and media untouched by failed revisions. Report narrative exceptions separately.

## 8. C5 — Casting, assets, voices and environments

Use the accepted ACE capability export as authoritative: character/species IDs, version/digest, body and action capabilities, poses, props, sets, camera profiles, layering rules, wardrobe compatibility and local asset references. Do not invent IDs based on desired assets. Build a deterministic catalog index and resolver; model sees a compact filtered catalog rather than source code or full asset dumps. Selection ranks requirements (species, action support, scene constraints, user-selected identity), then preferences (style, silhouette, role, visual diversity) with stable tie-breaking. If no compatible asset exists, return a missing-capability diagnostic and allow user-approved alternative or manual creation in a future separately scoped campaign; do not generate executable character definitions or mutate ACE in C. If B exposes declarative foundry parameters, validate and instantiate permitted variants with deterministic seed, version and provenance. Use only its accepted safe data interface. Existing character library remains compatible.

Lock a story character to ACE definition digest, procedural seed/config, voice ID, speech rate, language and voice engine fingerprint. Distinguish intentional costume/prop changes from identity drift. User may select or edit cast, then reapprove affected scenes. Preserve cast across episode revisions unless explicitly changed. Voices selected from actual installed voice list; avoid identity collisions by preference, never promise voice cloning, unique voices for unlimited characters, accent accuracy or external voice rights. Reject unsupported languages; no automatic fallback to an unrelated voice. Preview samples generated locally; cache with A key rules. Record pronunciation hints separately from dialogue and subtitle text with explicit support contract.

Resolve set/prop compatibility (position, anchor, size, collision, action access). Manifest all assets with content hashes, provenance/license and allowed local roots; reject missing assets and external references, unsafe markup or hidden code. Use only rights-cleared original/accepted assets; do not import known protected characters or third-party media simply because the model suggests them. Keep original user files read-only, copy validated content into project-managed storage. No generated image service requirement. Use local procedural sets and lighting; optional user-provided artwork through safe import. Tests: nonexistent registry entries, changing a character's config or voice invalidates affected plans, cast duplicates, intentional outfit change, missing prop/anchor, incompatible species action, unsafe asset path, corrupt hash, licensing unknown and imported original asset. Render multi-character preview plus at least one non-human interaction with compatible B capabilities.

**Gate C5:** every planned entity maps to pinned capabilities; stable identity, voice and asset provenance validated across actual scenes, with negative fixtures proving identity drift is rejected. Missing feature remains explicit rather than silent replacement.

## 9. C6 — Cinematography and shot planning

Create a declarative camera grammar above ACE: establishing/wide, two-shot, medium, close-up, reaction, insert, over-shoulder where supported, tracking, static, pan/zoom and transition. Map intent to actual supported parameters. Separate screen composition from narrative intent. Use world/canvas coordinates, camera bounds, safe framing zones, subject bounds and visible action. Plan shots with IDs, time ranges, subject priority, framing and movement, transition duration, easing, lighting preset and motivated reason. Use deterministic tie-breaking and seeded variations; model proposes shot intent, solver verifies feasibility. No arbitrary camera transforms or unsupported virtual lens effects.

Implement a geometry/time constraint pass: all required active subjects remain visible when intended, critical actions not clipped, readable captions have reserved safe zone, camera stays within set boundaries and no negative/overlapping durations except explicitly allowed blends. Include intended off-screen dialogue, silhouette/occlusion cases, aspect-ratio-specific framing and accessibility of subtitles. Check shot duration against dialogue and gesture phases; prefer stable shots on critical speech, intentional reaction shots and meaningful cuts over gratuitous motion. Treat 180-degree line, eye-line match, screen direction and continuity as rules/warnings according to context, with explicit creative override. Do not claim physically accurate cinematography from a 2D rig. If geometry unsupported, document limitation and produce feasible fallback only with visible warning/approval.

Use A's actual timing compiler and ACE bounds APIs; verify at boundaries and intermediate timestamps, not only endpoints. Add shot timeline preview and contact sheet from real frames. Build fixture corpus: two-person dialogue, group scene, moving speaker, pet interaction, narrator over set, vertical short, wide landscape, close-up with captions, intentional offscreen speaker. Independent frame checks use actual rendered image and expected subject mask/bounds or instrumented render trace with deliberately wrong geometry negative controls. Check camera cuts and sampled frame positions; timeline metadata alone is not proof of framing. Include static shot valid case and wrong target, clipping, subtitle overlap, sudden direction flip, zero duration and aspect-ratio mismatch. Record human editorial review for composition and pacing; do not equate heuristic score with artistic quality.

**Gate C6:** deterministic feasible shot plan compiles and renders actual representative scenes. Independent checks detect planted framing/time errors; supported intentional exceptions preserved. No unsupported camera feature advertised.

## 10. C7 — Acting direction, choreography and audio scheduling

Represent each scene as temporal action constraints over actors, props and set anchors. Use accepted ACE action IDs and argument schemas. Build action semantics registry: applicable rig/species, required state, resource locks (hands/feet/prop/position where relevant), duration model, interruptibility, effects, compatible simultaneous layers and transition rules. Derive from B manifests and measured fixtures; unknown semantics block automatic scheduling rather than guess. Model proposes actor intent/emotion; deterministic mapper chooses feasible action with visible mapping. Use canonical action/turn order, natural pause ranges, gaze and reaction timing. Include entrance/exit, walk, sit/stand, gestures, dialogue, listening, prop exchange, pet interactions, idle and emotional transitions only where supported. Do not overwrite mouth channel with incompatible gesture or schedule contradictory poses. Protect actor identity and prop ownership.

Temporal solver can be a deterministic interval scheduler with dependency graph and conflict detection; no need for heavyweight solver unless justified by real infeasible cases. Respect action prerequisites, travel/staging bounds, resource capacity and speaker overlap rules. Detect cycles, negative duration and contradictory constraints. Allow intended parallel actions and overlapping dialogue only where A mixer/verification supports it; preserve labels for speaker identity. If conflict cannot be resolved without altering narrative, return actionable diagnosis and request bounded replanning or manual edit. Never silently omit a story-critical action. Stage actors using ACE geometry and anchors; verify collision/occlusion where feasible and distinguish intentional overlap. Include motion start/end states and meaningful transitions; no claim of full physics simulation.

Integrate measured Kokoro clip lengths from A, Rhubarb cues, word/line boundaries if actually available, narration, silence, sound effects and user-provided licensed music. The compiled duration is driven by actual speech and action constraints. Speech intelligibility/levels, timing, subtitles and lip-sync remain A gates. Schedule music ducking and ambient tracks only when supported; intentional sound in gaps must not invalidate a silence gate designed for speech-only scenes. Extend A contract through explicit new mode and independent audio tests, never globally weaken it. Voice preview/asset metadata is not proof of actual words. Align dialogue and subtitle text; preserve intentional pauses and phoneme cues; no arbitrary time stretch or clipping to fit target duration.

Tests: overlapping incompatible hand actions, missing prop, invalid species action, two actors with shared resource, seated actor asked to walk without transition, simultaneous legal gestures, silent scene, rapid dialogue, overlapping speaker allowed/rejected, long pauses, soundtrack masking, cue mismatch, action endpoint and seek replay. Render stress scenes and challenge with suppressed animation, wrong actor or timing drift. Use independent expected events and actual output evidence.

**Gate C7:** validated choreography, timing and action conflicts handled deterministically; real rendered scene matches essential planned actions and audio timing within accepted tolerance; A verification retained. Unsupported acting features explicitly excluded.

## 11. C8 — Deterministic screenplay compiler and diagnostics

Build pure compiler from approved canonical plan, cast/asset registry snapshot, voice timing and dependency contract to actual A screenplay. Keep high-level planning schema separate from low-level execution schema. Use canonical ordering and stable IDs, deterministic seeds, versioned mappings and no provider calls. Lower shot/acting plans only into proven ACE/A capabilities; no raw script or code insertion. Asset paths resolved once through approved manifest and safe local roots, with exact bytes hashed. Maintain source maps from every output field, turn, shot, asset and action back to source plan ID. Error diagnostics include stage, JSON pointer, offending ID, expected capability, suggested valid alternatives and whether safe auto-repair is possible. Separate validation from repair; a model may propose a patch, but compiler never silently changes story-critical meaning or approved identity.

Provide `compile`, `validate-plan`, `explain`, `diff-plan` and optionally `preview` commands integrated into existing CLI. `compile` is local and model-free; if timing needs speech generation, distinguish static validation from local synthesis step. Support `--dry-run` without provider calls or publication, showing unresolved dependencies, predicted render budget, scene/shot counts and planned output. Preserve A's cache semantics and use exact approved artifact digests in job identity. A old screenplay still goes through `produce` unchanged. Canonical compiler output must pass A parser and actual ACE compiler, not just C schema. Add schema compatibility matrix for old A, current A+ACE and C plan; record migration decisions and adapter tests.

Tests: golden fixture outputs from independently authored expectations, property tests for ordering and determinism, malicious values, unknown action/voice, changed assets, cycle, missing shot, invalid time, deliberate invalid lowering, old screenplay round-trip. Render actual at least three fixture types including silent short, dialogue and multi-scene with recurring cast. Compare emitted film events/metadata against independently authored expected plan, full A decode/audio/subtitle/continuity. A plan with invalid or stale approval cannot invoke rendering. No final output on compilation failure.

**Gate C8:** exact same canonical input produces identical canonical output hash; independently validated A-compatible screenplay and real verified films; diagnostics actionable and negative controls fail closed.

## 12. C9 — Autonomous production orchestrator

Implement persistent stage DAG: brief validation -> outline -> continuity -> scene drafts -> casting/assets -> shot plan -> choreography -> local speech timing -> compile -> approve -> render -> verify -> package. Each stage has versioned input/output contract, content key, dependencies, attempt records, elapsed time, cost, cache policy and status. Reuse A's locking, atomic publication, supervised subprocess and cancellation/resume rather than duplicate. Store creative artifacts separately from render cache. Resume at first unmet stage; do not repeat successful provider calls when validated artifacts exist. Detect changed prompt/schema/model settings, bible, cast, asset or compiler/toolchain and invalidate precisely affected stages. Preserve accepted decisions; editing dialogue should not invalidate unrelated cast or scene artifacts, but timing/camera/assembly may change downstream. Changes to canon propagate through dependent scenes/episodes. Record why a stage is dirty. No cross-project leakage of private text through caches; dedupe only within authorized scope.

Expose `create <brief>` or `direct`, `resume`, `status`, `cancel`, `replay`, `batch-plan` and existing `produce`. Proposed one-command workflow supports manual mode, fixture/replay and explicitly opted-in external/local provider. `--review-mode manual` pauses at approval gates; `--review-mode policy` automatically accepts only validated low-risk decisions with named policy, budget and editorial requirements. External calls cannot be triggered merely by a default profile, UI refresh or `--offline`. All potentially billable calls require explicit owner approval and configured budget. Auto mode has finite iteration, scene, retry, token, wall-time and render concurrency limits. A failed gate returns exact reason and never publishes unverified film; previous accepted output remains. Cancellation stops provider retries and supervised local processes, preserves complete artifacts, records unknown in-flight calls conservatively. Never use destructive host changes or orphan processes.

Tests: kill/restart at each stage using isolated fixtures, idempotent retry, corrupt stage artifact, stale approval, changed model/prompt/asset/bible, concurrent jobs, partial provider response, quota outage, user cancellation, failed render, failed verification, old valid film preservation, zero calls in replay. Mock transport records request count; egress-denied network test verifies offline path. Real CPU end-to-end from deterministic fixture or manual brief to verified film, then replay with provider disabled and compare canonical plan/media equivalence per A. Optional authorized Gemini end-to-end separately reported; no claim if not run. Generate progress/events with monotonic state and clear ETA only from measured job estimates, no fictional success.

**Gate C9:** real concept/brief workflow and replay, bounded cost/retry, exact recovery and invalidation, no surprise network calls or corrupt publication; integration tests and evidence tied to exact head.

## 13. C10 — Editorial and independent audiovisual QA

Preserve all applicable A verification gates. Add separate C technical and editorial checks. Technical checks: plan/compiler agreement, scene/shot count and order, cast/voice identity, required dialogue and actions, continuity ledger agreement, intended framing, actual timing, subtitle text and boundaries, no unintentionally blank/frozen frames, no clipping/missing assets, correct output metadata, no failed stage masked as success. Use independent expected fixture facts rather than output manifest as sole oracle. A verification may accept an intentionally silent or static shot only through explicit supported mode; no bypass of ordinary speech/animation checks. Compare independent rendered frames/audio with expected content; where exact visual inference is unavailable, combine deterministic instrumented trace, negative-control renders and human sampled review with limitations stated. Local ASR or alignment is optional if already qualified by A or approved separately, no mandatory external service; evaluate false accepts and pronunciation limits. No claim of semantic speech or phoneme-perfect lip-sync merely from RMS or cue file.

Editorial rubric versioned before evaluation: narrative coherence, scene purpose, dialogue naturalness, pacing, character consistency, visual clarity, action motivation, composition, target audience fit, factual accuracy review for educational mode, originality and absence of obvious defects. Use 1–5 anchored criteria (1 broken, 3 adequate, 5 strong) with examples and reviewer rationale; score is human/qualified independent assessment, not an objective SOTA claim. Propose release minimum no critical incoherence, all hard constraints met, no unresolved factual-critical teaching issue, median >=3 per required criterion on held-out suite with reviewer coverage stated. Freeze rubric/threshold at C0/C10 before candidate evaluation; owner may approve revised target prospectively with new evidence, not post hoc. If only self-review is available mark editorial independence UNVERIFIED. Model critic can flag problems but cannot certify its own work or automatically override canon. Keep editorial acceptance separate from media verification. Produce review sheet with timestamps, frame thumbnails, scene synopsis and issue IDs. Allow bounded targeted revision and re-render affected scenes; preserve old valid artifacts and approvals.

Negative-control corpus includes wrong dialogue with same audio energy, swapped speaker/voice, missing action, valid cue not applied, clipped face, wrong prop, incorrect subtitle end, changed identity, black/duplicate frames, stale canon, omitted scene, incoherent episode, plausible false educational claim and fabricated PASS record. Run appropriate controls against each gate and record false negatives/positives; don't claim exhaustive semantic verification. Use release suite with hidden or held-out briefs not used in prompt tuning. Keep provider/model versions, reviewer source, settings, prompts, test cases and output hashes. Report success, failures, retries, human interventions and selection bias. Compare autonomous vs manual pipeline on equivalent tasks without implying model superiority from a handful of examples.

**Gate C10:** required media checks pass, planted technical defects detected, narrative/editorial rubric applied to held-out outputs with actual evidence and limitations. Unreviewed quality remains unverified. Any critical false acceptance blocks corresponding readiness claim until resolved or explicitly excluded as unsupported with owner approval; never waive hard A gates.

## 14. C11 — Local graphical filmmaking studio

Build a coherent local studio above existing CLI/backend, not an alternate renderer. Keep core APIs independently testable. UI first-party local assets, no runtime CDN or analytics. Proposed views: project dashboard, brief/genre setup, story bible and canon diff, cast/voice/asset browser, screenplay/scene editor, shot timeline and acting plan, local previews, review/approval, render queue and logs, verified film player, export and settings. Use real project store/state machine; no mock controls presented as working. Progressive rendering: low-res draft preview and final quality are distinct artifacts with separate approval and verification status. User can edit scenes/dialogue/camera/cast with source mapping, see invalidation impact, undo/redo via project revisions, resume after restart, compare versions and open output directory. Manual use works without provider, key or network. Provider setup clearly explains egress, quota, opt-in and budget; never expose keys in UI state/logs. Use optional local connection profiles from trusted config.

Choose simplest maintainable UI compatible with accepted stack. Prefer shared typed schemas, documented REST/IPC contracts, loopback-only server by default, same-origin request validation and anti-CSRF capability for writes, bounded uploads, safe project root and asset serving, no remote access or authentication expansion unless separately approved. Reject path traversal, symlink escapes, malformed requests and unexpected content types; escape all screenplay/model strings. No eval or dynamic execution of model-generated code. CSP where compatible; isolate previews of trusted compiled compositions from editor, block external network by default and don't give preview frames write authority. Ensure cancellation uses existing safe job API; concurrent edits optimistic version check. Accessibility: keyboard navigation, focus, contrast, responsive layout, clear errors and progress, labels for controls, reduced motion where reasonable. English default; UI text catalog extensible, don't promise multilingual TTS. Test Windows and Linux browser supported by A/B.

Add actual local run command and README; avoid Electron desktop packaging until proven necessary. Test browser E2E: create project without API, choose cast, edit dialogue, compile, preview, approve, render short real film, play, export/import, resume after reload, reject invalid edit and duplicate request; test stale version conflict, blocked provider, cancellation, malicious text/asset path, no external traffic, keyboard navigation. Capture screenshots and real outputs from exact candidate. Measure UI responsiveness with representative long project and virtualized scene list if needed, not arbitrary synthetic vanity benchmark.

**Gate C11:** one coherent working local user journey with actual backend and real film, no paid/cloud/API dependency for manual workflow; UI cannot bypass A/C approval or network boundaries. Supported browser/platform evidence recorded.

## 15. C12 — Long-form and episodic production qualification

Build held-out substantive reference productions: ~1-minute short, ~5-minute educational or narrative film, ~10-minute story, ~30-minute multi-act film and 3 related episodes with recurring cast/location/objects and evolving canon. Use unique scenes and dialogue/action, intentional reuse documented; no duplicating rendered MP4 or looping scenes to manufacture duration. Require actual local CPU render and A checks for each fixture; measure actual duration, scene/shot count, dialogue count, reuse, model requests/tokens (if authorized), cold/warm wall time, peak RSS/disk, failures, human edits and output hashes. Target duration ranges fixed before runs (e.g. 1 min ±10s, 5/10/30 min ±10%; adjust before qualification to approved brief and actual A timing constraints). No fabricated duration or artificial time stretching. Choose at least one recurring character with state change and at least one silent/action scene; include non-human/varied environments if B supports. One vertical short and standard landscape. Avoid overclaiming broad genre capability from this finite suite.

Run deterministic/replay fixtures mandatory; at least one end-to-end concept-to-film via live Gemini only if owner explicitly authorizes known billing boundary; otherwise mark live creative capability UNVERIFIED, not required for local manual/replay qualification. For autonomous Gemini release claim require actual live end-to-end with validated outputs and review, not mock. Local provider claim likewise requires observed local adapter test. Perform interrupted render/resume, early scene edit, late dialogue edit, canon change with affected downstream episode detection, concurrent batch under controlled limits, provider outage with cached accepted plan, offline render with network isolation per A. Test long project UI and memory bound; no excessive full-history repaste, bounded per-stage context and reproducible actual usage evidence. Compare manual vs automatic planning on same requirements with editorial review, report intervention rates and limits, not guaranteed artistry.

Long-form runs release-only, with explicit resource budgets, machine details, no arbitrary time estimate. Run repeated benchmarks only where practical and same workload; record median/spread if repeated, single-run otherwise. No 60-minute requirement; optional only with approved resources. Never upload full films publicly without consent; keep local artifact digest, small sanitized evidence and optional approved screenshots. If 30-minute or episode run blocked by quota/hardware/time, preserve checkpoints and mark qualification blocked; no extrapolation substitute.

**Gate C12:** actual 1/5/10/30-minute films and 3-episode suite pass applicable technical gates, continuity and editorial review scope stated; recovery and bounded resource evidence recorded; live model claims separately qualified.

## 16. C13 — Adversarial assurance and operational hardening

Freeze candidate SHA and dependencies. Re-run all affected A and B integration gates, C full CI, real local smoke, failure matrix, offline network isolation, import/export, editor security and editorial held-out evaluations. Do not assume B source full suite passed for another SHA. Evidence tied to exact revision and environment; old unaffected evidence requires explicit applicability argument. Use independent review discipline: separate candidate implementation from falsification; reserve independent fixture/oracle and, if possible, separate reviewer. Multiple agents reading same report are not independent replication.

Target mutations: remove schema validation, allow arbitrary action/asset, bypass approval digest, alter canonical ID, ignore continuity effect, stale summary, mutate prior episode, suppress budget reservation, retry unbounded, leak key in log, implicit external fallback, offline provider request, wrong shot/actor, skip cue application, modify subtitle end, ignore media verifier failure, publish partial film, stale dependency/cache, corrupt stage object, lose lock, bypass CSRF/path guard. Report detected, survived, invalid/equivalent with justification and unresolved. No test count or mutation score gaming; high-risk invariant survivors block release. Fault injection only in isolated scratch processes/projects; preserve original repo/user files. Threat model malicious screenplay/brief, provider output, imported archive, asset, browser request, dependency and stale job. Check no arbitrary code, unsafe asset loads, network exfiltration, credentials, local server exposure or surprise cost. Review SDK/dependency license notices, SBOM, asset provenance and GSAP scope. Do not make commercial-ready claim if unresolved; no automatic relicensing.

CI required on supported Windows/Linux: fast pure schema/provider/continuity/compile tests with mocked transport and blocked network, actual CPU smoke with accepted ACE and HyperFrames pins, browser UI smoke where supported, regression/mutation subset, provenance checks; long films/editorial/real provider qualified separate controlled release workflows. Pin Actions/deps appropriately and least privileges; no keys in PR jobs, no external model calls in normal CI. No critical skip/continue-on-error. Store sanitized report exact SHA, hashes, environment and counts including skipped. If required platform unsupported, mark gate blocked or seek owner-approved scope decision before claiming platform support.

**Gate C13:** required CI and release gates observed green for exact candidate, no unresolved P0/P1 hard invariant failures, no hidden skips, independent negative controls and privacy/supply-chain findings resolved within supported scope. Remaining limitations explicit. No claim of commercial/security/SOTA readiness without separate sufficient evidence.

## 17. C14 — Integrated release candidate and owner handoff

Prepare versioned candidate (suggest v1.0.0 only after owner approves version and scope; previous campaigns may have chosen other versions). Publish nothing automatically. Include README with install, manual screenplay, offline replay, optional provider configuration and studio commands; architecture and supported modes; project schema/migration docs; API/capability registry and examples; budget/privacy policy and offline guarantees; reproducibility and platform matrix; license/provenance/SBOM/notices; release evidence index and exact dependencies; rollback and troubleshooting. Document what is not supported (e.g. arbitrary generative video, unsupported actions/languages, local LLM hardware, public service hosting, commercial distribution boundary). Distinguish local engine readiness, optional model adapter readiness, editorial quality and commercial readiness. No promise of indefinite free Gemini quotas or film throughput. Record actual examples and exact results, not estimates presented as benchmark.

Deliver verified local installer/update path preserving A projects, CLI and settings; no overwrite of owner data. Test clean install and migration on supported platform, rollback to accepted A pin and opening old projects. Produce portable project examples and film reports; no model keys, large copyrighted assets or private film outputs committed. Owner receives reviewable PR(s), actual code and test evidence, open limitations, release candidate decision, next possible work as proposals only. No merging, tagging, public deployment or license changes without owner approval. Do not begin Campaign D or alter ACE/HyperFrames.

**Gate C14:** all mandatory C0–C13 gates pass within declared scope, predecessor guarantees retained, exact revisions and run evidence reconciled, owner release decision pending. If any gate is blocked, preserve candidate and report exact status instead of calling campaign finished.

## 18. Permanent tests and evidence matrix

| Test family | Routine PR | Candidate release |
|---|---|---|
| Schema/store/identity/migrations | Windows + Linux | clean upgrade/import/rollback |
| Provider mock/budget/privacy/offline | mandatory, no external requests | full negative controls + isolation |
| Narrative/continuity/cast/shot/acting | deterministic fixtures | held-out briefs and editorial review |
| A compatibility/compiler/real render | short CPU smoke | real full reference films |
| Cancellation/fault/lock/replay | fast subset | full isolated stage failure matrix |
| UI browser/security | supported browsers, smoke | complete local workflow and adversarial |
| Long films and episodic | optional/manual | mandatory 1/5/10/30 + 3 episodes |
| Live provider | never routine | optional opt-in; required only for live provider claim |
| Licenses/SBOM/artifact provenance | mandatory | full review and release notices |

Evidence record: command, exit code, exact tested SHA, parent, dependency and fixture hashes, platform/toolchain, provider/model/prompt/config version (no keys), stage/run ID, expected/observed result, durations, actual/estimated usage, pass/fail/skip counts, artifact digest and location, independent oracle source, limitations. Report `PASS`, `FAIL`, `BLOCKED`, `UNVERIFIED`, `NOT_APPLICABLE` with reason. Keep raw logs and private scripts local/ignored; CI small sanitized artifacts. Checkpoint-only commit does not automatically inherit tested status; inspect diff and record evidence applicability.

## 19. Persistent campaign state and execution policy

Create `docs/campaign-c/STATE.md`, `evidence/`, `decisions/`. Template (not actual state):

```yaml
campaign: ACS-C-1.0
lifecycle: PLANNED # ACTIVE / BLOCKED / QUALIFIED / CLOSED
predecessors:
  A10: {accepted_sha: null, owner_approval: null, evidence: null}
  B12: {accepted_sha: null, owner_approval: null, evidence: null}
branch: null
head: null
parent: null
baseline: null
active_milestone: C0
last_accepted_milestone: none
capability_digest: null
provider_policy: local-only
requirements: []
gates: {} # status, revision, evidence, limitations
operations: [] # pending/in-flight/succeeded/failed/unknown; reconcile before retry
findings: {} # source/reproduced/repaired/verified
next_action: verify A10/B12 acceptance and exact compatibility
blockers: [predecessor acceptance not yet established]
rollback: preserve accepted revisions and user data
```

Each milestone ends with concise status, touched files, actual commands/results, PR/head, evidence and next gate. If context is low, checkpoint rather than re-reading full repositories. Branch e.g. `campaign-c/c0-integration-baseline`; reconcile if exists. Preserve main, one milestone PR or justified smaller dependency group. No automatic merge. User authorization required for paid/external calls, releases, destructive changes and write scope expansion. If credentials or runner unavailable, preserve local verified branch and exact blocker. No speculative state or stale evidence transfer. Stop and replan on material new risk; no infinite repair loops.

## 20. Definition of done

A complete, verified local filmmaking platform that accepts authored scripts or optional creative plans, preserves A production and B animation guarantees, supports real multi-scene and episodic films, bounded optional model integration, deterministic replay, local studio workflow, robust continuity and independent quality evidence. Full manual/scripted path works without internet or LLM calls after installation. No mandatory paid services or cloud rendering. Claims limited to measured capabilities. C14 candidate is presented to owner; release and successor work remain explicit decisions.
