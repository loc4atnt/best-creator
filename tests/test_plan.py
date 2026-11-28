import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

import plan as planmod
import vplan

FIX = Path(__file__).parent / "fixtures" / "plans"
SCRIPT = Path(__file__).parents[1] / "skills" / "best-creator" / "scripts" / "plan.py"
FACTS = planmod.load_facts()


def full():
    return copy.deepcopy(vplan.load_plan(FIX / "ad_full.json"))


def codes(plan):
    return [i.code for i in planmod.validate(plan, FACTS)]


def footage(plan, shot_id):
    return next(l for l in vplan.get_shot(plan, shot_id)["layers"] if l["kind"] == "footage")


def test_full_fixture_has_no_errors():
    issues = planmod.validate(full(), FACTS)
    assert [i for i in issues if i.level == "error"] == []


def test_veo_rejects_7s():
    p = full()
    p["gflow"]["lane"] = "A"
    footage(p, "s01")["model"] = "veo-fast"
    vplan.get_shot(p, "s01")["duration_s"] = 7
    assert "MODEL_DURATION" in codes(p)


def test_veo_on_lane_b_only_default_length():
    p = full()
    footage(p, "s01")["model"] = "veo-lite"
    vplan.get_shot(p, "s01")["duration_s"] = 6
    assert "MODEL_DURATION" in codes(p)
    vplan.get_shot(p, "s01")["duration_s"] = 8
    vplan.get_shot(p, "s01")["layers"][2]["trim"] = [0.2, 7.5]
    assert "MODEL_DURATION" not in codes(p)


def test_omni12_range():
    p = full()
    vplan.get_shot(p, "s03")["duration_s"] = 16
    assert "MODEL_DURATION" in codes(p)


def test_character_plus_face_ref_is_two_faces():
    p = full()
    footage(p, "s01")["refs"] = [{"file": "assets/actor2.png", "face": True}]
    assert "TWO_FACE_REFS" in codes(p)


def test_lane_b_blocks_gflow_character_and_extend():
    p = full()
    p["characters"][0]["source"] = "gflow-character"
    footage(p, "s03")["mode"] = "extend"
    assert codes(p).count("LANE_B_UNSUPPORTED") == 2


def test_unavailable_lane_blocks_gflow():
    p = full()
    p["gflow"]["lane"] = "unavailable"
    assert "GFLOW_UNAVAILABLE" in codes(p)


def test_generated_music_needs_cap():
    p = full()
    p["audio"]["music"]["source"] = "generated"
    assert "GENERATED_MUSIC_NO_CAP" in codes(p)


def test_cap_without_generated_warns():
    p = full()
    p["budget"]["hyperframes_credits"] = 20
    issues = planmod.validate(p, FACTS)
    assert any(i.code == "HF_CAP_UNUSED" and i.level == "warning" for i in issues)


def test_sfx_at_end_is_out_of_shot():
    p = full()
    vplan.get_shot(p, "s01")["sound"]["sfx"][0]["at_s"] = 5
    assert "SFX_OUT_OF_SHOT" in codes(p)


def test_openverse_needs_attribution():
    p = full()
    vplan.get_shot(p, "s01")["sound"]["sfx"][0]["source"] = "openverse"
    assert "ATTRIBUTION_MISSING" in codes(p)


def test_trim_invalid():
    p = full()
    vplan.get_shot(p, "s01")["layers"][2]["trim"] = [3, 2]
    assert "TRIM_INVALID" in codes(p)


def test_diagram_on_gflow_warns():
    p = full()
    footage(p, "s03")["brief"] = "an animated bar chart of sales"
    issues = planmod.validate(p, FACTS)
    assert any(i.code == "ROUTE_DRAWABLE_ON_GFLOW" and i.level == "warning" for i in issues)


def test_overlay_fallback_warns():
    p = full()
    vplan.get_shot(p, "s01")["layers"][1]["tool"] = "ffmpeg-graphics"
    assert "OVERLAY_FALLBACK" in codes(p)


def test_length_off_target_warns():
    p = full()
    p["project"]["target_length_s"] = 60
    assert "LENGTH_OFF_TARGET" in codes(p)


def test_over_budget_estimate_warns():
    p = full()
    p["budget"]["credits"] = 20
    assert "OVER_BUDGET_ESTIMATE" in codes(p)


def test_clip_cost():
    assert planmod.clip_cost("omni-1.2-flash", 5, FACTS) == 15            # default resolution 720p: 3 credits/s
    assert planmod.clip_cost("omni-1.2-flash", 5, FACTS, "720p") == 15
    assert planmod.clip_cost("omni-1.2-flash", 5, FACTS, "360p") == 5
    assert planmod.clip_cost("veo-lite", 8, FACTS) == 10
    assert planmod.clip_cost("unknown-model", 8, FACTS) == 10


