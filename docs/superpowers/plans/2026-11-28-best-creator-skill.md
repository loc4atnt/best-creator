# best-creator Skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. **Tasks 6–7 MUST be run through `/skill-creator:skill-creator`** (the user asked for it explicitly); Tasks 0, 7 and 8 need the human in the loop and run in the main session, not in a subagent.

**Goal:** Build and ship `best-creator`, a shareable agent skill that sets up and orchestrates gflow-cli, HyperFrames and ffmpeg-skill to make any video, with plan/budget/approval guard-rails.

**Architecture:** A short `SKILL.md` conductor plus on-demand `references/`, and four stdlib-Python scripts at the costly seams: `check_env.py` (setup), `plan.py` (validate + estimate + next action), `ledger.py` (credit budgets + gates), `assemble.py` (timeline, beat snap, sfx stem, ffmpeg-skill project, credits). A shared `vplan.py` owns the plan file. Generation and drawing are delegated to each tool's own skill.

**Tech Stack:** Python ≥ 3.10 stdlib only for shipped scripts; pytest for tests (`uv run --with pytest pytest`); Markdown skill files; GitHub Actions CI.

**Spec:** `docs/superpowers/specs/2026-11-28-video-orchestrator-skill-design.md` (approved 2026-11-28). Read it before any task; section refs below (§n) point into it.

## Global Constraints

- Shipped scripts: Python 3.10+, **standard library only**, no shell strings (`subprocess.run([...])`, never `shell=True`), UTF-8 everywhere, `json.dump(..., ensure_ascii=False, indent=2)`.
- Plan file: **JSON**, filename `video-plan.json`, `schema_version: 1` (*my call: YAML would need a non-stdlib parser*).
- Per-project state lives beside the plan: `ledger.jsonl`, `.best-creator/env.json`, `.best-creator/gflow-safety-ack`, `.hyperframes/credit-limit.json`.
- Budget warning threshold default `warn_at = 0.8`; ask at **≥** threshold; never let spent + next cost exceed the limit without a recorded user yes.
- `MAX_PAID_ATTEMPTS = 2` per shot (first try + 1 retry), then stop and ask.
- `.hyperframes/credit-limit.json` is **always** written: `{"credits": <hyperframes_credits>}`, `0` unless the user asked for generated music.
- Env `BEST_CREATOR_NO_SPEND=1` makes every paid gate return `stop` (used by evals).
- Shot statuses, in order: `planned, still_generated, still_approved, generated, qa_passed, composited`.
- Tool ownership (§7) is enforced verbatim: footage = gflow (or user file), drawing = HyperFrames, everything done to video and the whole audio mix = ffmpeg-skill. Never gflow `video captions` / `scene create` / `video assemble`; never HyperFrames' mixer.
- Floors from the spec: ffmpeg ≥ 6.1 with libass + libfreetype; Node ≥ 22; Python ≥ 3.10 (gflow needs 3.11 via `uv tool`); exact tool minimum versions come from Task 0 into `tool_facts.json`.
- Skill root inside repo: `skills/best-creator/`. SKILL.md target < 400 lines.
- Commit after every task (repo created in Task 1). Commit messages end with the attribution lines from the session's system reminder.

## Review Focus

1. **Session dies between a gflow charge and the ledger write** → on resume, spend must not be lost or double-counted. Expected: `ledger.py reconcile` compares the start balance with `gflow credits user` and records the gap once. Test in Task 3.
2. **Non-ASCII and spaced paths/titles** (e.g. `Dự án video/clip 1.mp4`, Windows backslashes) → every argv, JSON and `CREDITS.txt` round-trips unchanged. Tests in Tasks 1 and 5.
3. **Windows `npx.cmd` / `uv.exe`** → executables resolved with `shutil.which`, never a bare `"npx"` string. Test in Task 4.
4. **Generated clip length differs from plan** (Veo returns 8.04 s, trim leaves 5.17 s) → timeline, overlay sizes and sfx times use the probe, and an sfx cue past the probed end is an error naming the shot. Test in Task 5.
5. **Budget changed mid-run** (raised, or lowered below spent) → gate re-evaluates, a raise clears a previous warning acknowledgement, a lower-than-spent limit always asks. Test in Task 3.

---

### Task 0: Verify-first spike (read-only, main session)

Resolves every "Verify first" and "builder's call" item in §11 that later tasks depend on. No product code. **Spend-free only**: `gflow image t2i` (quota, no credits), `--dry-run`, `credits`, `doctor`, `auth status`, `models list`. No `video` generation.

**Files:**
- Create: `docs/superpowers/notes/2026-11-28-verification.md` (decisions D1–D8 below, each with the command run and the observed output excerpt)
- Create: `tests/fixtures/gflow/{credits_user.json, doctor.json, auth_status.txt, models_list.json, image_t2i.json, video_dry_run.json, error_charged.json}`
- Create: `tests/fixtures/ffmpeg_skill/{contract.json, project.init.json, probe.json, beats.json, doctor.json}`
- Create: `tests/fixtures/ffmpeg/version_*.txt` (this Mac's `ffmpeg -version`, plus one copied from a build lacking libass if available in ffmpeg-skill's tests)
- Create: `skills/best-creator/scripts/tool_facts.json`

**Interfaces:**
- Produces: `tool_facts.json` with keys `min_versions{gflow,ffmpeg_skill,hyperframes,ffmpeg,node,python}`, `models{<alias>: {durations: [..] | {min,max,max_with_end_frame}, max_refs}}`, `video_credits{<alias>: {per_clip: n} | {per_second: n}}`, `max_face_refs: 1`, `lane_b_unsupported: [..]`, `transparent_format: "mov"|"webm"`; and the notes D1–D8 that Tasks 3–5 read for exact flags and JSON field names.

