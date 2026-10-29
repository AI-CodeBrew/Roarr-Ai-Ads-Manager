"""Offline demo model (MODEL=scripted).

Behaves like a real agent turn — thinking, a todo plan, two parallel subagents, tool
calls, a final markdown answer — so the UI and the streaming pipeline can be developed
and tested without an API key.
"""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

SUB_PREFIX = "Research:"
IMAGE_PREFIX = "Image direction:"
VIDEO_PREFIX = "Video direction:"
DEMO_PLAN_IMAGE = {
    "label": "Serum hero · feed 4:5",
    "concept": "The serum standing on warm travertine in low morning sun, a long soft shadow, one calm line of type.",
    "on_image_text": ["Glow, bottled."],
    "prompt": (
        "A 4:5 feed ad. Morning sun rakes across a warm travertine ledge; the serum stands slightly off-centre on "
        "the lower-right thirds intersection, casting a long soft shadow. Top band, left-aligned, a large elegant "
        'high-contrast serif headline: "Glow, bottled." Generous negative space, warm cream palette (#F3E9DC, '
        "accent #B5651D)."
    ),
    "aspect": "4:5",
}
_DEMO_NEGATIVES = (
    "Do not include: warped product, extra fingers, a third hand, extra people, subtitles or captions, any "
    "on-screen text, watermarks, plastic skin, repeating a spoken line."
)
DEMO_VIDEO_SEGMENTS = [
    {
        "label": "Hook: the wasted years",
        "what_happens": "Close on a woman at her bedroom mirror, the serum beside her cheek; she admits a mistake.",
        "spoken": ["Three years of the wrong serum."],
        "duration": 4,
        "prompt": (
            "4 second vertical phone video, a real creator filming herself at home. The serum <IMAGE_REF_0> (exact "
            "product from the reference image). PERSON_A: a woman in her late 20s, hair in a loose bun, small gold "
            "studs, a faded maroon cotton top. A small bedroom: a dressing table with a hairbrush and a charger, a "
            "door frame behind her; afternoon window light from the left, the right side of her face in shadow. "
            "[0-4s] Tight on her face, the serum already held beside her cheek, handheld micro-sway. She says, "
            'half-laughing at herself: "Three years of the wrong serum." The frame settles and holds. Audio: a warm '
            "late-20s female voice, unhurried, amused; quiet bedroom room tone. No music. " + _DEMO_NEGATIVES
        ),
        "images": [],
    },
    {
        "label": "The fix",
        "what_happens": "Two drops on her fingertips, then the serum toward the lens as she recommends it.",
        "spoken": ["Two drops, and it actually sinks in.", "Just get this one."],
        "duration": 6,
        "prompt": (
            "Continue from the last frame of the attached video. Same room, lighting, wardrobe, colour grade, and "
            "product already in that clip. Play the next beats without resetting the scene. [0-3s] Close on her "
            "fingertips, two drops of the serum <IMAGE_REF_0> already on them, locked off. Voiceover in her voice: "
            '"Two drops, and it actually sinks in." Hard cut. [3-6s] Back on her face, the serum held toward the '
            'lens. She says, matter of fact: "Just get this one." The last word lands by 5.5s, then a short '
            "room-tone tail and the frame holds. Keep conversational English and the same room tone as the attached "
            "video. " + _DEMO_NEGATIVES
        ),
        "images": [],
    },
]
DEMO_WRITES = {
    "pause": {
        "name": "meta_write",
        "args": {
            "method": "POST",
            "path": "120210000000001",
            "params": {"status": "PAUSED"},
            "summary": "Pause the ad 'Serum - UGC hook 2'",
            "reason": "It spent Rs 14,200 in the last 7 days for 2 purchases (Rs 7,100 each), well over your "
            "Rs 2,600 break-even cost per purchase.",
            "changes": [{"item": "Ad 'Serum - UGC hook 2'", "field": "Status", "before": "Active", "after": "Paused"}],
            "impact": "Stops spending on this ad today. The other 3 ads in the ad set keep running.",
        },
    },
    "price": {
        "name": "shopify_write",
        "args": {
            "mutation": "mutation($input: ProductVariantsBulkInput!) { productVariantsBulkUpdate(...) { userErrors "
            "{ field message } } }",
            "variables": {
                "productId": "gid://shopify/Product/1",
                "variants": [{"id": "gid://shopify/ProductVariant/11", "price": "2200.00"}],
            },
            "summary": "Lower the price of Glow Serum 30ml",
            "reason": "It's Rs 400 above the two closest competitors and add-to-cart fell 18% this month.",
            "changes": [
                {"item": "Glow Serum 30ml", "field": "Price", "before": "Rs 2,600", "after": "Rs 2,200"},
                {"item": "Glow Serum 30ml", "field": "Compare-at price", "before": "None", "after": "Rs 2,600"},
            ],
            "impact": "Customers see the new price and a 'was Rs 2,600' strike-through right away.",
        },
    },
}
DEMO_QUESTIONS = [
    {
        "question": "What's the main goal for this campaign?",
        "header": "Goal",
        "options": [
            {"label": "More sales (Recommended)", "description": "Optimise for purchases and ROAS"},
            {"label": "New customers", "description": "Reach people who haven't bought yet"},
            {"label": "Clear old stock", "description": "Push slow-moving products"},
        ],
    },
    {
        "question": "Which channels should we use?",
        "header": "Channels",
        "multi_select": True,
        "options": [
            {"label": "Meta ads", "description": "Facebook and Instagram"},
            {"label": "Email", "description": "Your subscriber list"},
            {"label": "SMS", "description": "Short, time-sensitive offers"},
        ],
    },
]
DEMO_DOC = """# Serum launch plan

## Goal
Sell 400 units in the first four weeks at a blended ROAS above 2.5.

## Budget
| Week | Spend | Focus |
| --- | --- | --- |
| 1 | $1,500 / week | Prospecting, broad audiences |
| 2-4 | $2,000 / week | Scale winners, add retargeting |

## Creatives
- Hero shot on warm stone (static, 1:1 and 9:16)
- 15s texture video
- Founder note carousel

## Next steps
1. Approve the plan
2. Generate creatives
3. Set up campaigns (paused) for review
"""