def test_resolution_only_on_omni():
    p = full()
    footage(p, "s01")["resolution"] = "360p"
    assert "RESOLUTION_UNSUPPORTED" not in codes(p)
    footage(p, "s01")["model"] = "veo-lite"
    vplan.get_shot(p, "s01")["duration_s"] = 8
    assert "RESOLUTION_UNSUPPORTED" in codes(p)


def test_360p_warns_as_draft_quality():
    p = full()
    footage(p, "s01")["resolution"] = "360p"
    issues = planmod.validate(p, FACTS)
    assert any(i.code == "LOW_RESOLUTION" and i.level == "warning" for i in issues)


def test_estimate_worst_case_is_double():
    est = planmod.estimate(full(), FACTS)
    assert est["shots"] == {"s01": 15, "s02": 0, "s03": 18}
    assert est["total"] == 33
    assert est["worst_case"] == 2 * est["total"]
    assert est["remaining"] == 33


def test_remaining_excludes_generated():
    p = full()
    vplan.set_status(p, "s01", "generated")
    assert planmod.estimate(p, FACTS)["remaining"] == 18


def kinds(p):
    return [(a.kind, a.chapter_id) for a in planmod.next_actions(p, FACTS)]


def test_next_actions_sequence():
    p = full()
    assert kinds(p) == [("stills", "ch1")]
    vplan.set_status(p, "s01", "still_generated")
    assert kinds(p) == [("approve_stills", "ch1")]
    vplan.set_status(p, "s01", "still_approved")
    acts = planmod.next_actions(p, FACTS)
    assert [(a.kind, a.chapter_id) for a in acts] == [("video", "ch1"), ("stills", "ch2")]
    assert acts[0].shot_ids == ["s01"] and acts[0].estimated_credits == 15
    vplan.set_status(p, "s01", "qa_passed")
    assert kinds(p)[0] == ("produce", "ch1")
    vplan.set_status(p, "s02", "qa_passed")
    vplan.set_status(p, "s03", "qa_passed")
    assert kinds(p) == [("done", None)]


def test_cli_validate_exit_codes(tmp_path):
    bad = full()
    vplan.get_shot(bad, "s01")["sound"]["sfx"][0]["at_s"] = 99
    path = tmp_path / "video-plan.json"
    vplan.save_plan(bad, path)
    r = subprocess.run([sys.executable, str(SCRIPT), "validate", str(path)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1
    assert "SFX_OUT_OF_SHOT" in r.stdout
    vplan.save_plan(full(), path)
    r = subprocess.run([sys.executable, str(SCRIPT), "validate", str(path), "--json"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0
    assert json.loads(r.stdout)["errors"] == []


def test_cli_status_and_next(tmp_path):
    path = tmp_path / "video-plan.json"
    vplan.save_plan(full(), path)
    r = subprocess.run([sys.executable, str(SCRIPT), "status", str(path), "s01", "still_generated"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    r = subprocess.run([sys.executable, str(SCRIPT), "next", str(path), "--json"], capture_output=True, text=True, encoding="utf-8")
    assert json.loads(r.stdout)[0]["kind"] == "approve_stills"


def test_mixed_transitions_caught_at_validate():
    p = full()
    vplan.get_shot(p, "s02")["layers"][1]["transition_out"] = {"type": "cut", "duration_s": 0}
    assert "MIXED_TRANSITIONS" in codes(p)


def test_i5_generated_gflow_shot_needs_qa_before_done():
    p = full()
    for sid in ("s02", "s03"):
        vplan.set_status(p, sid, "qa_passed")
    vplan.set_status(p, "s01", "generated")
    acts = planmod.next_actions(p, FACTS)
    assert (acts[0].kind, acts[0].shot_ids) == ("qa", ["s01"])


def test_i9_unpriced_and_retiring_models_warn():
    p = full()
    p["gflow"]["lane"] = "A"
    footage(p, "s01")["model"] = "veo-fast"
    vplan.get_shot(p, "s01")["duration_s"] = 8
    vplan.get_shot(p, "s01")["layers"][2]["trim"] = [0.2, 7.5]
    got = codes(p)
    assert "UNPRICED_MODEL" in got and "MODEL_RETIRING" in got


def test_i7_cli_prints_unicode_with_cp1252_stdout(tmp_path):
    import os
    path = tmp_path / "Dự án" / "video-plan.json"
    path.parent.mkdir()
    vplan.save_plan(full(), path)
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    r = subprocess.run([sys.executable, str(SCRIPT), "status", str(path), "s01", "still_generated"], capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
