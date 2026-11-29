# best-creator

**One agent skill to make any video with AI.** Ads, explainers, short films, reels, tutorials, or your
own footage with animation added. best-creator directs three open-source tools so you only talk to
one skill:

| Tool | What it does in a best-creator video |
|---|---|
| [gflow-cli](https://github.com/ffroliva/gflow-cli) | Real-looking people, places and objects (Google Flow: Veo / Omni video, Nano Banana stills). Spends your Flow credits. |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | Everything drawn: animation, motion graphics, arrows, callouts, titles, captions. Also finds sound effects and music. Local, free. |
| [ffmpeg-skill](https://github.com/kajisho5/ffmpeg-skill) | Everything done *to* video: cut, reframe, composite, join, audio mix, loudness, export, delivery checks. Local, free. |

The rule it follows: **footage from gflow, drawing from HyperFrames, everything done to video by ffmpeg.**

## What it does for you

1. **Checks your setup** (`check_env.py`): finds what's missing for your OS (macOS, Windows, Linux) and
   agent (Claude Code, Codex, Cursor), installs what it safely can, and gives you the few commands only
   you can run, such as the Google sign-in.
2. **Asks your direction first**: **Balanced** (cheapest good footage — Veo Lite, ~10 credits per 8 s
   clip) or **Quality** (the newest, best-rated Google Flow model — Omni 1.2 Flash, each shot at its
   exact length, ~24 credits per 8 s, then upscaled by Flow to **1080p** (free): the skill refuses to assemble
   a Quality video from 720p clips; Nano Banana Pro stills).
3. **Plans the video** as shots → layers → the tool that owns each layer (`video-plan.json`), with a
   Flow credit estimate and a worst case.
4. **Asks before spending.** You approve the plan, then the key still frames (free). After that it
   works on its own.
5. **Guards your credits** (`ledger.py`): records every paid call (failed ones too), asks you at 80 % of
   the budget or before crossing it, stops a shot after 2 paid attempts, and reconciles against your
   real balance after an interruption.
6. **Assembles and verifies** (`assemble.py`): overlays and sound effects timed to the measured clip
   lengths, optional cuts on the music's beat, music ducked under speech, platform loudness, delivery
   check, and a `CREDITS.txt` when a sound needs attribution.

## Install

The skill lives in `skills/best-creator/`.

- **Claude Code (plugin):** `/plugin marketplace add loc4atnt/best-creator`, then `/plugin install best-creator@best-creator`
- **Any skills-compatible agent:** `npx skills add loc4atnt/best-creator`
- **By hand:** copy `skills/best-creator/` into your agent's skills folder (`~/.claude/skills`,
  `~/.agents/skills` for Codex, `~/.cursor/skills`).

Then ask for a video ("make a 30-second ad for my bakery…"). The skill runs the setup check first and
walks you through installing gflow-cli, HyperFrames and ffmpeg-skill if they are missing.

**Requirements:** Python 3.10+, Node 22+, FFmpeg 6.1+ with libass (macOS: `brew install ffmpeg-full`),
Google Chrome. For real-looking footage: a Google account with
[Flow](https://labs.google/fx/tools/flow) access in a supported region. Without one, best-creator
still makes animated videos and edits your own footage.

Tested with gflow-cli 0.107.0, ffmpeg-skill 4.24.0, HyperFrames 0.9.104 and FFmpeg 9.0 on macOS,
including one live paid run on a lane-B (flow.google.com) Flow account. All three tools release
often; if something drifts, each tool's own skill describes its current version.

## Things to know

- **Your Google account.** gflow drives your own signed-in Flow session in a real Chrome window, so
  Google's terms apply. Read gflow's [DISCLAIMER](https://github.com/ffroliva/gflow-cli/blob/main/DISCLAIMER.md)
  and [ACCOUNT_SAFETY](https://github.com/ffroliva/gflow-cli/blob/main/docs/ACCOUNT_SAFETY.md). The skill
  asks you to accept them once per project.
- **First image upload on a Flow account** stops once for a "rights to use this image" dialog. You
  accept it yourself on flow.google.com; the skill never does.
- **Costs** (measured with Flow's own quotes, November 2026): Veo Lite ~10 credits per 8 s clip;
  Veo Fast ~20; Veo Quality ~100; Omni 1.2 Flash ~3 credits/s at 720p (1 credit/s at 360p, draft
  quality). Flow retires Veo Quality, Veo Fast and Omni Flash on 2026-12-05, so the Quality direction
  does not use them. Prices can change; the
  skill re-quotes without spending when it matters.
- **Music and sound licensing.** Bundled sound effects are free for commercial use. Openverse sounds
  need credit (written to `CREDITS.txt`). HeyGen catalog terms for published videos are not verified
  by this project. Music you supply is your responsibility.
- **HyperFrames never spends credits**, in either direction: no AI-generated music, images, video,
  avatars or paid voices. Every HyperFrames folder gets a credit limit of 0.
- **One transition type per video** (all crossfades or all cuts), because ffmpeg-skill's renderer takes
  one transition for the whole edit.

## Development

```bash
uv run --with pytest pytest            # or: python -m pip install pytest && pytest
```
Scripts are standard-library Python, so the skill installs with nothing extra. Design and plan:
`docs/superpowers/specs/`, `docs/superpowers/plans/`; verified tool facts:
`docs/superpowers/notes/`.

## License

MIT. best-creator only orchestrates the three tools; each keeps its own license (gflow-cli MIT,
ffmpeg-skill MIT, HyperFrames Apache-2.0).
