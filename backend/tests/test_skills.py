"""The skill library parses, and the sandbox economics calculator does the maths right."""

import re
import sys
from pathlib import Path

import pytest
from deepagents.middleware.skills import _list_skills_with_errors

from app.agent.factory import (
    IMAGE_DIRECTOR,
    IMAGE_SKILLS_DIR,
    PROMPTS,
    SHARED_SKILLS_DIR,
    SKILLS_DIR,
    STORE_PROFILE,
    VIDEO_DIRECTOR,
    VIDEO_SKILLS_DIR,
    _director_model,
    build_agent,
)
from app.runtime import get_runtime
from app.sandbox.backend import ReadOnlyFilesystemBackend
from tests.conftest import read_events, signup
from tests.test_sandbox import SCRIPT, ExecModel

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sandbox" / "sdk"))
from roarr.economics import sensitivity, unit_economics  # noqa: E402

STRATEGY = {
    "onboarding",
    "account-audit",
    "store-audit",
    "unit-economics",
    "customer-research",
    "competitor-research",
    "brand-positioning",
    "tracking-audit",
    "growth-plan",
}


def test_every_skill_parses():
    backend = ReadOnlyFilesystemBackend(root_dir=SKILLS_DIR, virtual_mode=True)
    skills, error = _list_skills_with_errors(backend, "/")
    assert error is None
    names = {s["name"] for s in skills}
    assert names == {p.name for p in SKILLS_DIR.iterdir() if (p / "SKILL.md").exists()}
    assert STRATEGY <= names and {"shopify-data", "meta-ads-data"} <= names
    for s in skills:
        assert 50 < len(s["description"]) <= 1024


IMAGE = {"art-direction", "paid-ads", "social-posts", "carousels", "product-shoot", "brand-design"}
VIDEO = {"video-direction", "video-storytelling", "ugc-video", "explainer-video", "brand-video"}
SHARED = {"hooks-and-angles", "ad-copy", "markets"}
LIBRARIES = {
    "/image-skills/": IMAGE_SKILLS_DIR,
    "/video-skills/": VIDEO_SKILLS_DIR,
    "/shared-skills/": SHARED_SKILLS_DIR,
}


def _check_refs(root: Path, name: str, body: str) -> None:
    import re

    for ref in re.findall(r"`(references/[\w./-]+)`", body):
        assert (root / name / ref).exists(), (name, ref)
    for prefix, lib in LIBRARIES.items():
        for ref in re.findall(rf"`{prefix}([\w./-]+)`", body):
            assert (lib / ref).exists(), (name, prefix + ref)


@pytest.mark.parametrize(
    ("root", "expected"), [(IMAGE_SKILLS_DIR, IMAGE), (VIDEO_SKILLS_DIR, VIDEO), (SHARED_SKILLS_DIR, SHARED)]
)
def test_creative_skills_parse_and_point_at_real_files(root, expected):
    backend = ReadOnlyFilesystemBackend(root_dir=root, virtual_mode=True)
    skills, error = _list_skills_with_errors(backend, "/")
    assert error is None and {s["name"] for s in skills} == expected
    for s in skills:
        assert 50 < len(s["description"]) <= 1024
    # Creative skills live only in the directors' libraries, never the main one.
    assert not expected & {p.name for p in SKILLS_DIR.iterdir()}
    for name in expected:
        body = (root / name / "SKILL.md").read_text()
        _check_refs(root, name, body)
        for ref in (root / name).rglob("*.md"):
            _check_refs(root, name, ref.read_text())
        if root == IMAGE_SKILLS_DIR:
            import re

            for ref in re.findall(r"`([a-g]-[a-z-]+\.yaml|funnel-and-golden-rules\.yaml)`", body):
                assert (root / name / "references" / "ad-templates" / ref).exists(), (name, ref)
            if name != "art-direction":
                assert "Read `art-direction` first" in body


def test_skills_named_in_prompts_exist():
    import re

    known = IMAGE | VIDEO | SHARED | {p.name for p in SKILLS_DIR.iterdir()}
    for prompt in ("image_director.md", "video_director.md", "main.md"):
        text = (PROMPTS / prompt).read_text()
        for name in re.findall(r"`([a-z]+(?:-[a-z]+)+)` skill|read the `([a-z-]+)`", text):
            assert set(filter(None, name)) <= known, (prompt, name)
    director = (PROMPTS / "video_director.md").read_text()
    for name in VIDEO | SHARED:
        assert f"`{name}`" in director, name


