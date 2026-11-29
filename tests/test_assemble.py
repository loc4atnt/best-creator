import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import assemble as asm
import vplan

FIX = Path(__file__).parent / "fixtures"
INIT_KEYS = set(json.loads((FIX / "ffmpeg_skill" / "project.init.json").read_text(encoding="utf-8")))
FFS = Path("/ffs")


def base_plan():
    p = copy.deepcopy(vplan.load_plan(FIX / "plans" / "ad_full.json"))
    probes = {"s01": 6.0, "s02": 4.0, "s03": 5.0}
    for _, shot in vplan.iter_shots(p):
        shot["outputs"]["probe"] = {"duration_s": probes[shot["id"]], "fps": 30.0, "width": 1920, "height": 1080}
        shot["outputs"]["composited"] = f"build/{shot['id']}_final.mp4"
    return p


def set_transition(p, shot_id, kind, dur):
    edit = next((l for l in vplan.get_shot(p, shot_id)["layers"] if l["kind"] == "edit"), None)
    if edit is None:
        edit = {"kind": "edit", "trim": None, "target_duration_s": None}
        vplan.get_shot(p, shot_id)["layers"].append(edit)
    edit["transition_out"] = {"type": kind, "duration_s": dur}


def test_timeline_crossfade_overlap():
    p = base_plan()
    set_transition(p, "s02", "crossfade", 0.5)
    t = asm.compute_timeline(p)
    assert [x.start_s for x in t] == [0.0, 5.5, 9.0]
    assert asm.project_transition(p) == ("crossfade", 0.5)


def test_mixed_transitions_error():
    p = base_plan()
    set_transition(p, "s02", "cut", 0)
    with pytest.raises(vplan.PlanError) as e:
        asm.project_transition(p)
    assert e.value.issues[0].code == "MIXED_TRANSITIONS"


def test_timeline_uses_probe_not_plan():
    p = base_plan()
    vplan.get_shot(p, "s01")["outputs"]["probe"]["duration_s"] = 8.04
    t = asm.compute_timeline(p)
    assert t[1].start_s == pytest.approx(8.04 - 0.5)


def test_missing_probe_names_shot():
    p = base_plan()
    vplan.get_shot(p, "s02")["outputs"]["probe"] = None
    with pytest.raises(vplan.PlanError) as e:
        asm.compute_timeline(p)
    assert e.value.issues[0].code == "PROBE_MISSING" and "s02" in e.value.issues[0].message


def with_sfx_files(p):
    for _, shot in vplan.iter_shots(p):
        for x in shot["sound"]["sfx"]:
            x["file"] = f"assets/sfx/{x['name']}.mp3"
    return p


def test_sfx_absolute_times():
    p = with_sfx_files(base_plan())
    ev = asm.sfx_events(p, asm.compute_timeline(p))
    assert [(e.shot_id, e.name, round(e.abs_s, 3)) for e in ev] == [("s01", "pop", 1.2), ("s02", "whoosh", 5.6)]


def test_sfx_past_probe_errors():
    p = with_sfx_files(base_plan())
    vplan.get_shot(p, "s01")["outputs"]["probe"]["duration_s"] = 1.1
    with pytest.raises(vplan.PlanError) as e:
        asm.sfx_events(p, asm.compute_timeline(p))
    assert e.value.issues[0].code == "SFX_PAST_PROBE" and "s01" in e.value.issues[0].message


def test_sfx_without_file_errors():
    p = base_plan()
    with pytest.raises(vplan.PlanError) as e:
        asm.sfx_events(p, asm.compute_timeline(p))
    assert e.value.issues[0].code == "SFX_FILE_MISSING"


def test_snap_moves_boundary_to_beat():
    beats = [0.25 + 0.5 * i for i in range(40)]
    d = asm.snap_durations([4.0, 4.0], [0.0, 0.0], beats)
    assert d[0] in (pytest.approx(3.75), pytest.approx(4.25))
    assert sum(d) == pytest.approx(8.0)


def test_snap_keeps_boundary_without_close_beat():
    assert asm.snap_durations([4.0, 4.0], [0.0, 0.0], [0.0, 10.0]) == [4.0, 4.0]


def test_snap_respects_min_shot():
    # nearest beat to the first boundary (1.2) would leave a 0.9 s shot; it must be skipped
    d = asm.snap_durations([1.2, 3.0], [0.0, 0.0], [0.9, 1.6], tolerance=0.4)
    assert d[0] >= 1.0


def test_snap_with_crossfade_overlap():
    beats = [0.5 * i for i in range(30)]
    d = asm.snap_durations([4.2, 4.0], [0.5, 0.0], beats)
    # boundary = 4.2 - 0.5 = 3.7 -> beat 3.5; duration adds the overlap back
    assert d[0] == pytest.approx(4.0)


