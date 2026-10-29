"""`ask_question`: the agent asks the merchant structured questions and waits for the answers.

The tool pauses the run with a LangGraph interrupt. The merchant answers in a question card
(picking options and/or typing their own answer), the run resumes, and the answers come
back as this tool's result.
"""

from typing import Any

from langchain_core.tools import tool
from langgraph.types import interrupt
from pydantic import BaseModel, Field, field_validator

QUESTION_INTERRUPT = "question"


class Option(BaseModel):
    label: str = Field(min_length=1, max_length=60, description="What the merchant picks: 1-5 words.")
    description: str = Field(default="", max_length=240, description="One line on what this choice means.")


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=400, description="The full question, ending with '?'.")
    header: str = Field(min_length=1, max_length=24, description="Very short label shown as a tab, e.g. 'Budget'.")
    options: list[Option] = Field(min_length=2, max_length=4, description="2-4 distinct choices.")
    multi_select: bool = Field(default=False, description="True if several options can be picked together.")

    @field_validator("options")
    @classmethod
    def _distinct(cls, options: list[Option]) -> list[Option]:
        labels = [o.label.strip().lower() for o in options]
        if len(set(labels)) != len(labels):
            raise ValueError("Option labels must be distinct")
        return options


class AskQuestionInput(BaseModel):
    questions: list[Question] = Field(min_length=1, max_length=4, description="1-4 questions asked together.")


def format_answers(questions: list[dict[str, Any]], response: Any) -> str:
    if not isinstance(response, dict) or response.get("skipped"):
        return (
            "The merchant skipped these questions. Continue with your best judgement and state the "
            "assumptions you made."
        )
    if reply := str(response.get("reply") or "").strip():
        return (
            "The merchant closed the questions and replied in chat instead:\n"
            f'"{reply}"\n'
            "Treat this as their answer. It may answer only some of the questions, or change what they "
            "want; follow it, and use your best judgement (stating your assumptions) for anything it "
            "leaves open."
        )
    answers = response.get("answers") or []
    lines = ["The merchant answered:"]
    skipped_any = False
    for i, q in enumerate(questions):
        a = answers[i] if i < len(answers) and isinstance(answers[i], dict) else {}
        if a.get("skipped"):
            skipped_any = True
            lines.append(f"{i + 1}. {q['question']} → (skipped)")
            continue
        picked = [str(s) for s in a.get("selected") or []]
        other = (a.get("other") or "").strip()
        parts = picked + ([f'"{other}"'] if other else [])
        lines.append(f"{i + 1}. {q['question']} → {', '.join(parts) if parts else '(no answer)'}")
    if skipped_any:
        lines.append("For skipped questions, use your best judgement and say what you assumed.")
    return "\n".join(lines)


@tool(args_schema=AskQuestionInput)
async def ask_question(questions: list[Any]) -> str:
    """Ask the merchant 1-4 questions with clickable options and wait for their answers.

    Use it when you are blocked on a decision that is genuinely theirs: an ambiguous request where
    the readings lead to different work, a preference (tone, budget, audience, which products), or
    a choice between approaches with real trade-offs. Don't use it for things you can find out with
    your tools, for small decisions with a sensible default (make the call and say what you assumed),
    or to confirm Shopify/Meta changes (the approval card already does that).

    Write each question so it stands alone. Give 2-4 distinct options with a one-line description;
    if you recommend one, put it first and end its label with "(Recommended)". The merchant can
    always type their own answer instead, so don't add an "Other" option. Ask everything you need
    in one call rather than one question at a time, and don't repeat the questions in your reply.
    """
    qs = [q.model_dump() if isinstance(q, BaseModel) else dict(q) for q in questions]
    response = interrupt({"type": QUESTION_INTERRUPT, "questions": qs})
    return format_answers(qs, response)