def test_video_library_is_omni_only():
    library = "".join(p.read_text() for p in VIDEO_SKILLS_DIR.rglob("*") if p.is_file())
    for word in ("Seedance", "fal stitch", "master prompt", "Veo"):
        assert word not in library, word
    image_library = "".join(p.read_text() for p in IMAGE_SKILLS_DIR.rglob("*") if p.is_file())
    assert "Nano Banana" not in image_library and "gemini" not in image_library.lower()


def test_directors_run_on_director_model_only(monkeypatch):
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", "sk-test")
    model, model_id = _director_model(None)
    assert model_id == "openai:gpt-6-luna" and model.model_name == "gpt-6-luna"
    assert model.reasoning == {"effort": "low", "summary": "auto"}
    # DIRECTOR_MODEL decides, whatever the chat runs on; the offline demo can be chosen there too.
    monkeypatch.setattr(s, "director_model", "scripted:demo")
    assert _director_model(None)[1] == "scripted:demo"
    # Its provider's key missing, or an unknown model: the directors are off, never another model.
    monkeypatch.setattr(s, "director_model", "anthropic:claude-sonnet-5-5")
    monkeypatch.setattr(s, "anthropic_api_key", None)
    assert _director_model(None) == (None, None)
    monkeypatch.setattr(s, "director_model", "acme:nope")
    assert _director_model(None) == (None, None)


async def test_directors_are_off_without_their_model(client, monkeypatch):
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", "sk-test")
    monkeypatch.setattr(s, "gemini_api_key", "g-test")
    monkeypatch.setattr(s, "director_model", "anthropic:claude-sonnet-5-5")
    monkeypatch.setattr(s, "anthropic_api_key", None)
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer, store=rt.store, model=ExecModel(), sandbox=rt.agents.sandbox
    )
    try:
        ws = (await signup(client, email="nodirector@store.com"))["workspaces"][0]["id"]
        SCRIPT.clear()
        SCRIPT["call"] = {"name": "task", "args": {"subagent_type": IMAGE_DIRECTOR, "description": "SUB: plan it"}}
        conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
        r = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "an ad"})
        events = await read_events(client, r.json()["run"]["id"])
        result = next(e for e in events if e["type"] in ("tool.result", "subagent.finished"))
        assert "sub_bound" not in SCRIPT  # no director ran, on any model
        assert IMAGE_DIRECTOR in result["output"] and "general-purpose" in result["output"]
    finally:
        rt.agents.override = None


def test_skills_point_at_real_things():
    template = (SKILLS_DIR / "onboarding" / "profile-template.md").read_text()
    for name in STRATEGY - {"onboarding"}:
        body = (SKILLS_DIR / name / "SKILL.md").read_text()
        assert "create_document" in body or name == "unit-economics"
        if "profile section" in body:
            sections = re.findall(r"`## ([^`]+)`", body)
            assert sections, f"{name} mentions a profile section without naming it as `## <Section>`"
            for section in sections:
                assert f"## {section}" in template, f"{name} writes a section the template lacks: {section}"
    assert STORE_PROFILE == "/memories/store-profile.md"


def test_unit_economics_cod_store():
    e = unit_economics(aov=4500, cogs=1600, shipping=250, packaging=60, return_rate=0.22, return_cost=250)
    assert e.delivered_revenue == pytest.approx(3510)
    assert e.variable_costs == pytest.approx(0.78 * 1600 + 250 + 60 + 0.22 * 250)
    assert e.break_even_cpa == pytest.approx(1897)
    assert e.break_even_roas_meta == pytest.approx(4500 / 1897)
    assert e.break_even_roas_delivered == pytest.approx(3510 / 1897)
    assert "Break-even ROAS (as Meta reports it)" in e.table("PKR")


def test_unit_economics_target_and_fees():
    e = unit_economics(aov=100, cogs=30, shipping=5, payment_fee_pct=3, payment_fee_fixed=0.3, target_margin_pct=10)
    assert e.contribution == pytest.approx(100 - 30 - 5 - 3 - 0.3)
    assert e.target_cpa == pytest.approx(e.contribution - 10)
    assert e.target_roas_meta == pytest.approx(100 / e.target_cpa)


