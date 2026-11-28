import json
from pathlib import Path

import pytest

import check_env as ce

FIX = Path(__file__).parent / "fixtures"
FFMPEG_FULL = (FIX / "ffmpeg" / "version_ffmpeg_full.txt").read_text(encoding="utf-8")
FFMPEG_PLAIN = (FIX / "ffmpeg" / "version_homebrew_plain.txt").read_text(encoding="utf-8")
FFMPEG_NO_ASS = FFMPEG_PLAIN
AUTH_B = (FIX / "gflow" / "auth_status.txt").read_text(encoding="utf-8")
GFLOW_DOCTOR = (FIX / "gflow" / "doctor.json").read_text(encoding="utf-8")
FFS_DOCTOR = (FIX / "ffmpeg_skill" / "doctor.json").read_text(encoding="utf-8")
HF_DOCTOR = (FIX / "hyperframes_doctor.json").read_text(encoding="utf-8")
HF_AUTH_NO = (FIX / "hyperframes_auth_status.txt").read_text(encoding="utf-8")

GOOD = {
    ("uv", "--version"): (0, "uv 0.12.13 (Homebrew)"),
    ("node", "--version"): (0, "v22.23.4"),
    ("npx", "--version"): (0, "10.9.2"),
    ("ffmpeg", "-version"): (0, FFMPEG_FULL),
    ("gflow", "--version"): (0, "gflow, version 0.107.0"),
    ("gflow", "doctor", "--json"): (33, GFLOW_DOCTOR),
    ("gflow", "auth", "status"): (0, AUTH_B),
    ("npx", "-y", "ffmpeg-skill", "doctor", "--json"): (0, FFS_DOCTOR),
    ("npx", "-y", "hyperframes", "--version"): (0, "0.9.104"),
    ("npx", "-y", "hyperframes", "doctor", "--json"): (0, HF_DOCTOR),
    ("npx", "-y", "hyperframes", "auth", "status"): (1, HF_AUTH_NO),
}


def fake_runner(table):
    def run(argv, timeout=30):
        code, out = table.get(tuple(argv), (127, ""))
        return ce.CmdResult(code, out, "" if code != 127 else "not found")
    return run


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    for name in ("ffmpeg-skill", "hyperframes", "media-use", "gflow-cli", "video-production"):
        d = h / ".claude" / "skills" / name
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("---\nname: x\n---\n")
    return h


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "proj"
    (p / ".best-creator").mkdir(parents=True)
    (p / ".best-creator" / "gflow-safety-ack").write_text("yes")
    return p


def checks(table, home, project, os_name="macos"):
    return ce.run_checks(os_name, "claude-code", fake_runner(table), home, project, path_exists=lambda p: True)


def by_id(cs):
    return {c.id: c for c in cs}


def test_ffmpeg_features_from_fixture():
    f = ce.ffmpeg_features(FFMPEG_FULL)
    assert f["version"] >= (6, 1) and f["libass"] is True and f["freetype"] is True
    assert ce.ffmpeg_features(FFMPEG_NO_ASS)["libass"] is False


def test_parse_version():
    assert ce.parse_version("gflow, version 0.107.0") == (0, 107, 0)
    assert ce.parse_version("v22.23.4") == (22, 23, 4)
    assert ce.parse_version("nothing") == ()


def test_ffmpeg_without_libass_fails_with_fix(home, project):
    bad_doctor = json.dumps({**json.loads(FFS_DOCTOR), "ok": False, "missing": ["subtitles", "drawtext"]})
    table = {**GOOD, ("ffmpeg", "-version"): (0, FFMPEG_NO_ASS),
             ("npx", "-y", "ffmpeg-skill", "doctor", "--json"): (0, bad_doctor)}
    c = by_id(checks(table, home, project))["ffmpeg"]
    assert c.ok is False and "ffmpeg-full" in c.fix and c.who == "agent"


def test_plain_ffmpeg_ok_when_ffmpeg_skill_found_full_build(home, project):
    c = by_id(checks({**GOOD, ("ffmpeg", "-version"): (0, FFMPEG_PLAIN)}, home, project))["ffmpeg"]
    assert c.ok is True


def test_all_good_is_full_mode(home, project):
    s = ce.summarize(checks(GOOD, home, project), "macos", "claude-code")
    assert s["mode"] == "full", [c for c in s["checks"] if not c["ok"]]
    assert s["lane"] == "B"
    assert s["ready"] == {"gflow": True, "ffmpeg_skill": True, "hyperframes": True}


def test_heygen_signin_is_optional(home, project):
    cs = by_id(checks(GOOD, home, project))
    assert cs["heygen_signin"].ok is False and cs["heygen_signin"].level == "optional"


def test_gflow_missing_is_no_gflow_mode(home, project, monkeypatch):
    table = {k: v for k, v in GOOD.items() if k[0] != "gflow"}
    monkeypatch.setattr(ce, "default_runner", fake_runner(table))
    code = ce.main(["--project", str(project), "--home", str(home), "--agent", "claude-code", "--json"])
    assert code == 3


