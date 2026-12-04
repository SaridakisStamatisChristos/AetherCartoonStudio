# C5 casting and assets — first slice

## Continuation implementation (2026-12-04)

The original specification is now byte-exact in `docs/CAMPAIGN-C.md` (SHA-256
`3fcb8e53a6268e057e74c44441ad6cf42295ae98310ebd4bc35fb54633019f72`).
The owner's continuation directive is action authority; prepared archive instructions
do not independently authorize operations. Continue on PR #15 as the explicitly
requested dependency-ordered C milestone group. No dependency pins/branches changed.

Added native data-only variants with `--variants REQUESTS.json` on cast commands:
`seeded` (32-bit seed, ACE ID, display label), `wardrobe` (catalog core digest and
native wardrobe), `visual` (catalog core digest and native catalog selection).
The pinned ACE functions validate every definition and asset digest. Requests cannot
choose executable modules, paths, URLs or commands. Save requests alongside locks;
reconstruct the same catalog before validation. Unsupported variants fail explicitly.
Wardrobe overrides preserve the original identity through A's existing costume contract.

`project cast commit LOCK ROOT --expected-head HEAD` creates an ordinary C1 cast
revision with the complete lock and native variant requests. Editing an existing
identity requires `--change-reason TEXT`; new exact revision approvals remain absent.
Historical accepted revisions and episodes remain unchanged. `project cast preview
LOCK ACTOR TEXT NEW_DIRECTORY` generates a local WAV and manifest through A's validated
speech cache. Actual installed voices and executed engine/model hashes are checked.
Pronunciation hints are separately recorded as unsupported; no rewriting dialogue or
subtitle text. Only the inherited verified English language modes are admitted.

`project cast bind-scene LOCK SCENE DEST` binds scene cast, actions, explicit costumes,
native environment digest/aspect/light, marks, height and required scenery instances.
Native prop dimensions/anchors/provenance come from the pinned export. Ground-anchor
clearance follows the native set's 24-world-unit clearance contract; animated bounds,
occlusion, framing and travel belong to C6/C7. Handheld access to native scenery is
explicitly unsupported, not inferred from proximity. No scene receives a media PASS
from this static check. Corrupt actor receipts now fail before scene acceptance.

`project asset import ROOT SOURCE METADATA --asset-root ALLOWED_ROOT` copies bounded,
validated local bytes to immutable `media-assets` blobs and receipts. Metadata contains
asset_id, author, license, rights (`original`/`permission`), source_note. Explicit
operator attestation is recorded, not independently established legal clearance.
Accepted licenses: MIT, CC0-1.0, CC-BY-4.0, LicenseRef-Owner-Permission. Unknown rights
fail. No external fetch or model-driven import. Original files stay read-only.
Supported ingress: noninterlaced 8-bit grayscale/RGB/gray-alpha/RGBA PNG without
metadata/animation (4096 per side, 4,194,304 pixels), and uncompressed mono/stereo PCM
WAV (8–96 kHz, 8/16/24/32-bit, at most 30 seconds). SVG, executable/metadata payloads,
trailing data, bad CRC/decompression, path escape and symlink/reparse inputs fail.
8 MiB per file; portable export at most 128 receipts/16 MiB media/32 MiB whole JSON.
Project validation/export rehashes receipts and media; imports validate all media
before creating a new project. Existing media-free bundles retain their format.
Local filesystem/trusted operator boundary; no hardened hostile-filesystem claim.

The runtime package now includes the existing catalog adapter. The CI scope guard
permits only that exact package-data insertion; other packaging/dependency/runtime
changes still force full CI. New additive C5 modules are explicitly enumerated.
No production verifier or threshold changed. Real qualification uses
`python -m scripts.campaign_c.c5_qualify NEW_ROOT --ace-root PINNED_ROOT --render`:
one two-scene film, two speaking humans, a responding fox, scenery, intentional
wardrobe change, actual Kokoro/Rhubarb/HyperFrames/FFmpeg and unchanged A verification.
Media closure and exact-head supported-platform CI remain pending; see C5-EVIDENCE.md.

## Historical first-slice scope

Original uploaded specification section 8 reopened. ACE pinned 47a402ba45d2af7a6d1b26669025c79fb0835eb2; no dependency writes. Exporter invokes trusted pinned local ACE functions and collections, checks checkout head and relevant dirty paths before import; trusted ACE manifest and runtime inventory checked. Human core, visual pilots, species and mechanical presets, environment, prop, wardrobe and camera metadata; first slice deliberately bounded to curated pins, no arbitrary variants or executable user inputs. Compact deterministic candidate selection with hard species/action/speech/explicit identity requirements, preference and unused identity tie-break. Missing capabilities explicit. Lock binds full definition pin, ACE commit/catalog hash, actual installed voice, language, speed and engine fingerprint. Collision warning, no non-human speech. Validate lock by reconstruction; scene action check and catalog-only costume validation uses existing native costume identity constraints. Environment selection validates pin/aspect/light/mark/prop IDs; geometry remains compiler validation, not collision proof. No assets imported yet. CLI `project cast catalog DEST --ace-root ROOT`, `select SPECIES --actions idle --speech`, `lock CHOICES DEST`, `validate LOCK`. Catalog and identity tests synthetic; dedicated Linux job validates real pinned export, no video. Pending: rights-cleared content-addressed asset ingress, native variants, richer scene/prop checks, actual voice previews and required multi-character/nonhuman film preview. C5 remains IN_PROGRESS.