def test_unit_economics_no_room_for_ads():
    e = unit_economics(aov=100, cogs=90, shipping=20)
    assert e.contribution < 0 and e.break_even_roas_meta is None
    assert "n/a" in e.table()
    with pytest.raises(ValueError):
        unit_economics(aov=100, cogs=10, return_rate=20)  # a share, not a percentage


def test_sensitivity():
    rows = sensitivity({"aov": 4500, "cogs": 1600, "shipping": 250}, "return_rate", [0.1, 0.3])
    assert rows[0]["break_even_cpa"] > rows[1]["break_even_cpa"]


async def test_agent_knows_whether_the_store_profile_exists(client):
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer, store=rt.store, model=ExecModel(), sandbox=rt.agents.sandbox
    )
    try:
        ws = (await signup(client))["workspaces"][0]["id"]

        async def turn(call: dict) -> list[dict]:
            SCRIPT.clear()
            SCRIPT["call"] = call
            conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
            run = (
                await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "go"})
            ).json()["run"]["id"]
            return await read_events(client, run)

        # No profile yet: the agent is told so (instead of trying to read a missing file) and creates it.
        profile = "# Store profile\n\n## Economics\n- Break-even cost per purchase 1,897 PKR\n"
        events = await turn({"name": "write_file", "args": {"file_path": STORE_PROFILE, "content": profile}})
        assert events[-1]["status"] == "completed"
        assert "Not built yet" in SCRIPT["system"][0]

        # Next conversation: it's in the prompt, and the agent is told not to read it again.
        await turn({"name": "write_todos", "args": {"todos": []}})
        system = SCRIPT["system"][0]
        assert "Break-even cost per purchase 1,897 PKR" in system and "Already loaded above" in system

        # Helpers don't get the profile in their prompt; they're told to work from the brief.
        await turn({"name": "task", "args": {"subagent_type": "general-purpose", "description": "SUB: check"}})
        assert "a helper: work from your brief" in SCRIPT["sub_system"][0]
    finally:
        rt.agents.override = None


async def _delegate(client, director: str) -> None:
    ws = (await signup(client, email=f"{director}@store.com"))["workspaces"][0]["id"]
    SCRIPT.clear()
    SCRIPT["call"] = {"name": "task", "args": {"subagent_type": director, "description": "SUB: plan it"}}
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    run = (await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "an ad"})).json()[
        "run"
    ]["id"]
    events = await read_events(client, run)
    assert events[-1]["status"] == "completed"


async def test_main_agent_delegates_to_the_directors(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "openai_api_key", "sk-test")
    monkeypatch.setattr(get_settings(), "gemini_api_key", "g-test")
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer,
        store=rt.store,
        model=ExecModel(),
        sandbox=rt.agents.sandbox,
        director_model=ExecModel(),
    )
    try:
        await _delegate(client, IMAGE_DIRECTOR)
        main, helper = set(SCRIPT["bound"][0]), set(SCRIPT["sub_bound"][0])
        assert {"render_image_plan", "get_image_plan", "render_video_plan", "task", "ask_question"} <= main
        assert "generate_image" not in main and "generate_video" not in main
        assert {"save_image_plan", "generate_image", "view_image", "read_file"} <= helper
        assert "render_image_plan" not in helper and "ask_question" not in helper and "save_video_plan" not in helper
        system = SCRIPT["sub_system"][0]
        assert (
            "image director: a senior advertising art director" in system
            and "/image-skills/art-direction/SKILL.md" in system
        )
        assert "/shared-skills/hooks-and-angles/SKILL.md" in system
        assert "/skills/onboarding" not in system and "/video-skills/video-direction/SKILL.md" not in system
        main_system = SCRIPT["system"][0]
        assert "image-director" in main_system and "video-director" in main_system
        assert "/skills/creative-brief/SKILL.md" in main_system

        await _delegate(client, VIDEO_DIRECTOR)
        helper = set(SCRIPT["sub_bound"][0])
        assert {"save_video_plan", "get_video_plan", "generate_video", "view_video", "view_image"} <= helper
        assert "render_video_plan" not in helper and "ask_question" not in helper and "generate_image" not in helper
        system = SCRIPT["sub_system"][0]
        assert "video director: a commercial director" in system and "/video-skills/video-direction/SKILL.md" in system
        assert "/shared-skills/markets/SKILL.md" in system and "/image-skills/art-direction/SKILL.md" not in system
    finally:
        rt.agents.override = None
