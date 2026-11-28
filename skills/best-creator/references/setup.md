# Setup

`python3 S/check_env.py --project <dir>` (add `--json` for machine-readable output) checks each tool
at three levels: its **runtime** is present (with minimum versions), its own **agent skill** is
installed for this agent, and it is **ready** (doctor, sign-in). It prints the fix for this operating
system and agent, says who runs it, and writes `.best-creator/env.json` (agent, lane, where
ffmpeg-skill lives) for the other scripts.

| Exit | Mode | Meaning |
|---|---|---|
| 0 | `full` | all three tools ready |
| 3 | `no-gflow` | HyperFrames + ffmpeg-skill ready; gflow not. Real-looking footage must come from the user's files. |
| 4 | `blocked` | ffmpeg-skill or HyperFrames cannot run. Fix first. |

Tested minimum versions: gflow-cli 0.107.0, ffmpeg-skill 4.24.0, HyperFrames 0.9.104, FFmpeg 6.1
(with libass + libfreetype), Node 22, Python 3.10. All three tools release often: if a command in
these docs fails, check the tool's own skill first. It describes its current version.

## What gets installed, and how

| Piece | macOS | Windows | Linux |
|---|---|---|---|
| Node 22+ (npx) | `brew install node@22` | `winget install -e --id OpenJS.NodeJS.LTS` | nvm → `nvm install 22` (user) |
| FFmpeg with libass | `brew install ffmpeg-full` (plain `ffmpeg` lacks subtitles/drawtext; ffmpeg-skill finds ffmpeg-full by itself) | `npx -y ffmpeg-skill setup` | `sudo apt-get install -y ffmpeg` (user) |
| uv | `brew install uv` | `irm https://astral.sh/uv/install.ps1 \| iex` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Google Chrome | `brew install --cask google-chrome` | `winget install -e --id Google.Chrome` | from google.com/chrome (user) |
| gflow-cli | `uv tool install gflow-cli && uv tool run --from gflow-cli playwright install chromium` | same | same |
| gflow skills | `npx -y skills add ffroliva/gflow-cli --skill gflow-cli --skill video-production -g -y -a <agent>` | same | same |
| ffmpeg-skill | `npx -y ffmpeg-skill` (Claude Code), `--codex`, `--cursor`, `--all` | same | same |
| HyperFrames skills | `npx -y hyperframes skills update` (core set only; installs for every detected agent) | same | same |

`<agent>` for the skills CLI: `claude-code`, `codex` or `cursor`. Skill folders: Claude Code
`~/.claude/skills`, Codex `~/.agents/skills`, Cursor `~/.cursor/skills`. In Claude Code the user may
prefer the gflow plugin instead (`/plugin marketplace add ffroliva/gflow-cli`, then
`/plugin install gflow@gflow-cli`). That's a user-only step, and the plugin ships disabled because its
server can spend credits.

## Steps only the user can do

Print these as `! <command>` so they run in the user's own prompt, then wait:

- `gflow auth login --browser chrome`: Google sign-in in a real Chrome window (one time).
- The first image-to-video run on a new Flow account stops with exit 27: the user opens the project on
  flow.google.com, uploads any image by hand and accepts the one-time "rights to use this image"
  dialog. It affirms that *they* hold the rights to what is uploaded, so never accept it for them.
- Accepting gflow's account-safety notes (creates `.best-creator/gflow-safety-ack` after their yes).
- `npx hyperframes auth login`: optional free HeyGen sign-in.
- Anything with `sudo` / admin rights, `/plugin` commands, enabling plugins.

## The gflow lane

Google is moving Flow from `labs.google` (lane **A**) to `flow.google.com` (lane **B**). Accounts on
lane B work, with fewer features: no Flow Characters (`character create` exits 7), no `@Name` or
`--reference-entity` references, single-segment `video extend` only, no `scene create` / `movie run`,
and Veo models make only Flow's default length (no `--duration`). `check_env.py` reads the lane from
`gflow auth status` without opening a browser and stores it. Put it in the plan's `gflow.lane`, and
`plan.py` will refuse what that lane cannot do.

## Degraded mode (`no-gflow`)

Common causes: no Google account with Flow access, a region where Flow isn't offered, or the user
doesn't want to sign in. Say plainly what that means ("I can animate, edit your footage and add
sound, but I can't generate real-looking footage"), set `gflow.lane` to `unavailable`, and plan with
HyperFrames scenes and the user's own files.
