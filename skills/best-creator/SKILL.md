---
name: best-creator
description: Make any kind of video with AI, of any length — ads, explainers, short films, reels/TikToks, tutorials, music videos, or the user's own footage with animation added — by orchestrating three tools. gflow-cli (Google Flow / Veo) makes real-looking people and places; HyperFrames makes animation, motion graphics, callouts, arrows, titles and captions; ffmpeg-skill cuts, composites, mixes audio, exports and verifies. Also checks that the workspace has all three tools and guides their installation, asks for a balanced or best-quality direction, plans shots with a credit estimate, asks for approval before spending Flow credits, tracks a budget, and adds sound effects and music. Use this whenever the user wants to create, produce, generate or edit a video — "make me a video about…", "turn this script into a short film", "an ad for my shop", "add animated labels and music to my clip", "AI video with Veo" — even if they never name these tools.
---

# best-creator — one skill, three video tools

You are the director. Three tools do the work, and each ships its own agent skill that knows
its commands better than this file does. Your job is to decide **what** gets made, **which tool**
makes each piece, **when the user must approve**, and **how the pieces fit together**, spending the
user's Flow credits only the way they chose (balanced or quality, §2) and never spending HyperFrames
credits.

**The rule of thumb: footage from gflow, drawing from HyperFrames, everything done to video by ffmpeg.**

- **gflow** (skills: `gflow-cli`, `video-production`): real-looking people, places and objects. It
  is the only tool that costs money (Google Flow credits), it is slow, and it can come back wrong.
  Use it only when a shot needs real-looking footage.
- **HyperFrames** (skills: `hyperframes`, `media-use`): anything that can be drawn — animation,
  diagrams, charts, titles, lower-thirds, arrows, highlights, styled captions — plus sourcing sound
  effects and music files. **Always free, in both directions**: never use a HyperFrames / HeyGen
  feature that costs credits (generated music, images, video, avatars, paid voices).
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

**First, the direction** — ask it on its own, before anything else, whenever gflow is available (setup
exit 0) and the video may need real-looking footage. Skip the question only when the user already said
which they want ("cheapest", "save credits" → balanced; "best quality", "the best model" → quality). In
Claude Code use `AskUserQuestion`; elsewhere one short message. Show the price of an 8 s clip for each:

| Direction | Flow footage | Stills | 8 s clip |
|---|---|---|---|
| **Balanced** (cân bằng) | `veo-lite`, trimmed; `omni-1.2-flash` 720p when a shot needs a set length or references | `nano2` | ~10 credits |
| **Quality** (chất lượng) | the newest, best-rated model: `omni-1.2-flash` at each shot's exact length, references for consistent faces, **upscaled by Flow to 1080p** for free (never delivered at 720p) | `nano-pro` | ~24 credits (~3 per second) |

Record the answer as `project.mode` (`balanced` | `quality`). Resuming a plan that was approved before
this field existed: it is `balanced` — set it without asking. The direction changes **which models**
are used, nothing else: approval before spending, the budget gate, the credit ceiling, the 2-attempt
limit and "drawable goes to HyperFrames" hold in both. HyperFrames stays at 0 credits in both.

Then find out, from the request or by asking (only what is missing, one short message, with your
proposed defaults so the user can just say "ok"):

- what the video is and who watches it (sets platform → aspect and loudness: YouTube 16:9,
  Reels/TikTok/Shorts 9:16)
- rough length
- what they already have: footage, photos, logo, voice recording, music
- narration? captions (styled → HyperFrames, plain → ffmpeg)? music (theirs, free catalog, none).
  Never AI-generated music, even if asked: it costs HyperFrames credits. Say so and offer the free
  catalog or their own track.
- **a Flow credit ceiling** for this video, if any gflow footage is planned

## 3. Plan → ✋ approval 1

Write `video-plan.json` (schema and four complete examples: `references/plan-format.md`), with
`project.mode` set to the chosen direction. Every shot lists its layers, and every layer names the tool
that owns it. Pick each gflow layer's model by the direction (§4, "Choosing the model"). Then:

```bash
python3 S/plan.py validate video-plan.json     # fix every ERROR; consider every WARNING (quality: NOT_BEST_MODEL)
python3 S/plan.py estimate video-plan.json     # per shot, total, worst case (2 tries each)
```

For a firmer number on the first gflow shot, get Flow's live price without spending: run the gflow
command you will use with `--max-credits 0`; it is refused before submit and `error.quoted` holds the
price.

