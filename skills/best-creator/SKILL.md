---
name: best-creator
description: Make any kind of video with AI, of any length — ads, explainers, short films, reels/TikToks, tutorials, music videos, or the user's own footage with animation added — by orchestrating three tools. gflow-cli (Google Flow / Veo) makes real-looking people and places; HyperFrames makes animation, motion graphics, callouts, arrows, titles and captions; ffmpeg-skill cuts, composites, mixes audio, exports and verifies. Also checks that the workspace has all three tools and guides their installation, plans shots with a credit estimate, asks for approval before spending Flow credits, tracks a budget, and adds sound effects and music. Use this whenever the user wants to create, produce, generate or edit a video — "make me a video about…", "turn this script into a short film", "an ad for my shop", "add animated labels and music to my clip", "AI video with Veo" — even if they never name these tools.
---

# best-creator — one skill, three video tools

You are the director. Three tools do the work, and each ships its own agent skill that knows
its commands better than this file does. Your job is to decide **what** gets made, **which tool**
makes each piece, **when the user must approve**, and **how the pieces fit together** without
wasting the user's paid credits.

**The rule of thumb: footage from gflow, drawing from HyperFrames, everything done to video by ffmpeg.**

- **gflow** (skills: `gflow-cli`, `video-production`): real-looking people, places and objects. It
  is the only tool that costs money (Google Flow credits), it is slow, and it can come back wrong.
  Use it only when a shot needs real-looking footage.
- **HyperFrames** (skills: `hyperframes`, `media-use`): anything that can be drawn — animation,
  diagrams, charts, titles, lower-thirds, arrows, highlights, styled captions — plus sourcing sound
  effects and music files. Local and free.
- **ffmpeg-skill** (skill: `ffmpeg-skill`): cut, trim, reframe, composite layers, join, mix audio,
  loudness, export and verification. Local and free.

The full ownership table and edge cases are in `references/routing.md`. Read it the first time you
plan a video.

Scripts live next to this file in `scripts/`. Below, `S` means that directory: run them as
`python3 S/<script>.py`. All of them take the plan file `video-plan.json` in the project folder,
and keep their state next to it.

## 1. Setup check — always first

```bash
python3 S/check_env.py --project <project-dir>
```