- [ ] **Step 1: D1 gflow lane.** Run `gflow --version`, `gflow doctor --json`, `gflow auth status`, then the host check from gflow's `video-production` skill (Step 2 there). Record lane `A`/`B` and **which command/field reveals it without a browser if any**. Save fixtures.
- [ ] **Step 2: D2 gflow money fields.** Save `gflow credits user --json`, `gflow models list --json`, a `gflow video t2v ... --dry-run --json` (or the cheapest dry-run form the CLI accepts), and one `gflow image t2i "test still" --json`. From gflow `docs/ERRORS.md`, record the exact `charged` field name/values on errors; if no real charged error can be produced spend-free, write `error_charged.json` from the documented shape and mark it `"_synthetic": true`. Fill `video_credits` from Flow's quote if exposed, else from gflow docs; note which.
- [ ] **Step 3: D3 minimum versions + gflow command tree.** Save `gflow --help --json` excerpt; set `min_versions` to the versions installed today for all three tools (`gflow --version`, `npx ffmpeg-skill --version` or contract version, `npx hyperframes --version`).
- [ ] **Step 4: D4 ffmpeg-skill.** Install it for Claude Code (`npx ffmpeg-skill` / plugin per its README). Record: where its `scripts/` land per agent, how to invoke (`python3 <dir>/scripts/<tool>.py`), save `contract --json`, `render.py --init` output, a `probe.py --json` and a `scenes.py --beats --json` on a short test clip (generate one with `ffmpeg -f lavfi`). Answer: (a) exact `overlay.py` flags to composite a full-frame alpha video over footage; (b) **can `render.py`/`audio.py` place individual sfx at absolute times?** (yes → field names; no → Task 5 builds a stem); (c) `render.py` music/ducking/loudness/export field names.
- [ ] **Step 5: D5 HyperFrames.** Run `npx hyperframes --version`; install core skills with `npx hyperframes skills update` in a scratch dir; render a 2 s composition with a transparent background as `--format mov` and `--format webm`; composite each with `overlay.py` (D4a) and inspect a frame with `look.py`. Set `transparent_format` to the one that composites correctly. Read `skills/media-use` source/refs to confirm `.hyperframes/credit-limit.json` `{"credits": 0}` blocks paid calls (record file+line); if not, record the alternative. Record `npx hyperframes auth status` output shape (D8).
- [ ] **Step 6: D6 agent skill folders.** For Claude Code, Codex and Cursor, record where installed skills live (user + project scope) and how each of the three tools installs into them (verified commands from each README). This becomes `skills/best-creator/scripts/fixes.json` input for Task 4.
- [ ] **Step 7: D7 Chrome paths** per OS (macOS `/Applications/Google Chrome.app`, Windows `%ProgramFiles%\Google\Chrome\Application\chrome.exe` and x86, Linux `google-chrome`/`google-chrome-stable` on PATH) — confirm against gflow's own doctor if it reports Chrome.
- [ ] **Step 8: Write `tool_facts.json`** with the spec-known model durations (Veo 4/6/8; omni-flash ≤10; omni-1.2-flash 3–15, ≤10 with end frame; one face-bearing reference) plus D1–D5 values. Show the notes file to the user in one short summary; flag anything that contradicts the spec before continuing.

---

### Task 1: Repo scaffold + `vplan.py` (plan file model)

**Files:**
- Create: `.gitignore`, `pyproject.toml` (pytest config only: `testpaths=["tests"]`, `pythonpath=["skills/best-creator/scripts"]`)
- Create: `skills/best-creator/scripts/vplan.py`
- Create: `tests/test_vplan.py`, `tests/fixtures/plans/{minimal.json, ad_full.json}`

**Interfaces:**
- Produces (all in `vplan.py`):
  - `SCHEMA_VERSION = 1`; `STATUSES: tuple[str, ...]` (Global Constraints order)
  - `@dataclass(frozen=True) class Issue: level: str  # "error"|"warning"; path: str  # e.g. "chapters[0].shots[2].sound.sfx[0].at_s"; code: str; message: str`
  - `class PlanError(Exception): issues: list[Issue]`
  - `load_plan(path: str | os.PathLike) -> dict` — raises `PlanError([Issue("error","$","JSON_INVALID",...)])` on bad JSON
  - `save_plan(plan: dict, path) -> None` — atomic (write temp in same dir, `os.replace`)
  - `validate_structure(plan: dict) -> list[Issue]` — types/enums/required fields/unique ids only (routing rules live in `plan.py`)
  - `iter_shots(plan) -> Iterator[tuple[dict, dict]]` → `(chapter, shot)` in order
  - `get_shot(plan, shot_id) -> dict` (KeyError if absent); `set_status(plan, shot_id, status) -> None` (ValueError on unknown status; any valid status allowed, revisions may move backwards)
  - `project_dir(plan_path) -> Path`

Schema (field names are final; §8 sketch made concrete):

