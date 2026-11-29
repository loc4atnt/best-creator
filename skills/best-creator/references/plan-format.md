# The plan file: `video-plan.json`

One file per video, in the project folder. It is the single source of truth: every script reads it,
the shot statuses let work resume after an interruption, and revisions edit it. Validate after every
edit: `python3 S/plan.py validate video-plan.json`.

## Contents
1. Schema
2. Example A — 30 s product ad (real footage + callouts)
3. Example B — 2 min motion-graphics explainer (no gflow)
4. Example C — the user's own footage with callouts and captions
5. Example D — 3-chapter short film on a lane-B account

## 1. Schema

```json
{
  "schema_version": 1,
  "project": {"title": "...", "aspect": "16:9|9:16|1:1|4:5", "fps": 30, "resolution": "1920x1080",
              "platform": "youtube|shorts|reels|tiktok|x|linkedin|facebook", "target_length_s": 30,
              "mode": "balanced|quality"},
  "gflow": {"lane": "A|B|unavailable"},
  "budget": {"credits": 60, "warn_at": 0.8},
  "audio": {
    "narration": {"source": "user|gflow-tts|hyperframes-tts|none", "file": null, "script": null},
    "music": {"source": "user|heygen-catalog|none", "file": null, "mood": null,
              "beat_snap": false, "attribution": null},
    "captions": "hyperframes|ffmpeg|none"
  },
  "characters": [{"name": "Chef", "source": "gflow-character|reference-image", "ref": "assets/chef.png"}],
  "chapters": [{"id": "ch1", "shots": [ SHOT, ... ]}]
}
```

`SHOT`:

```json
{
  "id": "s01", "duration_s": 5, "description": "what the viewer sees", "status": "planned", "attempts": 0,
  "layers": [
    {"kind": "footage", "tool": "gflow", "mode": "t2v|i2v|r2v|extend", "model": "omni-1.2-flash",
     "resolution": "720p", "still": null, "character": null, "refs": [{"file": "assets/x.png", "face": false}],
     "brief": "motion prompt"},
    {"kind": "footage", "tool": "hyperframes", "brief": "full-frame animation"},
    {"kind": "footage", "tool": "user", "file": "assets/clip.mp4"},
    {"kind": "overlay", "tool": "hyperframes|ffmpeg-graphics", "brief": "arrow + label 'hand-made'"},
    {"kind": "edit", "trim": [0.2, 4.8], "target_duration_s": null,
     "transition_out": {"type": "cut|crossfade", "duration_s": 0.5}}
  ],
  "sound": {"scene": "keep|keep-low|strip",
            "sfx": [{"name": "pop", "at_s": 1.2, "cue": "label appears", "source": "bundled|openverse|heygen|user",
                     "file": null, "attribution": null}]},
  "outputs": {"still": null, "footage": null, "trimmed": null, "overlays": [], "composited": null, "probe": null}
}
```

Rules worth knowing:
- `duration_s` is the length of the clip you generate or receive (for gflow, what you ask for; for a
  user file, its real length). `trim` picks the part that is used, so `trim` must fit inside it.
- One footage layer per shot; any number of overlay layers; at most one edit layer.
- **Every shot uses the same transition** (type and length). The renderer takes one transition for
  the whole edit, so `assemble.py` refuses a mix. The last shot's transition is ignored.
- `sfx[].at_s` is measured from the start of *that shot* (after trimming), so a pop stays on its
  label even when earlier shots change length.
- `resolution` (Omni models only): `720p` for anything published; omitted means 720p in the estimate
  but **pass `--resolution 720p` to gflow**, because Flow's own default is 360p.
- `project.mode` is the direction the user chose at intake: `balanced` (cheapest good footage:
  `veo-lite`, or `omni-1.2-flash` 720p for a set length or references) or `quality` (the best Flow
  model that can make each shot: today `omni-1.2-flash` at 720p).
  A plan approved before this field existed is `balanced`: set it without re-asking.
  `plan.py validate` warns `MODE_UNSET` while it is missing on a plan with gflow footage, and in
  quality mode `NOT_BEST_MODEL` / `QUALITY_RESOLUTION` when a shot could look better.
- `budget.credits` is the Flow budget. HyperFrames never spends credits: `hyperframes_credits` may
  be left out, and anything but 0 (or music `generated`) is an error.
- `status`: planned → still_generated → still_approved → generated → qa_passed → composited.
  Non-gflow shots skip the still steps.
