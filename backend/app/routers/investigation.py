"""故障调查路由：报告轮次查询、调查引用凭据、待办/实测/复测的专用操作。

这些操作跨 fault、inspection_round、investigation_ref、inspection_todo、
field_measurement 多个模块，业务判断全部放在 app.services.investigation，
路由层只做参数拆解与结果包装。
"""
from __future__ import annotations

from fastapi import APIRouter

from app.schemas import (
    BackfillPayload,
    ClaimPayload,
    RebindPayload,
    ReferencePayload,
    RetestPayload,
    RetestSubmitPayload,
    RoundQueryPayload,
    WorkflowResult,
)
from app.services.investigation import inspection_work_service, investigation_service

router = APIRouter(prefix="/api/investigation", tags=["故障调查"])


@router.post("/rounds/query", response_model=WorkflowResult)
def query_rounds(payload: RoundQueryPayload) -> WorkflowResult:
    """按故障时段和航段定位异常巡检报告（精确同航段、含异常、当前已确认）。"""
    items = investigation_service.find_rounds(
        waterway=payload.waterway,
        start=payload.start,
        end=payload.end,
        report_id=payload.report_id,
    )
    return WorkflowResult(
        ok=True,
        message=f"命中 {len(items)} 个符合条件的已确认异常轮次",
        data=items,
    )


@router.post("/references", response_model=WorkflowResult)
def create_reference(payload: ReferencePayload) -> WorkflowResult:
    """确认查询结果，形成可反查报告轮次的故障调查引用凭据。"""
    ref, message, dispatched = investigation_service.create_reference(
        fault_code=payload.fault_code,
        round_id=payload.round_id,
        remark=payload.remark,
    )
    return WorkflowResult(
        ok=ref is not None,
        message=message,
        data=ref,
        dispatched=dispatched,
    )


@router.get("/references/{fault_code}", response_model=WorkflowResult)
def list_references(fault_code: str) -> WorkflowResult:
    """反查故障的引用凭据（原轮次撤回后仍可查到原轮次与异常位置）。"""
    items = investigation_service.refs_for_fault(fault_code)
    return WorkflowResult(
        ok=True,
        message=f"故障 {fault_code} 共 {len(items)} 份调查引用凭据",
        data=items,
    )


@router.post("/references/{ref_id}/rebind", response_model=WorkflowResult)
def confirm_rebind(ref_id: int, payload: RebindPayload) -> WorkflowResult:
    """调查员确认改引新轮次；确认前的改绑请求会被拒绝。"""
    ref, message = investigation_service.confirm_rebind(
        ref_id=ref_id, round_id=payload.round_id
    )
    return WorkflowResult(ok=ref is not None, message=message, data=ref)


@router.post("/references/{ref_id}/close", response_model=WorkflowResult)
def close_investigation(ref_id: int) -> WorkflowResult:
    """故障调查结案；未确认改引前不得办结，复测不能代替改引。"""
    ref, message = investigation_service.close_investigation(ref_id)
    return WorkflowResult(ok=ref is not None, message=message, data=ref)


@router.get("/todos", response_model=WorkflowResult)
def list_todos(credential: str | None = None) -> WorkflowResult:
    """巡检报告凭故障调查引用凭据检索原位置待办。"""
    items = inspection_work_service.list_todos(credential=credential)
    return WorkflowResult(
        ok=True,
        message=f"共 {len(items)} 条巡检待办",
        data=items,
    )


@router.post("/todos/{todo_id}/claim", response_model=WorkflowResult)
def claim_todo(todo_id: int, payload: ClaimPayload) -> WorkflowResult:
    todo, message = inspection_work_service.claim_todo(todo_id, payload.inspector)
    return WorkflowResult(ok=todo is not None, message=message, data=todo)


@router.post("/measurements/backfill", response_model=WorkflowResult)
def backfill_measurement(payload: BackfillPayload) -> WorkflowResult:
    """迟到实测按原测量号回填，只收一次；可选择是否触发同位置复测。"""
    measure, message, todo = inspection_work_service.backfill_measurement(
        measurement_no=payload.measurement_no,
        reading=payload.reading,
        trigger_retest=payload.trigger_retest,
    )
    return WorkflowResult(
        ok=measure is not None,
        message=message,
        data={"measurement": measure, "retest_todo": todo},
        dispatched=todo is not None,
    )


@router.post("/retests", response_model=WorkflowResult)
def dispatch_retest(payload: RetestPayload) -> WorkflowResult:
    """巡检队另派设备复测；属巡检，不代表故障采用新版，删掉的位置不能再派。"""
    todo, message = inspection_work_service.dispatch_retest(
        report_id=payload.report_id,
        position=payload.position,
        trigger=payload.trigger or "巡检队现场另派",
    )
    return WorkflowResult(
        ok=todo is not None,
        message=message,
        data=todo,
        dispatched=todo is not None,
    )


@router.post("/retests/{todo_id}/submit", response_model=WorkflowResult)
def submit_retest(todo_id: int, payload: RetestSubmitPayload) -> WorkflowResult:
    """提交复测实际结果，并把实际办理结果回送故障上报。"""
    todo, message, ref = inspection_work_service.submit_retest(todo_id, payload.reading)
    return WorkflowResult(
        ok=todo is not None,
        message=message,
        data={"todo": todo, "reference": ref},
    )


@router.post("/rounds/{round_id}/withdraw", response_model=WorkflowResult)
def withdraw_round(round_id: int) -> WorkflowResult:
    """报告作者撤回轮次；历史凭据仍可反查被撤回的轮次。"""
    round_row, message = inspection_work_service.withdraw_round(round_id)
    return WorkflowResult(ok=round_row is not None, message=message, data=round_row)


@router.get("/measurements", response_model=WorkflowResult)
def list_measurements() -> WorkflowResult:
    items = inspection_work_service.list_measurements()
    return WorkflowResult(
        ok=True,
        message=f"共 {len(items)} 份现场量测原件",
        data=items,
    )