IMAGE_DIRECTOR_BRIEF = f"{IMAGE_PREFIX} plan one 4:5 feed ad for the serum. Brief:"
VIDEO_DIRECTOR_BRIEF = f"{VIDEO_PREFIX} plan a 10 s English UGC testimonial for the serum, calm. Brief:"


def _last_plan_id(messages: list[BaseMessage]) -> str:
    """The most recent image or video plan id in the conversation (from a director's report)."""
    import re

    for m in reversed(messages):
        found = re.findall(r"\bv?plan_[0-9a-f]{8}\b", _text(m.content))
        if found:
            return found[-1]
    return ""


def _id() -> str:
    return f"call_{uuid.uuid4().hex[:12]}"


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")


def _todos(*statuses: str) -> list[dict[str, str]]:
    items = ["Understand the request", "Research it with two helper agents", "Write the answer"]
    return [{"content": c, "status": s} for c, s in zip(items, statuses, strict=True)]


def _turn(messages: list[BaseMessage]) -> tuple[str, str, list[dict[str, Any]]]:
    """Return (thinking, text, tool_calls) for the next step."""
    humans = [m for m in messages if m.type == "human"]
    first = _text(humans[0].content) if humans else ""
    last_human = max((i for i, m in enumerate(messages) if m.type == "human"), default=0)
    step = sum(1 for m in messages[last_human:] if m.type == "ai")

    if first.startswith(SUB_PREFIX):  # running as a subagent
        topic = first.removeprefix(SUB_PREFIX).strip()
        if step == 0:
            return (
                f"I need to look into: {topic}. Let me check what's in the workspace first.",
                "Checking the workspace files.",
                [{"name": "ls", "args": {"path": "/"}, "id": _id()}],
            )
        return ("", f"**Findings — {topic}**\n\nNothing alarming; this is scripted demo output.", [])

    if first.startswith(VIDEO_PREFIX):  # running as the video director: plan, then report the plan
        if step == 0:
            return (
                "A 10 s testimonial: a confession hook, then the fix. Two chained segments, one continuous take.",
                "",
                [
                    {
                        "name": "save_video_plan",
                        "id": _id(),
                        "args": {
                            "title": "Serum testimonial",
                            "segments": DEMO_VIDEO_SEGMENTS,
                            "sequence": "chained",
                            "notes": "A confession, then the fix; calm and real, no music.",
                        },
                    }
                ],
            )
        result = next((_text(m.content) for m in reversed(messages) if m.type == "tool"), "")
        return ("", result, [])

    if first.startswith(IMAGE_PREFIX):  # running as the image director: plan, then report the plan
        if step == 0:
            return (
                "Reading the brief. One feed ad, product-led; I'll plan a single image.",
                "",
                [
                    {
                        "name": "save_image_plan",
                        "id": _id(),
                        "args": {"title": "Serum launch ad", "images": [DEMO_PLAN_IMAGE], "sequence": "independent"},
                    }
                ],
            )
        result = next((_text(m.content) for m in reversed(messages) if m.type == "tool"), "")
        return ("", result, [])

    request = _text(humans[-1].content) if humans else ""
    if "[The merchant attached" in request and step == 0:  # demo: files attached to the message
        import re

        files = re.findall(r'- (Image|Video) \d+: "([^"]+)"', request)
        names = ", ".join(f"{kind.lower()} {name}" for kind, name in files)
        return (
            "They attached files; first I'll work out what each is for.",
            f"Got it, I can see your {names}. Should I use "
            + ("them" if len(files) > 1 else "it")
            + " as a reference for a new ad or video, edit it, or give you feedback on it?",
            [],
        )
    plan_id = _last_plan_id(messages)
    if plan_id and "render" in request.lower():  # demo: the merchant approved the plan
        video = plan_id.startswith("vplan_")
        if step == 0:
            return (
                "They approved the plan, so I'll render it.",
                "Rendering it now; a video takes a few minutes." if video else "",
                [
                    {
                        "name": "render_video_plan" if video else "render_image_plan",
                        "id": _id(),
                        "args": {"plan_id": plan_id},
                    }
                ],
            )
        if video:
            return ("", "Done: the video is open on the right. Want a 16:9 cut for the website?", [])
        return ("", "Done: the ad is open on the right. Want a Story version or a different headline?", [])
    for word, director, brief in (
        ("video", "video-director", VIDEO_DIRECTOR_BRIEF),  # needs GEMINI_API_KEY for the director to exist
        ("image", "image-director", IMAGE_DIRECTOR_BRIEF),  # needs OPENAI_API_KEY
    ):
        if word not in request.lower():
            continue
        if step == 0:
            return (
                f"This goes to the {director.replace('-', ' ')}; it plans first.",
                f"I'll have the {director.replace('-', ' ')} plan this.",
                [
                    {
                        "name": "task",
                        "id": _id(),
                        "args": {"subagent_type": director, "description": f"{brief} {request[:120]}"},
                    }
                ],
            )
        plan = next((_text(m.content) for m in reversed(messages) if m.type == "tool"), "")
        summary = plan.split("\n\n", 1)[1] if "\n\n" in plan else plan
        return ("", f"Here's the plan:\n\n{summary}\n\nShall I render it? Say **render** and I'll make it.", [])
    if "document" in request.lower():  # demo of document assets: create, then edit it in place
        if step == 0:
            return (
                "This is something they'll keep, so it belongs in a document rather than the reply.",
                "I'll write it up as a document.",
                [{"name": "create_document", "id": _id(), "args": {"title": "Serum launch plan", "content": DEMO_DOC}}],
            )
        if step == 1:
            result = next((_text(m.content) for m in reversed(messages) if m.type == "tool"), "")
            asset_id = result.split("asset id ")[1].split(")")[0] if "asset id " in result else ""
            return (
                "One tweak: the budget line should be clearer.",
                "",
                [
                    {
                        "name": "update_document",
                        "id": _id(),
                        "args": {
                            "asset_id": asset_id,
                            "edits": [{"old_text": "$1,500 / week", "new_text": "$1,500 / week (60% prospecting)"}],
                        },
                    }
                ],
            )
        return (
            "",
            "The launch plan is ready: four weeks, Meta-first, with the budget split and the creatives to make. "
            "Want me to draft the ad copy next?",
            [],
        )
    for word, call in DEMO_WRITES.items():  # demo of approval cards (needs that account connected)
        if word in request.lower():
            if step == 0:
                return (
                    "This changes their account, so it goes to them as an approval card.",
                    "Here's the change; nothing happens until you approve it.",
                    [{**call, "id": _id()}],
                )
            result = next((_text(m.content) for m in reversed(messages) if m.type == "tool"), "")
            if "rejected" in result:
                return ("", "Okay, I left it as it is. Tell me what you'd prefer and I'll suggest something else.", [])
            if '"ok": false' in result:
                return (
                    "",
                    "The platform didn't accept that change, so nothing was changed. Want me to look into why?",
                    [],
                )
            return ("", "Done. I'll check how it's doing in a couple of days.", [])
    if "ask me" in request.lower():  # demo of ask_question in the middle of the work
        todos = ["Understand the goal", "Ask about goal and channels", "Draft the plan"]
        if step == 0:
            return (
                "This depends on the merchant's goals. I'll plan, then ask before going further.",
                "Let me set up a plan first.",
                [
                    {
                        "name": "write_todos",
                        "id": _id(),
                        "args": {
                            "todos": [
                                {"content": t, "status": s}
                                for t, s in zip(todos, ("completed", "in_progress", "pending"), strict=True)
                            ]
                        },
                    }
                ],
            )
        if step == 1:
            return (
                "",
                "A couple of quick questions before I continue.",
                [{"name": "ask_question", "id": _id(), "args": {"questions": DEMO_QUESTIONS}}],
            )
        if step == 2:
            return (
                "Got the answers; updating the plan.",
                "",
                [
                    {
                        "name": "write_todos",
                        "id": _id(),
                        "args": {"todos": [{"content": t, "status": "completed"} for t in todos]},
                    }
                ],
            )
        answer = next(
            (_text(m.content) for m in reversed(messages) if m.type == "tool" and m.name == "ask_question"), ""
        )
        return ("", f"Thanks! Here's what I'll work with:\n\n{answer}", [])
    if step == 0:
        return (
            f'The merchant asked: "{request[:120]}". I should plan the work before doing it.',
            "I'll plan this out first.",
            [{"name": "write_todos", "args": {"todos": _todos("in_progress", "pending", "pending")}, "id": _id()}],
        )
    if step == 1:
        return (
            "Two independent angles — I'll research them in parallel with subagents.",
            "Handing the research to two helpers in parallel.",
            [
                {"name": "write_todos", "args": {"todos": _todos("completed", "in_progress", "pending")}, "id": _id()},
                {
                    "name": "task",
                    "id": _id(),
                    "args": {
                        "subagent_type": "general-purpose",
                        "description": f"{SUB_PREFIX} audience and positioning for: {request[:80]}",
                    },
                },
                {
                    "name": "task",
                    "id": _id(),
                    "args": {
                        "subagent_type": "general-purpose",
                        "description": f"{SUB_PREFIX} channels and budget for: {request[:80]}",
                    },
                },
            ],
        )
    if step == 2:
        return (
            "Both helpers reported back. Time to write it up.",
            "",
            [{"name": "write_todos", "args": {"todos": _todos("completed", "completed", "in_progress")}, "id": _id()}],
        )
    if step == 3:
        return (
            "",
            "",
            [{"name": "write_todos", "args": {"todos": _todos("completed", "completed", "completed")}, "id": _id()}],
        )
    return (
        "",
        "## Summary\n\nHere's what the helpers found:\n\n"
        "- **Audience & positioning:** looks fine.\n- **Channels & budget:** looks fine.\n\n"
        "_This is the offline scripted model. Set `MODEL` to a real provider to get real answers._",
        [],
    )