- `outputs.*` are filled in as work happens. Paths are relative to the project folder.
  `outputs.footage_probe` is written by `assemble.py composite` in quality mode: the measured size of
  the generated clip itself, which must be at least 1080p (`QUALITY_BELOW_1080` otherwise).
- Quality mode needs `project.resolution` of at least 1080 on the short side (1920x1080 / 1080x1920).

## 2. Example A — 30 s product ad (real footage + callouts), lane A, YouTube

```json
{"schema_version": 1,
 "project": {"title": "Pho Bac — 30s", "aspect": "16:9", "fps": 30, "resolution": "1920x1080", "platform": "youtube", "target_length_s": 30, "mode": "balanced"},
 "gflow": {"lane": "A"},
 "budget": {"credits": 60, "warn_at": 0.8},
 "audio": {"narration": {"source": "user", "file": "assets/vo.wav", "script": null},
           "music": {"source": "heygen-catalog", "file": null, "mood": "warm acoustic", "beat_snap": true, "attribution": null},
           "captions": "hyperframes"},
 "characters": [{"name": "Chef", "source": "gflow-character", "ref": null}],
 "chapters": [{"id": "ch1", "shots": [
   {"id": "s01", "duration_s": 6, "description": "Steam rising from a bowl of pho, slow push-in", "status": "planned", "attempts": 0,
    "layers": [{"kind": "footage", "tool": "gflow", "mode": "i2v", "model": "omni-1.2-flash", "still": null, "character": null, "refs": [], "brief": "slow push-in, steam curling"},
               {"kind": "edit", "trim": [0.3, 5.8], "target_duration_s": null, "transition_out": {"type": "crossfade", "duration_s": 0.4}}],
    "sound": {"scene": "keep-low", "sfx": []},
    "outputs": {"still": null, "footage": null, "trimmed": null, "overlays": [], "composited": null, "probe": null}},
   {"id": "s02", "duration_s": 8, "description": "Chef pulls fresh noodles", "status": "planned", "attempts": 0,
    "layers": [{"kind": "footage", "tool": "gflow", "mode": "i2v", "model": "omni-1.2-flash", "still": null, "character": "Chef", "refs": [], "brief": "chef stretches noodles, hands in focus"},
               {"kind": "overlay", "tool": "hyperframes", "brief": "circle highlight on the noodles + label 'made fresh every morning'"},
               {"kind": "edit", "trim": [0.5, 7.5], "target_duration_s": null, "transition_out": {"type": "crossfade", "duration_s": 0.4}}],
    "sound": {"scene": "keep-low", "sfx": [{"name": "pop", "at_s": 2.0, "cue": "label appears", "source": "bundled", "file": null, "attribution": null}]},
    "outputs": {"still": null, "footage": null, "trimmed": null, "overlays": [], "composited": null, "probe": null}}
 ]}]}
```
(…more shots: customer tasting, storefront, HyperFrames end card with address and logo.)

## 3. Example B — 2 min motion-graphics explainer (no gflow)

`gflow.lane` can be anything; there are no gflow layers, so no stills, no credits, no approval 2.

```json
{"schema_version": 1,
 "project": {"title": "How solar panels work", "aspect": "16:9", "fps": 30, "resolution": "1920x1080", "platform": "youtube", "target_length_s": 120},
 "gflow": {"lane": "unavailable"},
 "budget": {"credits": 0, "warn_at": 0.8},
 "audio": {"narration": {"source": "hyperframes-tts", "file": null, "script": "Sunlight is made of photons…"},
           "music": {"source": "none", "file": null, "mood": null, "beat_snap": false, "attribution": null},
           "captions": "hyperframes"},
 "characters": [],
 "chapters": [{"id": "ch1", "shots": [
   {"id": "s01", "duration_s": 8, "description": "Title: How solar panels work", "status": "planned", "attempts": 0,
    "layers": [{"kind": "footage", "tool": "hyperframes", "brief": "kinetic title over a slow sun gradient"},
               {"kind": "edit", "trim": null, "target_duration_s": null, "transition_out": {"type": "cut", "duration_s": 0}}],
    "sound": {"scene": "keep", "sfx": [{"name": "whoosh", "at_s": 0.2, "cue": "title flies in", "source": "bundled", "file": null, "attribution": null}]},
    "outputs": {"still": null, "footage": null, "trimmed": null, "overlays": [], "composited": null, "probe": null}},
   {"id": "s02", "duration_s": 15, "description": "Diagram: photon knocks an electron loose", "status": "planned", "attempts": 0,
    "layers": [{"kind": "footage", "tool": "hyperframes", "brief": "animated cell cross-section, labelled layers"},
               {"kind": "edit", "trim": null, "target_duration_s": null, "transition_out": {"type": "cut", "duration_s": 0}}],
    "sound": {"scene": "keep", "sfx": []},
    "outputs": {"still": null, "footage": null, "trimmed": null, "overlays": [], "composited": null, "probe": null}}
 ]}]}
```