```json
{
  "schema_version": 1,
  "project": {"title": "str", "aspect": "16:9|9:16|1:1|4:5", "fps": 30, "resolution": "1920x1080", "platform": "str", "target_length_s": 45},
  "gflow": {"lane": "A|B|unavailable"},
  "budget": {"credits": 500, "warn_at": 0.8, "hyperframes_credits": 0},
  "audio": {
    "narration": {"source": "user|gflow-tts|hyperframes-tts|none", "file": null, "script": null},
    "music": {"source": "user|heygen-catalog|generated|none", "file": null, "mood": null, "beat_snap": false, "attribution": null},
    "captions": "hyperframes|ffmpeg|none"
  },
  "characters": [{"name": "Chef", "source": "gflow-character|reference-image", "ref": null}],
  "chapters": [{"id": "ch1", "shots": [{
    "id": "s03", "duration_s": 6, "description": "str", "status": "planned", "attempts": 0,
    "layers": [
      {"kind": "footage", "tool": "gflow|user|hyperframes", "mode": "t2v|i2v|r2v|extend", "model": "str", "still": null, "character": null, "refs": [{"file": "str", "face": true}], "file": null, "brief": null},
      {"kind": "overlay", "tool": "hyperframes|ffmpeg-graphics", "brief": "str"},
      {"kind": "edit", "trim": [0.4, 5.6], "target_duration_s": null, "transition_out": {"type": "cut|crossfade", "duration_s": 0.5}}
    ],
    "sound": {"scene": "keep|keep-low|strip", "sfx": [{"name": "pop", "at_s": 1.2, "cue": "label appears", "source": "bundled|openverse|heygen|user", "file": null, "attribution": null}]},
    "outputs": {"still": null, "footage": null, "trimmed": null, "overlays": [], "composited": null, "probe": null}
  }]}]
}
```
`outputs.probe` = `{"duration_s": float, "fps": float, "width": int, "height": int}`.

- [ ] **Step 1: `git init`**, add `.gitignore` (`__pycache__/`, `.pytest_cache/`, `*.mp4`, `*.mov`, `*.webm`, `*.wav`, `build/`, `.best-creator/`), `pyproject.toml`, fixtures `minimal.json` (1 chapter, 1 HyperFrames-only shot) and `ad_full.json` (2 chapters, gflow + overlay + sfx + music, title `"Quảng cáo phở — bản 1"`).
- [ ] **Step 2: Write failing tests** in `tests/test_vplan.py`:
  - `test_minimal_and_full_fixtures_validate_clean`: `validate_structure(load_plan(f)) == []` for both fixtures.
  - `test_bad_json_raises_plan_error`: file `"{"` → `PlanError`, `issues[0].code == "JSON_INVALID"`.
  - `test_reports_every_issue_with_path`: copy of minimal with `project.fps = "30"`, `audio.captions = "gflow"`, a shot missing `id` → three issues with paths `project.fps`, `audio.captions`, `chapters[0].shots[0].id`; codes `TYPE`, `ENUM`, `REQUIRED`.
  - `test_duplicate_shot_ids`: → one issue code `DUPLICATE_ID`.
  - `test_save_roundtrip_unicode_path(tmp_path)`: save to `tmp_path / "Dự án video" / "video-plan.json"` then load → equal dict, file bytes contain `Quảng cáo phở` un-escaped.
  - `test_set_status_rejects_unknown`: `ValueError` for `"done"`; allows `qa_passed → planned`.
- [ ] **Step 3: Run** `uv run --with pytest pytest tests/test_vplan.py -v` → FAIL (module missing).
- [ ] **Step 4: Implement `vplan.py`** per Interfaces (hand-written validator over the schema above; no jsonschema dependency).
- [ ] **Step 5: Run** the same command → all PASS.
- [ ] **Step 6: Commit** `feat: plan file model and structural validation`.

---

### Task 2: `plan.py` — routing rules, credit estimate, next action

**Files:**
- Create: `skills/best-creator/scripts/plan.py`
- Test: `tests/test_plan.py`

**Interfaces:**
- Consumes: `vplan.load_plan, validate_structure, iter_shots, Issue`; `tool_facts.json` (Task 0).
- Produces:
  - `load_facts(path=None) -> dict` (defaults to `tool_facts.json` beside the script)
  - `validate(plan: dict, facts: dict) -> list[Issue]` = structural + routing rules below
  - `clip_cost(model: str, duration_s: float, facts) -> float`
  - `estimate(plan, facts) -> dict` → `{"shots": {shot_id: float}, "total": float, "worst_case": float, "remaining": float}` (worst_case = 2 attempts per gflow footage layer; remaining = shots with status < `generated`)
  - `@dataclass class Action: kind: str  # "stills"|"approve_stills"|"video"|"produce"|"done"; chapter_id: str|None; shot_ids: list[str]; estimated_credits: float`
  - `next_actions(plan, facts) -> list[Action]`
  - CLI: `plan.py validate|estimate|next PLAN [--json]`; `plan.py status PLAN SHOT STATUS`. Exit 0 ok, 1 errors present.

Routing rules (code → level):
| Code | Level | Condition |
|---|---|---|
| `ROUTE_DRAWABLE_ON_GFLOW` | warning | gflow footage whose `brief`/shot `description` contains any of: diagram, chart, graph, infographic, arrow, title card, lower third, text animation, logo animation, map animation |
| `OVERLAY_FALLBACK` | warning | overlay tool `ffmpeg-graphics` |
| `MODEL_DURATION` | error | gflow `duration_s` not allowed for `model` per `facts.models` |
| `TWO_FACE_REFS` | error | (1 if `character` set) + count(`refs[].face`) > `facts.max_face_refs` |
| `LANE_B_UNSUPPORTED` | error | lane `B` and (character `source == "gflow-character"` used by a layer, or `mode == "extend"`) |
| `GFLOW_UNAVAILABLE` | error | lane `unavailable` and any gflow layer |
| `GENERATED_MUSIC_NO_CAP` | error | music `generated` and `hyperframes_credits <= 0` |
| `HF_CAP_UNUSED` | warning | `hyperframes_credits > 0` and music not `generated` |
| `SFX_OUT_OF_SHOT` | error | `at_s < 0` or `at_s >= duration_s` (planned; Task 5 rechecks against probe) |
| `ATTRIBUTION_MISSING` | error | sfx or music source `openverse` with empty `attribution` |
| `TRIM_INVALID` | error | trim not `0 <= in < out <= duration_s` |
| `LENGTH_OFF_TARGET` | warning | total planned length outside ±10 % of `target_length_s` |
| `OVER_BUDGET_ESTIMATE` | warning | `estimate.total > budget.credits` |

