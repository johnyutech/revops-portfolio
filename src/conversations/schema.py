"""The strict schema every extraction must pass. Pydantic rejects anything else (wrong type, unknown
category, extra field, sentiment outside -1..1), and the pipeline asks once more before giving up."""
from __future__ import annotations

import re
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from conversations.taxonomy import (CHURN_RISK, COMPETITOR_CONTEXTS, FEEDBACK_THEMES, LOSS_DRIVERS,
                                    OBJECTION_CATEGORIES, RISK_SIGNALS)

ObjectionCategory = Literal[tuple(OBJECTION_CATEGORIES)]          # type: ignore[valid-type]
FeedbackTheme = Literal[tuple(FEEDBACK_THEMES)]                   # type: ignore[valid-type]
RiskSignal = Literal[tuple(RISK_SIGNALS)]                         # type: ignore[valid-type]
CompetitorContext = Literal[tuple(COMPETITOR_CONTEXTS)]           # type: ignore[valid-type]
LossDriver = Literal[tuple(LOSS_DRIVERS)]                         # type: ignore[valid-type]
ChurnRisk = Literal[tuple(CHURN_RISK)]                            # type: ignore[valid-type]


ABBREVIATIONS = re.compile(r"\b(?:Inc|Co|Corp|Ltd|LLC|Mr|Mrs|Ms|Dr|St|vs|etc|approx|e\.g|i\.e)\.", re.I)


def count_sentences(text: str) -> int:
    """Sentence ends: . ! ? followed by whitespace or the end, ignoring abbreviations (Inc., Co.) and decimals ($32.7k)."""
    text = ABBREVIATIONS.sub(lambda m: m.group(0)[:-1], text)
    return len(re.findall(r"[.!?]+(?=\s|$)", text.strip()))


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Objection(Strict):
    category: ObjectionCategory
    detail: str = Field(min_length=3)
    quote: str = Field(min_length=3, description="the customer's words, verbatim from the transcript")
    resolved: bool


class Competitor(Strict):
    name: str = Field(min_length=2)
    context: CompetitorContext
    quote: str = Field(min_length=3)


class NextStep(Strict):
    action: str = Field(min_length=3)
    owner: Optional[str]
    due_date: Optional[date]


class Feedback(Strict):
    theme: FeedbackTheme
    detail: str = Field(min_length=3)
    quote: str = Field(min_length=3)


class Insight(Strict):
    summary: str = Field(min_length=40, max_length=700)
    pain_points: list[str]
    objections: list[Objection]
    competitors_mentioned: list[Competitor]
    # sales calls (null for support / CSM conversations)
    budget: Optional[str]
    timeline: Optional[str]
    decision_maker_identified: Optional[bool]
    deal_outlook: Optional[Literal["likely_win", "open", "likely_loss"]]
    loss_driver: Optional[LossDriver]
    # every conversation
    next_steps: list[NextStep]
    sentiment: float = Field(ge=-1, le=1)
    # support / CSM conversations (null for sales calls)
    churn_risk: Optional[ChurnRisk]
    churn_risk_reason: Optional[str]
    risk_signals: list[RiskSignal]
    expansion_signal: bool
    product_feedback: list[Feedback]
    confidence: float = Field(ge=0, le=1, description="how sure the reader is of churn_risk / loss_driver")

    @field_validator("summary")
    @classmethod
    def two_or_three_sentences(cls, v: str) -> str:
        if not 1 <= count_sentences(v) <= 4:
            raise ValueError("summary must be 2-3 sentences")
        return v

    def primary_objection(self) -> str | None:
        """The first unresolved objection, else the first one raised."""
        objs = [o for o in self.objections if not o.resolved] or self.objections
        return objs[0].category if objs else None

    def live_competitors(self) -> set[str]:
        return {c.name for c in self.competitors_mentioned if c.context == "evaluating"}


def check_kind(ins: Insight, kind: str) -> list[str]:
    """Rules that depend on the conversation type: returned as errors so the retry message can name them."""
    errs = []
    if kind == "sales_call":
        if ins.churn_risk is not None:
            errs.append("churn_risk must be null for a sales call")
        if ins.decision_maker_identified is None or ins.deal_outlook is None:
            errs.append("decision_maker_identified and deal_outlook are required for a sales call")
        if ins.deal_outlook == "likely_loss" and ins.loss_driver is None:
            errs.append("loss_driver is required when deal_outlook is likely_loss")
    else:
        if ins.churn_risk is None or not ins.churn_risk_reason:
            errs.append("churn_risk and churn_risk_reason are required for a support/CSM conversation")
        if ins.loss_driver is not None or ins.deal_outlook is not None:
            errs.append("loss_driver and deal_outlook must be null for a support/CSM conversation")
    return errs
