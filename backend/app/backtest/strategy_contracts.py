"""Request contracts for the persistent strategy library."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class StrategyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    code: str = Field(min_length=20, max_length=50_000)
    change_note: str = Field(default="初始版本", max_length=1000)
    source: Literal["manual", "agent"] = "manual"

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("策略名称不能为空")
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            value = item.strip()
            if value and value not in cleaned:
                cleaned.append(value[:32])
        return cleaned


class StrategyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    tags: list[str] | None = Field(default=None, max_length=20)
    status: Literal["active", "archived"] | None = None

    @field_validator("name")
    @classmethod
    def clean_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("策略名称不能为空")
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_optional_tags(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        cleaned: list[str] = []
        for item in values:
            value = item.strip()
            if value and value not in cleaned:
                cleaned.append(value[:32])
        return cleaned

    @model_validator(mode="after")
    def ensure_change(self):
        if self.name is None and self.description is None and self.tags is None and self.status is None:
            raise ValueError("至少提供一个要更新的字段")
        return self


class StrategyVersionCreateRequest(BaseModel):
    code: str = Field(min_length=20, max_length=50_000)
    change_note: str = Field(default="", max_length=1000)
    source: Literal["manual", "agent"] = "manual"
