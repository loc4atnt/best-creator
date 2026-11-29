#!/usr/bin/env python3
"""Assemble the finished shots into the final video through ffmpeg-skill.

  assemble.py probe PLAN SHOT FILE              record a clip's measured duration/fps/size in the plan
  assemble.py snap PLAN --beats BEATS.json      move shot boundaries onto music beats (writes target_duration_s)
  assemble.py timeline PLAN [--json]            absolute start time of every shot
  assemble.py composite PLAN [--shot S]         overlays + scene-sound gain per shot -> outputs.composited
  assemble.py build PLAN                        write the two render projects, the sfx stem argv and CREDITS.txt
  assemble.py render PLAN                       stage A render -> narration/sfx premix -> stage B render + check

Seams (spec §10): the probe of the final per-shot clip is the source of truth for timing; one
transition type for the whole edit (render.py takes a single transition); per-shot scene sound
via audio.py --gain; sound effects pre-mixed into one timed stem (render.py has no per-effect
timing); narration mixed onto the main track before music ducking. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import vplan
from vplan import Issue, PlanError, iter_shots

HERE = Path(__file__).resolve().parent
PLATFORM_PRESET = {"youtube": "youtube", "yt": "youtube", "shorts": "shorts", "youtube-shorts": "shorts",
                   "reels": "reels", "instagram": "reels", "ig": "reels", "tiktok": "tiktok", "x": "x",
                   "twitter": "x", "linkedin": "linkedin", "facebook": "facebook"}


def _facts() -> dict:
    return json.loads((HERE / "tool_facts.json").read_text(encoding="utf-8"))


def _edit(shot: dict) -> dict | None:
    return next((l for l in shot.get("layers", []) if l.get("kind") == "edit"), None)


def _transition_of(shot: dict) -> tuple[str, float]:
    e = _edit(shot)
    t = (e or {}).get("transition_out") or {"type": "cut", "duration_s": 0}
    return t["type"], float(t["duration_s"] if t["type"] == "crossfade" else 0)


def project_transition(plan: dict) -> tuple[str, float]:
    shots = [s for _, s in iter_shots(plan)]
    kinds = {_transition_of(s) for s in shots[:-1]}
    if len(kinds) > 1:
        raise PlanError([Issue("error", "chapters", "MIXED_TRANSITIONS",
                               f"render.py takes one transition for the whole edit; found {sorted(kinds)}. Use the same type and length for every shot.")])
    return kinds.pop() if kinds else ("cut", 0.0)


QUALITY_MIN_SHORT_SIDE = 1080


def _is_gflow_shot(shot: dict) -> bool:
    return any(l.get("kind") == "footage" and l.get("tool") == "gflow" for l in shot.get("layers", []))


def quality_issues(plan: dict, shot_ids=None) -> list[Issue]:
    """Quality mode: every generated clip must really be 1080p or more (Flow's upscale), measured on
    the footage itself (`outputs.footage_probe`), so a 720p clip scaled up later cannot pass."""
    if plan.get("project", {}).get("mode") != "quality":
        return []
    out = []
    for _, shot in iter_shots(plan):
        if not _is_gflow_shot(shot) or (shot_ids is not None and shot["id"] not in shot_ids):
            continue
        fp = (shot.get("outputs") or {}).get("footage_probe") or {}
        short = min(int(fp.get("width") or 0), int(fp.get("height") or 0))
        if short < QUALITY_MIN_SHORT_SIDE:
            size = f"{fp.get('width')}x{fp.get('height')}" if fp else "not measured"
            out.append(Issue("error", f"shot {shot['id']}", "QUALITY_BELOW_1080",
                             f"quality mode needs 1080p footage; shot {shot['id']} is {size}. Upscale it with "
                             f"`gflow video upscale <media_id> --scale 1080p` and point outputs.footage at the 1080p file"))
    return out


def _probe_duration(shot: dict) -> float:
    pr = (shot.get("outputs") or {}).get("probe")
    if not pr or not pr.get("duration_s"):
        raise PlanError([Issue("error", f"shot {shot['id']}", "PROBE_MISSING",
                               f"shot {shot['id']} has no measured duration; run `assemble.py probe PLAN {shot['id']} FILE` on its final clip")])
    return float(pr["duration_s"])


@dataclass
class ShotTiming:
    shot_id: str
    start_s: float
    duration_s: float
    overlap_in_s: float


def compute_timeline(plan: dict) -> list[ShotTiming]:
    _, xfade = project_transition(plan)
    out: list[ShotTiming] = []
    start = 0.0
    for i, (_, shot) in enumerate(iter_shots(plan)):
        dur = _probe_duration(shot)
        overlap = xfade if i > 0 else 0.0
        if i > 0:
            start = out[-1].start_s + out[-1].duration_s - xfade
        out.append(ShotTiming(shot["id"], round(start, 6), dur, overlap))
    return out


def snap_durations(planned: list[float], xfades: list[float], beats: list[float],
                   tolerance: float | None = None, min_shot_s: float = 1.0) -> list[float]:
    """New shot durations so that every cut lands on a measured beat within tolerance."""
    n = len(planned)
    if n < 2 or not beats:
        return list(planned)
    beats = sorted(beats)
    if tolerance is None:
        gaps = [b - a for a, b in zip(beats, beats[1:]) if b > a]
        tolerance = statistics.median(gaps) / 2 if gaps else 0.0
    starts = [0.0]
    for k in range(1, n):
        starts.append(starts[-1] + planned[k - 1] - xfades[k - 1])
    planned_end = starts[-1] + planned[-1]
    chosen = [0.0]
    for k in range(1, n):
        cands = sorted((abs(b - starts[k]), b) for b in beats if abs(b - starts[k]) <= tolerance + 1e-9)
        pick = next((b for _, b in cands if b - chosen[-1] >= min_shot_s), starts[k])
        chosen.append(pick)
    durs = [chosen[k + 1] - chosen[k] + xfades[k] for k in range(n - 1)]
    durs.append(planned_end - chosen[-1])
    return [round(d, 6) for d in durs]


@dataclass
class SfxEvent:
    abs_s: float
    file: str
    shot_id: str
    name: str


def sfx_events(plan: dict, timeline: list[ShotTiming]) -> list[SfxEvent]:
    starts = {t.shot_id: t for t in timeline}
    events: list[SfxEvent] = []
    for _, shot in iter_shots(plan):
        t = starts[shot["id"]]
        for x in shot["sound"]["sfx"]:
            if x["at_s"] >= t.duration_s:
                raise PlanError([Issue("error", f"shot {shot['id']}", "SFX_PAST_PROBE",
                                       f"sound '{x['name']}' at {x['at_s']:g} s is past the end of shot {shot['id']} ({t.duration_s:g} s measured)")])
            if not x.get("file"):
                raise PlanError([Issue("error", f"shot {shot['id']}", "SFX_FILE_MISSING",
                                       f"sound '{x['name']}' in shot {shot['id']} has no file yet; source it with HyperFrames media-use first")])
            events.append(SfxEvent(t.start_s + x["at_s"], x["file"], shot["id"], x["name"]))
    return sorted(events, key=lambda e: e.abs_s)


def sfx_stem_argv(events: list[SfxEvent], total_s: float, out_path: str, ffmpeg: str = "ffmpeg") -> list[str]:
    argv = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    for e in events:
        argv += ["-i", e.file]
    parts = []
    for i, e in enumerate(events):
        ms = int(round(e.abs_s * 1000))
        # effect files often start with a little silence; trim it so the hit lands exactly on the cue
        parts.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"silenceremove=start_periods=1:start_threshold=-50dB,adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(events)))
    parts.append(f"{mix}amix=inputs={len(events)}:normalize=0:duration=longest,apad=whole_dur={total_s:.3f}[out]")
    argv += ["-filter_complex", ";".join(parts), "-map", "[out]", "-t", f"{total_s:.3f}", "-ar", "48000", "-ac", "2", out_path]
    return argv


def narration_mix_argv(video: str, narration: str, out_path: str, ffmpeg: str = "ffmpeg") -> list[str]:
    fc = ("[1:a]aformat=sample_rates=48000:channel_layouts=stereo[n];"
          "[0:a]aformat=sample_rates=48000:channel_layouts=stereo[s];"
          "[s][n]amix=inputs=2:normalize=0:duration=first[a]")
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", video, "-i", narration,
            "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "pcm_s16le", out_path]


def shot_steps(plan: dict, shot: dict, ffmpeg_skill_dir: Path, python: str, workdir: Path) -> list[list[str]]:
    """ffmpeg-skill calls that turn a shot's footage into its final clip: overlays, then scene-sound gain."""
    outs = shot["outputs"]
    base = outs.get("trimmed") or outs.get("footage")
    if not base:
        raise PlanError([Issue("error", f"shot {shot['id']}", "FOOTAGE_MISSING", f"shot {shot['id']} has no footage or trimmed clip yet")])
    width = str(int((outs.get("probe") or {}).get("width") or plan["project"]["resolution"].lower().split("x")[0]))
    gain = _facts()["gain_db"][shot["sound"]["scene"]]
    final = str(workdir / f"{shot['id']}_final.mp4")
    overlay = str(ffmpeg_skill_dir / "scripts" / "overlay.py")
    audio = str(ffmpeg_skill_dir / "scripts" / "audio.py")
    steps: list[list[str]] = []
    layers = list(outs.get("overlays") or [])
    current = base
    for i, layer in enumerate(layers, 1):
        last = i == len(layers) and gain == 0
        out = final if last else str(workdir / f"{shot['id']}_ov{i}.mp4")
        steps.append([python, overlay, current, "--video", layer, "--position", "0,0", "--margin", "0",
                      "--scale", width, "-o", out, "--overwrite"])
        current = out
    if gain != 0:
        steps.append([python, audio, current, f"--gain={gain:g}", "-o", final, "--overwrite"])
    return steps


def _frame(plan: dict) -> dict:
    w, h = (int(x) for x in plan["project"]["resolution"].lower().split("x"))
    return {"aspect": plan["project"]["aspect"], "width": w, "fps": plan["project"]["fps"]}


def _preset(plan: dict) -> str:
    return PLATFORM_PRESET.get(plan["project"]["platform"].lower(), "youtube")


def build_stage_a(plan: dict, timeline: list[ShotTiming]) -> dict:
    """Stage A: picture timeline (shots joined, captions if ffmpeg owns them) into a ProRes intermediate."""
    by_id = {s["id"]: s for _, s in iter_shots(plan)}
    clips = []
    for t in timeline:
        src = by_id[t.shot_id]["outputs"].get("composited")
        if not src:
            raise PlanError([Issue("error", f"shot {t.shot_id}", "NOT_COMPOSITED", f"shot {t.shot_id} has no final clip; run `assemble.py composite`")])
        clips.append({"src": src})
    kind, dur = project_transition(plan)
    proj = {"output": "build/stage_a.mov", "frame": _frame(plan), "clips": clips,
            "transition": {"type": "fade", "duration": dur} if kind == "crossfade" else {"type": "none", "duration": 0},
            "export": {"preset": "prores", "normalize": False}}
    if plan["audio"]["captions"] == "ffmpeg":
        proj["captions"] = {"srt": "captions.srt"}
    return proj


def build_stage_b(plan: dict, src: str, sfx_stem: str | None) -> dict:
    """Stage B: the sound (music ducked under speech, effects bed), loudness, platform export and check."""
    proj: dict = {"output": "final.mp4", "frame": _frame(plan), "clips": [{"src": src}]}
    audio: dict = {}
    music = plan["audio"]["music"]
    if music["source"] != "none" and music.get("file"):
        audio.update({"music": music["file"], "music_volume": -16, "duck": True, "music_loop": True, "music_fade_out": 2})
    if sfx_stem:
        audio.update({"effects": sfx_stem, "effects_volume": -8})
    if audio:
        proj["audio"] = audio
    proj["loudness"] = {"lufs": -14, "tp": -1}
    proj["export"] = {"preset": _preset(plan), "normalize": True}
    proj["check"] = {"platform": _preset(plan), "content": True}
    return proj


def check_audio_inputs(plan: dict, project: Path) -> None:
    """Narration and music the plan promises must exist before rendering, or they would be silently dropped."""
    nar, mus = plan["audio"]["narration"], plan["audio"]["music"]
    if nar["source"] != "none" and not (nar.get("file") and (Path(project) / nar["file"]).exists()):
        raise PlanError([Issue("error", "audio.narration.file", "NARRATION_FILE_MISSING",
                               f"narration is '{nar['source']}' but its file {nar.get('file')!r} is missing; record or generate it first")])
    if mus["source"] != "none" and not (mus.get("file") and (Path(project) / mus["file"]).exists()):
        raise PlanError([Issue("error", "audio.music.file", "MUSIC_FILE_MISSING",
                               f"music is '{mus['source']}' but its file {mus.get('file')!r} is missing; source it first or set music to none")])


def write_credits(plan: dict, out_path) -> Path | None:
    lines = []
    for _, shot in iter_shots(plan):
        for x in shot["sound"]["sfx"]:
            if x.get("attribution"):
                lines.append(f"Sound “{x['name']}” ({x.get('file') or x['source']}) — {x['attribution']}")
    m = plan["audio"]["music"]
    if m.get("attribution"):
        lines.append(f"Music ({m.get('file') or m['source']}) — {m['attribution']}")
    if not lines:
        return None
    out = Path(out_path)
    out.write_text("Credits\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return out


# ---- CLI ---------------------------------------------------------------------------------

def _env(project: Path) -> dict:
    p = project / ".best-creator" / "env.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _ffs_dir(project: Path) -> Path:
    d = os.environ.get("FFMPEG_SKILL_DIR") or _env(project).get("ffmpeg_skill_dir")
    if not d:
        sys.exit("ffmpeg-skill not located: run check_env.py --project <dir> first (or set FFMPEG_SKILL_DIR)")
    return Path(d)


def _run(argv: list[str], cwd: Path) -> None:
    print("$ " + " ".join(argv), flush=True)
    r = subprocess.run(argv, cwd=cwd)
    if r.returncode != 0:
        sys.exit(f"step failed with exit {r.returncode}")


def _probe(ffs: Path, file: str, cwd: Path) -> dict:
    r = subprocess.run([sys.executable, str(ffs / "scripts" / "probe.py"), file, "--json"], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(r.stderr or r.stdout)
    d = json.loads(r.stdout)
    v = d.get("video") or {}
    return {"duration_s": float(d["duration"]), "fps": float(v.get("fps") or 0), "width": int(v.get("width") or 0), "height": int(v.get("height") or 0)}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe"); p.add_argument("plan"); p.add_argument("shot"); p.add_argument("file")
    p = sub.add_parser("snap"); p.add_argument("plan"); p.add_argument("--beats", required=True)
    p.add_argument("--tolerance", type=float)
    p = sub.add_parser("timeline"); p.add_argument("plan"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("composite"); p.add_argument("plan"); p.add_argument("--shot")
    p = sub.add_parser("build"); p.add_argument("plan")
    p = sub.add_parser("render"); p.add_argument("plan")
    a = ap.parse_args(argv)

    plan = vplan.load_plan(a.plan)
    project = vplan.project_dir(a.plan)
    try:
        if a.cmd == "probe":
            shot = vplan.get_shot(plan, a.shot)
            shot["outputs"]["probe"] = _probe(_ffs_dir(project), a.file, project)
            vplan.save_plan(plan, a.plan)
            print(json.dumps(shot["outputs"]["probe"]))
            return 0
        if a.cmd == "snap":
            beats = json.loads(Path(a.beats).read_text(encoding="utf-8"))["beats"]
            shots = [s for _, s in iter_shots(plan)]
            _, xf = project_transition(plan)
            planned = []
            for s in shots:
                e = _edit(s) or {}
                trim = e.get("trim")
                planned.append(float(trim[1] - trim[0]) if trim else float(s["duration_s"]))
            new = snap_durations(planned, [xf] * len(shots), beats, a.tolerance)
            for s, d in zip(shots, new):
                e = _edit(s)
                if e is None:
                    e = {"kind": "edit", "trim": None, "target_duration_s": None, "transition_out": None}
                    s["layers"].append(e)
                e["target_duration_s"] = d
            vplan.save_plan(plan, a.plan)
            print(json.dumps({s["id"]: d for s, d in zip(shots, new)}))
            return 0
        if a.cmd in ("build", "render"):
            issues = quality_issues(plan)
            if issues:
                raise PlanError(issues)
        if a.cmd == "timeline":
            t = compute_timeline(plan)
            print(json.dumps([asdict(x) for x in t], indent=2) if a.json else
                  "\n".join(f"{x.shot_id:8} start {x.start_s:8.3f}  dur {x.duration_s:7.3f}" for x in t))
            return 0
        ffs = _ffs_dir(project)
        work = project / "build"
        work.mkdir(exist_ok=True)
        if a.cmd == "composite":
            for _, shot in iter_shots(plan):
                if a.shot and shot["id"] != a.shot:
                    continue
                if plan["project"].get("mode") == "quality" and _is_gflow_shot(shot):
                    shot["outputs"]["footage_probe"] = _probe(ffs, shot["outputs"]["footage"], project)
                    vplan.save_plan(plan, a.plan)
                    issues = quality_issues(plan, {shot["id"]})
                    if issues:
                        raise PlanError(issues)
                steps = shot_steps(plan, shot, ffs, sys.executable, Path("build"))
                for st in steps:
                    _run(st, project)
                final = steps[-1][steps[-1].index("-o") + 1] if steps else (shot["outputs"].get("trimmed") or shot["outputs"]["footage"])
                shot["outputs"]["composited"] = final
                shot["outputs"]["probe"] = _probe(ffs, final, project)
                shot["status"] = "composited"
                vplan.save_plan(plan, a.plan)
            return 0
        check_audio_inputs(plan, project)
        timeline = compute_timeline(plan)
        events = sfx_events(plan, timeline)
        total = timeline[-1].start_s + timeline[-1].duration_s if timeline else 0
        stem = "build/sfx_stem.wav" if events else None
        stage_a = build_stage_a(plan, timeline)
        narr = plan["audio"]["narration"]
        mixed = "build/stage_a_mixed.mov" if narr["source"] != "none" and narr.get("file") else stage_a["output"]
        stage_b = build_stage_b(plan, mixed, stem)
        (project / "stage_a.render.json").write_text(json.dumps(stage_a, ensure_ascii=False, indent=2), encoding="utf-8")
        (project / "stage_b.render.json").write_text(json.dumps(stage_b, ensure_ascii=False, indent=2), encoding="utf-8")
        credits = write_credits(plan, project / "CREDITS.txt")
        render = [sys.executable, str(ffs / "scripts" / "render.py")]
        if a.cmd == "build":
            _run(render + ["stage_a.render.json", "--dry-run"], project)
            print(f"wrote stage_a.render.json, stage_b.render.json{', CREDITS.txt' if credits else ''}")
            return 0
        if a.cmd == "render":
            ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
            _run(render + ["stage_a.render.json", "--overwrite"], project)
            if mixed != stage_a["output"]:
                _run(narration_mix_argv(stage_a["output"], narr["file"], mixed, ffmpeg), project)
            if events:
                _run(sfx_stem_argv(events, total, stem, ffmpeg), project)
            _run(render + ["stage_b.render.json", "--overwrite"], project)
            print("final.mp4 written" + (" with CREDITS.txt" if credits else ""))
            return 0
    except PlanError as e:
        for i in e.issues:
            print(f"ERROR {i.code}: {i.message}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
