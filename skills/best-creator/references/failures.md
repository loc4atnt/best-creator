# When things go wrong

## Stop conditions (pause and ask the user)

| Situation | What to say / offer |
|---|---|
| `ledger.py gate` exit 10 (≥ 80 % spent, or next batch would cross the budget) | Show its message: raise the budget, simplify shots, or switch shots to animation. Act on the answer (`raise`, `ack`, or edit the plan). |
| `ledger.py gate` exit 20 | No-spend mode, no ledger yet, or a bad cost. Use a free route, or fix the call. |
| A shot failed its quality check on both paid attempts | Reword the prompt, make the shot in HyperFrames or from a user file, or approve one more paid attempt (`ledger.py allow video-plan.json --shot <id>`). |
| A step only the user can do | Print it as `! <command>` and wait. |
| gflow's daily image quota is used up | Say so. Stills resume tomorrow from the plan's statuses; nothing is lost. |

## gflow errors (`--json` gives `error.class`, `exit_code`, `charged`, `next_action`)

| Exit / class | Meaning | Do |
|---|---|---|
| 45 `CreditCapExceededError` | Flow's quote is above `--max-credits` (or unreadable). Charged: no. | Expected when probing prices with `--max-credits 0`. Otherwise the price changed: re-estimate and gate again. |
| 11 `ProfileLockedError` | Another gflow command holds the profile. Charged: no. | Run gflow calls one at a time; set `GFLOW_CLI_LEASE_WAIT_SECONDS=90`. |
| 11 `ConfigurationError` "no duration control" | This account/model has no length option (lane B Veo). Charged: no. | Drop `--duration` (8 s), or switch to `omni-1.2-flash`. Fix the plan. |
| 36 | Command not available on this lane. Charged: no. | Use the lane-B alternative (see `setup.md`). |
| 7 on `character create` | Flow Characters don't work on lane B. | Use a reference-image character. |
| 27 `MediaUploadRejectedError` "upload-terms confirmation" | First image upload on this Flow account: Google shows a one-time "rights to use this image" dialog that gflow will not accept for the user (it is a legal statement). Charged: no. | User step: open the project on flow.google.com, upload any image by hand and accept the dialog once. Then re-run the same command. |
| 33 from `gflow doctor` | It found something to fix, not a crash. | Read its remediation lines; warnings can be ignored. |
| `RecaptchaError` right after sign-in | Cookie/host mismatch. | Re-run `gflow auth status`; see gflow's `video-production` skill, step 2. |
| Session expired | | User step: `! gflow auth login --browser chrome`. |

**`charged` is the money signal.** `no`: nothing billed. `yes`: record it. `maybe`: gflow can't tell;
`ledger.py record` exits 10, so read the balance and run `ledger.py reconcile`. Before retrying after a
`maybe`, check the Flow project for a finished clip: it may already exist.

**Resuming after an interruption:** before any new spend, run
`gflow credits user --json > gflow/balance.json` and
`ledger.py resume video-plan.json --credits-json gflow/balance.json`. It records every `gflow/*.json`
result not yet in the ledger (a file already recorded is skipped), then reconciles whatever is left
against the balance. If the balance went *up* (a top-up, a refill, another Google account), it refuses
to guess: check which account is signed in (`gflow auth status`) and record known charges by hand.

## Assembly errors (`assemble.py`)

| Code | Fix |
|---|---|
| `PROBE_MISSING` | Run `assemble.py probe video-plan.json <shot> <file>` on that shot's trimmed or final clip. |
| `MIXED_TRANSITIONS` | Give every shot the same `transition_out` type and length. |
| `SFX_PAST_PROBE` | The cue is after the end of the trimmed shot: move `at_s` or trim less. |
| `NARRATION_FILE_MISSING` / `MUSIC_FILE_MISSING` | The plan promises narration or music but the file isn't there: make or source it, or set that source to `none`. |
| `SFX_FILE_MISSING` | Source the effect with HyperFrames `media-use` and put the path in `sfx[].file`. |
| `FOOTAGE_MISSING` / `NOT_COMPOSITED` | That shot hasn't been generated or composited yet: check `plan.py next`. |
| render `check` FAIL | Read the failing rows (`check.py` explains each). Loudness and format fail rows are usually fixed by the export preset; content rows (black or frozen frames) point at a bad shot. |

## Quality problems in generated clips

Film-strip borders, a room that changes between shots, morphing props, rushed speech, people-policy
refusals: these are gflow `video-production` territory. Load that skill's `failure-modes.md` rather
than guessing.