Show the user a compact shot table (id, length, what's on screen, which tool), the estimate, the worst
case, the direction, and the music/narration/captions choices. **Nothing paid happens before they
approve.** On approval, start the ledger. Do this for every video, even one with no gflow, because it
also writes the HyperFrames credit limit (always 0):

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
| `stills` | For each listed gflow shot, make a key still with `gflow image t2i ... --model <nano2 \| nano-pro for quality> --aspect <a> --json --out stills/` (free; daily quota per model — if `nano-pro`'s runs out, say so and offer `nano2`). Put the path in `outputs.still`, set status `still_generated`. |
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
- **Quality mode: 1080p, never 720p.** Every Flow model renders 1280×720, so right after a clip
  passes its check, upscale it with Flow (the `media_id` is in `gflow/<id>.json`):
  ```bash
  gflow video upscale <media_id> --scale 1080p --project <flow project id> --out footage/1080/
  # → footage/1080/videos/<date>/<media_id>_1080p.mp4  (1920×1080, sound kept, 0 credits)
  ```
  Point `outputs.footage` at that file. The 1080p upscale is free (measured on `omni-1.2-flash`,
  2026-11-29: balance unchanged) and sharpens detail, not just size; 4K would cost credits — never
  use it without asking. Upscale the **first** clip before generating any other shot: if it fails (exit 22 — Flow offers no
  1080p for that model; exit 36 — not available on this account) stop and tell the user before more
  credits go to clips that would end at 720p. Never fall back to 720p or to an ffmpeg resize on your
  own. `assemble.py composite` measures each generated clip and refuses anything under 1080p
  (`QUALITY_BELOW_1080`), and so do `build` and `render`; `plan.py validate` requires a
  1920x1080 / 1080x1920 project.
- Make one Flow project per video (`gflow project create --name "<title>" --json`) and reuse its id.
- Choosing the model, by `project.mode` (prices from live quotes, November 2026; re-quote when it
  matters). Always pass `--resolution 720p` to Omni models: Flow's default is 360p, draft quality.
  - **balanced** — the cheapest good footage:
    - `veo-lite`: a flat ~10 credits per clip (8 s at Flow's default length): generate 8 s and trim.
      On lane B it cannot make any other length.
    - `omni-1.2-flash` at 720p (~3 credits/s): when a shot needs a set length (3–15 s, ≤10 s with an
      end frame) or up to 7 reference images.
  - **quality** — the newest, best-rated model that can make the shot and is not retired, in the
    order of `modes.quality.video_rank` in `scripts/tool_facts.json` (`plan.py validate` warns
    `NOT_BEST_MODEL` otherwise). Today that is `omni-1.2-flash` at 720p for every shot it can make
    (3–15 s, ≤10 s with an end frame, up to 7 references): generate each shot at the length it needs
    plus ~0.5 s of handles, and give recurring people a reference image so faces stay the same.
    Not `veo-quality`: 100 credits a clip, no references, no length choice on lane B, and Flow retires
    it on 2026-12-05. When Flow adds a better model, quote it and put it first in `video_rank`.
    Do not swap down to a cheaper model on your own to save credits; if the budget is short, the gate
    asks the user, and "use a cheaper model for some shots" is one of the options you may offer.

**When the gate says ask (exit 10)**, show its message as is: it already offers to raise the budget,
simplify shots or switch shots to animation (in quality mode, add: a cheaper model for some shots). Then: raise → `ledger.py raise video-plan.json --budget
flow --to N`; "carry on within budget" → `ledger.py ack video-plan.json --budget flow`; simplify or
switch → edit the plan, re-validate, re-estimate. Never generate past the limit without a yes.

## 5. Post-production — exact seam rules in `references/handoffs.md`

The order matters because overlays and sound effects are timed against the *final* clip lengths:

1. **Music first** (if any). Source it: user file → HyperFrames `media-use` HeyGen catalog (free).
   Never generated. If the user wants cuts on the beat:
   `python3 <ffmpeg-skill>/scripts/scenes.py music.wav --beats --json > beats.json` then
   `python3 S/assemble.py snap video-plan.json --beats beats.json`.
2. **Trim** each shot with ffmpeg-skill (`cut.py`, `fit.py`) to its `trim` / `target_duration_s` →
   `outputs.trimmed`, then measure it: `python3 S/assemble.py probe video-plan.json <shot> <file>`.
3. **Overlays**: one HyperFrames composition per overlay layer (e.g. `hf/<shot>_ov1/`), sized and
   timed to that probe (width × height, project fps, probed duration), root background transparent,
   rendered with `--format mov`. Right after creating each HyperFrames project folder, run
   `python3 S/ledger.py hf-limit video-plan.json --dir <that folder>` (limit 0): HyperFrames reads
   its credit limit from its own project folder, and 0 makes every paid call refuse. Paths →
   `outputs.overlays`.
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
layer, the ffmpeg assembly. Tell every HyperFrames helper: "free sources and local tools only — never
`media-use generate`, avatars, paid HeyGen voices or `heygen` CLI recipes, whatever the media-use skill
says about planning for the best result; `.hyperframes/credit-limit.json` is 0 and in force". Tell every
gflow helper the direction and the exact model, resolution and `--max-credits` for each shot. Helpers return file paths. You update the plan and run the gates. In agents without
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
