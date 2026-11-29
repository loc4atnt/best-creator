#!/usr/bin/env python3
"""Validate a video plan against the routing rules, estimate Flow credits, and say what to do next.

  plan.py validate PLAN [--json]     exit 0 = no errors, 1 = errors
        project.mode "quality" also warns when a shot could use a better Flow model
  plan.py estimate PLAN [--json]
  plan.py next PLAN [--json]
  plan.py status PLAN SHOT STATUS

Standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import vplan
from vplan import Issue, iter_shots

HERE = Path(__file__).resolve().parent
MAX_ATTEMPTS_FOR_WORST_CASE = 2
DRAWABLE_WORDS = (
    "diagram", "chart", "graph", "infographic", "arrow", "title card", "lower third",
    "text animation", "logo animation", "map animation",
)


def load_facts(path: str | Path | None = None) -> dict:
    with open(path or HERE / "tool_facts.json", encoding="utf-8") as f:
        return json.load(f)


def _gflow_footage(shot: dict) -> dict | None:
    for layer in shot.get("layers", []):
        if layer.get("kind") == "footage" and layer.get("tool") == "gflow":
            return layer
    return None


def _edit(shot: dict) -> dict | None:
    for layer in shot.get("layers", []):
        if layer.get("kind") == "edit":
            return layer
    return None


def _allowed_duration(model: str, duration: float, lane: str, facts: dict) -> bool:
    m = facts.get("models", {}).get(model)
    if m is None:
        return True  # unknown model: gflow itself will refuse; nothing to check here
    if lane == "B" and m.get("lane_b_durations") == "default-only":
        return duration == facts.get("veo_default_duration_s", 8)
    d = m.get("durations")
    if isinstance(d, list):
        return duration in d
    if isinstance(d, dict):
        return d.get("min", 0) <= duration <= d.get("max", float("inf"))
    return True


def clip_cost(model: str, duration_s: float, facts: dict, resolution: str | None = None) -> float:
    table = facts.get("video_credits", {})
    rate = table.get(model) or table.get("_fallback") or {"per_clip": 0}
    if "per_second_by_resolution" in rate:
        res = resolution or facts.get("default_resolution", "720p")
        return rate["per_second_by_resolution"][res] * duration_s
    if "per_second" in rate:
        return rate["per_second"] * duration_s
    return rate.get("per_clip", 0)


def _layer_cost(layer: dict, duration_s: float, facts: dict) -> float:
    return clip_cost(layer["model"], duration_s, facts, layer.get("resolution"))


def _refs_needed(layer: dict) -> int:
    return len(layer.get("refs") or []) + (1 if layer.get("character") else 0)


def _retired(model: str, facts: dict, today: str) -> bool:
    r = facts.get("models", {}).get(model, {}).get("retires_on")
    return bool(r) and today >= r


def best_model(shot: dict, lane: str, facts: dict, today: str | None = None) -> str | None:
    """Quality mode: the highest-ranked Flow model that can make this shot and is not retired."""
    today = today or date.today().isoformat()
    layer = _gflow_footage(shot)
    if layer is None:
        return None
    for model in facts.get("modes", {}).get("quality", {}).get("video_rank", []):
        m = facts.get("models", {}).get(model, {})
        if _retired(model, facts, today):
            continue
        if _refs_needed(layer) > m.get("max_refs", 0):
            continue
        if not _allowed_duration(model, shot["duration_s"], lane, facts):
            continue
        return model
    return None


def validate(plan: dict, facts: dict, today: str | None = None) -> list[Issue]:
    today = today or date.today().isoformat()
    issues = vplan.validate_structure(plan)
    if any(i.level == "error" for i in issues):
        return issues  # routing rules assume a well-formed plan
    lane = plan["gflow"]["lane"]
    mode = plan["project"].get("mode")
    chars = {c["name"]: c for c in plan.get("characters", [])}
    total_len = 0.0
    shots = list(iter_shots(plan))

    def add(level, path, code, msg):
        issues.append(Issue(level, path, code, msg))

    for ci, chapter in enumerate(plan["chapters"]):
        for si, shot in enumerate(chapter["shots"]):
            sp = f"chapters[{ci}].shots[{si}]"
            dur = shot["duration_s"]
            edit = _edit(shot)
            trim = edit.get("trim") if edit else None
            seg = (trim[1] - trim[0]) if trim else dur
            xfade = 0.0
            if edit and edit.get("transition_out") and edit["transition_out"]["type"] == "crossfade":
                xfade = edit["transition_out"]["duration_s"]
            total_len += seg - xfade
            for li, layer in enumerate(shot["layers"]):
                lp = f"{sp}.layers[{li}]"
                if layer["kind"] == "overlay" and layer["tool"] == "ffmpeg-graphics":
                    add("warning", lp, "OVERLAY_FALLBACK", "overlays belong to HyperFrames; ffmpeg graphics is a fallback only when HyperFrames is unavailable")
                if layer["kind"] != "footage" or layer["tool"] != "gflow":
                    continue
                text = f"{layer.get('brief') or ''} {shot['description']}".lower()
                if any(w in text for w in DRAWABLE_WORDS):
                    add("warning", lp, "ROUTE_DRAWABLE_ON_GFLOW", "this looks drawable: make it with HyperFrames instead of paid gflow footage")
                if lane == "unavailable":
                    add("error", lp, "GFLOW_UNAVAILABLE", "gflow is not available in this workspace; use HyperFrames or a user file")
                if not _allowed_duration(layer["model"], dur, lane, facts):
                    add("error", f"{sp}.duration_s", "MODEL_DURATION", f"{layer['model']} cannot make a {dur:g} s clip" + (" on this account (lane B: Veo uses Flow's default length only)" if lane == "B" else ""))
                if layer["model"] not in facts.get("video_credits", {}):
                    add("warning", f"{lp}.model", "UNPRICED_MODEL", f"no measured price for {layer['model']}; the estimate uses a {clip_cost(layer['model'], dur, facts):g}-credit fallback — get a live quote with --max-credits 0")
                model_facts = facts.get("models", {}).get(layer["model"], {})
                if _retired(layer["model"], facts, today):
                    add("error", f"{lp}.model", "MODEL_RETIRED", f"{layer['model']} was retired on {model_facts['retires_on']}; choose another model")
                elif model_facts.get("retires_on"):
                    add("warning", f"{lp}.model", "MODEL_RETIRING", f"{layer['model']} retires on {model_facts['retires_on']}: generate this shot before then" + ("" if mode == "quality" else "; prefer veo-lite or omni-1.2-flash"))
                if layer["model"] in facts.get("models", {}) and _refs_needed(layer) > model_facts.get("max_refs", 0):
                    add("error", lp, "REFS_OVER_CAP", f"{layer['model']} takes {model_facts.get('max_refs', 0)} reference image(s); this layer needs {_refs_needed(layer)} (a character counts as one)")
                if mode == "quality":
                    best = best_model(shot, lane, facts, today)
                    rank = facts.get("modes", {}).get("quality", {}).get("video_rank", [])
                    if best and layer["model"] != best and (layer["model"] not in rank or rank.index(layer["model"]) > rank.index(best)):
                        add("warning", f"{lp}.model", "NOT_BEST_MODEL", f"quality mode: {best} can make this shot and is better than {layer['model']}")
                    if model_facts.get("resolutions") and layer.get("resolution") != facts["modes"]["quality"].get("resolution", "720p"):
                        add("warning", f"{lp}.resolution", "QUALITY_RESOLUTION", f"quality mode: set resolution {facts['modes']['quality'].get('resolution', '720p')} (Flow's own default is 360p)")
                res = layer.get("resolution")
                if res and not facts.get("models", {}).get(layer["model"], {}).get("resolutions"):
                    add("error", f"{lp}.resolution", "RESOLUTION_UNSUPPORTED", f"{layer['model']} has no resolution choice; remove `resolution`")
                elif res == "360p":
                    add("warning", f"{lp}.resolution", "LOW_RESOLUTION", "360p is draft quality; use 720p for anything published")
                faces = (1 if layer.get("character") else 0) + sum(1 for r in layer.get("refs", []) if r.get("face"))
                if faces > facts.get("max_face_refs", 1):
                    add("error", lp, "TWO_FACE_REFS", f"{faces} face-bearing references in one generation; gflow allows {facts.get('max_face_refs', 1)}")
                if lane == "B":
                    c = chars.get(layer.get("character") or "")
                    if c and c["source"] == "gflow-character":
                        add("error", lp, "LANE_B_UNSUPPORTED", "Flow Characters do not work on this account (lane B); use a reference-image character")
                    if layer.get("mode") == "extend":
                        add("error", lp, "LANE_B_UNSUPPORTED", "multi-segment video extend does not work on this account (lane B)")
            if trim and not (0 <= trim[0] < trim[1] <= dur):
                add("error", f"{sp}.layers.trim", "TRIM_INVALID", f"trim {trim} must satisfy 0 <= in < out <= {dur:g}")
            for xi, sfx in enumerate(shot["sound"]["sfx"]):
                xp = f"{sp}.sound.sfx[{xi}]"
                if not 0 <= sfx["at_s"] < dur:
                    add("error", f"{xp}.at_s", "SFX_OUT_OF_SHOT", f"{sfx['at_s']:g} s is outside the {dur:g} s shot")
                if sfx["source"] == "openverse" and not sfx.get("attribution"):
                    add("error", f"{xp}.attribution", "ATTRIBUTION_MISSING", "Openverse sounds need an attribution line for CREDITS.txt")

    kinds = set()
    for _, shot in shots[:-1]:
        e = _edit(shot) or {}
        t = e.get("transition_out") or {"type": "cut", "duration_s": 0}
        kinds.add((t["type"], float(t["duration_s"]) if t["type"] == "crossfade" else 0.0))
    if len(kinds) > 1:
        add("error", "chapters", "MIXED_TRANSITIONS", f"every shot must use the same transition (the renderer takes one for the whole edit); found {sorted(kinds)}")

    if mode == "quality":
        w, h = (int(x) for x in plan["project"]["resolution"].lower().split("x"))
        if min(w, h) < 1080:
            add("error", "project.resolution", "QUALITY_BELOW_1080", "quality mode delivers at least 1080p: use 1920x1080 (16:9) or 1080x1920 (9:16)")
    if mode is None and any(_gflow_footage(s) for _, s in shots):
        add("warning", "project.mode", "MODE_UNSET", "new plan: ask the user which direction they want — balanced (cheapest good footage) or quality (best Flow model) — and set project.mode; a plan approved before it existed is balanced: set it without asking")

    target = plan["project"]["target_length_s"]
    if shots and target > 0 and abs(total_len - target) > 0.1 * target:
        add("warning", "project.target_length_s", "LENGTH_OFF_TARGET", f"planned length {total_len:.1f} s is more than 10% away from the {target:g} s target")
    est = estimate(plan, facts)
    if est["total"] > plan["budget"]["credits"]:
        add("warning", "budget.credits", "OVER_BUDGET_ESTIMATE", f"estimated {est['total']:g} credits exceeds the budget of {plan['budget']['credits']:g}")
    return issues


def _rank(status: str) -> int:
    return vplan.STATUSES.index(status)


def estimate(plan: dict, facts: dict) -> dict:
    shots: dict[str, float] = {}
    remaining = 0.0
    for _, shot in iter_shots(plan):
        layer = _gflow_footage(shot)
        cost = _layer_cost(layer, shot["duration_s"], facts) if layer else 0
        shots[shot["id"]] = cost
        if _rank(shot["status"]) < _rank("generated"):
            remaining += cost
    total = sum(shots.values())
    return {"shots": shots, "total": total, "worst_case": total * MAX_ATTEMPTS_FOR_WORST_CASE, "remaining": remaining}


@dataclass
class Action:
    kind: str  # "stills" | "approve_stills" | "qa" | "video" | "produce" | "done"
    chapter_id: str | None
    shot_ids: list[str] = field(default_factory=list)
    estimated_credits: float = 0


def _chapter_action(chapter: dict, facts: dict) -> Action | None:
    shots = chapter["shots"]
    gflow = [s for s in shots if _gflow_footage(s)]
    by = lambda st: [s["id"] for s in gflow if s["status"] == st]  # noqa: E731
    if by("still_generated"):
        return Action("approve_stills", chapter["id"], by("still_generated"))
    if by("planned"):
        return Action("stills", chapter["id"], by("planned"))
    if by("generated"):
        return Action("qa", chapter["id"], by("generated"))
    if by("still_approved"):
        ids = by("still_approved")
        cost = sum(_layer_cost(_gflow_footage(s), s["duration_s"], facts) for s in gflow if s["id"] in ids)
        return Action("video", chapter["id"], ids, cost)
    others = [s["id"] for s in shots if not _gflow_footage(s) and _rank(s["status"]) < _rank("generated")]
    if others:
        return Action("produce", chapter["id"], others)
    return None


def _done(chapter: dict) -> bool:
    return all(_rank(s["status"]) >= _rank("qa_passed") for s in chapter["shots"])


def next_actions(plan: dict, facts: dict) -> list[Action]:
    open_chapters = [c for c in plan["chapters"] if not _done(c)]
    if not open_chapters:
        return [Action("done", None, [], 0)]
    actions: list[Action] = []
    first = open_chapters[0]
    act = _chapter_action(first, facts)
    if act:
        actions.append(act)
    stills_pending = any(_gflow_footage(s) and s["status"] in ("planned", "still_generated") for s in first["shots"])
    if not stills_pending and len(open_chapters) > 1:
        nxt = _chapter_action(open_chapters[1], facts)
        if nxt and nxt.kind in ("stills", "approve_stills"):
            actions.append(nxt)
    return actions or [Action("done", None, [], 0)]


# ---- CLI ---------------------------------------------------------------------------------

def _print_issues(issues: list[Issue]) -> None:
    if not issues:
        print("plan OK: no issues")
    for i in issues:
        print(f"{i.level.upper():7} {i.code:24} {i.path}: {i.message}")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "estimate", "next"):
        p = sub.add_parser(name)
        p.add_argument("plan")
        p.add_argument("--json", action="store_true")
    p = sub.add_parser("status")
    p.add_argument("plan")
    p.add_argument("shot")
    p.add_argument("status", choices=vplan.STATUSES)
    args = ap.parse_args(argv)

    try:
        plan = vplan.load_plan(args.plan)
    except vplan.PlanError as e:
        _print_issues(e.issues)
        return 1
    facts = load_facts()

    if args.cmd == "validate":
        issues = validate(plan, facts)
        errors = [i for i in issues if i.level == "error"]
        if args.json:
            print(json.dumps({"errors": [asdict(i) for i in errors],
                              "warnings": [asdict(i) for i in issues if i.level == "warning"]}, ensure_ascii=False, indent=2))
        else:
            _print_issues(issues)
        return 1 if errors else 0
    if vplan.validate_structure(plan):
        _print_issues(vplan.validate_structure(plan))
        return 1
    if args.cmd == "estimate":
        est = estimate(plan, facts)
        if args.json:
            print(json.dumps(est, ensure_ascii=False, indent=2))
        else:
            for sid, c in est["shots"].items():
                print(f"{sid:10} {c:g} credits")
            print(f"total {est['total']:g} · worst case (2 tries each) {est['worst_case']:g} · still to spend {est['remaining']:g}")
        return 0
    if args.cmd == "next":
        acts = next_actions(plan, facts)
        if args.json:
            print(json.dumps([asdict(a) for a in acts], ensure_ascii=False, indent=2))
        else:
            for a in acts:
                print(f"{a.kind:15} {a.chapter_id or '-':8} {', '.join(a.shot_ids)}" + (f"  (~{a.estimated_credits:g} credits)" if a.estimated_credits else ""))
        return 0
    if args.cmd == "status":
        try:
            vplan.set_status(plan, args.shot, args.status)
        except KeyError:
            print(f"no shot {args.shot!r} in the plan", file=sys.stderr)
            return 1
        vplan.save_plan(plan, args.plan)
        print(f"{args.shot} → {args.status}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