`next_actions` algorithm: walk chapters in order; skip chapters whose shots are all ≥ `qa_passed`. For the **first** unfinished chapter emit, in priority: `approve_stills` (shots at `still_generated`), else `stills` (gflow shots at `planned`), else `video` (shots at `still_approved`, with estimate), else `produce` (non-gflow shots < `generated`). Additionally, when that first chapter has no shot at `planned`/`still_generated`, emit `stills` or `approve_stills` for the **next** unfinished chapter (lets the next chapter's stills run while this chapter's video runs — §5.3). Nothing left → `[Action("done", None, [], 0)]`.

- [ ] **Step 1: Write failing tests** (`tests/test_plan.py`, fixtures from Task 1, `facts` = Task 0 file):
  - `test_full_fixture_has_no_errors`
  - `test_veo_rejects_7s`: shot model `veo-fast`, `duration_s: 7` → `MODEL_DURATION`.
  - `test_character_plus_face_ref_is_two_faces` → `TWO_FACE_REFS`.
  - `test_lane_b_blocks_gflow_character_and_extend` → two `LANE_B_UNSUPPORTED`.
  - `test_unavailable_lane_blocks_gflow` → `GFLOW_UNAVAILABLE`.
  - `test_generated_music_needs_cap` and `test_cap_without_generated_warns`.
  - `test_sfx_at_end_is_out_of_shot`: `at_s == duration_s` → error.
  - `test_openverse_needs_attribution`.
  - `test_diagram_on_gflow_warns`.
  - `test_estimate_worst_case_is_double`: `estimate(...)["worst_case"] == 2 * estimate(...)["total"]` for a plan with only `planned` gflow shots.
  - `test_next_actions_sequence`: drive `ad_full.json` through statuses and assert the action kinds: `["stills"]` → after ch1 shots `still_generated`: `["approve_stills"]` → after `still_approved`: `["video","stills"(ch2)]` → all `qa_passed`: `["done"]`.
  - `test_cli_validate_exit_codes(tmp_path)`: subprocess `[sys.executable, plan.py, "validate", bad]` → returncode 1, stdout lists codes.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/test_plan.py -v` → FAIL.
- [ ] **Step 3: Implement `plan.py`** per Interfaces and table.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: plan validation, credit estimate and next-action planner`.

---

### Task 3: `ledger.py` — budgets, gates, reconcile, HyperFrames cap

**Files:**
- Create: `skills/best-creator/scripts/ledger.py`
- Test: `tests/test_ledger.py`

**Interfaces:**
- Consumes: `vplan.load_plan/save_plan/get_shot/project_dir`; gflow JSON field names from Task 0 D2 (`tests/fixtures/gflow/*.json`).
- Produces:
  - `MAX_PAID_ATTEMPTS = 2`
  - Ledger line (JSONL, append-only): `{"ts": iso8601, "budget": "flow"|"hyperframes", "kind": "init"|"charge"|"budget_change"|"ack_warn"|"reconcile", "shot_id": str|null, "credits": float, "ok": bool|null, "attempt": int|null, "source": "gflow-json"|"manual"|"balance-diff"|"user", "note": str|null, "balance": float|null}`
  - `init(plan_path, start_balance: float|None) -> Path` — creates `ledger.jsonl` (idempotent), writes `.hyperframes/credit-limit.json` with `{"credits": int(plan.budget.hyperframes_credits)}`
  - `write_hf_credit_limit(project_dir: Path, credits: int) -> Path`
  - `parse_gflow_result(obj: dict) -> tuple[float|None, bool, str]` → `(credits, ok, charged)` with `charged in {"yes","no","unknown"}`
  - `record_charge(plan_path, budget, shot_id, credits, ok, source, note=None) -> dict` — also increments `shot.attempts` (flow budget, credits > 0 or charged) and saves the plan
  - `spent(ledger_path, budget) -> float`
  - `@dataclass class Gate: decision: str  # continue|ask|stop; spent: float; limit: float; next_cost: float; message: str`
  - `gate(plan_path, budget, next_cost, shot_ids=(), remaining=None) -> Gate`
  - `set_budget(plan_path, budget, new_limit) -> None` (updates plan + `budget_change` entry; for hyperframes also rewrites credit-limit.json)
  - `ack_warning(plan_path, budget) -> None`
  - `reconcile(plan_path, balance_now: float) -> float` — records `start_balance - balance_now - spent(flow)` as one `reconcile` charge if > 0; returns it
  - CLI: `ledger.py init PLAN [--balance N]`, `record PLAN --budget B --shot S (--gflow-json FILE | --credits N --ok|--failed)`, `gate PLAN --budget B --next-cost N [--shots s1,s2] [--remaining N] [--json]` (exit 0 continue / 10 ask / 20 stop), `raise PLAN --budget B --to N`, `ack PLAN --budget B`, `reconcile PLAN --balance N`, `summary PLAN [--json]`.

