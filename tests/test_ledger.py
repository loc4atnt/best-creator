import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import ledger
import vplan

FIX = Path(__file__).parent / "fixtures"
SCRIPT = Path(__file__).parents[1] / "skills" / "best-creator" / "scripts" / "ledger.py"


@pytest.fixture
def plan_path(tmp_path, monkeypatch):
    monkeypatch.delenv("BEST_CREATOR_NO_SPEND", raising=False)
    p = tmp_path / "video-plan.json"
    plan = vplan.load_plan(FIX / "plans" / "ad_full.json")
    plan["budget"]["credits"] = 500
    vplan.save_plan(plan, p)
    ledger.init(p, start_balance=1000)
    return p


def spend(p, credits, shot="s01", ok=True):
    ledger.record_charge(p, "flow", shot, credits, ok, "manual")


def test_init_writes_hf_limit_zero(plan_path):
    limit = plan_path.parent / ".hyperframes" / "credit-limit.json"
    assert json.loads(limit.read_text()) == {"credits": 0}


def test_init_is_idempotent(plan_path):
    ledger.init(plan_path, start_balance=1000)
    lines = (plan_path.parent / "ledger.jsonl").read_text().splitlines()
    assert [json.loads(l)["kind"] for l in lines].count("init") == 1


def test_continue_below_threshold(plan_path):
    spend(plan_path, 300)
    assert ledger.gate(plan_path, "flow", 50).decision == "continue"


def test_ask_at_exactly_80_percent(plan_path):
    spend(plan_path, 400)
    assert ledger.gate(plan_path, "flow", 10).decision == "ask"


def test_ask_when_next_would_cross(plan_path):
    spend(plan_path, 100)
    g = ledger.gate(plan_path, "flow", 450)
    assert g.decision == "ask"
    assert "Spent 100 of 500 credits" in g.message
    assert "Raise the budget to 550" in g.message


def test_ack_suppresses_warn_until_cross(plan_path):
    spend(plan_path, 420)
    ledger.ack_warning(plan_path, "flow")
    assert ledger.gate(plan_path, "flow", 50).decision == "continue"
    assert ledger.gate(plan_path, "flow", 90).decision == "ask"


def test_raise_clears_ack(plan_path):
    spend(plan_path, 420)
    ledger.ack_warning(plan_path, "flow")
    ledger.set_budget(plan_path, "flow", 600)
    spend(plan_path, 70)  # 490 >= 0.8 * 600
    assert vplan.load_plan(plan_path)["budget"]["credits"] == 600
    assert ledger.gate(plan_path, "flow", 0).decision == "ask"


def test_lower_below_spent_asks(plan_path):
    spend(plan_path, 320)
    ledger.ack_warning(plan_path, "flow")
    ledger.set_budget(plan_path, "flow", 300)
    assert ledger.gate(plan_path, "flow", 0).decision == "ask"


def test_hf_zero_cap_stops(plan_path):
    assert ledger.gate(plan_path, "hyperframes", 10).decision == "stop"
    assert ledger.gate(plan_path, "hyperframes", 0).decision == "continue"


def test_hf_raise_rewrites_limit_file(plan_path):
    ledger.set_budget(plan_path, "hyperframes", 30)
    limit = plan_path.parent / ".hyperframes" / "credit-limit.json"
    assert json.loads(limit.read_text()) == {"credits": 30}


def test_no_spend_env_stops(plan_path, monkeypatch):
    monkeypatch.setenv("BEST_CREATOR_NO_SPEND", "1")
    g = ledger.gate(plan_path, "flow", 5)
    assert g.decision == "stop" and "No-spend" in g.message


def test_attempt_cap_asks(plan_path):
    spend(plan_path, 6, shot="s03", ok=False)
    spend(plan_path, 6, shot="s03")
    assert vplan.get_shot(vplan.load_plan(plan_path), "s03")["attempts"] == 2
    g = ledger.gate(plan_path, "flow", 6, shot_ids=["s03"])
    assert g.decision == "ask" and "s03" in g.message


def test_charged_failure_counts(plan_path):
    spend(plan_path, 20, ok=False)
    assert ledger.spent(plan_path.parent / "ledger.jsonl", "flow") == 20


def test_parse_gflow_fixtures():
    g = FIX / "gflow"
    load = lambda n: json.loads((g / n).read_text())  # noqa: E731
    assert ledger.parse_gflow_result(load("image_t2i.json")) == (0.0, True, "no")
    assert ledger.parse_gflow_result(load("video_success.json")) == (10.0, True, "yes")
    assert ledger.parse_gflow_result(load("error_profile_locked.json")) == (None, False, "no")
    assert ledger.parse_gflow_result(load("quote_veo_lite.json")) == (None, False, "no")
    assert ledger.parse_gflow_result(load("error_charged_maybe.json")) == (None, False, "unknown")


def test_reconcile_records_gap_once(plan_path):
    spend(plan_path, 40)
    assert ledger.reconcile(plan_path, balance_now=900) == 60
    assert ledger.spent(plan_path.parent / "ledger.jsonl", "flow") == 100
    assert ledger.reconcile(plan_path, balance_now=900) == 0


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def test_cli_gate_exit_codes_and_record_json(plan_path):
    r = run("record", plan_path, "--budget", "flow", "--shot", "s01", "--gflow-json", FIX / "gflow" / "video_success.json")
    assert r.returncode == 0, r.stderr
    assert ledger.spent(plan_path.parent / "ledger.jsonl", "flow") == 10
    assert run("gate", plan_path, "--budget", "flow", "--next-cost", 10).returncode == 0
    r = run("gate", plan_path, "--budget", "flow", "--next-cost", 600, "--json")
    assert r.returncode == 10 and json.loads(r.stdout)["decision"] == "ask"
    assert run("gate", plan_path, "--budget", "hyperframes", "--next-cost", 1).returncode == 20


def test_cli_record_unknown_charge_asks_for_reconcile(plan_path):
    r = run("record", plan_path, "--budget", "flow", "--shot", "s01", "--gflow-json", FIX / "gflow" / "error_charged_maybe.json")
    assert r.returncode == 10
    assert "reconcile" in r.stdout


def test_video_success_without_price_is_unknown():
    obj = {"status": "ok", "command": "video i2v", "videos": [{"media_name": "x"}]}
    assert ledger.parse_gflow_result(obj) == (None, True, "unknown")


def test_hf_limit_written_into_composition_dir(plan_path, tmp_path):
    comp = plan_path.parent / "hf" / "s01_ov1"
    comp.mkdir(parents=True)
    r = run("hf-limit", plan_path, "--dir", comp)
    assert r.returncode == 0, r.stderr
    assert json.loads((comp / ".hyperframes" / "credit-limit.json").read_text()) == {"credits": 0}


def test_gate_message_singular_shot(plan_path):
    spend(plan_path, 410)
    m = ledger.gate(plan_path, "flow", 10, shot_ids=["s01"]).message
    assert "(1 shot)" in m and "shots)" not in m
