#!/usr/bin/env python3
"""Credit ledger: record every paid call, and gate the next batch against the approved budget.

  ledger.py init PLAN (--balance N | --credits-json FILE) [--account EMAIL]
  ledger.py record PLAN --budget flow|hyperframes --shot S (--gflow-json FILE | --credits N (--ok|--failed))
        exit 0 = recorded (or nothing to record), 10 = gflow can't say if it charged: reconcile
  ledger.py gate PLAN --budget B --next-cost N [--shots s1,s2] [--remaining N] [--json]
        exit 0 = continue, 10 = ask the user, 20 = stop
  ledger.py raise PLAN --budget B --to N
  ledger.py ack PLAN --budget B            user said "carry on within this budget"
  ledger.py allow PLAN --shot S            user approved one more paid attempt for a shot
  ledger.py reconcile PLAN (--balance N | --credits-json FILE) [--account EMAIL]
  ledger.py resume PLAN (--balance N | --credits-json FILE)   after an interruption: record
        every gflow/*.json not yet in the ledger, then reconcile against the balance
  ledger.py summary PLAN [--json]
  ledger.py hf-limit PLAN --dir DIR [--music]   HyperFrames credit limit for one HyperFrames
        project folder: 0, or the generated-music cap for the one folder that makes the music

Two budgets: "flow" (gflow video credits, always) and "hyperframes" (generated music, only when
the user asked for it). Standard library only.
"""
from __future__ import annotations

import argparse
import codecs
import hashlib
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
RECONCILE_HINT = ("gflow cannot say whether this call was billed. Read the balance with "
                  "`gflow credits user --json > gflow/balance.json`, then run "
                  "`ledger.py reconcile PLAN --credits-json gflow/balance.json`.")


def _ledger_path(plan_path) -> Path:
    return vplan.project_dir(plan_path) / "ledger.jsonl"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(ledger_path: Path) -> list[dict]:
    """All rows; a line that cannot be parsed (a write cut short by a crash) is skipped."""
    path = Path(ledger_path)
    if not path.exists():
        return []
    rows = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                print(f"ledger: skipping unreadable line {n} in {path.name}", file=sys.stderr)
    return rows


def _append(ledger_path: Path, entry: dict) -> dict:
    row = {"ts": _now(), "budget": None, "kind": None, "shot_id": None, "credits": 0.0, "ok": None,
           "attempt": None, "source": None, "note": None, "balance": None, "ref": None}
    row.update(entry)
    path = Path(ledger_path)
    needs_newline = path.exists() and path.stat().st_size > 0 and path.read_bytes()[-1:] != b"\n"
    with open(path, "a", encoding="utf-8") as f:
        if needs_newline:
            f.write("\n")  # close a line a crash left half-written
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return row


def write_hf_credit_limit(project_dir: Path, credits: int) -> Path:
    d = Path(project_dir) / ".hyperframes"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "credit-limit.json"
    p.write_text(json.dumps({"credits": int(credits)}) + "\n", encoding="utf-8")
    return p


def _has_gflow(plan: dict) -> bool:
    return any(l.get("kind") == "footage" and l.get("tool") == "gflow"
               for _, s in vplan.iter_shots(plan) for l in s.get("layers", []))


def _start(rows: list[dict]) -> tuple[float | None, str | None]:
    for r in rows:
        if r["kind"] == "init" and r.get("balance") is not None:
            return float(r["balance"]), r.get("note")
    return None, None


def init(plan_path, start_balance: float | None = None, account: str | None = None) -> Path:
    plan = vplan.load_plan(plan_path)
    lp = _ledger_path(plan_path)
    rows = _read(lp)
    start, _ = _start(rows)
    if start_balance is None and start is None and _has_gflow(plan):
        raise ValueError("this plan uses gflow: start the ledger with the Flow balance "
                         "(`gflow credits user --json`, then `ledger.py init PLAN --credits-json FILE`)")
    write_hf_credit_limit(lp.parent, 0)
    has_init = any(r["kind"] == "init" for r in rows)
    if not has_init or (start is None and start_balance is not None):
        _append(lp, {"kind": "init", "budget": "flow", "source": "user", "balance": start_balance, "note": account})
    return lp


