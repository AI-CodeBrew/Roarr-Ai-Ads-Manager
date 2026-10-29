import pytest
from pydantic import ValidationError

from app.agent.factory import build_agent
from app.runtime import get_runtime
from app.tools.questions import AskQuestionInput, format_answers
from tests.conftest import read_events, signup
from tests.test_sandbox import SCRIPT, ExecModel

QUESTIONS = [
    {
        "question": "Which audience should the Black Friday campaign target?",
        "header": "Audience",
        "options": [
            {"label": "Past buyers (Recommended)", "description": "Highest intent, cheapest conversions"},
            {"label": "Lookalikes", "description": "Scale beyond current customers"},
        ],
    },
    {
        "question": "Which channels should we use?",
        "header": "Channels",
        "multi_select": True,
        "options": [
            {"label": "Meta ads", "description": ""},
            {"label": "Email", "description": ""},
            {"label": "SMS", "description": ""},
        ],
    },
]


def test_question_validation():
    AskQuestionInput.model_validate({"questions": QUESTIONS})
    bad = [
        {"questions": []},
        {"questions": [QUESTIONS[0]] * 5},
        {"questions": [{**QUESTIONS[0], "options": QUESTIONS[0]["options"][:1]}]},
        {"questions": [{**QUESTIONS[0], "options": [{"label": "A"}, {"label": "a"}]}]},
        {"questions": [{**QUESTIONS[0], "header": "x" * 30}]},
    ]
    for payload in bad:
        with pytest.raises(ValidationError):
            AskQuestionInput.model_validate(payload)


def test_format_answers():
    text = format_answers(
        QUESTIONS,
        {"answers": [{"selected": ["Lookalikes"]}, {"selected": ["Meta ads", "Email"], "other": "TikTok too"}]},
    )
    assert "1. Which audience should the Black Friday campaign target? → Lookalikes" in text
    assert '2. Which channels should we use? → Meta ads, Email, "TikTok too"' in text
    assert "skipped" in format_answers(QUESTIONS, {"skipped": True})
    partial = format_answers(QUESTIONS, {"answers": [{"skipped": True}, {"selected": ["SMS"]}]})
    assert "1. Which audience should the Black Friday campaign target? → (skipped)" in partial
    assert "best judgement" in partial and "→ SMS" in partial
    assert '"Only past buyers, by email"' in format_answers(QUESTIONS, {"reply": "Only past buyers, by email"})


@pytest.fixture
async def question_agent(client):
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer, store=rt.store, model=ExecModel(), sandbox=rt.agents.sandbox
    )
    SCRIPT.clear()
    SCRIPT["call"] = {"name": "ask_question", "args": {"questions": QUESTIONS}}
    yield
    rt.agents.override = None


async def _start(client) -> tuple[str, str, list[dict]]:
    ws = (await signup(client))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    run = (
        await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "Plan Black Friday"})
    ).json()["run"]["id"]
    return ws, conv, await read_events(client, run)


