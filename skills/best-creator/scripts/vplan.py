"""The video plan file (video-plan.json): load, save, structural validation, shot helpers.

Standard library only. Routing rules (which tool may do what) live in plan.py; this module
only checks shape: required fields, types, enums and unique ids.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 1
STATUSES: tuple[str, ...] = (
    "planned", "still_generated", "still_approved", "generated", "qa_passed", "composited",
)


@dataclass(frozen=True)
class Issue:
    level: str  # "error" | "warning"
    path: str
    code: str
    message: str


class PlanError(Exception):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(f"{i.path}: {i.message}" for i in issues))


def load_plan(path: str | os.PathLike) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise PlanError([Issue("error", "$", "JSON_INVALID", f"not valid JSON: {e}")]) from e


def save_plan(plan: dict, path: str | os.PathLike) -> None:
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".video-plan.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def project_dir(plan_path: str | os.PathLike) -> Path:
    return Path(plan_path).resolve().parent


def iter_shots(plan: dict) -> Iterator[tuple[dict, dict]]:
    for chapter in plan.get("chapters", []):
        for shot in chapter.get("shots", []):
            yield chapter, shot


def get_shot(plan: dict, shot_id: str) -> dict:
    for _, shot in iter_shots(plan):
        if shot.get("id") == shot_id:
            return shot
    raise KeyError(shot_id)


def set_status(plan: dict, shot_id: str, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}; expected one of {', '.join(STATUSES)}")
    get_shot(plan, shot_id)["status"] = status


# ---- structural validation -------------------------------------------------------------

NUM = (int, float)
_ENUMS = {
    "aspect": ("16:9", "9:16", "1:1", "4:5"),
    "lane": ("A", "B", "unavailable"),
    "narration": ("user", "gflow-tts", "hyperframes-tts", "none"),
    "music": ("user", "heygen-catalog", "none"),  # never "generated": HyperFrames spends no credits
    "project_mode": ("balanced", "quality"),
    "captions": ("hyperframes", "ffmpeg", "none"),
    "character": ("gflow-character", "reference-image"),
    "kind": ("footage", "overlay", "edit"),
    "footage_tool": ("gflow", "user", "hyperframes"),
    "overlay_tool": ("hyperframes", "ffmpeg-graphics"),
    "mode": ("t2v", "i2v", "r2v", "extend"),
    "transition": ("cut", "crossfade"),
    "scene": ("keep", "keep-low", "strip"),
    "sfx_source": ("bundled", "openverse", "heygen", "user"),
}


class _V:
    def __init__(self) -> None:
        self.issues: list[Issue] = []

    def err(self, path: str, code: str, msg: str) -> None:
        self.issues.append(Issue("error", path, code, msg))

    def obj(self, d: Any, path: str) -> dict | None:
        if not isinstance(d, dict):
            self.err(path, "TYPE", "expected an object")
            return None
        return d

    def field(self, d: dict, key: str, path: str, types, *, required: bool = True,
              nullable: bool = False, enum: tuple | None = None) -> Any:
        p = f"{path}.{key}" if path else key
        if key not in d:
            if required:
                self.err(p, "REQUIRED", "missing")
            return None
        v = d[key]
        if v is None:
            if not nullable:
                self.err(p, "TYPE", "must not be null")
            return None
        if isinstance(v, bool) and bool not in (types if isinstance(types, tuple) else (types,)):
            self.err(p, "TYPE", f"expected {_tname(types)}, got bool")
            return None
        if not isinstance(v, types):
            self.err(p, "TYPE", f"expected {_tname(types)}, got {type(v).__name__}")
            return None
        if isinstance(v, float) and not math.isfinite(v):
            self.err(p, "RANGE", "must be a finite number")
            return None
        if enum is not None and v not in enum:
            self.err(p, "ENUM", f"{v!r} is not one of {', '.join(enum)}")
            return None
        return v


def _tname(types) -> str:
    types = types if isinstance(types, tuple) else (types,)
    names = {int: "number", float: "number", str: "string", bool: "boolean", list: "list", dict: "object"}
    return "/".join(sorted({names.get(t, t.__name__) for t in types}))


def validate_structure(plan: dict) -> list[Issue]:
    v = _V()
    if v.obj(plan, "$") is None:
        return v.issues
    sv = v.field(plan, "schema_version", "", int)
    if sv is not None and sv != SCHEMA_VERSION:
        v.err("schema_version", "ENUM", f"expected {SCHEMA_VERSION}")

    proj = v.obj(plan.get("project"), "project") if "project" in plan else v.err("project", "REQUIRED", "missing")
    if proj is not None:
        v.field(proj, "title", "project", str)
        v.field(proj, "aspect", "project", str, enum=_ENUMS["aspect"])
        v.field(proj, "fps", "project", NUM)
        res = v.field(proj, "resolution", "project", str)
        if res is not None and not _is_resolution(res):
            v.err("project.resolution", "FORMAT", "expected WIDTHxHEIGHT, e.g. 1920x1080")
        v.field(proj, "platform", "project", str)
        v.field(proj, "target_length_s", "project", NUM)
        v.field(proj, "mode", "project", str, required=False, enum=_ENUMS["project_mode"])

    gf = v.obj(plan.get("gflow"), "gflow") if "gflow" in plan else v.err("gflow", "REQUIRED", "missing")
    if gf is not None:
        v.field(gf, "lane", "gflow", str, enum=_ENUMS["lane"])

    bud = v.obj(plan.get("budget"), "budget") if "budget" in plan else v.err("budget", "REQUIRED", "missing")
    if bud is not None:
        n = v.field(bud, "credits", "budget", NUM)
        if n is not None and n < 0:
            v.err("budget.credits", "RANGE", "must be >= 0")
        hf = v.field(bud, "hyperframes_credits", "budget", NUM, required=False)
        if hf is not None and hf != 0:
            v.err("budget.hyperframes_credits", "HF_CREDITS_FORBIDDEN",
                  "HyperFrames never spends credits in this skill: set it to 0 or remove it")
        w = v.field(bud, "warn_at", "budget", NUM)
        if w is not None and not 0 < w <= 1:
            v.err("budget.warn_at", "RANGE", "must be in (0, 1]")

    aud = v.obj(plan.get("audio"), "audio") if "audio" in plan else v.err("audio", "REQUIRED", "missing")
    if aud is not None:
        nar = v.obj(aud.get("narration"), "audio.narration") if "narration" in aud else v.err("audio.narration", "REQUIRED", "missing")
        if nar is not None:
            v.field(nar, "source", "audio.narration", str, enum=_ENUMS["narration"])
            v.field(nar, "file", "audio.narration", str, required=False, nullable=True)
            v.field(nar, "script", "audio.narration", str, required=False, nullable=True)
        mus = v.obj(aud.get("music"), "audio.music") if "music" in aud else v.err("audio.music", "REQUIRED", "missing")
        if mus is not None:
            if mus.get("source") == "generated":
                v.err("audio.music.source", "HF_CREDITS_FORBIDDEN",
                      "generated music costs HyperFrames credits, which this skill never spends: use the user's file, the free HeyGen catalog, or none")
            else:
                v.field(mus, "source", "audio.music", str, enum=_ENUMS["music"])
            for k in ("file", "mood", "attribution"):
                v.field(mus, k, "audio.music", str, required=False, nullable=True)
            v.field(mus, "beat_snap", "audio.music", bool, required=False)
        v.field(aud, "captions", "audio", str, enum=_ENUMS["captions"])

    chars = v.field(plan, "characters", "", list, required=False)
    for i, c in enumerate(chars or []):
        p = f"characters[{i}]"
        if v.obj(c, p) is not None:
            v.field(c, "name", p, str)
            v.field(c, "source", p, str, enum=_ENUMS["character"])
            v.field(c, "ref", p, str, required=False, nullable=True)

    chapters = v.field(plan, "chapters", "", list)
    seen: dict[str, str] = {}
    for ci, ch in enumerate(chapters or []):
        cp = f"chapters[{ci}]"
        if v.obj(ch, cp) is None:
            continue
        cid = v.field(ch, "id", cp, str)
        if cid is not None:
            _unique(v, seen, cid, f"{cp}.id")
        shots = v.field(ch, "shots", cp, list)
        for si, shot in enumerate(shots or []):
            _validate_shot(v, shot, f"{cp}.shots[{si}]", seen)
    return v.issues


def _unique(v: _V, seen: dict[str, str], ident: str, path: str) -> None:
    if ident in seen:
        v.err(path, "DUPLICATE_ID", f"id {ident!r} already used at {seen[ident]}")
    else:
        seen[ident] = path


def _is_resolution(s: str) -> bool:
    parts = s.lower().split("x")
    return len(parts) == 2 and all(p.isdigit() and int(p) > 0 for p in parts)


def _validate_shot(v: _V, shot: Any, sp: str, seen: dict[str, str]) -> None:
    if v.obj(shot, sp) is None:
        return
    sid = v.field(shot, "id", sp, str)
    if sid is not None:
        _unique(v, seen, sid, f"{sp}.id")
    d = v.field(shot, "duration_s", sp, NUM)
    if d is not None and d <= 0:
        v.err(f"{sp}.duration_s", "RANGE", "must be > 0")
    v.field(shot, "description", sp, str)
    v.field(shot, "status", sp, str, enum=STATUSES)
    a = v.field(shot, "attempts", sp, int, required=False)
    if a is not None and a < 0:
        v.err(f"{sp}.attempts", "RANGE", "must be >= 0")

    layers = v.field(shot, "layers", sp, list)
    for li, layer in enumerate(layers or []):
        lp = f"{sp}.layers[{li}]"
        if v.obj(layer, lp) is None:
            continue
        kind = v.field(layer, "kind", lp, str, enum=_ENUMS["kind"])
        if kind == "footage":
            tool = v.field(layer, "tool", lp, str, enum=_ENUMS["footage_tool"])
            if tool == "gflow":
                v.field(layer, "mode", lp, str, enum=_ENUMS["mode"])
                v.field(layer, "model", lp, str)
                v.field(layer, "character", lp, str, required=False, nullable=True)
                v.field(layer, "resolution", lp, str, required=False, nullable=True, enum=("360p", "720p"))
                refs = v.field(layer, "refs", lp, list, required=False)
                for ri, r in enumerate(refs or []):
                    rp = f"{lp}.refs[{ri}]"
                    if v.obj(r, rp) is not None:
                        v.field(r, "file", rp, str)
                        v.field(r, "face", rp, bool)
            if tool == "user":
                v.field(layer, "file", lp, str)
            for k in ("still", "file", "brief"):
                v.field(layer, k, lp, str, required=False, nullable=True)
        elif kind == "overlay":
            v.field(layer, "tool", lp, str, enum=_ENUMS["overlay_tool"])
            v.field(layer, "brief", lp, str)
        elif kind == "edit":
            trim = v.field(layer, "trim", lp, list, required=False, nullable=True)
            if trim is not None and (len(trim) != 2 or not all(isinstance(t, NUM) and not isinstance(t, bool) for t in trim)):
                v.err(f"{lp}.trim", "TYPE", "expected [in_s, out_s]")
            v.field(layer, "target_duration_s", lp, NUM, required=False, nullable=True)
            tr = v.field(layer, "transition_out", lp, dict, required=False, nullable=True)
            if tr is not None:
                v.field(tr, "type", f"{lp}.transition_out", str, enum=_ENUMS["transition"])
                v.field(tr, "duration_s", f"{lp}.transition_out", NUM)

    snd = v.field(shot, "sound", sp, dict)
    if snd is not None:
        v.field(snd, "scene", f"{sp}.sound", str, enum=_ENUMS["scene"])
        sfx = v.field(snd, "sfx", f"{sp}.sound", list)
        for xi, x in enumerate(sfx or []):
            xp = f"{sp}.sound.sfx[{xi}]"
            if v.obj(x, xp) is None:
                continue
            v.field(x, "name", xp, str)
            v.field(x, "at_s", xp, NUM)
            v.field(x, "cue", xp, str, required=False, nullable=True)
            v.field(x, "source", xp, str, enum=_ENUMS["sfx_source"])
            v.field(x, "file", xp, str, required=False, nullable=True)
            v.field(x, "attribution", xp, str, required=False, nullable=True)

    v.field(shot, "outputs", sp, dict)
