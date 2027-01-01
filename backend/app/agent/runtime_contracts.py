"""HTTP contracts and clarification structures for the Agent runtime."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ClarificationOption(BaseModel):
    label: str
    value: str = ""
    description: str = ""

    @model_validator(mode="after")
    def default_value(self):
        if not self.value:
            self.value = self.label
        return self


class ClarificationQuestion(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,31}$")
    question: str
    options: list[ClarificationOption] = Field(default_factory=list, max_length=5)
    allow_free_text: bool = True


class ClarificationRequest(BaseModel):
    questions: list[ClarificationQuestion] = Field(min_length=1, max_length=3)


class AgentRunRequest(BaseModel):
    session_id: int | None = Field(default=None, gt=0)
    content: str = Field(min_length=1, max_length=8000)


class AgentResumeRequest(BaseModel):
    answers: dict[str, str] = Field(min_length=1)


class AgentRunResponse(BaseModel):
    run_id: int
    session_id: int
    status: Literal["running", "waiting_user", "success", "failed"]
    answer: str | None = None
    error: str | None = None
    pending_questions: list[ClarificationQuestion] = Field(default_factory=list)
    steps: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    evidence_count: int = 0
    messages: list[dict[str, Any]] = Field(default_factory=list)