async def test_ask_and_answer(client, question_agent):
    ws, conv, events = await _start(client)
    assert events[-1]["status"] == "interrupted"
    asked = next(e for e in events if e["type"] == "question.required")
    assert [q["header"] for q in asked["questions"]] == ["Audience", "Channels"]
    assert "ask_question" in SCRIPT["bound"][0]

    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert detail["pending_approvals"] == [] and len(detail["pending_questions"]) == 1
    parts = detail["messages"][-1]["parts"]
    assert any(p["type"] == "tool" and p["name"] == "ask_question" and p["status"] == "awaiting_answer" for p in parts)
    assert next(p for p in parts if p["type"] == "question")["status"] == "pending"

    url = f"/api/questions/{asked['question_id']}/answer"
    for bad in (
        {"answers": [{"selected": ["Nope"]}, {"selected": ["Email"]}]},  # unknown option
        {"answers": [{"selected": ["Past buyers (Recommended)", "Lookalikes"]}, {"selected": ["Email"]}]},  # single
        {"answers": [{"selected": []}, {"selected": ["Email"]}]},  # unanswered
        {"answers": [{"selected": ["Lookalikes"]}]},  # missing one
    ):
        assert (await client.post(url, json=bad)).status_code == 422, bad
    assert (
        await client.post(f"/api/approvals/{asked['question_id']}/decide", json={"decisions": [{"type": "approve"}]})
    ).status_code == 404

    r = await client.post(
        url,
        json={"answers": [{"selected": ["Lookalikes"]}, {"selected": ["Meta ads", "Email"], "other": "TikTok too"}]},
    )
    assert r.status_code == 202
    resumed = await read_events(client, r.json()["run"]["id"])
    assert resumed[-1]["status"] == "completed"
    result = next(e for e in resumed if e["type"] == "tool.result")
    assert "The merchant answered" in result["output"] and '"TikTok too"' in result["output"]
    assert (await client.post(url, json={"skipped": True})).status_code == 409

    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert detail["pending_questions"] == []
    q_part = next(p for m in detail["messages"] for p in m["parts"] if p["type"] == "question")
    assert q_part["status"] == "answered" and q_part["answers"][1]["other"] == "TikTok too"
    assert "TikTok too" in detail["messages"][-1]["content"]  # ExecModel echoes the tool result


async def test_skip_question(client, question_agent):
    _, _, events = await _start(client)
    asked = next(e for e in events if e["type"] == "question.required")
    r = await client.post(f"/api/questions/{asked['question_id']}/answer", json={"skipped": True})
    resumed = await read_events(client, r.json()["run"]["id"])
    assert "skipped these questions" in next(e for e in resumed if e["type"] == "tool.result")["output"]


async def test_subagents_cannot_ask(client, question_agent):
    SCRIPT["call"] = {"name": "task", "args": {"subagent_type": "general-purpose", "description": "SUB: research"}}
    await _start(client)
    assert "ask_question" in SCRIPT["bound"][0]
    assert "ask_question" not in SCRIPT["sub_bound"][0]


async def test_skip_one_question(client, question_agent):
    ws, conv, events = await _start(client)
    asked = next(e for e in events if e["type"] == "question.required")
    url = f"/api/questions/{asked['question_id']}/answer"
    r = await client.post(url, json={"answers": [{"skipped": True}, {"selected": ["Email"]}]})
    assert r.status_code == 202
    resumed = await read_events(client, r.json()["run"]["id"])
    assert "→ (skipped)" in next(e for e in resumed if e["type"] == "tool.result")["output"]
    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    q_part = next(p for m in detail["messages"] for p in m["parts"] if p["type"] == "question")
    assert q_part["status"] == "answered" and q_part["answers"][0]["skipped"] is True


async def test_skip_each_question_is_skip_all(client, question_agent):
    _, _, events = await _start(client)
    asked = next(e for e in events if e["type"] == "question.required")
    r = await client.post(
        f"/api/questions/{asked['question_id']}/answer", json={"answers": [{"skipped": True}, {"skipped": True}]}
    )
    resumed = await read_events(client, r.json()["run"]["id"])
    assert "skipped these questions" in next(e for e in resumed if e["type"] == "tool.result")["output"]


async def test_reply_in_chat_answers_the_questions(client, question_agent):
    ws, conv, events = await _start(client)
    asked = next(e for e in events if e["type"] == "question.required")
    r = await client.post(
        f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "Just past buyers, email only"}
    )
    assert r.status_code == 202
    body = r.json()
    assert body["message"]["role"] == "user" and body["run"]["kind"] == "resume"
    resumed = await read_events(client, body["run"]["id"])
    assert resumed[-1]["status"] == "completed"
    output = next(e for e in resumed if e["type"] == "tool.result")["output"]
    assert "replied in chat" in output and '"Just past buyers, email only"' in output

    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert detail["pending_questions"] == []
    roles = [m["role"] for m in detail["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]
    q_part = next(p for m in detail["messages"] for p in m["parts"] if p["type"] == "question")
    assert q_part["status"] == "replied"
    already = await client.post(f"/api/questions/{asked['question_id']}/answer", json={"skipped": True})
    assert already.status_code == 409
