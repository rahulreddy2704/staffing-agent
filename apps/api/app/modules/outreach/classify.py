"""Sorting a candidate's reply (prompt `reply_classify`), with simple rules when the AI is off.

STOP / START / HELP keywords are handled before this, as soon as the text arrives
(compliance.keyword). A low-confidence AI answer becomes `other`, for a person to read.
"""

import logging
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import field_validator

from app.ai.llm import LLMError, get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.core.config import get_settings
from app.modules.outreach.models import LabelSource, ReplyLabel

logger = logging.getLogger(__name__)

PROMPT_NAME = "reply_classify"
MIN_CONFIDENCE = 0.6
MAX_TEXT = 2_000


class ReplyClassification(StructuredOutput):
    label: Literal["interested", "not_interested", "question", "wrong_number", "opt_out", "other"]
    confidence: float
    reason: str

    @field_validator("confidence")
    @classmethod
    def _clamp(cls, value: float) -> float:
        return max(0.0, min(1.0, value))

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        return " ".join(value.split())[:200]


@dataclass(frozen=True, slots=True)
class Classified:
    label: ReplyLabel
    confidence: float
    source: LabelSource
    reason: str
    prompt_id: str | None = None
    model: str | None = None


def _any(patterns: tuple[str, ...], text: str) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


_OPT_OUT = (
    r"\b(stop|quit) (texting|messaging|emailing|contacting|calling)\b",
    r"\b(remove|take) me (off|from)\b",
    r"\bdo ?n[o']?t (text|contact|email|message|call) me\b",
    r"\bunsubscribe\b",
    r"\blose my number\b",
    r"\bstop (sending|bothering|harassing)\b",
    r"\bno more (texts?|messages?|emails?|calls?)\b",
    r"\bleave me alone\b",
    r"\bopt(ing)? ?out\b",
)
# Short replies that carry a revocation word ("please stop", "stop it", "quit") are opt-outs
# too: under the FCC's rule any reasonable words revoke consent, and a wrongly blocked lead is
# one click for a recruiter to undo, whereas a text after a revocation can't be undone.
_OPT_OUT_SHORT = r"\b(stop|quit|cancel|revoke)\b"
_SHORT_REPLY_WORDS = 6
_WRONG = (
    r"\bwrong (number|person)\b",
    r"\bthis is ?n[o']?t (him|her|them)\b",
    r"\b(you|u) (have|got) the wrong\b",
    r"\bno one (here )?(by|named)\b",
)
_NOT_INTERESTED = (
    r"\bnot (interested|looking|available)\b",
    r"\bno,? thanks?\b",
    r"\bno thank you\b",
    r"\b(accepted|took) (an? )?(offer|job|position)\b",
    r"\bpass\b",
    r"^\s*no\s*[.!]*\s*$",
)
_INTERESTED = (
    r"^\s*(yes|yeah|yep|sure|ok|okay|absolutely|definitely|interested)\b",
    r"\b(i'?m|i am|am) interested\b",
    r"\b(call|reach) me\b",
    r"\bsounds (good|great|interesting)\b",
    r"\bsend (me )?(the )?(details|jd|job description|more info)\b",
    r"\b(let'?s|happy to|glad to|love to) (talk|chat|connect)\b",
    r"\bi'?d (like|love) to\b",
)
_QUESTION = (
    r"\?",
    r"^\s*(what|who|where|when|how|is it|is this|can you|could you)\b",
)


def by_rules(text: str) -> Classified:
    lowered = " ".join(text.lower().split())
    if len(lowered.split()) <= _SHORT_REPLY_WORDS and re.search(_OPT_OUT_SHORT, lowered):
        return Classified(
            ReplyLabel.OPT_OUT, 0.6, LabelSource.RULES, "Short reply with a stop word."
        )
    for label, patterns in (
        (ReplyLabel.OPT_OUT, _OPT_OUT),
        (ReplyLabel.WRONG_NUMBER, _WRONG),
        (ReplyLabel.NOT_INTERESTED, _NOT_INTERESTED),
        (ReplyLabel.INTERESTED, _INTERESTED),
        (ReplyLabel.QUESTION, _QUESTION),
    ):
        if _any(patterns, lowered):
            return Classified(label, 0.6, LabelSource.RULES, "Matched a common phrase.")
    return Classified(ReplyLabel.OTHER, 0.3, LabelSource.RULES, "No common phrase matched.")


def classify(reply: str, our_message: str | None) -> Classified:
    """The AI's label, or the rules' when the AI is off or fails."""
    prompt = load_prompt(PROMPT_NAME)
    parts = []
    if our_message:
        parts.append(f"<our_message>\n{our_message[:MAX_TEXT]}\n</our_message>")
    parts.append(f"<reply>\n{reply[:MAX_TEXT]}\n</reply>")
    try:
        result = get_llm().structured(
            ReplyClassification,
            "\n\n".join(parts),
            system=prompt,
            model=get_settings().llm_outreach_model,
            effort="low",
            max_tokens=500,
        )
    except LLMError as exc:
        logger.info("reply classified by rules: %s", type(exc).__name__)
        return by_rules(reply)
    output = result.output
    label = ReplyLabel(output.label)
    if output.confidence < MIN_CONFIDENCE and label is not ReplyLabel.OPT_OUT:
        label = ReplyLabel.OTHER
    return Classified(
        label, output.confidence, LabelSource.AI, output.reason, prompt.id, result.model
    )
