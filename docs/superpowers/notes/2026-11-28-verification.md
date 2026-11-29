# Verification notes (Task 0) — 2026-11-28

Machine: macOS (Apple Silicon), Python 3.14, Node 22.23, uv 0.12.13, ffmpeg 9.0.2 (homebrew ffmpeg-full).
Fixtures saved under `tests/fixtures/`, personal data sanitized (email → user@example.com, paths → /Users/user, signed URLs redacted).

## D1 — gflow lane
- `gflow --version` → 0.107.0.
- `gflow auth status` (no browser window) prints an event `"event": "auth_migrated_host_fallback_authenticated"` with detail `labs NextAuth absent; flow.google.com OSID session + SSO cookies present` → **lane B** (flow.google.com). A lane-A account would not print this event. `check_env.py` detects the lane from this text: event present → `B`; "Flow session verified" without it → `A`; not verified → `unavailable`.
- `gflow doctor --json` → `{"overall_status": "issues"|..., "checks": [{check, severity, summary, remediation}]}`; exit **33** = "found something to fix" (here only a `warn`), not a crash. Treat ready = no check with severity `fail`/`error`.
- Concurrency: gflow holds a profile lock; two gflow commands at once → exit 11 `ProfileLockedError` (`charged: "no"`). Set `GFLOW_CLI_LEASE_WAIT_SECONDS=90` and run gflow calls **sequentially**.

## D2 — money fields
- Balance: `gflow credits user --json` → `{"status":"ok","credits": 50, ...}` (field `credits`). This account: **50 credits**.
- Errors: `{"status":"fail","error":{..., "charged": "no"|"maybe"|"yes", "next_action", "class", "exit_code", "retryable"}}` (docs/ERRORS.md). `CreditCapExceededError` (exit 45) carries `quoted` and `max_credits`.
- **Spend-free live quote:** add `--max-credits 0` to any video command → refused before submit with `error.quoted` = Flow's price. Measured: `veo-lite` (default length) **10 credits**; `omni-1.2-flash --duration 5` **5 credits** (≈1 credit/s).
- Lane-B surprise: `veo-*` models have **no duration control** on this account (`--duration` → exit 11 ConfigurationError, charged no). Veo clips run at Flow's default length (8 s). `omni-1.2-flash` accepts `--duration` 3–15.
- Model retirements per `gflow models list --json`: `veo-fast`, `veo-quality`, `omni-flash` retire on **2026-12-05**. Default model for the skill: `omni-1.2-flash` (cheapest per second, flexible length, 7 refs).
- Image success JSON (`image_t2i.json`) has no credit field → images are never charged. Video success shape is not captured yet (`video_success.json` is synthetic, using `quoted_credits`) — Task 8 replaces it.
- `parse_gflow_result` rules: `status == "ok"` → ok, credits = `quoted_credits` if present else 0, charged = "yes" if credits > 0 else "no"; `status == "fail"` → ok False, charged = `error.charged`, credits = `error.quoted` when charged == "yes" else None.

## D3 — minimum versions
gflow 0.107.0, ffmpeg-skill 4.24.0, HyperFrames 0.9.104 (versions verified today). `gflow --help --json` saved as `help_tree.json`.