def test_sfx_stem_argv_unicode_and_delay():
    ev = [asm.SfxEvent(6.7, "Âm thanh/pop 1.mp3", "s02", "pop")]
    argv = asm.sfx_stem_argv(ev, 12.0, "out dir/sfx.wav")
    assert "Âm thanh/pop 1.mp3" in argv and "out dir/sfx.wav" in argv
    fc = argv[argv.index("-filter_complex") + 1]
    assert "adelay=6700|6700" in fc
    assert argv[argv.index("-t") + 1] == "12.000"


def test_composite_argv_chains_overlays():
    p = base_plan()
    shot = vplan.get_shot(p, "s01")
    shot["outputs"]["trimmed"] = "build/s01 trimmed.mp4"
    shot["outputs"]["overlays"] = ["build/s01_ov1.mov", "build/s01_ov2.mov"]
    steps = asm.shot_steps(p, shot, FFS, "python3", Path("build"))
    ov = [s for s in steps if s[1].endswith("overlay.py")]
    assert len(ov) == 2
    assert ov[0][2] == "build/s01 trimmed.mp4" and "--video" in ov[0] and "build/s01_ov1.mov" in ov[0]
    assert ov[1][2] == ov[0][ov[0].index("-o") + 1]
    assert ov[0][ov[0].index("--scale") + 1] == "1920"
    gain = [s for s in steps if s[1].endswith("audio.py")]
    assert gain and "--gain=-10" in gain[0]
    assert steps[-1][steps[-1].index("-o") + 1] == str(Path("build") / "s01_final.mp4")


def test_keep_scene_sound_has_no_gain_step():
    p = base_plan()
    shot = vplan.get_shot(p, "s03")
    shot["outputs"]["footage"] = "build/s03.mp4"
    steps = asm.shot_steps(p, shot, FFS, "python3", Path("build"))
    assert not any(s[1].endswith("audio.py") for s in steps)


def test_stage_projects_use_only_render_keys():
    p = with_sfx_files(base_plan())
    t = asm.compute_timeline(p)
    a = asm.build_stage_a(p, t)
    b = asm.build_stage_b(p, "build/stage_a_mixed.mov", "build/sfx stem.wav")
    assert set(a) <= INIT_KEYS and set(b) <= INIT_KEYS
    assert [c["src"] for c in a["clips"]] == ["build/s01_final.mp4", "build/s02_final.mp4", "build/s03_final.mp4"]
    assert a["transition"] == {"type": "fade", "duration": 0.5}
    assert "captions" not in a  # captions owned by HyperFrames in this plan
    assert b["audio"]["music"] == "assets/music.wav" and b["audio"]["duck"] is True
    assert b["audio"]["effects"] == "build/sfx stem.wav"
    assert b["check"] == {"platform": "youtube", "content": True}


def test_ffmpeg_captions_go_in_stage_a():
    p = base_plan()
    p["audio"]["captions"] = "ffmpeg"
    a = asm.build_stage_a(p, asm.compute_timeline(p))
    assert a["captions"]["srt"] == "captions.srt"


def test_credits_only_when_needed(tmp_path):
    p = base_plan()
    assert asm.write_credits(p, tmp_path / "CREDITS.txt") is None
    assert not (tmp_path / "CREDITS.txt").exists()
    x = vplan.get_shot(p, "s01")["sound"]["sfx"][0]
    x["source"], x["attribution"] = "openverse", "“Pop” by Nguyễn A — CC BY 4.0"
    out = asm.write_credits(p, tmp_path / "CREDITS.txt")
    assert "Nguyễn A — CC BY 4.0" in out.read_text(encoding="utf-8")