## 4. Example C — the user's own footage + callouts + plain captions (vertical)

```json
{"schema_version": 1,
 "project": {"title": "Bike repair tip", "aspect": "9:16", "fps": 30, "resolution": "1080x1920", "platform": "reels", "target_length_s": 20},
 "gflow": {"lane": "unavailable"},
 "budget": {"credits": 0, "warn_at": 0.8},
 "audio": {"narration": {"source": "none", "file": null, "script": null},
           "music": {"source": "user", "file": "assets/beat.mp3", "mood": null, "beat_snap": false, "attribution": null},
           "captions": "ffmpeg"},
 "characters": [],
 "chapters": [{"id": "ch1", "shots": [
   {"id": "s01", "duration_s": 24, "description": "User's clip: fixing a chain", "status": "planned", "attempts": 0,
    "layers": [{"kind": "footage", "tool": "user", "file": "assets/chain.mov"},
               {"kind": "overlay", "tool": "hyperframes", "brief": "arrow to the quick-link at 3 s, label 'press here'"},
               {"kind": "edit", "trim": [2.0, 22.0], "target_duration_s": null, "transition_out": null}],
    "sound": {"scene": "keep", "sfx": [{"name": "click", "at_s": 3.0, "cue": "arrow lands", "source": "bundled", "file": null, "attribution": null}]},
    "outputs": {"still": null, "footage": "assets/chain.mov", "trimmed": null, "overlays": [], "composited": null, "probe": null}}
 ]}]}
```
Plain captions: put `captions.srt` in the project folder (from `caption.py --transcribe` or written
from the script); the render burns it in.

## 5. Example D — 3-chapter short film on a lane-B account

Lane B has no Flow Characters, so the recurring person is a **reference image** used with `--ref`
(one face per generation). The user chose the **quality** direction, so every shot uses
`omni-1.2-flash` at 720p, generated at the length it needs. Chapters let stills (`nano-pro`) be approved one chapter at a time.

```json
{"schema_version": 1,
 "project": {"title": "The Last Ferry", "aspect": "16:9", "fps": 24, "resolution": "1920x1080", "platform": "youtube", "target_length_s": 150, "mode": "quality"},
 "gflow": {"lane": "B"},
 "budget": {"credits": 180, "warn_at": 0.8},
 "audio": {"narration": {"source": "none", "file": null, "script": null},
           "music": {"source": "user", "file": "assets/score.wav", "mood": "melancholy", "beat_snap": false, "attribution": null},
           "captions": "none"},
 "characters": [{"name": "Lan", "source": "reference-image", "ref": "assets/lan_ref.png"}],
 "chapters": [
   {"id": "ch1-departure", "shots": [
     {"id": "s01", "duration_s": 7, "description": "Wide: empty pier at dusk", "status": "planned", "attempts": 0,
      "layers": [{"kind": "footage", "tool": "gflow", "mode": "i2v", "model": "omni-1.2-flash", "resolution": "720p", "still": null, "character": null, "refs": [], "brief": "static wide, water lapping, lamps flicker on"},
                 {"kind": "edit", "trim": [0.5, 6.5], "target_duration_s": null, "transition_out": {"type": "crossfade", "duration_s": 0.5}}],
      "sound": {"scene": "keep", "sfx": []},
      "outputs": {"still": null, "footage": null, "trimmed": null, "overlays": [], "composited": null, "probe": null}},
     {"id": "s02", "duration_s": 6, "description": "Lan walks onto the pier", "status": "planned", "attempts": 0,
      "layers": [{"kind": "footage", "tool": "gflow", "mode": "i2v", "model": "omni-1.2-flash", "resolution": "720p", "still": null, "character": "Lan", "refs": [], "brief": "medium shot, she stops and looks out"},
                 {"kind": "edit", "trim": [0.3, 5.8], "target_duration_s": null, "transition_out": {"type": "crossfade", "duration_s": 0.5}}],
      "sound": {"scene": "keep-low", "sfx": []},
      "outputs": {"still": null, "footage": null, "trimmed": null, "overlays": [], "composited": null, "probe": null}}
   ]},
   {"id": "ch2-crossing", "shots": ["…"]},
   {"id": "ch3-arrival", "shots": ["…"]}
 ]}
```