def read_gflow_json(path) -> dict | None:
    """A gflow --json result, whatever encoding the shell wrote it in; None if it can't be read."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return None
    enc = "utf-16" if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    try:
        obj = json.loads(raw.decode(enc))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return obj if isinstance(obj, dict) else None


def parse_gflow_result(obj: dict) -> tuple[float | None, bool, str]:
    """(credits, ok, charged) from a gflow --json result; charged is "yes", "no" or "unknown"."""
    if obj.get("status") == "ok":
        if obj.get("succeeded") is False:
            return None, False, "unknown"
        if obj.get("quoted_credits") is not None:
            credits = float(obj["quoted_credits"])
            return credits, True, "yes" if credits > 0 else "no"
        if str(obj.get("command", "")).startswith("video") or "videos" in obj:
            return None, True, "unknown"  # a finished video with no readable price: reconcile from the balance
        return 0.0, True, "no"  # images spend no credits
    err = obj.get("error") or {}
    charged = {"yes": "yes", "no": "no"}.get(err.get("charged"), "unknown")
    if charged == "yes" and err.get("quoted") is None:
        return None, False, "unknown"  # billed, but the amount is not in the result
    credits = float(err["quoted"]) if charged == "yes" else None
    return credits, False, charged


def spent(ledger_path, budget: str) -> float:
    return sum(float(r["credits"] or 0) for r in _read(Path(ledger_path))
               if r["budget"] == budget and r["kind"] in _SPEND_KINDS)


def _bump_attempts(plan_path, shot_id: str | None) -> int | None:
    if not shot_id:
        return None
    plan = vplan.load_plan(plan_path)
    try:
        shot = vplan.get_shot(plan, shot_id)
    except KeyError:
        print(f"ledger: no shot {shot_id!r} in the plan; the charge is recorded without an attempt count", file=sys.stderr)
        return None
    shot["attempts"] = int(shot.get("attempts", 0)) + 1
    vplan.save_plan(plan, plan_path)
    return shot["attempts"]


def _seen(rows: list[dict], ref: str | None) -> bool:
    return bool(ref) and any(r.get("ref") == ref for r in rows)


def record_charge(plan_path, budget: str, shot_id: str | None, credits: float, ok: bool,
                  source: str, note: str | None = None, ref: str | None = None) -> dict | None:
    """Record a paid call. The money row is written first, so nothing can lose it. Returns None
    for a result already recorded (same media id / file)."""
    lp = _ledger_path(plan_path)
    if _seen(_read(lp), ref):
        return None
    row = _append(lp, {"kind": "charge", "budget": budget, "shot_id": shot_id, "credits": float(credits),
                       "ok": ok, "source": source, "note": note, "ref": ref})
    if budget == "flow" and credits > 0:
        _bump_attempts(plan_path, shot_id)
    return row


def record_unknown(plan_path, shot_id: str | None, ref: str | None = None, note: str | None = None) -> dict | None:
    """A call gflow cannot price: counts as a paid attempt; the amount comes from reconcile."""
    lp = _ledger_path(plan_path)
    if _seen(_read(lp), ref):
        return None
    row = _append(lp, {"kind": "unknown", "budget": "flow", "shot_id": shot_id, "source": "gflow-json",
                       "note": note, "ref": ref})
    _bump_attempts(plan_path, shot_id)
    return row


def _limit(plan: dict, budget: str) -> float:
    return float(plan["budget"]["credits"] if budget == "flow" else plan["budget"]["hyperframes_credits"])


def _warn_acknowledged(rows: list[dict], budget: str, limit: float) -> bool:
    acked_at = None
    for r in rows:
        if r["budget"] != budget:
            continue
        if r["kind"] == "ack_warn":
            acked_at = r.get("credits_limit")
        elif r["kind"] == "budget_change":
            acked_at = None
    return acked_at is not None and float(acked_at) == float(limit)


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

    if not any(r["kind"] == "init" for r in rows):
        return g("stop", "No ledger yet: run `ledger.py init` after the user approves the plan.")
    if not (isinstance(next_cost, (int, float)) and math.isfinite(next_cost) and next_cost >= 0):
        return g("stop", f"Invalid next cost {next_cost!r}: give the estimate in credits (a number >= 0).")
    if not (math.isfinite(limit) and limit >= 0):
        return g("stop", f"Invalid {budget} budget {limit!r} in the plan.")
    if os.environ.get("BEST_CREATOR_NO_SPEND") == "1" and next_cost > 0:
        return g("stop", "No-spend mode: paid generation is disabled.")
    if budget == "hyperframes" and limit <= 0 and next_cost > 0:
        return g("stop", "Generated music was not requested; use a free source.")
    for sid in shot_ids:
        try:
            attempts = int(vplan.get_shot(plan, sid).get("attempts", 0))
        except KeyError:
            return g("stop", f"No shot {sid!r} in the plan.")
        allowed = MAX_PAID_ATTEMPTS + sum(1 for r in rows if r["kind"] == "allow_attempt" and r["shot_id"] == sid)
        if attempts >= allowed:
            return g("ask", f"Shot {sid} has used all {attempts} of its paid attempts. Reword it, switch it to "
                            "HyperFrames or a user file, or approve one more attempt (`ledger.py allow`)?")
    crossing = used + next_cost > limit
    warning = limit > 0 and used >= warn_at * limit and not _warn_acknowledged(rows, budget, limit)
    if crossing or warning:
        suggest = math.ceil((used + (remaining if remaining is not None else next_cost)) / 50) * 50
        n = len(shot_ids)
        batch = f"the next batch ({n} shot{'s' if n != 1 else ''})" if shot_ids else "the next batch"
        return g("ask", f"Spent {used:g} of {limit:g} credits; {batch} needs ~{next_cost:g}. Raise the budget to "
                        f"{suggest:g}, simplify shots, or switch some shots to animation?")
    return g("continue")


def set_budget(plan_path, budget: str, new_limit: float) -> None:
    if not (math.isfinite(new_limit) and new_limit >= 0):
        raise ValueError("a budget must be a number >= 0")
    plan = vplan.load_plan(plan_path)
    key = "credits" if budget == "flow" else "hyperframes_credits"
    old = plan["budget"][key]
    plan["budget"][key] = new_limit
    vplan.save_plan(plan, plan_path)
    _append(_ledger_path(plan_path), {"kind": "budget_change", "budget": budget, "source": "user",
                                       "note": f"{old:g} -> {new_limit:g}"})


def ack_warning(plan_path, budget: str) -> None:
    plan = vplan.load_plan(plan_path)
    _append(_ledger_path(plan_path), {"kind": "ack_warn", "budget": budget, "source": "user",
                                       "credits_limit": _limit(plan, budget)})


def allow_attempt(plan_path, shot_id: str) -> None:
    vplan.get_shot(vplan.load_plan(plan_path), shot_id)  # KeyError for an unknown shot
    _append(_ledger_path(plan_path), {"kind": "allow_attempt", "budget": "flow", "shot_id": shot_id, "source": "user"})


def reconcile(plan_path, balance_now: float, account: str | None = None) -> float:
    lp = _ledger_path(plan_path)
    start, start_account = _start(_read(lp))
    if start is None:
        raise ValueError("no start balance recorded; run `ledger.py init PLAN --credits-json FILE` first")
    if account and start_account and account != start_account:
        raise ValueError(f"the Flow balance is from a different account ({account}) than the one this video started on; "
                         "switch back (`gflow auth use`) before reconciling")
    gap = round(float(start) - float(balance_now) - spent(lp, "flow"), 6)
    if gap < 0:
        raise ValueError(f"the balance is {-gap:g} credits higher than the ledger allows (a top-up, a monthly refill or "
                         "another account); the ledger cannot be reconciled from it. Check `gflow credits user` and "
                         "record known charges by hand.")
    if gap == 0:
        return 0.0
    _append(lp, {"kind": "reconcile", "budget": "flow", "credits": gap, "source": "balance-diff",
                 "balance": balance_now, "note": "spend not recorded by an earlier session"})
    return gap


def _record_json_file(plan_path, budget: str, shot_id: str | None, path) -> str:
    """Record one gflow --json file. Returns "recorded", "duplicate", "free" or "unknown"."""
    p = Path(path)
    raw = p.read_bytes() if p.exists() else b""
    obj = read_gflow_json(p)
    if obj is None:
        ref = "sha256:" + hashlib.sha256(raw).hexdigest()
        return "unknown" if record_unknown(plan_path, shot_id, ref, "unreadable gflow result") else "duplicate"
    ref = obj.get("media_id") or "sha256:" + hashlib.sha256(raw).hexdigest()
    credits, ok, charged = parse_gflow_result(obj)
    if charged == "no":
        return "free"
    if charged == "unknown":
        return "unknown" if record_unknown(plan_path, shot_id, ref) else "duplicate"
    return "recorded" if record_charge(plan_path, budget, shot_id, credits or 0, ok, "gflow-json", ref=ref) else "duplicate"


def resume(plan_path, balance_now: float, account: str | None = None) -> dict:
    """After an interruption: record every gflow/*.json not yet in the ledger, then reconcile."""
    plan = vplan.load_plan(plan_path)
    ids = {s["id"] for _, s in vplan.iter_shots(plan)}
    folder = vplan.project_dir(plan_path) / "gflow"
    done = {}
    for f in sorted(folder.glob("*.json")) if folder.exists() else []:
        if f.stem.startswith("balance"):
            continue
        done[f.name] = _record_json_file(plan_path, "flow", f.stem if f.stem in ids else None, f)
    return {"files": done, "reconciled": reconcile(plan_path, balance_now, account)}


def summary(plan_path) -> dict:
    plan = vplan.load_plan(plan_path)
    lp = _ledger_path(plan_path)
    return {b: {"spent": spent(lp, b), "limit": _limit(plan, b)} for b in BUDGETS}


# ---- CLI ---------------------------------------------------------------------------------

def _balance_args(a) -> tuple[float, str | None]:
    if getattr(a, "credits_json", None):
        obj = read_gflow_json(a.credits_json)
        if not obj or obj.get("credits") is None:
            raise ValueError(f"{a.credits_json} is not a `gflow credits user --json` result")
        return float(obj["credits"]), obj.get("email") or getattr(a, "account", None)
    if a.balance is None:
        raise ValueError("give --balance N or --credits-json FILE")
    return float(a.balance), getattr(a, "account", None)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def balance_opts(p):
        p.add_argument("--balance", type=float)
        p.add_argument("--credits-json")
        p.add_argument("--account")

    p = sub.add_parser("init"); p.add_argument("plan"); balance_opts(p)
    p = sub.add_parser("record"); p.add_argument("plan"); p.add_argument("--budget", choices=BUDGETS, required=True)
    p.add_argument("--shot"); p.add_argument("--gflow-json"); p.add_argument("--credits", type=float)
    p.add_argument("--ok", action="store_true"); p.add_argument("--failed", action="store_true")
    p = sub.add_parser("gate"); p.add_argument("plan"); p.add_argument("--budget", choices=BUDGETS, required=True)
    p.add_argument("--next-cost", type=float, required=True); p.add_argument("--shots", default="")
    p.add_argument("--remaining", type=float); p.add_argument("--json", action="store_true")
    p = sub.add_parser("raise"); p.add_argument("plan"); p.add_argument("--budget", choices=BUDGETS, required=True)
    p.add_argument("--to", type=float, required=True)
    p = sub.add_parser("ack"); p.add_argument("plan"); p.add_argument("--budget", choices=BUDGETS, required=True)
    p = sub.add_parser("allow"); p.add_argument("plan"); p.add_argument("--shot", required=True)
    p = sub.add_parser("reconcile"); p.add_argument("plan"); balance_opts(p)
    p = sub.add_parser("resume"); p.add_argument("plan"); balance_opts(p)
    p = sub.add_parser("summary"); p.add_argument("plan"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("hf-limit"); p.add_argument("plan"); p.add_argument("--dir", required=True)
    p.add_argument("--music", action="store_true")
    a = ap.parse_args(argv)

    try:
        if a.cmd == "init":
            bal, acct = (None, a.account) if a.balance is None and not a.credits_json else _balance_args(a)
            print(f"ledger: {init(a.plan, bal, acct)}")
            return 0
        if a.cmd == "record":
            if a.gflow_json:
                outcome = _record_json_file(a.plan, a.budget, a.shot, a.gflow_json)
                if outcome == "unknown":
                    print(RECONCILE_HINT)
                    return 10
                if outcome == "free":
                    print("not charged; nothing recorded")
                    return 0
                if outcome == "duplicate":
                    print("already recorded; nothing added")
                    return 0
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
            print("warning acknowledged for this budget, until the next batch would cross it")
            return 0
        if a.cmd == "allow":
            allow_attempt(a.plan, a.shot)
            print(f"one more paid attempt allowed for {a.shot}")
            return 0
        if a.cmd == "reconcile":
            bal, acct = _balance_args(a)
            gap = reconcile(a.plan, bal, acct)
            print(f"recorded {gap:g} unaccounted credits" if gap else "ledger matches the balance")
            return 0
        if a.cmd == "resume":
            bal, acct = _balance_args(a)
            res = resume(a.plan, bal, acct)
            for name, outcome in res["files"].items():
                print(f"{name}: {outcome}")
            print(f"recorded {res['reconciled']:g} unaccounted credits" if res["reconciled"] else "ledger matches the balance")
            return 0
        if a.cmd == "summary":
            s = summary(a.plan)
            print(json.dumps(s, indent=2) if a.json else "\n".join(f"{b}: {v['spent']:g} of {v['limit']:g}" for b, v in s.items()))
            return 0
        if a.cmd == "hf-limit":
            plan = vplan.load_plan(a.plan)
            print(write_hf_credit_limit(Path(a.dir), plan["budget"]["hyperframes_credits"] if a.music else 0))
            return 0
    except (ValueError, KeyError) as e:
        print(f"ledger: {e}", file=sys.stderr)
        return 10
    return 2


if __name__ == "__main__":
    sys.exit(main())
