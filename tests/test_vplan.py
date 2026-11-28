import copy
import json
from pathlib import Path

import pytest

import vplan

FIX = Path(__file__).parent / "fixtures" / "plans"


def load(name):
    return vplan.load_plan(FIX / name)


def test_minimal_and_full_fixtures_validate_clean():
    for name in ("minimal.json", "ad_full.json"):
        assert vplan.validate_structure(load(name)) == [], name


def test_bad_json_raises_plan_error(tmp_path):
    p = tmp_path / "video-plan.json"
    p.write_text("{", encoding="utf-8")
    with pytest.raises(vplan.PlanError) as e:
        vplan.load_plan(p)
    assert e.value.issues[0].code == "JSON_INVALID"


def test_reports_every_issue_with_path():
    plan = copy.deepcopy(load("minimal.json"))
    plan["project"]["fps"] = "30"
    plan["audio"]["captions"] = "gflow"
    del plan["chapters"][0]["shots"][0]["id"]
    issues = vplan.validate_structure(plan)
    got = {(i.path, i.code) for i in issues}
    assert ("project.fps", "TYPE") in got
    assert ("audio.captions", "ENUM") in got
    assert ("chapters[0].shots[0].id", "REQUIRED") in got
    assert all(i.level == "error" for i in issues)


def test_duplicate_shot_ids():
    plan = copy.deepcopy(load("ad_full.json"))
    plan["chapters"][1]["shots"][0]["id"] = "s01"
    issues = vplan.validate_structure(plan)
    assert [i.code for i in issues] == ["DUPLICATE_ID"]


def test_save_roundtrip_unicode_path(tmp_path):
    plan = load("ad_full.json")
    target = tmp_path / "Dự án video" / "video-plan.json"
    target.parent.mkdir()
    vplan.save_plan(plan, target)
    assert vplan.load_plan(target) == plan
    assert "Quảng cáo phở".encode("utf-8") in target.read_bytes()


def test_set_status_rejects_unknown():
    plan = copy.deepcopy(load("ad_full.json"))
    with pytest.raises(ValueError):
        vplan.set_status(plan, "s01", "done")
    vplan.set_status(plan, "s01", "qa_passed")
    vplan.set_status(plan, "s01", "planned")
    assert vplan.get_shot(plan, "s01")["status"] == "planned"


def test_iter_shots_order_and_get_shot_missing():
    plan = load("ad_full.json")
    assert [s["id"] for _, s in vplan.iter_shots(plan)] == ["s01", "s02", "s03"]
    with pytest.raises(KeyError):
        vplan.get_shot(plan, "nope")


def test_project_dir(tmp_path):
    assert vplan.project_dir(tmp_path / "video-plan.json") == tmp_path


def test_resolution_enum():
    plan = copy.deepcopy(load("ad_full.json"))
    plan["chapters"][0]["shots"][0]["layers"][0]["resolution"] = "1080p"
    assert [(i.code) for i in vplan.validate_structure(plan)] == ["ENUM"]


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_non_finite_budget_rejected(bad):
    plan = copy.deepcopy(load("ad_full.json"))
    plan["budget"]["credits"] = bad
    assert any(i.code == "RANGE" and i.path == "budget.credits" for i in vplan.validate_structure(plan))
