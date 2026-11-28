#!/usr/bin/env python3
"""Credit ledger: record every paid call, and gate the next batch against the approved budget.

  ledger.py init PLAN [--balance N]
  ledger.py record PLAN --budget flow|hyperframes --shot S (--gflow-json FILE | --credits N (--ok|--failed))
  ledger.py gate PLAN --budget B --next-cost N [--shots s1,s2] [--remaining N] [--json]
        exit 0 = continue, 10 = ask the user, 20 = stop
  ledger.py raise PLAN --budget B --to N
  ledger.py ack PLAN --budget B
  ledger.py reconcile PLAN --balance N
  ledger.py summary PLAN [--json]
  ledger.py hf-limit PLAN --dir DIR      write .hyperframes/credit-limit.json into a HyperFrames project dir

Two budgets: "flow" (gflow video credits, always) and "hyperframes" (generated music, only when
the user asked for it). `.hyperframes/credit-limit.json` is always written so HyperFrames refuses
paid calls on its own. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import vplan

MAX_PAID_ATTEMPTS = 2
BUDGETS = ("flow", "hyperframes")
_SPEND_KINDS = ("charge", "reconcile")


def _ledger_path(plan_path) -> Path:
    return vplan.project_dir(plan_path) / "ledger.jsonl"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(ledger_path: Path) -> list[dict]:
    if not Path(ledger_path).exists():
        return []
    with open(ledger_path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _append(ledger_path: Path, entry: dict) -> dict:
    row = {"ts": _now(), "budget": None, "kind": None, "shot_id": None, "credits": 0.0, "ok": None,
           "attempt": None, "source": None, "note": None, "balance": None}
    row.update(entry)
    with open(ledger_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def write_hf_credit_limit(project_dir: Path, credits: int) -> Path:
    d = Path(project_dir) / ".hyperframes"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "credit-limit.json"
    p.write_text(json.dumps({"credits": int(credits)}) + "\n", encoding="utf-8")
    return p


def init(plan_path, start_balance: float | None = None) -> Path:
    plan = vplan.load_plan(plan_path)
    lp = _ledger_path(plan_path)
    write_hf_credit_limit(lp.parent, plan["budget"]["hyperframes_credits"])
    if not any(r["kind"] == "init" for r in _read(lp)):
        _append(lp, {"kind": "init", "budget": "flow", "source": "user", "balance": start_balance})
    return lp


def parse_gflow_result(obj: dict) -> tuple[float | None, bool, str]:
    """(credits, ok, charged) from a gflow --json result; charged is "yes", "no" or "unknown"."""
    if obj.get("status") == "ok":
        if obj.get("quoted_credits") is not None:
            credits = float(obj["quoted_credits"])
            return credits, True, "yes" if credits > 0 else "no"
        if str(obj.get("command", "")).startswith("video") or "videos" in obj:
            return None, True, "unknown"  # a finished video with no readable price: reconcile from the balance
        return 0.0, True, "no"  # images spend no credits
    err = obj.get("error") or {}
    charged = {"yes": "yes", "no": "no"}.get(err.get("charged"), "unknown")
    credits = float(err["quoted"]) if charged == "yes" and err.get("quoted") is not None else None
    return credits, False, charged


def spent(ledger_path, budget: str) -> float:
    return sum(float(r["credits"] or 0) for r in _read(Path(ledger_path))
               if r["budget"] == budget and r["kind"] in _SPEND_KINDS)


def record_charge(plan_path, budget: str, shot_id: str | None, credits: float, ok: bool,
                  source: str, note: str | None = None) -> dict:
    lp = _ledger_path(plan_path)
    attempt = None
    if budget == "flow" and shot_id and credits > 0:
        plan = vplan.load_plan(plan_path)
        shot = vplan.get_shot(plan, shot_id)
        shot["attempts"] = int(shot.get("attempts", 0)) + 1
        attempt = shot["attempts"]
        vplan.save_plan(plan, plan_path)
    return _append(lp, {"kind": "charge", "budget": budget, "shot_id": shot_id, "credits": float(credits),
                        "ok": ok, "attempt": attempt, "source": source, "note": note})


def _limit(plan: dict, budget: str) -> float:
    return float(plan["budget"]["credits"] if budget == "flow" else plan["budget"]["hyperframes_credits"])


def _warn_acknowledged(rows: list[dict], budget: str) -> bool:
    acked = False
    for r in rows:
        if r["budget"] != budget:
            continue
        if r["kind"] == "ack_warn":
            acked = True
        elif r["kind"] == "budget_change":
            acked = False
    return acked


@dataclass
class Gate:
    decision: str  # continue | ask | stop
    spent: float
    limit: float
    next_cost: float
    message: str


def gate(plan_path, budget: str, next_cost: float, shot_ids=(), remaining: float | None = None) -> Gate:
    plan = vplan.load_plan(plan_path)
    lp = _ledger_path(plan_path)
    rows = _read(lp)
    used = spent(lp, budget)
    limit = _limit(plan, budget)
    warn_at = float(plan["budget"].get("warn_at", 0.8))

    def g(decision, message=""):
        return Gate(decision, used, limit, next_cost, message)

    if os.environ.get("BEST_CREATOR_NO_SPEND") == "1" and next_cost > 0:
        return g("stop", "No-spend mode: paid generation is disabled.")
    if budget == "hyperframes" and limit <= 0 and next_cost > 0:
        return g("stop", "Generated music was not requested; use a free source.")
    for sid in shot_ids:
        shot = vplan.get_shot(plan, sid)
        if int(shot.get("attempts", 0)) >= MAX_PAID_ATTEMPTS:
            return g("ask", f"Shot {sid} has used both of its {MAX_PAID_ATTEMPTS} paid attempts. Reword it, switch it to "
                            "HyperFrames or a user file, or approve another attempt?")
    crossing = used + next_cost > limit
    warning = limit > 0 and used >= warn_at * limit and not _warn_acknowledged(rows, budget)
    if crossing or warning:
        suggest = math.ceil((used + (remaining if remaining is not None else next_cost)) / 50) * 50
        n = len(shot_ids)
        batch = f"the next batch ({n} shot{'s' if n != 1 else ''})" if shot_ids else "the next batch"
        return g("ask", f"Spent {used:g} of {limit:g} credits; {batch} needs ~{next_cost:g}. Raise the budget to "
                        f"{suggest:g}, simplify shots, or switch some shots to animation?")
    return g("continue")


def set_budget(plan_path, budget: str, new_limit: float) -> None:
    plan = vplan.load_plan(plan_path)
    key = "credits" if budget == "flow" else "hyperframes_credits"
    old = plan["budget"][key]
    plan["budget"][key] = new_limit
    vplan.save_plan(plan, plan_path)
    lp = _ledger_path(plan_path)
    if budget == "hyperframes":
        write_hf_credit_limit(lp.parent, int(new_limit))
    _append(lp, {"kind": "budget_change", "budget": budget, "source": "user", "credits": 0.0,
                 "note": f"{old:g} -> {new_limit:g}"})


def ack_warning(plan_path, budget: str) -> None:
    _append(_ledger_path(plan_path), {"kind": "ack_warn", "budget": budget, "source": "user"})


def reconcile(plan_path, balance_now: float) -> float:
    lp = _ledger_path(plan_path)
    start = next((r["balance"] for r in _read(lp) if r["kind"] == "init"), None)
    if start is None:
        raise ValueError("no start balance recorded; run `ledger.py init PLAN --balance N` first")
    gap = float(start) - float(balance_now) - spent(lp, "flow")
    if gap <= 0:
        return 0.0
    _append(lp, {"kind": "reconcile", "budget": "flow", "credits": gap, "source": "balance-diff",
                 "balance": balance_now, "note": "spend not recorded by an earlier session"})
    return gap


def summary(plan_path) -> dict:
    plan = vplan.load_plan(plan_path)
    lp = _ledger_path(plan_path)
    return {b: {"spent": spent(lp, b), "limit": _limit(plan, b)} for b in BUDGETS}


# ---- CLI ---------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("plan"); p.add_argument("--balance", type=float)
    p = sub.add_parser("record"); p.add_argument("plan"); p.add_argument("--budget", choices=BUDGETS, required=True)
    p.add_argument("--shot"); p.add_argument("--gflow-json"); p.add_argument("--credits", type=float)
    p.add_argument("--ok", action="store_true"); p.add_argument("--failed", action="store_true")
    p = sub.add_parser("gate"); p.add_argument("plan"); p.add_argument("--budget", choices=BUDGETS, required=True)
    p.add_argument("--next-cost", type=float, required=True); p.add_argument("--shots", default="")
    p.add_argument("--remaining", type=float); p.add_argument("--json", action="store_true")
    p = sub.add_parser("raise"); p.add_argument("plan"); p.add_argument("--budget", choices=BUDGETS, required=True)
    p.add_argument("--to", type=float, required=True)
    p = sub.add_parser("ack"); p.add_argument("plan"); p.add_argument("--budget", choices=BUDGETS, required=True)
    p = sub.add_parser("reconcile"); p.add_argument("plan"); p.add_argument("--balance", type=float, required=True)
    p = sub.add_parser("summary"); p.add_argument("plan"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("hf-limit"); p.add_argument("plan"); p.add_argument("--dir", required=True)
    a = ap.parse_args(argv)

    if a.cmd == "init":
        print(f"ledger: {init(a.plan, a.balance)}")
        return 0
    if a.cmd == "record":
        if a.gflow_json:
            with open(a.gflow_json, encoding="utf-8") as f:
                credits, ok, charged = parse_gflow_result(json.load(f))
            if charged == "unknown":
                print("gflow cannot say whether this call was billed. Read the balance with "
                      "`gflow credits user --json`, then run `ledger.py reconcile PLAN --balance N`.")
                return 10
            if charged == "no":
                print("not charged; nothing recorded")
                return 0
            record_charge(a.plan, a.budget, a.shot, credits or 0, ok, "gflow-json")
        else:
            if a.credits is None or a.ok == a.failed:
                ap.error("record needs --gflow-json, or --credits with exactly one of --ok/--failed")
            record_charge(a.plan, a.budget, a.shot, a.credits, a.ok, "manual")
        s = summary(a.plan)[a.budget]
        print(f"recorded; {a.budget} spent {s['spent']:g} of {s['limit']:g}")
        return 0
    if a.cmd == "gate":
        shots = [s for s in a.shots.split(",") if s]
        res = gate(a.plan, a.budget, a.next_cost, shots, a.remaining)
        print(json.dumps(asdict(res), ensure_ascii=False) if a.json else (res.message or "continue"))
        return {"continue": 0, "ask": 10, "stop": 20}[res.decision]
    if a.cmd == "raise":
        set_budget(a.plan, a.budget, a.to)
        print(f"{a.budget} budget is now {a.to:g}")
        return 0
    if a.cmd == "ack":
        ack_warning(a.plan, a.budget)
        print("warning acknowledged until the next batch would cross the limit")
        return 0
    if a.cmd == "reconcile":
        gap = reconcile(a.plan, a.balance)
        print(f"recorded {gap:g} unaccounted credits" if gap else "ledger matches the balance")
        return 0
    if a.cmd == "hf-limit":
        plan = vplan.load_plan(a.plan)
        print(write_hf_credit_limit(Path(a.dir), plan["budget"]["hyperframes_credits"]))
        return 0
    if a.cmd == "summary":
        s = summary(a.plan)
        print(json.dumps(s, indent=2) if a.json else "\n".join(f"{b}: {v['spent']:g} of {v['limit']:g}" for b, v in s.items()))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
