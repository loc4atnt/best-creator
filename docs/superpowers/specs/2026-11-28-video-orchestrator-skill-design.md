# Video orchestrator skill — design

Date: 2026-11-28
Status: approved by user 2026-11-28
Working name: `best-creator` (*builder's call, see §11*)

## 1. Intent

A single agent skill that lets a user make **any kind of video, of any length**, by talking to one skill. Underneath, it orchestrates three existing open-source tools:

| Tool | Repo | Role in this skill |
|---|---|---|
| gflow-cli | github.com/ffroliva/gflow-cli | Real-looking footage: people, places, objects (Google Flow: Veo 3.1 / Omni video, Nano Banana / Imagen stills) |
| HyperFrames | github.com/heygen-com/hyperframes | Everything drawn: animation, motion graphics, markers, arrows, callouts, titles, captions, charts — rendered from HTML |
| ffmpeg-skill | github.com/kajisho5/ffmpeg-skill | Everything done *to* video: cut, scale, reframe, composite layers, join, audio mix, loudness, export, verification |

The skill does two jobs:

1. **Setup.** Check that the workspace has all three tools (and what they need), and guide the agent to install what is missing. Steps only a human can do are handed to the user as short instructions.
2. **Production.** Guide the agent from an idea to a finished, verified video file, using each tool for what it does best and spending paid credits carefully.

Why: the user wants one entry point that hides the three-tool complexity, and wants the tools used *efficiently* — the right tool per layer, minimal paid regeneration, no re-teaching of things each tool already teaches.

The skill will be **shared publicly** (GitHub / skills marketplaces), so it must work for other people on other machines and agents.

## 2. Goals, non-goals, anti-goals

**Goals**
- Any genre (ad, explainer, short film, tutorial, social short, music video, edit of the user's own footage…) and any length, without per-genre hard-coded recipes.
- One plan file that breaks the video into shots → layers → owning tool.
- Two user approval points (plus one quick still-approval per extra chapter on long videos), then autonomous production within an approved credit budget (see §5).
- Cross-platform setup: macOS, Windows, Linux; Claude Code, Codex, Cursor (other `SKILL.md`-reading agents best-effort).
- Works in degraded mode when gflow is unavailable (no Flow access / region / no account): HyperFrames + ffmpeg + user files.
- The user's own footage, photos, logos, voice recordings and music are first-class sources for any layer.
- Full sound design: natural scene sound, designed sound effects timed to on-screen events, background music, narration, and a proper mix.

**Non-goals**
- Re-documenting the three tools' commands. Each ships its own agent skill; ours defers to them.
- Wrapping the tools behind our own CLI (rejected, see §4).
- Paid AI music by default. Generated music is used only when the user asks for it (see §5.5).
- Hosting, uploading or publishing the finished video to platforms.
- Supporting other generation engines (Runway, Kling, HeyGen avatars…) in v1.

**Anti-goals** (failure even if it "works")
- Spending Flow credits the user did not approve, or crossing the budget without a yes.
- Silently picking a different tool for the same job from run to run (e.g. captions sometimes by gflow, sometimes by ffmpeg, sometimes by HyperFrames).
- Attempting human-only steps itself (Google sign-in, enabling plugins, `/plugin` commands, admin passwords).
- Reporting "done" without measuring the output file and looking at frames.
- Delivering a video that uses attribution-required sound (e.g. CC BY) without a credits file.
- A skill so large that loading it plus the three tool skills overflows the agent's context.

## 3. Constraints (verified from the repos on 2026-11-28)

- **Only gflow video spends money** (Flow credits). gflow images spend no credits but count against a daily image quota. `scene create` stitching is free. gflow offers `--max-credits` per call, `--dry-run` on multi-clip commands, `gflow credits user` for the balance, and `gflow mcp run --no-spend`.
- **gflow drives the user's real signed-in Google account in Chrome.** Sign-in (`gflow auth login --browser chrome`) is interactive. Its Claude Code plugin ships disabled. Google's terms apply; gflow has DISCLAIMER.md and docs/ACCOUNT_SAFETY.md that the user must be shown once.
- **gflow host lanes:** some accounts are served `flow.google.com` (lane B) where many commands exit 36. gflow's own `video-production` skill documents the check; ours must run it before planning and plan only with commands available on that lane.
- **Veo always generates audio.** There is no silent mode; unwanted audio is stripped at assembly.
- gflow clip durations: 4/6/8 s (Veo), up to 10 s (omni-flash), 3–15 s (omni-1.2-flash, ≤10 s with an end frame). One face-bearing reference per generation.
- **HyperFrames** needs Node 22+ and FFmpeg. It renders MP4, and **transparent** WebM (VP9 alpha) or MOV (ProRes 4444). Skills install: `npx hyperframes skills update` installs only the core set (preferred); non-interactive `npx skills add` installs all 9.
- **HyperFrames `media-use` skill** sources media into the project's `assets/` with a ledger record: ~20 bundled sound effects (whoosh, pop, click, riser, impact, chime, typing…); Openverse effects (free, CC BY — credit required); HeyGen catalog of effects and 10k+ music tracks (free HeyGen sign-in via `npx hyperframes auth login`, human-only step); generated music (costs HyperFrames credits; honours `.hyperframes/credit-limit.json`); local MusicGen; local Kokoro TTS (`npx hyperframes tts`). It can also mix placed audio — **not used here** (ffmpeg owns the mix).
- **ffmpeg-skill** needs FFmpeg 6.1+ with libass/freetype/libx264 etc. (some Homebrew bottles lack libass), Python 3.10+ (stdlib only). It has `doctor`, a machine-readable `contract --json`, `overlay.py --keep-alpha`, `join.py`, `render.py` (whole edit from a declarative `project.json`), `check.py`, `look.py` (frames for the agent to inspect), and a local review page. Audio: `audio.py` music bed with sidechain ducking, a never-ducked effects bed (`--effects`), fades, voice clean-up; `scenes.py --beats` + `cut.py --snap beats` / render `snap` block for beat-synced cuts.
- **gflow** needs Python 3.11+, `uv`, Playwright Chromium, Google Chrome, a display for first sign-in.
- All three ship new versions very frequently. Pin and test against minimum versions; never rely on unstable internals.
- Prior art for the HyperFrames→ffmpeg handoff: `kajisho5/remotion-ffmpeg-skill` (graphics take length/fps/size from `probe.py`, verified with `check.py`/`look.py`, composited with `overlay.py`). Follow the same pattern.

## 4. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | **Pure guide** — SKILL.md + references; only bundled code is the setup check | Smallest and most update-proof, but leaves credit math, overlay timing and final assembly to agent judgment — exactly where agents drift and waste money |
| B | **All-in-one wrapper** — our scripts drive all three tools from a plan | Deterministic, but re-implements ~70 gflow commands, 42 ffmpeg tools and HyperFrames' render; breaks with each upstream release; discards each tool's own QA guidance |
| **C** | **Guide + scripts at the seams** — A plus a few small scripts only where mistakes are costly or repetitive | **Chosen.** Deterministic where money and timing matter, flexible where judgment matters, low maintenance. Cost: four scripts to keep tested; `assemble.py` is coupled to ffmpeg-skill's `project.json` |

The user picked **C**.

## 5. Decisions made with the user

1. **Any genre, any length.** No genre recipes; the plan file adapts.
2. **Tool ownership rule** (fixed, see §7). Use gflow only when a shot needs real-looking people/places; anything drawable goes to HyperFrames; all manipulation goes to ffmpeg.
3. **Approval mode A:** user approves (1) the plan + credit estimate and (2) the key stills; then the agent runs autonomously within budget.
   **Stills are approved chapter by chapter:** approval 2 covers chapter 1's stills; at the start of each later chapter the agent pauses once to show that chapter's stills, while earlier chapters keep generating. A one-chapter video therefore has exactly two approvals. This keeps work within gflow's daily image quota and gets footage on day one.
4. **Budget warnings:** the agent tracks spend in a ledger. At ≥80% of budget, or when the next batch would cross it, it pauses and asks the user to raise the budget, simplify shots, or switch shots to animation. It never crosses the limit without a yes.
5. **Audio and sound design:**
   - *Natural scene sound / dialogue:* from gflow clips (Veo always generates audio; the prompt can ask for specific sounds). Kept, lowered or stripped per shot.
   - *Designed sound effects:* sourced by HyperFrames `media-use` — bundled set first (Pixabay Content License: free for commercial use, no attribution required — verified in its CREDITS.md), then Openverse (CC BY, credit required), HeyGen catalog when signed in. Each effect is placed at a time tied to an on-screen event in the plan (e.g. the moment a label appears).
   - *Background music:* priority order — user's file → HeyGen catalog (free sign-in) → none. **Generated music (HyperFrames credits) only when the user explicitly asks;** it then gets its own credit cap tracked in the ledger, separate from the Flow budget. Local MusicGen only on request.
   - *Narration:* user's recording, gflow `audio narrate` (Edge/Gemini voices, optional `gflow-cli[tts]` extra) or HyperFrames' local Kokoro TTS.
   - *Mix:* ffmpeg-skill only — music ducked under speech, effects on a never-ducked bed, fades, platform loudness, Veo room tone stripped where a shot should be quiet. HyperFrames sources files but never does the mix.
   - *Beat sync (optional, when there is music):* shot changes snap to measured beats.
   - *Attribution:* any sound needing credit is written to a `CREDITS.txt` delivered with the video.
   *(user chose: free sources by default, generated music only on request)*
6. **Shared publicly:** cross-platform, multi-agent setup check.
7. **User's own files** are a normal source for any layer.
8. **Approach C** (above).

## 6. Workflow

```
1. Setup check            → fix what's missing; user does human-only steps; re-check
2. Intake                 → idea, length, aspect, audience/platform, sources the user has, credit ceiling
3. Plan + credit estimate → ✋ APPROVAL 1
4. Key stills, chapter 1  → ✋ APPROVAL 2   (skipped if the plan has no gflow layers)
5. Autonomous production:
     a. gflow footage: image→video from approved stills, batch by batch, ledger-gated;
        at each new chapter: generate its stills → ✋ chapter stills approval → its footage
        (earlier chapters' footage/overlays/edits continue meanwhile)
     b. per-clip quality gate (gflow video-production's clip QA); at most 2 paid attempts per shot (first try + 1 retry) *(my call)*
     c. music first (if any): source it (user file → HeyGen catalog; generated only if asked); if beat snap is on, measure beats now
     d. trim/fit footage with ffmpeg (cut points snapped to beats if chosen); probe final per-shot timing
     e. HyperFrames overlay layers rendered to the probed duration/fps/size, transparent
     f. sound: source effects via HyperFrames media-use (free sources); narration
     g. ffmpeg: composite layers per shot, join, audio mix, loudness, export
     h. verify: ffmpeg-skill check.py + look.py frames inspected by the agent; listen-check points named
6. Deliver                → final file + CREDITS.txt (if any) + review page + summary (credits spent, files)
```

**Stop conditions in step 5** (the agent pauses and asks): budget threshold (§5.4); a shot fails its quality gate on both of its 2 paid attempts (offer: reword, switch shot to HyperFrames/user file, or approve more credits); a human-only step is required (e.g. gflow session expired).

**Revisions after delivery:** the user can ask for changes in plain words; the agent edits the plan, and only the affected shots/layers are regenerated (paid gflow re-generation needs a ledger check like any other spend). ffmpeg-skill's review page produces instructions the user can paste back.

**Long videos:** the plan groups shots into chapters; stills and generation run chapter by chapter (stills batch → approval → video batches), each batch ledger-gated. If the daily image quota runs out mid-chapter, the agent says so and resumes the next day from the plan's shot statuses. Character consistency uses gflow Characters (`@Name`) and gflow `video-production`'s consistency guidance.

## 7. Tool ownership (the routing table the skill enforces)

| Job | Owner | Notes |
|---|---|---|
| Real-looking people, places, objects, live action | gflow | stills first (free), then i2v; r2v/Characters for consistency |
| Key stills / storyboard frames | gflow images | free, daily-quota limited; `nano2` for bulk per gflow guidance |
| Animation, motion graphics, illustrations, diagrams, charts | HyperFrames | full-frame MP4 when the shot is purely graphic |
| Markers, arrows, circles, highlights, callouts, labels drawn over footage | HyperFrames | **transparent layer**, composited by ffmpeg |
| Titles, lower-thirds, end cards | HyperFrames | ffmpeg `graphics.py` only as fallback when HyperFrames unavailable |
| Captions / subtitles | HyperFrames for styled/animated captions; ffmpeg `caption.py` for plain burned or sidecar captions | the plan states which per project — never gflow `video captions`. Caption timing from speech: ffmpeg-skill `caption.py --transcribe` (optional local speech engine) or the narration script |
| Cut, trim, speed, reframe, scale, crop, colour, stabilise | ffmpeg-skill | |
| Compositing layers | ffmpeg-skill (`overlay.py --keep-alpha`) | |
| Joining shots, transitions | ffmpeg-skill (`join.py` / `render.py`) | not gflow `scene create`/`video assemble` (keeps one assembly path); exception: gflow `video extend`/`chain` for a single continuous generated shot |
| Audio mix, ducking, effects bed, loudness, export, delivery checks | ffmpeg-skill | never HyperFrames' own mixer |
| Narration TTS | user recording, gflow `audio narrate`, or HyperFrames local TTS | |
| Natural scene sound | gflow (in the clip) | ffmpeg keeps/lowers/strips per shot |
| Sound effects (sourcing) | HyperFrames `media-use` | bundled/Openverse free first; HeyGen catalog if signed in |
| Background music (sourcing) | user file → HyperFrames `media-use` HeyGen catalog → none | generated only on explicit request, own cap |
| Beat detection / beat-snapped cuts | ffmpeg-skill | |
| Verification | ffmpeg-skill `check.py` + `look.py` + agent's own eyes | |

Rule of thumb in the skill: **footage from gflow, drawing from HyperFrames, everything done to video by ffmpeg.**

## 8. The plan file

A single machine-readable file per project (e.g. `video-plan.json` or YAML; *format is builder's call, must be validatable by `plan.py`*). Sketch:

```yaml
project: { title, aspect: "16:9", fps: 30, resolution: 1920x1080, platform: youtube, target_length_s: 45 }
budget: { credits: 500, warn_at: 0.8, hyperframes_credits: 0 }   # >0 only if user asked for generated music
audio:
  narration: { source: user|gflow-tts|hyperframes-tts|none, script: ... }
  music: { source: user|heygen-catalog|generated|none, file: ..., mood: ..., beat_snap: true }
  captions: hyperframes|ffmpeg|none
characters: [ { name: Chef, source: gflow-character|reference-image, ref: ... } ]
chapters:
  - id: ch1
    shots:
      - id: s03
        duration_s: 6
        description: "Chef plates the dish"
        layers:
          - { kind: footage, tool: gflow, mode: i2v, still: stills/s03.png, model: ..., character: Chef }
          - { kind: overlay, tool: hyperframes, transparent: true, brief: "arrow + label 'hand-made pasta'" }
          - { kind: edit, tool: ffmpeg, ops: [trim 0.4-5.6], transition_out: crossfade 0.5 }
        sound:
          scene: keep-low          # keep | keep-low | strip
          sfx: [ { name: pop, at_s: 1.2, cue: "label appears", source: bundled } ]
        status: planned|still_generated|still_approved|generated|qa_passed|composited
```

The `status` per shot lets the agent resume after interruption and limits re-work on revisions.

## 9. Skill structure

```
best-creator/
├── SKILL.md                 # workflow, ownership rule, approval + budget rules; short (target < 400 lines)
├── references/
│   ├── setup.md             # per-OS / per-agent install recipes, human-only steps, degraded mode
│   ├── plan-format.md       # plan schema + examples (ad, explainer, short film, own-footage edit)
│   ├── routing.md           # §7 table with edge cases
│   ├── handoffs.md          # exact seam contracts (§10)
│   ├── audio.md             # §5.5 sound design: sources, priority, sfx timing, ducking/loudness, beat sync, attribution
│   └── failures.md          # stop conditions, retry policy, common errors per tool
└── scripts/
    ├── check_env.py         # setup check (stdlib only)
    ├── plan.py              # validate plan, estimate credits, list next batch
    ├── ledger.py            # record spend, compute threshold, decide pause/continue
    └── assemble.py          # plan + finished layers → ffmpeg-skill project.json (+ per-shot composite steps)
```

### Scripts

- **`check_env.py`** — stdlib Python, prints a human-readable report and `--json`. Checks per tool at three levels: runtime present (+ min version), the tool's own agent skill installed for the detected agent, and ready (gflow `doctor` + `auth status` + host-lane check; ffmpeg-skill `doctor`; HyperFrames test render of a 1 s blank composition). For each failure prints the exact fix for this OS + agent, and marks it `agent can run` or `ask the user`. Optional extra: free HeyGen sign-in for HyperFrames' music catalog and more effects (`npx hyperframes auth status`; if not signed in, offer once and hand the user `! npx hyperframes auth login`). Bootstrap: SKILL.md tells the agent, if Python is missing, to install `uv` (which provides Python) and run the script via `uv run`.
- **`plan.py`** — validates the plan against the schema and the routing rules (e.g. flags a gflow layer that only draws a diagram; flags a duration the chosen gflow model cannot do; flags two face-bearing references in one shot). Estimates credits per shot and total, and prints the next batch.
- **`ledger.py`** — append-only spend log in the project folder (estimated vs actual per shot, from gflow's JSON output/`charged` field and `gflow credits`). Tracks two budgets: Flow credits always, HyperFrames credits only when generated music was requested. **`.hyperframes/credit-limit.json` is always written** — the approved music cap, or `0` when generated music was not requested — so HyperFrames itself refuses paid calls; and the conductor tells every HyperFrames helper explicitly "free sources only, do not call `media-use generate`" (HyperFrames' own media-use skill otherwise prefers the best result regardless of cost). Failed gflow calls are recorded too: gflow reports a `charged` field on errors, and a charged failure counts against the budget. Command `ledger.py gate --next-batch N` returns continue / ask-user (≥ warn_at or would cross) / stop, with the message text to show.
- **`assemble.py`** — turns the plan + finished files into ffmpeg-skill inputs: per-shot composite steps (`overlay.py --keep-alpha` of HyperFrames layers onto footage) and a `project.json` for `render.py` (clips, transitions, beat snap if chosen, captions if ffmpeg owns them, narration/music with ducking, sound-effects bed placed at absolute times computed from each shot's start + `at_s`, per-shot scene-sound levels, loudness, export preset, check) and writes `CREDITS.txt` from the attribution records. Runs `render.py --dry-run` first.

### Context management

SKILL.md stays short; references load on demand. In Claude Code, the conductor dispatches **one helper subagent per tool-heavy step** (gflow generation batch, HyperFrames layer, ffmpeg assembly), each loading only that tool's own skill and receiving the relevant plan slice. In agents without subagents, the conductor does the work inline, loading one tool skill at a time.

## 10. Seam contracts (handoffs)

1. **Footage → timing:** after gflow generation and ffmpeg trim/fit, run ffmpeg-skill `probe.py` on the final per-shot clip; its duration, fps and frame size are the source of truth for every overlay on that shot (not the plan's planned duration).
2. **HyperFrames overlay:** composition size = probed frame size, fps = project fps, duration = probed duration; render transparent (*ProRes 4444 MOV vs VP9 WebM: builder's call, pick whichever composites reliably with `overlay.py --keep-alpha`; verify alpha per HyperFrames' docs, not by `pix_fmt`*). Background left unpainted.
3. **Composite:** `overlay.py --keep-alpha` onto the footage; `look.py` frame check at the overlay's key moments.
4. **Assembly:** `render.py` with the generated `project.json`; then `check.py --platform <target> --content`; then the review page.
5. **Purely graphic shots:** HyperFrames renders full-frame opaque MP4 at project size/fps; treated as footage from step 3 on.
6. **Audio:** per-shot scene sound applied as planned (keep / keep-low / strip); sound effects placed at absolute timeline times = final shot start (after trims and transitions) + `at_s`, so they stay synced to the overlay event they cue; dialogue and narration on the speech bus; music ducked under speech; effects on the never-ducked bed; platform loudness at export. If beat snap is on, beats are measured on the final music file before cut points are fixed, and overlay/sfx times are recomputed after snapping.

## 11. Left to the builder

- Skill name (working name `best-creator`) and exact trigger description (optimise with skill-creator's description tooling).
- Plan file format (JSON vs YAML) and exact schema field names.
- Credit cost source for estimates: prefer gflow's own quote (`--dry-run` / `--max-credits` reads Flow's quote; `gflow models list --json`) and fall back to a maintained table; document which.
- Transparent intermediate codec (§10.2).
- Whether per-shot compositing happens in `assemble.py` steps or inside `render.py` (if its video-layer support handles timed alpha overlays well enough).
- Minimum tested versions of each tool at build time.
- **Verify first:** that `credit-limit.json` with `{"credits": 0}` is accepted and blocks all paid HyperFrames calls; if not, find the equivalent (e.g. never passing the generate path, `--provider` pinning). Note `--local-only` is *not* a fit: it also blocks the free HeyGen catalog.
- **Verify first:** how ffmpeg-skill places individual sound effects at given times. `audio.py --effects` takes an effects *bed*; per-effect start times are not documented in the README. Check `contract --json` / `render.py` schema. If unsupported, `assemble.py` pre-builds one timed effects stem (one audio file with each effect at its absolute time) and hands that to `--effects`.
- **Verify first, on the user's account (read-only):** the gflow host lane. On lane B (`flow.google.com`) `character create` exits 7 and r2v by `@Name` exits 36, so character consistency must fall back to local `--ref` reference images (r2v with local files and i2v from approved stills are supported there). The skill must handle both lanes.
- Exact per-agent install commands (Claude Code plugin vs `npx skills add` vs Codex plugin), verified against each repo at build time.

## 12. Testing

- Unit tests for the four scripts (plan validation cases, ledger thresholds incl. exactly-80% and would-cross cases, assemble output against fixtures, check_env with mocked tool outputs per OS).
- **Live account:** the user has agreed to testing against their signed-in Google Flow account (gflow is installed on the build machine). Use it to verify the host-lane check, `charged`/balance reading in `ledger.py`, and quote-based estimates in `plan.py`, and capture real gflow JSON output as test fixtures. Spend-free calls (images, `--dry-run`, `credits`, `doctor`) need no further approval; **the one small paid end-to-end run needs the user to name a credit cap right before it runs.**
- Skill evals via skill-creator: a set of prompts covering an ad with real footage + callouts, a pure motion-graphics explainer (no gflow), an edit of user footage, a long multi-chapter film plan (estimate only, `--no-spend`), a missing-tool workspace, a budget-threshold pause, a gflow-unavailable degraded run, and a sound-design case (effects timed to callouts + catalog music + beat-snapped cuts + credits file). Spend-free where possible (gflow images, `--dry-run`, `--no-spend`); at most one small paid end-to-end run, explicitly approved.
- Cross-platform: check_env tested on macOS, Windows and Linux (CI matrix).

## 13. Risks

- Upstream churn (all three release often) → minimum-version checks, defer to tools' own skills, keep scripts touching only stable surfaces (ffmpeg-skill's 12 `stable` tools where possible).
- Google account risk from gflow automation → shown once, user acknowledges; skill never enables spend tools without the user.
- Context bloat from three large tool skills → subagent-per-step, short SKILL.md.
- Credit estimate inaccuracy → ledger uses actual `charged` values; threshold rechecked before every batch.
- Music licensing → the HeyGen catalog's terms for published/commercial videos are **unverified**; the skill tells the user so and never claims a track is cleared. Openverse effects need the credits file. User-supplied music is the user's responsibility; the skill says so once.
- Character drift on lane-B accounts (no Flow Characters) → reference-image fallback, gflow `video-production` consistency guidance, and the per-clip QA gate.
