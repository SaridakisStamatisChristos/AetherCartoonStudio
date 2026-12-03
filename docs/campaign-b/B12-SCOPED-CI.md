# Scoped recovery after completed qualification

The owner requested: fix Studio #14's dirty GSAP checkout, wait for the full
character run to finish, fix both repositories, then use scoped CI. The full
character run [47128338555](https://github.com/SaridakisStamatisChristos/character-skill-build/actions/runs/47128338555)
completed SUCCESS at `1187f6e3`: 149 scene cases, the native action sweep, dist
consistency and HyperFrames lint/check. Its separate component workflow failed
on Linux's missing local speech engine and a Windows authoring catalog fetch.

Studio's [prior run](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47129452444)
at `2e795a8` passed both platform unit and cold/warm production jobs and Linux
enforced offline isolation. Windows offline provisioning failed on a dirty GSAP
file, before the actual monitoring/render test executed. The installer regression
reproduces default-branch checkout converting vendor newlines before checkout of
a pin that adds literal-byte attributes. `git clone --no-checkout` repairs it;
existing user edits remain untouched. Local installer/cache/doctor results:
54 pass, one platform skip. An actual pinned checkout with autocrlf enabled has
clean status and matches the literal GSAP blob. The follow-up scope/installer
suite passes nine cases with one platform skip.

The new candidate is `47a402ba45d2af7a6d1b26669025c79fb0835eb2`. Its scoped
component run still executes every Python/Node test and all 18 browser collectors
on both platforms. Local TCP queue regression fails with the former five-entry
queue and passes with 64; browser authoring passes. The original hosted fetch
failure lacked the socket errno; this remains a reproduced matching mechanism,
not confirmed causality for that old run. Linux CI now provisions `espeak-ng` and
records its version before actual local speech qualification. Full details and
scope limits are in character PR #18 and its `B12-CI-RECOVERY.md`.

Studio recovery classification is anchored at the completed run's exact SHA.
Only listed installer/test/workflow/checkpoint/provenance paths qualify. The
dependency lock may select only the unchanged old pin or this exact repaired
candidate; changes to other lock fields or runtime files force full CI. Negative
tests cover unexpected runtime paths, traversal, missing scope, arbitrary pins
and FFmpeg/origin changes. Classification never changes input expectations.

Scoped Studio CI executes **all unit tests and actual offline production on both
Windows and Linux**, including the Windows job that previously never reached
production. Only duplicate cold/warm jobs are intentionally not rerun. The scope
artifact identifies the exact candidate, baseline and excluded jobs. Both original
run histories and their failed artifacts remain retained; their results are not
relabeled as final-SHA executions. A scoped green is not full Campaign B or release
acceptance. Other branches or out-of-scope changes keep the full existing matrix.

No merge or release is authorized. Rollback: revert these focused repair/scope
commits and restore the preceding lock; never reset existing dependency worktrees.