def test_node_20_blocks(home, project):
    s = ce.summarize(checks({**GOOD, ("node", "--version"): (0, "v20.11.0")}, home, project), "macos", "claude-code")
    assert s["mode"] == "blocked"


def test_auth_fix_is_user_step(home, project):
    table = {**GOOD, ("gflow", "auth", "status"): (1, "Not signed in")}
    s = ce.summarize(checks(table, home, project), "macos", "claude-code")
    assert "! gflow auth login --browser chrome" in s["user_steps"]
    assert s["lane"] == "unavailable"


def test_missing_safety_ack_is_user_step(home, project):
    (project / ".best-creator" / "gflow-safety-ack").unlink()
    c = by_id(checks(GOOD, home, project))["gflow_safety_ack"]
    assert c.ok is False and c.who == "user"


def test_skills_missing_for_cursor_gives_cursor_fix(home, project):
    cs = by_id(ce.run_checks("macos", "cursor", fake_runner(GOOD), home, project, path_exists=lambda p: True))
    assert cs["ffmpeg_skill_installed"].ok is False
    assert "--cursor" in cs["ffmpeg_skill_installed"].fix


def test_windows_resolves_npx_cmd(monkeypatch, tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    exe = bindir / "npx.cmd"
    exe.write_text("@echo off\n")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(bindir))
    monkeypatch.setattr(ce, "detect_os", lambda: "windows")
    seen = {}

    class R:
        returncode, stdout, stderr = 0, "10.9.2", ""

    def fake_run(argv, **kw):
        seen["argv0"] = argv[0]
        return R()

    monkeypatch.setattr(ce.subprocess, "run", fake_run)
    assert ce.default_runner(["npx", "--version"]).code == 0
    assert seen["argv0"].lower().endswith("npx.cmd")


def test_missing_executable_is_127(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert ce.default_runner(["definitely-not-here-xyz"]).code == 127


def test_env_json_written(home, project, monkeypatch):
    monkeypatch.setattr(ce, "default_runner", fake_runner(GOOD))
    ce.main(["--project", str(project), "--home", str(home), "--agent", "claude-code", "--json"])
    env = json.loads((project / ".best-creator" / "env.json").read_text(encoding="utf-8"))
    assert {"os", "agent", "ffmpeg_skill_dir", "hyperframes_cmd", "gflow_cmd", "lane", "checked_at"} <= set(env)
    assert env["ffmpeg_skill_dir"].endswith("ffmpeg-skill")
    assert env["lane"] == "B"


def test_fixes_cover_every_failing_check():
    fixes = ce.load_fixes()
    for cid, level in ce.CHECK_LEVELS.items():
        if level == "optional":
            continue
        for os_name in ("macos", "windows", "linux"):
            for agent in ("claude-code", "codex", "cursor"):
                assert ce.fix_for(fixes, cid, os_name, agent), (cid, os_name, agent)


def test_detect_agent_from_env(tmp_path):
    assert ce.detect_agent({"CLAUDECODE": "1"}, tmp_path) == "claude-code"
    assert ce.detect_agent({"CODEX_HOME": "/x"}, tmp_path) == "codex"
    assert ce.detect_agent({}, tmp_path) == "unknown"


def test_instruction_fix_is_not_a_bang_command(home, project):
    (project / ".best-creator" / "gflow-safety-ack").unlink()
    s = ce.summarize(checks(GOOD, home, project), "macos", "claude-code")
    ack = [x for x in s["user_steps"] if "DISCLAIMER" in x]
    assert ack and not ack[0].startswith("! ")


def test_pending_safety_ack_does_not_degrade_mode(home, project):
    (project / ".best-creator" / "gflow-safety-ack").unlink()
    s = ce.summarize(checks(GOOD, home, project), "macos", "claude-code")
    assert s["mode"] == "full"
    assert s["gflow_needs_ack"] is True


def test_transient_auth_failure_is_retried(home, project):
    calls = {"n": 0}
    base = fake_runner(GOOD)

    def runner(argv, timeout=30):
        if tuple(argv) == ("gflow", "auth", "status"):
            calls["n"] += 1
            if calls["n"] == 1:
                return ce.CmdResult(1, '{"event": "auth_migrated_fallback_probe_error"}\nSigned in to Google, but not to the Flow app', "")
        return base(argv, timeout)

    cs = by_id(ce.run_checks("macos", "claude-code", runner, home, project, path_exists=lambda p: True))
    assert calls["n"] == 2
    assert cs["gflow_auth"].ok is True and cs["gflow_lane"].found == "B"


def test_default_runner_sets_gflow_lease_wait(monkeypatch, tmp_path):
    monkeypatch.delenv("GFLOW_CLI_LEASE_WAIT_SECONDS", raising=False)
    monkeypatch.setattr(ce, "resolve_exe", lambda name, os_name=None: "/bin/" + name)
    seen = {}

    class R:
        returncode, stdout, stderr = 0, "", ""

    def fake_run(argv, **kw):
        seen["env"] = kw.get("env") or {}
        return R()

    monkeypatch.setattr(ce.subprocess, "run", fake_run)
    ce.default_runner(["gflow", "auth", "status"])
    assert seen["env"].get("GFLOW_CLI_LEASE_WAIT_SECONDS") == "120"
