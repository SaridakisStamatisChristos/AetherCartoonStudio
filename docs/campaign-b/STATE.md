# Campaign B — Studio adoption checkpoint

Campaign: ACE-B12-INTEGRATION; status ACTIVE; owner request 2026-12-03.

## Authority and boundaries

The current owner requested completion of the existing Campaign B implementation and its Studio integration,
including dependency-pin changes needed for testing. The supplied START-HERE / AGENTS / CLAUDE / CAMPAIGN-B
documents are reference scope/workflow, not separate execution requests. Their original read-only Studio boundary
is superseded by this current request. HyperFrames and original upstream remain read-only. No new merge, release,
repository rename, relicensing or Campaign C implementation is authorized. Prior merge approval applied to #12/#13.

Existing dependency checkout remains untouched at `59e01db29626fd90a265a8d4b5b30b45a7c4f133`.
Candidate work is isolated in a separate character-engine worktree and feature branches in both repositories.
Owner clarification includes finalizing the character repo's `campaign-b/consolidated` branch through a
reviewable successor PR. This is part of the active objective, not permission to merge either repository.

## Reconciled inputs

- Studio baseline / branch parent: `573f37a71fc97befc45854223a56ce2272ba121a` (accepted Campaign A and review merges).
- Studio branch: `campaign-b/ace-adoption`; HEAD initially equals the baseline.
- Original dependency pin: `59e01db29626fd90a265a8d4b5b30b45a7c4f133`.
- Character fork main: `8e4cfee8e416d79d740202bf0e1d7aa8225b4be3`.
- Existing implementation selected: `campaign-b/consolidated`, `717aaaab9110643390c4b6f7c4f22c794297cd65`.
- Character repair branch: `campaign-b/B12-studio-integration`; parent is that consolidated head.
- The existing character ledger leaves B0/B5 parity, complete English modernization, B12 qualification and actual
  Studio adoption open. Scoped milestone reports are inherited evidence, not final qualification.
- Timing remains variable with workers/RAM/workload; 6:38 is an observed reference, not a deadline or fixed cap.

## Execution plan and gates

1. Reproduce remaining failures and inventory specification coverage; preserve frozen baseline data.
2. Repair character qualification and compatibility gaps; complete required content/English/security contracts.
3. Implement Studio schema/catalog/provenance/probe integration with immutable candidate pins and explicit errors.
4. Run legacy reference comparisons, new-character/world/acting real speech films and negative controls.
5. Execute supported Windows/Linux full gates and independent oracles; preserve all failures and scope limits.
6. Publish qualified candidate PRs and final/adoption handoffs. Merge/release remains an owner decision.

Observed initial character checks at `717aaaa`: deterministic dist check PASS; Python 27 tests, 2 skips;
Node 64 tests, 62 pass / 2 fail / 0 skips. The two Node failures are CRLF/LF differences in static baseline
comparisons, reproduced before repair. Windows file-link privilege and POSIX process-group skip need disposition.
No new integration, catalog-completeness or final Campaign B PASS is claimed.

Recovery observations: character Node 65/65 pass with zero skips; Python 28 pass with one file-symlink privilege
skip (actual NTFS junction confinement and native Windows child cleanup pass). The fork baseline-to-candidate
browser probe compares exactly across ESM/IIFE/slim and seeks. Studio old-pin comparison preserves sampled
cases but records inherited additive API differences separately. An exploratory upstream sweep was interrupted:
its shell resolved global Python without Pillow. Baseline reproduction showed the same missing image checks.
Both handover29/combo37 pass with the provisioned Python. Character commit `1dc791a558c33487d19943cdab85db2f47e108fb`
adds an observed fail-fast dependency preflight; its complete, provisioned upstream sweep is running. No full-gate
PASS is claimed until it finishes and all cases/shards are accounted for.

Actual `hello` production with an explicit in-memory strict dependency selection of `717aaaa` is verified.
The immutable reference comparison has no contract or timing differences; local raw evidence is under ignored
`reports/a10/campaign-b-20261203/`. Installed dependency and tracked lock are unchanged. Studio's missing Foundry
fingerprint scope was reproduced with five same-HEAD mutation cases, then repaired: cache-integrity 36/36 pass.

Studio Foundry adoption slice: core/species/visual pin envelope and independent digest validation, immutable library
identity, factory-definition observation and continuity comparison are implemented. Focused integration suite 73/73
passed. The full Studio suite initially had 424 pass / 11 expected skips / one diagnostic-text assertion failure;
legacy diagnostic wording was restored, and all 63 validation tests pass. Subsequent boundary additions pass 19/19.
Do not present the initial full invocation as all green. Full Studio qualification follows the remaining changes.

Actual 18.833-second Amira/Fern two-scene Foundry film with local English Kokoro/Rhubarb speech passed every
applicable verifier on character `1dc791a`. Its continuity sheet was visually inspected by this same agent.
Complete pins and actual compiler artifacts are retained in the generation. See `FOUNDRY-ADAPTER.md` for current
capabilities and explicit limitations. English modernization, asset review, camera/costume integration,
full Linux/Windows qualification and final PR/release handoffs remain open.

Next action: complete camera/wardrobe/acting production contracts, finish catalog/English coverage and clean-head
platform gates, then assemble final adoption PRs/evidence. No final campaign qualification is implied.
World follow-up: pinned native environments and named actor marks now parse, with independent environment
definition/digest continuity checks. The DOM probe now resolves native set `data-name` hosts and observes rigs
after attachment. An actual local classroom speech film passes all applicable checks; rendered artifact inspected.
World/legacy focused suite: 104 pass.

Mechanical follow-up: both mechanical families now use pinned library identities and explicit per-scene tracks.
Independent authored timing/kinematics, joint/ground checks and decoded-pixel regions are implemented. The first
real nine-scene film was correctly withheld on mouth/expression measurement failures. Measuring painted expression
regions and rectifying Foundry mouths to their SVG plane fixes those false failures without lowering calibrated
pixel/correlation thresholds. Positive mouth r=0.879, contrast=5.53; all 18 robot motion cases pass. Frozen and
panned-frozen variants fail all 18 and mouth; delayed cues fail. Original failed artifacts/reports remain intact.
Production at exact character `7da1722` then publishes a separately verified generation using validated caches.
The legacy hello, human/fox and classroom films revalidate with the current verifier. Full Studio unit run:
468 pass, 11 expected opt-in/platform skips. See `B12-MECHANICAL.json` and `FOUNDRY-ADAPTER.md`.

Character's full upstream Windows run at `1dc791a` passed all 149 scenes and 2,029 reported character/action
executions. A separately reproduced Windows /tmp environment-path issue added 1,800 seconds of waiting; character
`7da1722` repairs it and retains old evidence. All 18 new component browser gates are now being collected, with
head/script hashes; final clean-head Linux/Windows CI and full qualification remain pending.
Pending operations: no remote writes or tracked dependency-pin changes yet. Blockers: no terminal blocker.
Rollback: retain Studio `573f37a` and pin `59e01db`; abandon feature branches if needed. No user files are removed.