## D4 — ffmpeg-skill
- Install: `npx ffmpeg-skill` (Claude Code → `~/.claude/skills/ffmpeg-skill`), `--cursor` (`~/.cursor/skills`), `--codex` (`~/.agents/skills`), `--all`. Scripts: `python3 <dir>/scripts/<tool>.py`. Doctor: `npx ffmpeg-skill doctor --json` → `{"ok": bool, "ffmpeg": "9.0.2", "missing": [...], ...}`.
- (a) Composite a full-frame alpha layer: `overlay.py BASE.mp4 --video LAYER.mov --position 0,0 --margin 0 --scale <width> -o OUT.mp4`. Layer alpha is honoured (both ProRes 4444 and VP9-alpha checked visually). `--keep-alpha` is only for keeping alpha in the *output* — not needed.
- (b) **Timed sfx: not supported.** `audio.py --effects FILE` mixes one effects track (never ducked, `--effects-volume` dB). → `assemble.py` builds one timed stem with ffmpeg (`adelay` + `amix`) and passes it as `effects`.
- (c) `render.py` project keys (refuses unknown keys): `output, frame{aspect,width,height,fps,fit}, clips[]{src,in,out,speed,snap}, transition{type,duration}` (**one transition for the whole edit**, types = join.py's: fade, dissolve, …, none), `captions{...}`, `overlays[]`, `audio{music, music_volume, duck, duck_amount, music_fade_out, music_loop, effects, effects_volume, gain, replace, voice, stems{dialogue,music,effects}}`, `loudness{lufs,tp}`, `export{preset,normalize}`, `check{platform,content}`, `snap{to,tolerance,min_confidence,source}`. **No per-clip volume** → per-shot scene sound is applied before render with `audio.py CLIP --gain <dB> -o` (keep 0, keep-low −10, strip −96; `--mute` would drop the track and break joins). **No narration input** → `assemble.py` mixes narration into the joined main track with ffmpeg before the audio stage (two-stage render).
- `probe.py --json` → `duration`, `video.{width,height,fps}`. `scenes.py FILE --beats --json` → top-level `beats: [seconds...]` and `beat_grid`.

## D5 — HyperFrames
- `npx hyperframes --version` → 0.9.104. `npx hyperframes init NAME --example blank --non-interactive` scaffolds and also installs the core skills to `~/.claude/skills`, `~/.agents/skills`, `~/.cursor/skills` (hyperframes, hyperframes-cli, hyperframes-registry, media-use, reverse-any-video, style-sampling). Refresh: `npx hyperframes skills update`.
- Transparent overlay: set the root background to `transparent`, `npx hyperframes render --format mov --output overlay.mov` → ProRes `yuva444p12le`. WebM → VP9 with `ALPHA_MODE=1`. **Chosen: `mov`.**
- Credit limit: `.hyperframes/credit-limit.json` `{"credits": 0}` is valid (`packages/cli/src/media-use/lib/credit-limit.mjs`: rejects only `< 0`); `media-use generate` refuses any call priced above the remaining limit, and unpriced paid paths throw via `refuseUnderLimit` once a limit exists. ✔ design holds.

## D6 — agent skill folders
- Claude Code: `~/.claude/skills/<name>` (user), `./.claude/skills` (project); plugins under `~/.claude/plugins/`.
- Codex: `~/.agents/skills/<name>`. Cursor: `~/.cursor/skills/<name>`.
- gflow skills (no installer in gflow itself): `npx skills add ffroliva/gflow-cli --skill gflow-cli --skill video-production -g -y [-a claude-code -a cursor -a codex]` → `~/.agents/skills/` with symlinks into `~/.claude/skills/`. Alternative for Claude Code: `/plugin marketplace add ffroliva/gflow-cli` + `/plugin install gflow@gflow-cli` (user-only; ships disabled).

## D7 — Chrome
macOS `/Applications/Google Chrome.app` (present); Windows `%ProgramFiles%\Google\Chrome\Application\chrome.exe` or `%ProgramFiles(x86)%\...`; Linux `google-chrome` / `google-chrome-stable` on PATH.

## D8 — HeyGen sign-in
`npx hyperframes auth status` → exit 1, `Not signed in to HeyGen.` (exit 0 when signed in). Fix (user-only): `! npx hyperframes auth login`.

## Contradictions with the spec (rulings)
1. Spec §5/§8 per-shot `transition_out` vs render.py's single project transition → assemble requires one transition type/duration across the edit and errors `MIXED_TRANSITIONS` otherwise.
2. Plan Task 5 linear gains (1.0/0.3/0.0) → dB gains via `audio.py --gain` (0/−10/−96), stored in `tool_facts.json.gain_db`.
3. Narration has no render.py input → two-stage render (stage A: clips+join+overlays; narration premix by ffmpeg; stage B: audio/loudness/export/check).
4. Veo duration is fixed on lane B → `plan.py` `MODEL_DURATION` uses `lane_b_durations: default-only` (only 8 s allowed for Veo on lane B).

## Correction (after eval round 1)
The 5-credit quote for `omni-1.2-flash --duration 5` was at Flow's **default resolution, 360p**. At
`--resolution 720p` the same clip quotes **15 credits** (3 credits/s; `quote_omni12_5s_720p.json`).
Default model is therefore **veo-lite** (flat ~10 per 8 s clip); Omni at 720p is for shots that need a
set length or many references. `tool_facts.json` now prices Omni per second by resolution.
The gflow session also changed Google account during the eval round (balance 1050 instead of 50).

## Directions and 1080p (2026-11-29)
- Spend-free quotes (lane B): `veo-quality` 100 credits per 8 s clip for t2v and for i2v from a still
  (`quote_veo_quality.json`); `veo-fast` 20. i2v from an in-project media UUID exits 36 on this host
  (local files only), not charged.
- Every Flow clip measured is 1280×720, `veo-quality` included.
- Live: `omni-1.2-flash` i2v, 5 s, 720p → 15 credits, 1280×720. `gflow video upscale <media_id> --scale 1080p`
  → `<out>/videos/<date>/<media_id>_1080p.mp4`, 1920×1080, audio kept, 4.96 s. Balance 280 → 265: the
  1080p upscale cost 0. Detail visibly sharper than the 720p original.
