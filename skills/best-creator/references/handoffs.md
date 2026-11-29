# Seams: how work passes between the tools

Most mistakes happen where one tool hands work to the next: a label that appears a second late, an
overlay a few pixels too small, a sound effect on the wrong shot. These rules remove the guesswork.
Commands below were verified on gflow 0.107, ffmpeg-skill 4.24 and HyperFrames 0.9.104.

`<ffs>` = the ffmpeg-skill folder recorded in `.best-creator/env.json` (`ffmpeg_skill_dir`).

## 1. gflow → footage

```bash
gflow project create --name "<title>" --json > .best-creator/gflow-project.json     # once per video
# stills: --model nano2 (balanced) or nano-pro (quality); free, daily quota per model
gflow image t2i "<still prompt>" --aspect 16:9 --model nano2 --project <id> --json --out stills/
# balanced default: veo-lite, 8 s, ~10 credits, trimmed later
gflow video i2v --initial-frame stills/<still>.png "<motion prompt>" --model veo-lite \
  --aspect 16:9 --max-credits <cost> --project <id> --out-file footage/<shot>.mp4 --json > gflow/<shot>.json
# quality default, and a set length or references in balanced: omni-1.2-flash at 720p, ~3 credits/s
gflow video i2v --initial-frame stills/<still>.png "<motion prompt>" --model omni-1.2-flash --duration 6 --resolution 720p \
  --aspect 16:9 --max-credits <cost> --project <id> --out-file footage/<shot>.mp4 --json > gflow/<shot>.json
```
- Quality mode: every model renders 1280×720. After the clip passes QA, upscale it with Flow and use
  the 1080p file as `outputs.footage`: `gflow video upscale <media_id> --scale 1080p --project <id>
  --out footage/1080/` (`media_id` from `gflow/<shot>.json`) → `footage/1080/videos/<date>/<media_id>_1080p.mp4`,
  1920×1080 with sound, 0 credits (measured on `omni-1.2-flash`). Exit 22 or 36 means no 1080p: stop and ask.
- Always pass `--aspect` (video defaults to 9:16).
- `--max-credits <cost>` means a misread price can never cost more than planned.
- `--resolution` exists only on Omni models; leaving it off means 360p.
- Lane B: no `--duration` on Veo models; a person comes from `--ref <file>` with `r2v`, or from an
  approved still with `i2v`; one face-bearing reference per call.
- Record the result with `ledger.py record ... --gflow-json gflow/<shot>.json` before anything else.

## 2. Footage → timing (the source of truth)

After trimming a shot with ffmpeg-skill (`cut.py` / `fit.py`), measure it:
```bash
python3 S/assemble.py probe video-plan.json <shot> build/<shot>_trim.mp4
```
This stores `outputs.probe = {duration_s, fps, width, height}`. Every overlay and sound effect on that
shot is timed against **this measurement**, never against the planned `duration_s`: Veo returns 8.04 s
when asked for 8, and trims rarely land exactly where planned.

## 3. HyperFrames overlay layer

- Composition size = probe `width` × `height`; fps = project fps; duration = probe `duration_s`.
- Leave the root/body background **unpainted** (`transparent`). An opaque background becomes visible
  pixels and hides the footage.
- Render: `npx hyperframes render --format mov --output build/<shot>_ov1.mov` (ProRes 4444 with alpha).
  WebM also works, but MOV is what this skill uses.
- Check transparency by looking at a composited frame, not by `pix_fmt` (a VP9 file can read as
  `yuv420p` and still carry alpha).
- Add the path to `outputs.overlays` (several layers are composited in order).

Purely graphic shots: render full-frame opaque MP4 at project size and fps and treat it as footage
(`outputs.footage`).

## 4. Composite

`python3 S/assemble.py composite video-plan.json` runs, per shot:
`overlay.py <base> --video <layer.mov> --position 0,0 --margin 0 --scale <width> -o ...` for each
layer, then `audio.py <clip> --gain=<dB>` for the scene sound level. It re-probes the result,
stores `outputs.composited` and sets status `composited`. Look at one frame per overlay with
`<ffs>/scripts/look.py`.

## 5. Assembly (two stages)

`assemble.py build` writes `stage_a.render.json` and `stage_b.render.json` and dry-runs stage A.
`assemble.py render` then runs:
1. **Stage A** (`render.py`): the shots in order, one transition for the whole edit, plain captions
   if ffmpeg owns them → `build/stage_a.mov` (ProRes).
2. **Narration premix** (if any): narration mixed onto the main sound track, so music ducks under it.
3. **Sound-effects stem**: every effect placed at `shot start + at_s` in one WAV
   (`build/sfx_stem.wav`); ffmpeg-skill takes effects only as a single bed.
4. **Stage B** (`render.py`): music (ducked under speech), effects bed (never ducked), loudness,
   platform export, delivery check with content checks → `final.mp4`.

Shot start times come from `assemble.py timeline` (probe-based, crossfade overlaps subtracted).

## 6. Beat-snapped cuts

Only when `audio.music.beat_snap` is true, and the order matters:
music file chosen → `scenes.py music.wav --beats --json > beats.json` → `assemble.py snap ...
--beats beats.json` (writes `target_duration_s`) → trim to those lengths → probe → overlays. Snapping
after overlays exist would knock them out of sync.