Exit code **0** = everything ready. **3** = ready without gflow (no generated real-looking footage;
HyperFrames, ffmpeg and the user's own files still work). **4** = blocked.

- Run every command under "The agent can run" yourself, then re-run the check.
- Hand every line under "Ask the user to run" to the user exactly as printed (`! <command>` runs it
  in their prompt). Never attempt these yourself: they need the user's Google sign-in, a browser
  window, `/plugin` commands or an admin password. Wait until they say it's done, then re-check.
- **gflow account safety (once per project).** gflow drives the user's own signed-in Google account
  in a real Chrome window, so Google's terms apply. Before the first gflow use, tell the user that in
  two sentences, link `https://github.com/ffroliva/gflow-cli/blob/main/DISCLAIMER.md` and
  `docs/ACCOUNT_SAFETY.md`, and ask whether they accept. Only after a yes, create the empty file
  `<project>/.best-creator/gflow-safety-ack`.
- The optional HeyGen sign-in (free music catalog, more sound effects) is offered once, never pushed.
- If Python itself is missing: install `uv` (macOS `brew install uv`; Windows
  `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`; Linux
  `curl -LsSf https://astral.sh/uv/install.sh | sh`), then run `uv run --python 3.12 python S/check_env.py ...`.

The check also records the gflow **lane** (`A` or `B`) in `.best-creator/env.json`. Lane B accounts
(served from flow.google.com) cannot use Flow Characters, multi-segment `video extend`, or a chosen
length on Veo models; `plan.py` enforces this. Details: `references/setup.md`.

## 2. Intake

Find out, from the request or by asking (only what is missing, one short message, with your proposed
defaults so the user can just say "ok"):

- what the video is and who watches it (sets platform → aspect and loudness: YouTube 16:9,
  Reels/TikTok/Shorts 9:16)
- rough length
- what they already have: footage, photos, logo, voice recording, music
- narration? captions (styled → HyperFrames, plain → ffmpeg)? music (theirs, free catalog, none;
  AI-generated music only if they ask — it costs HyperFrames credits)
- **a Flow credit ceiling** for this video, if any gflow footage is planned

## 3. Plan → ✋ approval 1

Write `video-plan.json` (schema and four complete examples: `references/plan-format.md`). Every shot
lists its layers, and every layer names the tool that owns it. Then:

```bash
python3 S/plan.py validate video-plan.json     # fix every ERROR; consider every WARNING
python3 S/plan.py estimate video-plan.json     # per shot, total, worst case (2 tries each)
```

For a firmer number on the first gflow shot, get Flow's live price without spending: run the gflow
command you will use with `--max-credits 0`; it is refused before submit and `error.quoted` holds the
price.

Show the user a compact shot table (id, length, what's on screen, which tool), the estimate, the worst
case, and the music/narration/captions choices. **Nothing paid happens before they approve.** On
approval, start the ledger. Do this for every video, even one with no gflow, because it also writes
the HyperFrames credit limit:

```bash
gflow credits user --json > gflow/balance_start.json      # skip when the plan has no gflow layers
python3 S/ledger.py init video-plan.json --credits-json gflow/balance_start.json   # no-gflow plan: just init
```

## 4. Produce — driven by `plan.py next`

Loop on `python3 S/plan.py next video-plan.json` until it says `done`. It returns one action for the
current chapter (and possibly `stills` for the next chapter so stills for chapter 2 can be made while
chapter 1's video renders):

| Action | What to do |
|---|---|
| `stills` | For each listed gflow shot, make a key still with `gflow image t2i ... --aspect <a> --json --out stills/` (free; daily quota). Put the path in `outputs.still`, set status `still_generated`. |
| `approve_stills` | ✋ Show the user those stills (approval 2 for chapter 1; one quick look per later chapter). Redo any they reject (still free). Approved → `still_approved`. |
| `qa` | A generated clip waits for its quality check (below). Pass → `qa_passed`; fail → back to `still_approved` for one retry. |
| `video` | Gate, then generate (below). |
| `produce` | Non-gflow footage: a full-frame HyperFrames render, or the user's file. Set `outputs.footage`, look at a frame, then `qa_passed`. |

Set statuses with `python3 S/plan.py status video-plan.json <shot> <status>`.

**Generating gflow video, one shot at a time** (gflow holds a profile lock: never run two gflow
commands at once; set `GFLOW_CLI_LEASE_WAIT_SECONDS=90`):

```bash
python3 S/ledger.py gate video-plan.json --budget flow --next-cost <shot cost> --shots <id> --remaining <estimate.remaining>
# exit 0 → go · 10 → ask the user with the printed message · 20 → stop
gflow video i2v --initial-frame <still> "<motion prompt>" --model <model> [--duration N] \
  --aspect <16:9|9:16> --max-credits <shot cost> --project <id> --out-file footage/<id>.mp4 --json > gflow/<id>.json
python3 S/ledger.py record video-plan.json --budget flow --shot <id> --gflow-json gflow/<id>.json
```

- Record **every** result, failures included: a failed call can still be billed (`charged`).
  Recording the same file twice is harmless. If `record` exits 10 (gflow cannot tell whether it
  charged), run `gflow credits user --json > gflow/balance.json` and
  `ledger.py reconcile video-plan.json --credits-json gflow/balance.json`.
- **Resuming after an interruption**, before any new spend:
  `ledger.py resume video-plan.json --credits-json gflow/balance.json` records every `gflow/*.json`
  not yet in the ledger, then reconciles the rest against the real balance.
- On success put the clip path in `outputs.footage` and set status `generated`.
- Then check the clip with gflow `video-production`'s quality gate (its `clip_qa.py`) and look at
  frames across the whole clip, not just the first. Pass → `qa_passed`. Fail → status back to
  `still_approved` and one retry with a better prompt. The gate stops you at 2 paid attempts per
  shot; if the user approves another, run `ledger.py allow video-plan.json --shot <id>`.
- Make one Flow project per video (`gflow project create --name "<title>" --json`) and reuse its id.
- Choosing the model (prices measured with live quotes; re-quote when it matters):
  - `veo-lite`: a flat ~10 credits per clip (8 s at Flow's default length). The cheapest good
    footage: generate 8 s and trim. On lane B it cannot make any other length.
  - `omni-1.2-flash`: when a shot needs a set length (3–15 s, ≤10 s with an end frame) or up to 7
    reference images. About **3 credits/s at 720p**. Always pass `--resolution 720p`: Flow's default
    is 360p (1 credit/s), which is draft quality only.

**When the gate says ask (exit 10)**, show its message as is: it already offers to raise the budget,
simplify shots or switch shots to animation. Then: raise → `ledger.py raise video-plan.json --budget
flow --to N`; "carry on within budget" → `ledger.py ack video-plan.json --budget flow`; simplify or
switch → edit the plan, re-validate, re-estimate. Never generate past the limit without a yes.

## 5. Post-production — exact seam rules in `references/handoffs.md`

The order matters because overlays and sound effects are timed against the *final* clip lengths:

1. **Music first** (if any). Source it (user file → HyperFrames `media-use` HeyGen catalog; generated
   only if the user asked, with its own cap). If the user wants cuts on the beat:
   `python3 <ffmpeg-skill>/scripts/scenes.py music.wav --beats --json > beats.json` then
   `python3 S/assemble.py snap video-plan.json --beats beats.json`.
2. **Trim** each shot with ffmpeg-skill (`cut.py`, `fit.py`) to its `trim` / `target_duration_s` →
   `outputs.trimmed`, then measure it: `python3 S/assemble.py probe video-plan.json <shot> <file>`.
3. **Overlays**: one HyperFrames composition per overlay layer (e.g. `hf/<shot>_ov1/`), sized and
   timed to that probe (width × height, project fps, probed duration), root background transparent,
   rendered with `--format mov`. Right after creating each HyperFrames project folder, run
   `python3 S/ledger.py hf-limit video-plan.json --dir <that folder>` (limit 0): HyperFrames reads
   its credit limit from its own project folder. Only the one folder that makes generated music gets
   `--music` (the user's cap). Paths → `outputs.overlays`.
4. **Sound effects** via HyperFrames `media-use`, free sources only (bundled set first). Put each
   file path into its `sound.sfx[].file`; Openverse sounds need `attribution`.
5. **Assemble**:
   ```bash
   python3 S/assemble.py composite video-plan.json   # overlays + scene-sound level per shot
   python3 S/assemble.py build video-plan.json       # render projects + dry run + CREDITS.txt
   python3 S/assemble.py render video-plan.json      # picture → narration/sfx premix → sound, loudness, export, check
   ```
6. **Verify**: ffmpeg-skill `look.py` frames at each overlay and transition, the render's `check`
   result, and the review page (`npx ffmpeg-skill review stage_b.render.json`). Name the moments the
   user should listen to (sound effects, ducking under speech).

Audio rules (scene sound levels, ducking, effects bed, narration, licensing): `references/audio.md`.

## Delegating (keeps your context small)

The three tool skills are large. In Claude Code, hand each tool-heavy step to a helper subagent that
loads **only** that tool's skill and gets just the plan slice it needs: a gflow batch, one HyperFrames
layer, the ffmpeg assembly. Tell every HyperFrames helper: "free sources only — do not call
`media-use generate`" (unless the plan's music is `generated`), and that `.hyperframes/credit-limit.json`
is in force. Helpers return file paths. You update the plan and run the gates. In agents without
subagents, do the steps yourself and load one tool skill at a time.

## Stop and ask when

- the budget gate says ask or stop
- a shot has failed its quality check on both paid attempts (offer: reword, make it with HyperFrames
  or a user file, or approve another attempt)
- a step needs the user (sign-in expired, plugin to enable, admin password)
- gflow's daily image quota runs out: say so, and resume from the plan's statuses later

Failure codes and what they mean: `references/failures.md`.

## Revisions

Edit the plan and regenerate only what changed. Paid regeneration goes through the gate like any
other spend. A trim or overlay change only needs `composite` → `render`. The review page builds
change instructions the user can paste back.

## Delivering

Give the user: the path of `final.mp4`, `CREDITS.txt` if one was written, the review page, credits
spent (`ledger.py summary video-plan.json`) against the budget, and anything you could not verify
(how the sound feels, for example). Never say a track is cleared for commercial use: say where it came
from and let the user decide.