@pytest.mark.skipif(not os.environ.get("FFMPEG_SKILL_DIR") or not shutil.which("ffmpeg"), reason="needs FFMPEG_SKILL_DIR and ffmpeg")
def test_render_dry_run_integration(tmp_path):
    ffs = Path(os.environ["FFMPEG_SKILL_DIR"])
    for i, (src, d) in enumerate([("testsrc2", 3), ("testsrc", 2)], 1):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}=size=1920x1080:rate=30:duration={d}",
                        "-f", "lavfi", "-i", f"sine=frequency={300 * i}:duration={d}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", str(tmp_path / f"s0{i}_final.mp4")], check=True)
    p = vplan.load_plan(FIX / "plans" / "minimal.json")
    shot2 = copy.deepcopy(p["chapters"][0]["shots"][0]); shot2["id"] = "s02"
    p["chapters"][0]["shots"].append(shot2)
    for i, (_, shot) in enumerate(vplan.iter_shots(p), 1):
        shot["outputs"]["composited"] = str(tmp_path / f"s0{i}_final.mp4")
        shot["outputs"]["probe"] = {"duration_s": [3.0, 2.0][i - 1], "fps": 30.0, "width": 1920, "height": 1080}
    proj = asm.build_stage_a(p, asm.compute_timeline(p))
    pj = tmp_path / "stage_a.json"
    pj.write_text(json.dumps(proj), encoding="utf-8")
    r = subprocess.run([sys.executable, str(ffs / "scripts" / "render.py"), str(pj), "--dry-run"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr


def test_sfx_stem_trims_leading_silence():
    argv = asm.sfx_stem_argv([asm.SfxEvent(1.0, "pop.mp3", "s01", "pop")], 3.0, "o.wav")
    assert "silenceremove=start_periods=1" in argv[argv.index("-filter_complex") + 1]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_sfx_stem_onset_lands_on_cue(tmp_path):
    pop = tmp_path / "pop.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=0.12",
                    "-f", "lavfi", "-i", "sine=frequency=2000:duration=0.1:sample_rate=48000",
                    "-filter_complex", "[1]aformat=channel_layouts=stereo[b];[0][b]concat=n=2:v=0:a=1", str(pop)], check=True)
    out = tmp_path / "stem.wav"
    subprocess.run(asm.sfx_stem_argv([asm.SfxEvent(1.0, str(pop), "s01", "pop")], 2.0, str(out)), check=True)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(out), "-af", "silencedetect=noise=-40dB:d=0.05", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8")
    import re
    end = float(re.search(r"silence_end: ([\d.]+)", r.stderr).group(1))
    assert abs(end - 1.0) <= 0.02, end


def test_i8_missing_narration_and_music_files_are_errors(tmp_path):
    p = base_plan()
    p["audio"]["narration"] = {"source": "user", "file": None, "script": None}
    with pytest.raises(vplan.PlanError) as e:
        asm.check_audio_inputs(p, tmp_path)
    assert e.value.issues[0].code == "NARRATION_FILE_MISSING"
    p["audio"]["narration"] = {"source": "none", "file": None, "script": None}
    with pytest.raises(vplan.PlanError) as e:
        asm.check_audio_inputs(p, tmp_path)  # music file assets/music.wav does not exist in tmp_path
    assert e.value.issues[0].code == "MUSIC_FILE_MISSING"
    (tmp_path / "assets").mkdir(); (tmp_path / "assets" / "music.wav").write_bytes(b"x")
    asm.check_audio_inputs(p, tmp_path)


# ---- quality mode: generated footage must really be 1080p (Flow upscale), never 720p --------

def quality_plan():
    p = base_plan()
    p["project"]["mode"] = "quality"
    for sid in ("s01", "s03"):
        vplan.get_shot(p, sid)["outputs"]["footage_probe"] = {"duration_s": 8.0, "fps": 24.0, "width": 1920, "height": 1080}
    return p


def test_quality_accepts_1080p_footage():
    assert asm.quality_issues(quality_plan()) == []


def test_quality_refuses_720p_footage_even_if_scaled_later():
    p = quality_plan()
    vplan.get_shot(p, "s03")["outputs"]["footage_probe"] = {"duration_s": 8.0, "fps": 24.0, "width": 1280, "height": 720}
    issues = asm.quality_issues(p)
    assert [i.code for i in issues] == ["QUALITY_BELOW_1080"] and "s03" in issues[0].path


def test_quality_refuses_unmeasured_footage():
    p = quality_plan()
    del vplan.get_shot(p, "s01")["outputs"]["footage_probe"]
    assert [i.code for i in asm.quality_issues(p)] == ["QUALITY_BELOW_1080"]


def test_quality_vertical_1080_is_fine():
    p = quality_plan()
    for sid in ("s01", "s03"):
        vplan.get_shot(p, sid)["outputs"]["footage_probe"].update(width=1080, height=1920)
    assert asm.quality_issues(p) == []


def test_balanced_does_not_require_1080():
    p = quality_plan()
    p["project"]["mode"] = "balanced"
    vplan.get_shot(p, "s03")["outputs"]["footage_probe"] = {"duration_s": 8.0, "fps": 24.0, "width": 1280, "height": 720}
    assert asm.quality_issues(p) == []


def test_quality_build_refuses_720p(tmp_path):
    p = quality_plan()
    vplan.get_shot(p, "s03")["outputs"]["footage_probe"]["height"] = 720
    path = tmp_path / "video-plan.json"
    vplan.save_plan(p, path)
    assert asm.main(["build", str(path)]) == 1
