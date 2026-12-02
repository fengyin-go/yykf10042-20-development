"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class RoundQueryPayload(BaseModel):
    waterway: str
    start: str | None = None
    end: str | None = None
    report_id: str | None = None


class ReferencePayload(BaseModel):
    fault_code: str
    round_id: int
    remark: str | None = None


class RebindPayload(BaseModel):
    round_id: int


class ClaimPayload(BaseModel):
    inspector: str = "巡检员"


class BackfillPayload(BaseModel):
    measurement_no: str
    reading: str
    trigger_retest: bool = False


class RetestPayload(BaseModel):
    report_id: str
    position: str
    trigger: str | None = None


class RetestSubmitPayload(BaseModel):
    reading: str


class WorkflowResult(BaseModel):
    ok: bool
    message: str
    data: dict[str, Any] | list[Any] | None = None
    dispatched: bool = False