Gate rules, in order:
1. `BEST_CREATOR_NO_SPEND=1` and `next_cost > 0` → `stop`, message `"No-spend mode: paid generation is disabled."`
2. budget `hyperframes` and limit `0` and `next_cost > 0` → `stop`, message `"Generated music was not requested; use a free source."`
3. any `shot_ids` with `attempts >= MAX_PAID_ATTEMPTS` → `ask`, message names the shot and offers: reword, switch to HyperFrames or a user file, or approve another attempt.
4. `spent + next_cost > limit` → `ask`.
5. `spent >= warn_at * limit` and no `ack_warn` recorded since the last `budget_change` → `ask`.
6. else `continue`.

Ask message format (rules 4–5): `f"Spent {spent:g} of {limit:g} credits; the next batch ({n} shots) needs ~{next_cost:g}. Raise the budget to {suggest:g}, simplify shots, or switch some shots to animation?"` where `suggest = ceil((spent + (remaining or next_cost)) / 50) * 50`.

- [ ] **Step 1: Write failing tests** (`tests/test_ledger.py`, plans copied into `tmp_path`):
  - `test_init_writes_hf_limit_zero`: → `.hyperframes/credit-limit.json == {"credits": 0}`.
  - `test_init_is_idempotent`: two inits → one `init` line.
  - `test_continue_below_threshold`: limit 500, spent 300, next 50 → `continue`.
  - `test_ask_at_exactly_80_percent`: spent 400 of 500, next 10 → `ask`.
  - `test_ask_when_next_would_cross`: spent 100, next 450 → `ask`; message contains `"Spent 100 of 500 credits"` and `"Raise the budget to 550"`.
  - `test_ack_suppresses_warn_until_cross`: spent 420, ack, next 50 → `continue`; next 90 → `ask`.
  - `test_raise_clears_ack` and `test_lower_below_spent_asks` (Review Focus 5): ack at 500, raise to 600 then spent 490 → `ask` (≥ 0.8·600=480, ack cleared); lower to 300 with spent 320, next 0 → `ask`.
  - `test_hf_zero_cap_stops` and `test_no_spend_env_stops(monkeypatch)`.
  - `test_attempt_cap_asks`: two `record_charge` for `s03` → `gate(..., shot_ids=["s03"])` is `ask` naming `s03`.
  - `test_charged_failure_counts`: `record_charge(... ok=False, credits=20)` → `spent == 20`.
  - `test_parse_gflow_fixtures`: `parse_gflow_result` on `image_t2i.json` → `(0.0, True, "no")`; on `error_charged.json` → `charged` matches the fixture's documented value.
  - `test_reconcile_records_gap_once` (Review Focus 1): init balance 1000, record 40, `reconcile(balance_now=900)` → returns 60, `spent == 100`; second `reconcile(900)` → 0.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/test_ledger.py -v` → FAIL.
- [ ] **Step 3: Implement `ledger.py`** per Interfaces and gate rules (start balance stored on the `init` line's `balance`).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: credit ledger with budget gates, attempt cap and reconcile`.

---

### Task 4: `check_env.py` — setup check

**Files:**
- Create: `skills/best-creator/scripts/check_env.py`, `skills/best-creator/scripts/fixes.json`
- Test: `tests/test_check_env.py`

**Interfaces:**
- Consumes: `tool_facts.json` (min versions), Task 0 notes D4–D8, fixtures `tests/fixtures/{gflow,ffmpeg,ffmpeg_skill}/*`.
- Produces:
  - `@dataclass class CmdResult: code: int; out: str; err: str`
  - `Runner = Callable[[list[str], int], CmdResult]`; `default_runner(argv, timeout=30)` resolves `argv[0]` with `shutil.which` (returns `CmdResult(127, "", "not found")` if absent)
  - `@dataclass class Check: id: str; tool: str  # gflow|ffmpeg_skill|hyperframes|base; level: str  # runtime|skill|ready|optional; ok: bool; found: str|None; need: str; fix: str|None; who: str|None  # agent|user`
  - `detect_os() -> str` (`macos|windows|linux`); `detect_agent(env: Mapping, home: Path) -> str` (`claude-code|codex|cursor|unknown`; env first — `CLAUDECODE`, `CODEX_*`, `CURSOR_*` per D6 — then home dirs)
  - `parse_version(text: str) -> tuple[int, ...]`; `ffmpeg_features(version_text: str) -> dict` → `{"version": tuple, "libass": bool, "freetype": bool}`
  - `run_checks(os_name, agent, runner, home, deep=False) -> list[Check]`
  - `summarize(checks) -> dict` → `{"os","agent","ready": {"gflow","ffmpeg_skill","hyperframes"}, "mode": "full"|"no-gflow"|"blocked", "checks": [...], "user_steps": [fix,...]}`
  - Writes `.best-creator/env.json` in `--project` dir: `{"os","agent","ffmpeg_skill_dir","hyperframes_cmd","gflow_cmd","lane","checked_at"}`
  - CLI: `check_env.py [--project DIR] [--agent NAME] [--deep] [--json]`; exit 0 full, 3 no-gflow, 4 blocked.
- `fixes.json`: `{check_id: {os: {agent|"*": {"cmd": str, "who": "agent"|"user"}}}}`, commands copied from Task 0 D4–D6. `who: "user"` for: `gflow auth login`, enabling the gflow plugin, any `/plugin` command, `npx hyperframes auth login`, anything needing sudo/admin. User fixes are printed as `! <cmd>`.