class ScriptedDemoModel(BaseChatModel):
    delay: float = 0.015

    @property
    def _llm_type(self) -> str:
        return "scripted-demo"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedDemoModel":
        return self

    def _message(self, messages: list[BaseMessage]) -> AIMessage:
        thinking, text, calls = _turn(messages)
        blocks: list[dict[str, Any]] = []
        if thinking:
            blocks.append({"type": "thinking", "thinking": thinking})
        if text:
            blocks.append({"type": "text", "text": text})
        return AIMessage(content=blocks, tool_calls=calls)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:  # type: ignore[override]
        return ChatResult(generations=[ChatGeneration(message=self._message(messages))])

    def _chunks(self, messages: list[BaseMessage]) -> Iterator[AIMessageChunk]:
        thinking, text, calls = _turn(messages)
        idx = 0
        for kind, body in (("thinking", thinking), ("text", text)):
            if not body:
                continue
            words = body.split(" ")
            for i, w in enumerate(words):
                piece = w if i == 0 else " " + w
                yield AIMessageChunk(content=[{"type": kind, kind: piece, "index": idx}])
            idx += 1
        if calls:
            yield AIMessageChunk(
                content=[],
                tool_call_chunks=[
                    {"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": idx + i}
                    for i, c in enumerate(calls)
                ],
            )
        yield AIMessageChunk(
            content=[],
            usage_metadata={"input_tokens": 1200, "output_tokens": 80, "total_tokens": 1280},
            chunk_position="last",
        )

    def _stream(self, messages, stop=None, run_manager=None, **kwargs) -> Iterator[ChatGenerationChunk]:  # type: ignore[override]
        for chunk in self._chunks(messages):
            yield ChatGenerationChunk(message=chunk)

    async def _astream(  # type: ignore[override]
        self, messages, stop=None, run_manager=None, **kwargs
    ) -> AsyncIterator[ChatGenerationChunk]:
        for chunk in self._chunks(messages):
            await asyncio.sleep(self.delay)
            gen = ChatGenerationChunk(message=chunk)
            if run_manager:
                await run_manager.on_llm_new_token("", chunk=gen)
            yield gen
