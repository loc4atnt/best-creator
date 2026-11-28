# Changelog

## 0.1.0 — 2026-11-28
First release.
- `SKILL.md` conductor + references (routing, plan format, seams, audio, setup, failures).
- Scripts (Python 3.10+, standard library only): `check_env.py`, `plan.py`, `ledger.py`, `assemble.py`, `vplan.py`.
- Verified against gflow-cli 0.107.0, ffmpeg-skill 4.24.0, HyperFrames 0.9.104, FFmpeg 9.0 on macOS; one live paid run on a lane-B Google Flow account (10 credits, ledger matched the balance).
