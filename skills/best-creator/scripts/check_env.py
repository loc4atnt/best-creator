#!/usr/bin/env python3
"""Check that this workspace can run gflow-cli, ffmpeg-skill and HyperFrames, and say how to fix what is missing.

  check_env.py [--project DIR] [--agent claude-code|codex|cursor] [--home DIR] [--json]

Exit 0 = everything ready ("full"), 3 = ready without gflow ("no-gflow": no real-looking footage),
4 = blocked (ffmpeg-skill or HyperFrames cannot run). Fixes marked "user" must be run by the
person (print them as `! <command>`); the agent may run the others. Also writes
<project>/.best-creator/env.json for the other scripts. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping

HERE = Path(__file__).resolve().parent


@dataclass
class CmdResult:
    code: int
    out: str
    err: str


Runner = Callable[..., CmdResult]


@dataclass
class Check:
    id: str
    tool: str  # gflow | ffmpeg_skill | hyperframes | base
    level: str  # runtime | skill | ready | optional
    ok: bool
    found: str | None
    need: str
    fix: str | None = None
    who: str | None = None  # agent | user
    instruction: bool = False  # True: the fix is something to read/do, not a command to type


CHECK_LEVELS: dict[str, str] = {
    "python": "runtime", "node": "runtime", "npx": "runtime", "ffmpeg": "runtime",
    "uv": "runtime", "chrome": "runtime", "gflow_cli": "runtime", "gflow_skills": "skill",
    "gflow_doctor": "ready", "gflow_auth": "ready", "gflow_lane": "ready", "gflow_safety_ack": "ready",
    "ffmpeg_skill_installed": "skill", "ffmpeg_skill_doctor": "ready",
    "hyperframes_cli": "runtime", "hyperframes_skills": "skill", "hyperframes_doctor": "ready",
    "heygen_signin": "optional",
}
CHECK_TOOL = {
    "python": "base", "node": "base", "npx": "base", "ffmpeg": "base",
    "uv": "gflow", "chrome": "gflow", "gflow_cli": "gflow", "gflow_skills": "gflow", "gflow_doctor": "gflow",
    "gflow_auth": "gflow", "gflow_lane": "gflow", "gflow_safety_ack": "gflow",
    "ffmpeg_skill_installed": "ffmpeg_skill", "ffmpeg_skill_doctor": "ffmpeg_skill",
    "hyperframes_cli": "hyperframes", "hyperframes_skills": "hyperframes", "hyperframes_doctor": "hyperframes",
    "heygen_signin": "hyperframes",
}
SKILL_DIRS = {
    "claude-code": [".claude/skills"],
    "codex": [".agents/skills", ".codex/skills"],
    "cursor": [".cursor/skills"],
    "unknown": [".claude/skills", ".agents/skills", ".cursor/skills"],
}
HF_ESSENTIAL = ("Node.js", "FFmpeg", "Chrome")


def load_facts() -> dict:
    return json.loads((HERE / "tool_facts.json").read_text(encoding="utf-8"))


def load_fixes() -> dict:
    return json.loads((HERE / "fixes.json").read_text(encoding="utf-8"))


def fix_for(fixes: dict, check_id: str, os_name: str, agent: str) -> dict | None:
    by_os = fixes.get(check_id, {}).get(os_name, {})
    return by_os.get(agent) or by_os.get("*")


def detect_os() -> str:
    s = platform.system()
    return {"Darwin": "macos", "Windows": "windows"}.get(s, "linux")


def detect_agent(env: Mapping[str, str], home: Path) -> str:
    if env.get("CLAUDECODE") or env.get("CLAUDE_CODE_ENTRYPOINT"):
        return "claude-code"
    if any(k.startswith("CODEX_") for k in env):
        return "codex"
    if any(k.startswith("CURSOR_") for k in env):
        return "cursor"
    return "unknown"


def resolve_exe(name: str, os_name: str | None = None) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    if (os_name or detect_os()) == "windows":
        for ext in (".cmd", ".exe", ".bat"):
            found = shutil.which(name + ext)
            if found:
                return found
    return None


def default_runner(argv: list[str], timeout: int = 30) -> CmdResult:
    exe = resolve_exe(argv[0], detect_os())
    if exe is None:
        return CmdResult(127, "", f"{argv[0]}: not found")
    try:
        env = dict(os.environ)
        env.setdefault("GFLOW_CLI_LEASE_WAIT_SECONDS", "120")  # wait for another gflow command's profile lock
        p = subprocess.run([exe, *argv[1:]], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return CmdResult(124, "", f"{argv[0]}: timed out after {timeout}s")
    except OSError as e:
        return CmdResult(126, "", str(e))
    return CmdResult(p.returncode, p.stdout or "", p.stderr or "")


def parse_version(text: str) -> tuple[int, ...]:
    m = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", text or "")
    if not m:
        return ()
    return tuple(int(g) for g in m.groups() if g is not None)


def _ver(s: str) -> tuple[int, ...]:
    return parse_version(s)


def ffmpeg_features(version_text: str) -> dict:
    head = (version_text or "").splitlines()[0] if version_text else ""
    m = re.search(r"ffmpeg version n?(\d+(?:\.\d+)*)", head)
    return {
        "version": parse_version(m.group(1)) if m else (),
        "libass": "--enable-libass" in version_text,
        "freetype": "--enable-libfreetype" in version_text,
    }


def _json(text: str) -> dict | None:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        i = (text or "").find("{")
        if i > 0:
            try:
                return json.loads(text[i:])
            except json.JSONDecodeError:
                return None
        return None


def _skill_dir(home: Path, project: Path, agent: str, name: str) -> Path | None:
    for base in [project / ".claude" / "skills"] + [home / d for d in SKILL_DIRS.get(agent, SKILL_DIRS["unknown"])]:
        if (base / name / "SKILL.md").exists():
            return base / name
    if agent in ("claude-code", "unknown"):  # Claude Code plugins
        plugins = home / ".claude" / "plugins"
        if plugins.exists():
            for p in plugins.glob(f"**/skills/{name}/SKILL.md"):
                return p.parent
    return None


def _chrome_present(os_name: str, runner: Runner, path_exists) -> bool:
    if os_name == "macos":
        return path_exists("/Applications/Google Chrome.app")
    if os_name == "windows":
        roots = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.environ.get("LOCALAPPDATA", "")]
        return any(path_exists(os.path.join(r, "Google", "Chrome", "Application", "chrome.exe")) for r in roots if r)
    return any(runner([n, "--version"]).code == 0 for n in ("google-chrome", "google-chrome-stable"))


def run_checks(os_name: str, agent: str, runner: Runner, home: Path, project: Path,
               path_exists: Callable[[str], bool] = os.path.exists) -> list[Check]:
    facts = load_facts()
    mins = {k: _ver(v) for k, v in facts["min_versions"].items()}
    out: list[Check] = []

    def add(cid, ok, found, need):
        out.append(Check(cid, CHECK_TOOL[cid], CHECK_LEVELS[cid], bool(ok), found, need))

    py = sys.version_info[:3]
    add("python", py >= mins["python"], ".".join(map(str, py)), f"Python >= {facts['min_versions']['python']}")

    r = runner(["node", "--version"])
    add("node", r.code == 0 and _ver(r.out) >= mins["node"], r.out.strip() or None, f"Node.js >= {facts['min_versions']['node']}")
    r = runner(["npx", "--version"])
    add("npx", r.code == 0, r.out.strip() or None, "npx (comes with Node.js)")

    # ffmpeg-skill's doctor resolves the build it will really use (on macOS the keg-only ffmpeg-full)
    d = runner(["npx", "-y", "ffmpeg-skill", "doctor", "--json"], 120)
    ffs_doc = _json(d.out) if d.code == 0 else None
    ffs_ok = bool(ffs_doc and ffs_doc.get("ok"))
    r = runner(["ffmpeg", "-version"])
    feats = ffmpeg_features(r.out) if r.code == 0 else {"version": (), "libass": False, "freetype": False}
    text_ok = (feats["libass"] and feats["freetype"]) or ffs_ok
    add("ffmpeg", r.code == 0 and feats["version"] >= mins["ffmpeg"] and text_ok,
        ".".join(map(str, feats["version"])) + ("" if feats["libass"] else " (no libass on PATH)") if feats["version"] else None,
        f"FFmpeg >= {facts['min_versions']['ffmpeg']} with libass + libfreetype (captions, titles)")

    # gflow
    r = runner(["uv", "--version"])
    add("uv", r.code == 0, r.out.strip() or None, "uv (installs gflow and its Python)")
    add("chrome", _chrome_present(os_name, runner, path_exists), None, "Google Chrome (gflow signs in through it)")
    r = runner(["gflow", "--version"])
    add("gflow_cli", r.code == 0 and _ver(r.out) >= mins["gflow"], r.out.strip() or None, f"gflow-cli >= {facts['min_versions']['gflow']}")
    gflow_present = r.code == 0
    gs = [_skill_dir(home, project, agent, n) for n in ("gflow-cli", "video-production")]
    add("gflow_skills", all(gs), ", ".join(str(g) for g in gs if g) or None, "gflow's gflow-cli + video-production skills")
    if gflow_present:
        r = runner(["gflow", "doctor", "--json"], 120)
        doc = _json(r.out)
        bad = [c["check"] for c in (doc or {}).get("checks", []) if c.get("severity") in ("fail", "error")]
        add("gflow_doctor", r.code in (0, 33) and doc is not None and not bad, ", ".join(bad) or (doc or {}).get("overall_status"), "gflow doctor without failures")
        r = runner(["gflow", "auth", "status"], 180)
        text = r.out + r.err
        signed_in = r.code == 0 and "Flow session verified" in text
        if not signed_in and any(k in text for k in ("probe_error", "ProfileLocked", "locked")):
            r = runner(["gflow", "auth", "status"], 180)  # a busy profile or a flaky probe is not a signed-out user
            text = r.out + r.err
            signed_in = r.code == 0 and "Flow session verified" in text
        add("gflow_auth", signed_in, "signed in" if signed_in else "not signed in", "a signed-in Google Flow session")
        lane = ("B" if "auth_migrated_host_fallback_authenticated" in text else "A") if signed_in else "unavailable"
    else:
        add("gflow_doctor", False, None, "gflow doctor without failures")
        add("gflow_auth", False, None, "a signed-in Google Flow session")
        lane = "unavailable"
    add("gflow_lane", lane in ("A", "B"), lane, "a Flow account gflow can drive (lane A or B)")
    add("gflow_safety_ack", (project / ".best-creator" / "gflow-safety-ack").exists(), None,
        "the user has read gflow's DISCLAIMER and ACCOUNT_SAFETY notes and accepted them")

    # ffmpeg-skill
    fdir = _skill_dir(home, project, agent, "ffmpeg-skill")
    add("ffmpeg_skill_installed", fdir is not None, str(fdir) if fdir else None, "the ffmpeg-skill skill")
    add("ffmpeg_skill_doctor", ffs_ok,
        ", ".join((ffs_doc or {}).get("missing") or []) or ((ffs_doc or {}).get("ffmpeg")), "ffmpeg-skill doctor ok")

    # HyperFrames
    r = runner(["npx", "-y", "hyperframes", "--version"], 180)
    add("hyperframes_cli", r.code == 0 and _ver(r.out) >= mins["hyperframes"], r.out.strip() or None,
        f"HyperFrames >= {facts['min_versions']['hyperframes']}")
    hs = [_skill_dir(home, project, agent, n) for n in ("hyperframes", "media-use")]
    add("hyperframes_skills", all(hs), ", ".join(str(h) for h in hs if h) or None, "HyperFrames' hyperframes + media-use skills")
    r = runner(["npx", "-y", "hyperframes", "doctor", "--json"], 180)
    hdoc = _json(r.out)
    rows = {c["name"]: c for c in (hdoc or {}).get("checks", [])}
    failing = [n for n in HF_ESSENTIAL if not rows.get(n, {}).get("ok")]
    add("hyperframes_doctor", hdoc is not None and not failing, ", ".join(failing) or "Node.js, FFmpeg, Chrome ok", "HyperFrames doctor: Node.js, FFmpeg and Chrome rows ok")
    r = runner(["npx", "-y", "hyperframes", "auth", "status"], 60)
    add("heygen_signin", r.code == 0, "signed in" if r.code == 0 else "not signed in",
        "optional free HeyGen sign-in: music catalog and more sound effects")

    fixes = load_fixes()
    for c in out:
        if not c.ok:
            f = fix_for(fixes, c.id, os_name, agent)
            if f:
                c.fix, c.who, c.instruction = f["cmd"], f["who"], bool(f.get("instruction"))
    return out


def summarize(checks: list[Check], os_name: str, agent: str) -> dict:
    def ready(tool):
        # a pending safety acknowledgement is a conversation step, not a broken install
        return all(c.ok for c in checks if c.tool in (tool, "base") and c.level != "optional" and c.id != "gflow_safety_ack")
    needs_ack = any(c.id == "gflow_safety_ack" and not c.ok for c in checks)
    rd = {"gflow": ready("gflow"), "ffmpeg_skill": ready("ffmpeg_skill"), "hyperframes": ready("hyperframes")}
    mode = "blocked" if not (rd["ffmpeg_skill"] and rd["hyperframes"]) else ("full" if rd["gflow"] else "no-gflow")
    lane = next((c.found for c in checks if c.id == "gflow_lane"), "unavailable") or "unavailable"
    user_steps, agent_steps = [], []
    for c in checks:
        if c.ok or not c.fix or c.level == "optional":
            continue
        step = f"! {c.fix}" if c.who == "user" and not c.instruction else c.fix
        (user_steps if c.who == "user" else agent_steps).append(step)
    return {"os": os_name, "agent": agent, "mode": mode, "lane": lane, "ready": rd, "gflow_needs_ack": needs_ack and rd["gflow"],
            "agent_steps": list(dict.fromkeys(agent_steps)), "user_steps": list(dict.fromkeys(user_steps)),
            "checks": [asdict(c) for c in checks]}


def _report(s: dict) -> str:
    lines = [f"best-creator setup check — {s['os']}, {s['agent']}: mode {s['mode'].upper()}"]
    for tool in ("base", "gflow", "ffmpeg_skill", "hyperframes"):
        lines.append(f"\n[{tool}]")
        for c in (c for c in s["checks"] if c["tool"] == tool):
            mark = "ok " if c["ok"] else ("-- " if c["level"] == "optional" else "XX ")
            lines.append(f"  {mark}{c['id']:24} {c['found'] or ''}" + ("" if c["ok"] else f"   need: {c['need']}"))
    if s["agent_steps"]:
        lines.append("\nThe agent can run:")
        lines += [f"  {x}" for x in s["agent_steps"]]
    if s["user_steps"]:
        lines.append("\nAsk the user to run (in the prompt):")
        lines += [f"  {x}" for x in s["user_steps"]]
    if s.get("gflow_needs_ack"):
        lines.append("\ngflow is installed and signed in; before its first use, the user must accept its account-safety notes (see above).")
    if s["mode"] == "no-gflow":
        lines.append("\nWithout gflow: videos can use HyperFrames animation and the user's own footage, but no generated real-looking footage.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", default=".")
    ap.add_argument("--agent", choices=("claude-code", "codex", "cursor", "unknown"))
    ap.add_argument("--home", default=str(Path.home()))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    home, project = Path(a.home), Path(a.project).resolve()
    os_name = detect_os()
    agent = a.agent or detect_agent(os.environ, home)
    checks = run_checks(os_name, agent, default_runner, home, project)
    s = summarize(checks, os_name, agent)
    fdir = next((c.found for c in checks if c.id == "ffmpeg_skill_installed" and c.ok), None)
    (project / ".best-creator").mkdir(parents=True, exist_ok=True)
    env = {"os": os_name, "agent": agent, "ffmpeg_skill_dir": fdir,
           "hyperframes_cmd": ["npx", "-y", "hyperframes"], "gflow_cmd": ["gflow"], "lane": s["lane"],
           "mode": s["mode"], "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (project / ".best-creator" / "env.json").write_text(json.dumps(env, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(s, ensure_ascii=False, indent=2) if a.json else _report(s))
    return {"full": 0, "no-gflow": 3, "blocked": 4}[s["mode"]]


if __name__ == "__main__":
    sys.exit(main())
