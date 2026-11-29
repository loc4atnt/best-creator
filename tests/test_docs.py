import json
import re
from pathlib import Path

import plan as planmod

SKILL = Path(__file__).parents[1] / "skills" / "best-creator"
FACTS = planmod.load_facts()


def _json_blocks(md: str) -> list[str]:
    return re.findall(r"```json\n(.*?)```", md, re.S)


def test_plan_format_examples_a_to_c_validate():
    blocks = [b for b in _json_blocks((SKILL / "references" / "plan-format.md").read_text(encoding="utf-8")) if '"schema_version"' in b]
    complete = [json.loads(b) for b in blocks if '["…"]' not in b and 'SHOT' not in b]
    assert len(complete) == 3
    for p in complete:
        errors = [i for i in planmod.validate(p, FACTS) if i.level == "error"]
        assert errors == [], (p["project"]["title"], errors)


def test_skill_md_is_short_and_names_real_commands():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) < 400
    scripts = {p.stem for p in (SKILL / "scripts").glob("*.py")}
    for name, sub in re.findall(r"S/([a-z_]+)\.py ([a-z-]+)", text):
        assert name in scripts, name
        src = (SKILL / "scripts" / f"{name}.py").read_text(encoding="utf-8")
        if sub not in ("video",):  # positional args like 'video-plan.json' are filtered below
            assert f'"{sub}"' in src or sub.startswith("video"), (name, sub)


def test_forbidden_assembly_paths_only_mentioned_as_never():
    for f in [SKILL / "SKILL.md", *(SKILL / "references").glob("*.md")]:
        for line in f.read_text(encoding="utf-8").splitlines():
            for bad in ("scene create", "video assemble", "video captions"):
                if bad in line:
                    assert re.search(r"[Nn]ever|not |no `|no scene|isn't|cannot", line), (f.name, line)


def test_skill_asks_the_direction_and_never_spends_hyperframes_credits():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "project.mode" in text and "Balanced" in text and "Quality" in text
    for f in [SKILL / "SKILL.md", *(SKILL / "references").glob("*.md")]:
        body = f.read_text(encoding="utf-8")
        assert "--music" not in body, f.name  # no paid-music HyperFrames folder any more
        assert "--budget hyperframes" not in body, f.name


def test_quality_rank_names_known_priced_models():
    rank = FACTS["modes"]["quality"]["video_rank"]
    assert rank and all(m in FACTS["models"] and m in FACTS["video_credits"] for m in rank)
    assert FACTS["modes"]["balanced"]["video_model"] == FACTS["default_video_model"]
