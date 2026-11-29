# Who does what

One owner per job, every time. When two tools *can* do something, the table says which one *does*,
so the same request gives the same result each run and the pieces fit together.

| Job | Owner | Why / notes |
|---|---|---|
| Real-looking people, places, objects, live action | **gflow** | Only gflow makes photoreal footage. Stills first (free), then image-to-video from the approved still. The model follows `project.mode` (balanced / quality, SKILL.md §2). |
| Key stills / storyboard frames | **gflow images** (`image t2i`, `nano2`; `nano-pro` in quality mode) | Free (daily quota). Approving a still is cheap; approving a clip is not. |
| Keeping a person consistent across shots | **gflow** | Lane A: a Flow Character (`@Name`). Lane B: a reference image (`--ref`, one face per generation) plus gflow `video-production`'s consistency guidance. |
| One continuous camera move longer than one clip | **gflow `video extend`** (lane A) | The only exception to "ffmpeg joins shots", because the join must be generated. On lane B, plan separate shots instead. |
| Animation, motion graphics, illustration, diagrams, charts, maps | **HyperFrames** | Full-frame opaque MP4 when the whole shot is graphic. |
| Arrows, circles, highlights, callouts, labels over footage | **HyperFrames** | A **transparent** layer (`--format mov`), composited by ffmpeg. |
| Titles, lower-thirds, end cards, logo reveals | **HyperFrames** | ffmpeg-skill `graphics.py` only as a fallback when HyperFrames is unavailable (plan.py warns). |
| Styled / animated captions | **HyperFrames** | |
| Plain burned-in or sidecar captions | **ffmpeg-skill** (`caption.py`, or `captions.srt` in the render) | Timing from speech: `caption.py --transcribe`, or from the narration script. Never gflow `video captions`. |
| Cut, trim, speed, reframe, crop, scale, colour, stabilise | **ffmpeg-skill** | |
| Compositing a layer onto footage | **ffmpeg-skill** `overlay.py` (via `assemble.py composite`) | |
| Joining shots, transitions | **ffmpeg-skill** `render.py` (via `assemble.py render`) | Never gflow `scene create` / `video assemble`: one assembly path keeps timing and sound consistent. |
| Natural scene sound | **gflow** (inside the clip) | Veo always generates sound. Keep, lower or strip per shot. |
| Sound effects (finding the file) | **HyperFrames `media-use`** | Bundled set → Openverse (credit needed) → HeyGen catalog (signed in). |
| Background music (finding the file) | user file → **HyperFrames `media-use`** HeyGen catalog → none | Never generated: HyperFrames spends no credits in this skill. |
| Narration voice | user recording, **gflow `audio narrate`**, or **HyperFrames** local TTS | |
| Mixing, ducking, effects bed, loudness, export, delivery check | **ffmpeg-skill** | Never HyperFrames' own mixer. |
| Beat detection, beat-snapped cuts | **ffmpeg-skill** `scenes.py --beats` + `assemble.py snap` | |
| Verification | **ffmpeg-skill** `check.py`, `look.py` + your own eyes on the frames | |

## Edge cases

- **A real person explaining a chart** → gflow footage of the person, plus a HyperFrames overlay
  layer with the chart. Two layers, two owners, one shot.
- **"Make the logo fly in"** → HyperFrames, even if the background is gflow footage.
- **Product close-up with exact text on the label** → gflow mangles small text. Generate the product
  without readable text and add the label as a HyperFrames overlay, or use the user's real photo.
- **"Animated" in the sense of cartoon characters moving like film** → that is still footage
  (gflow), unless the user wants a flat or motion-graphics look (HyperFrames).
- **The user's own footage + "make it look cinematic"** → ffmpeg-skill colour / LUT; no gflow.
- **No gflow available** (mode `no-gflow`) → every real-looking shot becomes either the user's
  footage or a HyperFrames scene. Say plainly that generated real-looking footage isn't available.
- **A shot failed twice in gflow** → offer three ways on: a reworded prompt with one more paid
  attempt, a stylised HyperFrames version, or a user file. Balanced: lead with the free ones.
  Quality: lead with the retry on the same model.
