# Changelog

## Unreleased
- Intake asks the direction first: **balanced** (cheapest good footage, as before) or **quality** (the
  newest, best-rated Flow model that can make each shot and is not retired — `omni-1.2-flash` at 720p
  today, ranked in `tool_facts.json` `modes.quality.video_rank`; `nano-pro` stills). Stored as `project.mode`; `plan.py validate` warns
  `MODE_UNSET`, and in quality mode `NOT_BEST_MODEL` / `QUALITY_RESOLUTION`. New errors
  `MODEL_RETIRED` and `REFS_OVER_CAP`.
- Quality mode delivers 1080p: each generated clip (Flow renders 720p) is upscaled with
  `gflow video upscale --scale 1080p` (free, measured on `omni-1.2-flash`); `assemble.py composite/build/render` refuse generated footage
  under 1080p (`QUALITY_BELOW_1080`, measured into `outputs.footage_probe`), and `plan.py validate`
  requires a ≥1080p project resolution.
- Measured prices: `veo-quality` 100 and `veo-fast` 20 credits per 8 s clip (`quote_veo_quality.json`).
- HyperFrames never spends credits: music `generated` and a non-zero `budget.hyperframes_credits` are
  errors (`HF_CREDITS_FORBIDDEN`), `hyperframes_credits` is optional, the ledger has only the `flow`
  budget (`--budget` defaults to it), and `ledger.py hf-limit` always writes 0 (no `--music`).

## 0.1.0 — 2026-11-28
First release.
- `SKILL.md` conductor + references (routing, plan format, seams, audio, setup, failures).
- Scripts (Python 3.10+, standard library only): `check_env.py`, `plan.py`, `ledger.py`, `assemble.py`, `vplan.py`.
- Verified against gflow-cli 0.107.0, ffmpeg-skill 4.24.0, HyperFrames 0.9.104, FFmpeg 9.0 on macOS; one live paid run on a lane-B Google Flow account (10 credits, ledger matched the balance).
