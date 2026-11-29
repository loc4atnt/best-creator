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


def test_generated_music_is_never_allowed():
    p = full()
    p["audio"]["music"]["source"] = "generated"
    assert "HF_CREDITS_FORBIDDEN" in codes(p)


def test_hyperframes_credit_cap_is_never_allowed():
    p = full()
    p["budget"]["hyperframes_credits"] = 20
    issues = planmod.validate(p, FACTS)
    assert any(i.code == "HF_CREDITS_FORBIDDEN" and i.level == "error" for i in issues)


def test_hyperframes_credits_field_is_optional():
    p = full()
    del p["budget"]["hyperframes_credits"]
    assert [i for i in planmod.validate(p, FACTS) if i.level == "error"] == []


# ---- direction: balanced (cheapest good footage) vs quality (best Flow model) -------------

BEFORE_RETIREMENT = "2026-11-29"
AFTER_RETIREMENT = "2026-12-06"


def vcodes(plan, today=BEFORE_RETIREMENT):
    return [i.code for i in planmod.validate(plan, FACTS, today=today)]


def plain_shot(plan, model="veo-lite"):
    """s03 with no character and no refs, 8 s: every model can make it."""
    vplan.get_shot(plan, "s03")["duration_s"] = 8
    footage(plan, "s03")["model"] = model
    footage(plan, "s03").pop("resolution", None)
    return plan


def test_mode_must_be_known():
    p = full()
    p["project"]["mode"] = "cheap"
    assert "ENUM" in vcodes(p)


def test_mode_unset_warns_when_gflow_is_planned():
    p = full()
    p["project"].pop("mode", None)
    assert "MODE_UNSET" in vcodes(p)
    p["project"]["mode"] = "balanced"
    assert "MODE_UNSET" not in vcodes(p)


def test_mode_unset_is_silent_without_gflow():
    p = vplan.load_plan(FIX / "minimal.json")
    assert "MODE_UNSET" not in vcodes(p)


def test_quality_picks_omni_first():
    p = plain_shot(full())
    p["project"]["mode"] = "quality"
    assert FACTS["modes"]["quality"]["video_rank"][0] == "omni-1.2-flash"
    for lane in ("A", "B"):
        assert planmod.best_model(vplan.get_shot(p, "s03"), lane, FACTS, BEFORE_RETIREMENT) == "omni-1.2-flash"
    assert "NOT_BEST_MODEL" in vcodes(p)  # veo-lite on a quality plan
    footage(p, "s03")["model"] = "veo-quality"  # not in the rank: retiring, no references
    assert "NOT_BEST_MODEL" in vcodes(p)
    footage(p, "s03")["model"] = "omni-1.2-flash"
    footage(p, "s03")["resolution"] = "720p"
    assert "NOT_BEST_MODEL" not in vcodes(p)


def test_quality_handles_references_and_set_lengths():
    p = full()  # s01: reference-image character, 5 s; s03: 6 s, lane B
    for sid in ("s01", "s03"):
        assert planmod.best_model(vplan.get_shot(p, sid), "B", FACTS, BEFORE_RETIREMENT) == "omni-1.2-flash"


# the ranking mechanism, with a rank that still lists a retiring, reference-less model
RANKED = {**FACTS, "modes": {**FACTS["modes"], "quality": {**FACTS["modes"]["quality"],
          "video_rank": ["veo-quality", "omni-1.2-flash", "veo-lite"]}}}


def test_rank_skips_a_model_that_cannot_take_references():
    p = full()
    assert planmod.best_model(vplan.get_shot(p, "s01"), "B", RANKED, BEFORE_RETIREMENT) == "omni-1.2-flash"


def test_rank_skips_a_model_that_cannot_make_the_length():
    shot = vplan.get_shot(full(), "s03")  # 6 s: Veo makes only 8 s on lane B
    assert planmod.best_model(shot, "B", RANKED, BEFORE_RETIREMENT) == "omni-1.2-flash"
    assert planmod.best_model(shot, "A", RANKED, BEFORE_RETIREMENT) == "veo-quality"


def test_rank_skips_retired_models():
    shot = vplan.get_shot(plain_shot(full()), "s03")
    assert planmod.best_model(shot, "B", RANKED, BEFORE_RETIREMENT) == "veo-quality"
    assert planmod.best_model(shot, "B", RANKED, AFTER_RETIREMENT) == "omni-1.2-flash"


def test_quality_project_must_be_1080():
    p = plain_shot(full(), "omni-1.2-flash")
    p["project"]["mode"] = "quality"
    p["project"]["resolution"] = "1280x720"
    assert "QUALITY_BELOW_1080" in vcodes(p)
    p["project"]["resolution"] = "1080x1920"
    assert "QUALITY_BELOW_1080" not in vcodes(p)
    p["project"]["mode"] = "balanced"
    p["project"]["resolution"] = "1280x720"
    assert "QUALITY_BELOW_1080" not in vcodes(p)


def test_quality_omni_must_be_720p():
    p = plain_shot(full(), "omni-1.2-flash")
    p["project"]["mode"] = "quality"
    footage(p, "s03")["resolution"] = "360p"
    assert "QUALITY_RESOLUTION" in vcodes(p, AFTER_RETIREMENT)
    footage(p, "s03")["resolution"] = "720p"
    footage(p, "s01")["resolution"] = "720p"
    assert "QUALITY_RESOLUTION" not in vcodes(p, AFTER_RETIREMENT)


def test_balanced_never_asks_for_the_expensive_model():
    p = plain_shot(full())
    p["project"]["mode"] = "balanced"
    assert "NOT_BEST_MODEL" not in vcodes(p)


def test_retired_model_is_an_error():
    p = plain_shot(full(), "veo-quality")
    assert "MODEL_RETIRED" in vcodes(p, AFTER_RETIREMENT)
    assert "MODEL_RETIRED" not in vcodes(p, BEFORE_RETIREMENT)


def test_veo_quality_is_priced_from_the_live_quote():
    quoted = json.loads((Path(__file__).parent / "fixtures" / "gflow" / "quote_veo_quality.json").read_text(encoding="utf-8"))["error"]["quoted"]
    assert planmod.clip_cost("veo-quality", 8, FACTS) == quoted == 100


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
    footage(p, "s01")["model"] = "omni-flash"  # retiring and never quoted
    vplan.get_shot(p, "s01")["duration_s"] = 8
    vplan.get_shot(p, "s01")["layers"][2]["trim"] = [0.2, 7.5]
    got = vcodes(p)
    assert "UNPRICED_MODEL" in got and "MODEL_RETIRING" in got


def test_i7_cli_prints_unicode_with_cp1252_stdout(tmp_path):
    import os
    path = tmp_path / "Dự án" / "video-plan.json"
    path.parent.mkdir()
    vplan.save_plan(full(), path)
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    r = subprocess.run([sys.executable, str(SCRIPT), "status", str(path), "s01", "still_generated"], capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
