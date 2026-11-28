# Sound and music

Sound is half of how a video feels, and it is where AI videos most often sound cheap: invented room
tone under every shot, music drowning the voice, a whoosh half a second off the cut. Every sound has
one source and one place where it gets mixed (ffmpeg-skill).

## Sources, in order of preference

| Sound | Source | Notes |
|---|---|---|
| Natural scene sound, dialogue | gflow clip | Veo **always** generates sound, even when you don't ask. You can ask for specific sounds in the prompt ("rain on a tin roof"). |
| Designed effects (whoosh, pop, click, riser, impact, chime, typing…) | HyperFrames `media-use`: **bundled set** | Free, Pixabay Content License: commercial use allowed, no credit needed. |
| More effects | Openverse via `media-use` | Free, usually CC BY: **credit required** → `attribution` in the plan → `CREDITS.txt`. |
| More effects and music | HeyGen catalog via `media-use` | Needs the free HeyGen sign-in. Terms for published/commercial videos are **not verified**: tell the user where the track came from and let them decide. |
| Background music | user's file → HeyGen catalog → none | No music is a valid choice. A quiet video beats a mismatched one. |
| Generated music | `media-use generate` | Costs HyperFrames credits. **Only when the user asks.** Run `ledger.py raise video-plan.json --budget hyperframes --to <cap>`, then make the music in its own HyperFrames folder and give only that folder the cap: `ledger.py hf-limit video-plan.json --dir <music folder> --music`. Every other HyperFrames folder keeps limit 0. |
| Narration | user recording · gflow `audio narrate` (Edge/Gemini voices, needs `gflow-cli[tts]`) · HyperFrames local TTS (`npx hyperframes tts`, Kokoro) | |

Every HyperFrames helper must be told "free sources only — do not call `media-use generate`" unless
music is `generated`. `.hyperframes/credit-limit.json` (`{"credits": 0}`, written by `ledger.py init` and `hf-limit` into
each HyperFrames folder) makes HyperFrames refuse paid calls by itself as a second safety net.

## Per-shot scene sound (`sound.scene`)

| Value | Gain | Use for |
|---|---|---|
| `keep` | 0 dB | dialogue, sound that tells the story |
| `keep-low` | −10 dB | ambience under narration or music |
| `strip` | −96 dB (silent, track kept) | shots that should be quiet, or where Veo invented sound that doesn't fit |

The track is kept even when stripped, so joins and crossfades still work.

## Sound effects (`sound.sfx`)

- Tie each effect to an on-screen event (`cue`) and time it from the start of its shot (`at_s`): the
  moment a label pops in, a logo lands, a cut happens. Effects without a visual reason feel random.
- Less is more: one effect per visual beat, and not on every cut.
- `assemble.py` places them at `shot start + at_s` in one stem; a cue past the end of the measured
  shot is an error naming the shot.
- Effects sit on their own bed at −8 dB and are never ducked.

## Music and speech

- Music at −16 dB, ducked automatically under speech (dialogue or narration), looped if shorter than
  the video, faded out over the last 2 s.
- Narration is mixed onto the main track before ducking, so the music makes room for it.
- Final loudness is set for the platform at export (−14 LUFS, −1 dBTP for YouTube-style delivery);
  the render's check confirms it.

## Beat sync

Optional, only with music. Cut points move to the nearest measured beat (within half a beat, never
leaving a shot shorter than 1 s). Order: music → beats → `assemble.py snap` → trims → probe → overlays.

## Credits and licensing

- `CREDITS.txt` is written only when something needs credit. Deliver it with the video and suggest
  pasting it into the description.
- Never say a track is "cleared" or "royalty-free for commercial use" unless its license says so.
  Say where it came from.
- Music the user supplies is their responsibility. Say so once, without lecturing.