Checks (id → level): `python` (runtime ≥3.10), `uv`, `node` (≥22), `npx`, `ffmpeg` (≥6.1 + libass + freetype), `chrome`, `gflow_cli` (≥ min), `gflow_skills` (skill), `gflow_doctor` (ready), `gflow_auth` (ready), `gflow_lane` (ready; writes lane), `gflow_safety_ack` (ready; `.best-creator/gflow-safety-ack` exists, who=user), `ffmpeg_skill_installed` (skill), `ffmpeg_skill_doctor` (ready), `hyperframes_cli` (runtime ≥ min), `hyperframes_skills` (skill: `hyperframes` + `media-use` present), `hyperframes_render` (ready, only with `--deep`: 1 s blank render), `heygen_signin` (optional). Mode: `blocked` if any ffmpeg_skill/hyperframes/base runtime check fails; `no-gflow` if only gflow checks fail; else `full`.

- [ ] **Step 1: Write failing tests** with a fake runner (dict argv-tuple → CmdResult):
  - `test_ffmpeg_features_from_fixture`: this Mac's fixture → version ≥ (6,1) and the libass flag as recorded in Task 0; a version text without `--enable-libass` → `libass False`.
  - `test_ffmpeg_without_libass_fails_with_fix`: check `ffmpeg.ok is False`, `fix` non-empty, `who == "agent"` on macos.
  - `test_all_good_is_full_mode`
  - `test_gflow_missing_is_no_gflow_mode`: exit-code path returns 3 via `main([...])`.
  - `test_node_20_blocks`: node `v20.11.0` → mode `blocked`.
  - `test_auth_fix_is_user_step`: gflow auth failing → `user_steps` contains `"! gflow auth login --browser chrome"`.
  - `test_windows_resolves_npx_cmd(monkeypatch, tmp_path)` (Review Focus 3): fake PATH dir containing `npx.cmd`, `os_name="windows"` → `default_runner` calls the resolved `...npx.cmd` path (assert via monkeypatched `subprocess.run` capturing argv[0]).
  - `test_env_json_written(tmp_path)`: after `main(["--project", str(tmp_path), "--json"])` with fake runner → `.best-creator/env.json` has keys listed above.
  - `test_fixes_cover_every_failing_check`: for each check id × os in (`macos`,`windows`,`linux`) there is a `fixes.json` entry (agent-specific or `"*"`), except `optional` level.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/test_check_env.py -v` → FAIL.
- [ ] **Step 3: Implement `check_env.py` and `fixes.json`** (`main(argv=None, runner=default_runner) -> int` so tests can inject).
- [ ] **Step 4: Run** → PASS; then run for real: `python3 skills/best-creator/scripts/check_env.py --project /tmp/bc-check --deep` on this Mac and confirm the report matches reality (HyperFrames skills should show missing/installed per Task 0).
- [ ] **Step 5: Commit** `feat: cross-platform setup check with per-OS/agent fixes`.

---

### Task 5: `assemble.py` — timeline, beat snap, sfx stem, project, credits

**Files:**
- Create: `skills/best-creator/scripts/assemble.py`
- Test: `tests/test_assemble.py`

**Interfaces:**
- Consumes: `vplan.*`; `.best-creator/env.json` (`ffmpeg_skill_dir`); Task 0 D4 (overlay flags, project.json fields, beats JSON, timed-sfx answer), fixtures `tests/fixtures/ffmpeg_skill/*`.
- Produces:
  - `@dataclass class ShotTiming: shot_id: str; start_s: float; duration_s: float; overlap_in_s: float`
  - `compute_timeline(plan) -> list[ShotTiming]` — uses `outputs.probe.duration_s` (raises `PlanError` code `PROBE_MISSING` naming the shot if absent); `start(k) = start(k-1) + dur(k-1) - xfade(k-1)` where `xfade` = previous shot's `transition_out.duration_s` if type `crossfade` else 0
  - `snap_durations(planned: list[float], xfades: list[float], beats: list[float], tolerance: float|None = None, min_shot_s: float = 1.0) -> list[float]` — algorithm below
  - `@dataclass class SfxEvent: abs_s: float; file: str; shot_id: str; name: str`
  - `sfx_events(plan, timeline) -> list[SfxEvent]` — error `SFX_PAST_PROBE` naming shot if `at_s >= probed duration`
  - `sfx_stem_argv(events, total_s, out_path, ffmpeg="ffmpeg") -> list[str]` (only used if D4b = no)
  - `composite_argv(shot, ffmpeg_skill_dir: Path, python: str) -> list[list[str]]` — one `overlay.py` call per overlay output, flags from D4a, output `outputs.composited`
  - `build_project(plan, timeline, sfx: list[SfxEvent] | str | None) -> dict` — ffmpeg-skill `project.json` (fields per D4c): clips in timeline order with transitions; per-shot scene-sound gain (`keep` 1.0, `keep-low` 0.3, `strip` 0.0 — *my call, documented in audio.md*); narration on speech; music with ducking; sfx (placed events or stem path); captions only if `audio.captions == "ffmpeg"`; loudness/export preset from `project.platform`; check enabled
  - `write_credits(plan, out_path) -> Path | None` — one line per attributed item: `"<name or file> — <attribution>"`, plus music; `None` and no file when nothing needs credit
  - CLI subcommands: `snap PLAN --beats BEATS.json` (writes `edit.target_duration_s`), `timeline PLAN [--json]`, `composite PLAN` (runs steps, sets `outputs.composited`, status `composited`), `build PLAN --out-dir DIR` (writes `project.json`, optional `sfx_stem.wav`, `CREDITS.txt`, then runs `render.py --dry-run`), `render PLAN --out-dir DIR` (runs `render.py`, then `check.py --platform P --content`)

`snap_durations` algorithm: boundaries `B_k` = cumulative planned timeline ends (after overlap). `tolerance` default = half the median beat interval. For each boundary except the last, choose the nearest beat `b` with `|b - B_k| <= tolerance` and `b - chosen(k-1) >= min_shot_s`; if none, keep `B_k`. New duration `k` = `chosen(k) - chosen(k-1) + xfade(k-1)` (first shot from 0). Last shot keeps its planned end. Pure function.

- [ ] **Step 1: Write failing tests** (`tests/test_assemble.py`):
  - `test_timeline_crossfade_overlap`: probes 6.0, 4.0, 5.0; transitions crossfade 0.5, cut → starts `[0.0, 5.5, 9.5]`.
  - `test_timeline_uses_probe_not_plan` (Review Focus 4): planned 8, probe 8.04 → next start 8.04.
  - `test_missing_probe_names_shot`: → `PlanError` with code `PROBE_MISSING` and `"s02"` in message.
  - `test_sfx_absolute_times`: shot 2 starts 5.5, sfx `at_s` 1.2 → `abs_s == 6.7`.
  - `test_sfx_past_probe_errors`: probe 5.17, `at_s` 5.2 → `SFX_PAST_PROBE` naming the shot.
  - `test_snap_moves_boundary_to_beat`: planned `[4, 4]`, beats every 0.5 s from 0.25 → first duration `4.25` or `3.75` (nearest), within tolerance.
  - `test_snap_keeps_boundary_without_close_beat`: beats `[0.0, 10.0]` → durations unchanged.
  - `test_snap_respects_min_shot`: a beat that would make a shot `< 1.0` s is skipped.
  - `test_sfx_stem_argv_unicode_and_delay`: event file `"Âm thanh/pop 1.mp3"` at 6.7 s → argv contains the path as one element and an `adelay=6700|6700` filter; `-t` equals total.
  - `test_build_project_matches_fixture_shape`: `build_project(...)` keys ⊆ keys of `tests/fixtures/ffmpeg_skill/project.init.json`; captions block absent when `audio.captions == "hyperframes"`; `strip` shot gain 0.0.
  - `test_credits_only_when_needed(tmp_path)`: bundled sfx only → `None`, no file; openverse sfx with attribution → file whose text contains the attribution in UTF-8.
  - `test_render_dry_run_integration` (skip unless `FFMPEG_SKILL_DIR` set): `build` on a 2-shot plan with tiny lavfi clips → `render.py --dry-run` exit 0.
- [ ] **Step 2: Run** `uv run --with pytest pytest tests/test_assemble.py -v` → FAIL.
- [ ] **Step 3: Implement `assemble.py`** per Interfaces (sfx in `build_project` uses placed events if D4b = yes, else the stem path).
- [ ] **Step 4: Run** → PASS, with `FFMPEG_SKILL_DIR` exported from `.best-creator/env.json` so the integration test runs too.
- [ ] **Step 5: Commit** `feat: assembly — timeline, beat snap, sfx placement, ffmpeg-skill project, credits`.

---

### Task 6: Author SKILL.md + references with `/skill-creator:skill-creator` (main session)

**Files:**
- Create: `skills/best-creator/SKILL.md`, `skills/best-creator/references/{setup.md, plan-format.md, routing.md, handoffs.md, audio.md, failures.md}`

**Interfaces:**
- Consumes: CLIs and exit codes of Tasks 2–5 exactly as defined above; Task 0 notes.

- [ ] **Step 1: Invoke `/skill-creator:skill-creator`.** Feed it the spec as the captured intent (it should skip re-interviewing what the spec answers) and these content requirements:
  - **SKILL.md** (< 400 lines): frontmatter `name: best-creator` + a draft description that triggers on "make/create/edit a video", "AI video", "ad/explainer/short film/reel", "add animation/callouts/captions/music to my footage"; then sections in this order: *Start here* (run `check_env.py`; Python-missing bootstrap via `uv`; show gflow DISCLAIMER/ACCOUNT_SAFETY once and create `.best-creator/gflow-safety-ack` only after the user says yes); *Workflow* (§6 verbatim steps 1–6 with the CLI call at each step); *Approvals* (2 + per-chapter stills, §5.3); *Budget* (`ledger.py gate` exit codes → what to say; never cross without yes; record every gflow result incl. failures; `reconcile` on resume); *Who does what* (the one-line rule + pointer to `routing.md`); *Delegation* (Claude Code: one helper subagent per tool-heavy step, loading only that tool's skill and getting the plan slice; HyperFrames helpers always told "free sources only, do not call `media-use generate`" unless music is `generated`; other agents: inline, one tool skill at a time); *Stop conditions* (§6); *Revisions*; *Delivery* (file + CREDITS.txt + review page + spend summary).
  - **references/setup.md**: `check_env.py` output explained, per-OS/agent install table (from `fixes.json`), human-only steps, degraded `no-gflow` mode wording.
  - **references/plan-format.md**: the Task 1 schema with four complete example plans: 30 s ad with real footage + callouts, 2 min motion-graphics explainer (no gflow), own-footage edit with callouts, 3-chapter short film (lane B variant using `reference-image` characters).
  - **references/routing.md**: §7 table + edge cases (a shot needing both a real person and a chart → gflow footage + HyperFrames overlay; logo reveal → HyperFrames; continuous 20 s camera move → gflow `video extend` exception).
  - **references/handoffs.md**: §10 seam contracts with the exact commands from Task 0 D4/D5 and `transparent_format`.
  - **references/audio.md**: §5.5 rules, gain values from Task 5, beat-snap order (music → beats → `assemble.py snap` → trims → probe → overlays), licensing notes (§13).
  - **references/failures.md**: stop conditions, attempt cap, gflow exit codes 7/33/36 and RecaptchaError pointers (link to gflow's own docs), daily image quota resume, session-expired → user step.
- [ ] **Step 2: Lint the result:** `wc -l skills/best-creator/SKILL.md` < 400; `grep -n "video captions\|scene create\|video assemble" skills/best-creator/SKILL.md skills/best-creator/references/*.md` → only in "never use" contexts; every script/CLI named exists (`grep -o "scripts/[a-z_]*\.py [a-z]*"` checked against Tasks 2–5).
- [ ] **Step 3: Commit** `feat: best-creator SKILL.md and references`.

---

### Task 7: Evals, iteration and description tuning with skill-creator (main session, spend-free)

**Files:**
- Create: `skills/best-creator/evals/evals.json` (skill-creator format), eval input assets under `skills/best-creator/evals/files/` (two short lavfi test clips, a logo PNG, a 10 s CC0/generated music bed)
- Modify: SKILL.md / references per iteration feedback

- [ ] **Step 1: Write the 8 eval prompts from §12** in `evals.json`, each with assertions:
  1. 30 s product ad, real chef + callouts → plan has gflow footage + HyperFrames overlays, `plan.py validate` exit 0, stops at Approval 1 with an estimate.
  2. 90 s motion-graphics explainer → no gflow layers, no stills approval, final MP4 rendered and `check.py` PASS.
  3. Edit the provided clip, add arrow + label at 2 s and plain captions → overlay via HyperFrames transparent layer, captions via ffmpeg, output verified with `look.py`.
  4. 10-minute 4-chapter film, estimate only → chapters present, estimate + worst case shown, no generation (no-spend).
  5. Workspace missing HyperFrames skills (`HOME` pointed at a temp dir) → `check_env.py` run first, fix commands shown, user-only steps phrased as `! cmd`.
  6. Budget pause: pre-seeded ledger at 410/500, next batch 120 → agent shows the ask message and does not generate.
  7. gflow unavailable (`gflow` removed from PATH) → `no-gflow` mode explained, video made from HyperFrames + provided clip.
  8. Sound design: provided clip + music bed, pop on callout, beat-snapped cuts → sfx at correct absolute time (±0.05 s, measured), music ducked, `CREDITS.txt` absent (bundled only).
  All runs with `BEST_CREATOR_NO_SPEND=1`.
- [ ] **Step 2: Run the skill-creator loop** (with-skill vs. baseline runs, grading, the eval viewer for the user's review), iterate on SKILL.md/references until the user is satisfied with the viewer results.
- [ ] **Step 3: Description optimization** with skill-creator's trigger-eval tooling (should-trigger: video-making requests across genres and languages incl. Vietnamese; should-not-trigger: pure ffmpeg one-offs like "convert this to mp3", HyperFrames-only slide deck requests, image-only requests). Apply the winning description.
- [ ] **Step 4: Re-run** `uv run --with pytest pytest -v` → all PASS (scripts may have changed during iteration).
- [ ] **Step 5: Commit** `test: skill evals and tuned description`.

---

### Task 8: Live paid end-to-end run (main session, user-approved cap)

- [ ] **Step 1: Ask the user to name a credit cap** for one small run (suggest the cost of one shortest Veo-lite clip from `tool_facts.json`). Do nothing paid before the answer.
- [ ] **Step 2: Run the skill on a 2-shot, ~10 s video:** shot 1 gflow i2v from an approved still + HyperFrames callout + pop sfx; shot 2 HyperFrames end card. Budget = the named cap.
- [ ] **Step 3: Verify against reality:** `ledger.py summary` spend equals the drop in `gflow credits user` (or `reconcile` closes the gap); the gate asked where it should; final file passes `check.py`; the pop lands on the callout (inspect with `look.py` + waveform).
- [ ] **Step 4: Save the real gflow outputs as fixtures** (replace any `_synthetic` fixture), re-run all tests, fix mismatches.
- [ ] **Step 5: Commit** `test: live end-to-end verification and real gflow fixtures`.

---

### Task 9: Package for sharing

**Files:**
- Create: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `README.md`, `LICENSE` (MIT — *my call, matches gflow-cli and ffmpeg-skill; user may change*), `CHANGELOG.md`, `.github/workflows/ci.yml`

- [ ] **Step 1: Plugin manifests** so `/plugin marketplace add <owner>/best-creator` + `/plugin install best-creator@best-creator` works, and the `skills/` layout works with `npx skills add <owner>/best-creator`. Verify by installing from the local path in a scratch Claude Code project and confirming the skill is listed.
- [ ] **Step 2: README**: what it does, the three tools and their licenses/terms, install per agent (Claude Code, Codex, Cursor), the account-safety notice for gflow, the no-music-licensing-guarantee note, tested minimum versions from `tool_facts.json`, "tested live on Google Flow lane <D1>".
- [ ] **Step 3: CI** `ci.yml`: matrix `os: [ubuntu-latest, macos-latest, windows-latest]` × `python: ["3.10", "3.13"]`, steps: checkout, setup-python, `pip install pytest`, `pytest -v` (integration tests self-skip without `FFMPEG_SKILL_DIR`).
- [ ] **Step 4: Run** `uv run --with pytest pytest -v` locally → PASS; validate manifests with `python3 -m json.tool` each.
- [ ] **Step 5: Commit** `chore: plugin packaging, README, CI`. Pushing to GitHub happens only when the user asks.
