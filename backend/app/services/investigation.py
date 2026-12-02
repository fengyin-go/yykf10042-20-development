"""故障调查域服务。

承载故障上报与巡检报告之间的调查关系：
- 按故障时段 + 精确同航段定位「含异常且当前已确认」的巡检报告轮次；
- 确认时形成故障调查引用凭据，凭据在原轮次撤回后仍可反查报告轮次与异常位置；
- 迟到的现场实测按原测量号回填且只收一次；
- 巡检队就实际看见的异常点另派复测，复测属于巡检，不代表故障上报采用新版；
- 调查员确认改引前，不得改绑故障、不得用复测办结调查；新版删掉的位置不能再派。

注意：store.edit(module) 只提交该模块的记录，跨模块写入必须按模块分成
顺序执行的多个 edit 块，不能在同一个 edit 块里改别的模块。
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.store import store

ROUND_MODULE = "inspection_round"
REF_MODULE = "investigation_ref"
TODO_MODULE = "inspection_todo"
MEASURE_MODULE = "field_measurement"

# 已被接受（不再重派）的复测/复查待办状态。
ACCEPTED_RETEST_STATUS = ("复测中", "复测已提交", "已接续")


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value).split(",") if part.strip()]


def _find(rows: list[dict[str, Any]], **criteria: Any) -> dict[str, Any] | None:
    for row in rows:
        if all(row.get(key) == expected for key, expected in criteria.items()):
            return row
    return None


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


class InvestigationService:
    """故障调查引用凭据与改引、办结。"""

    # ------------------------------------------------------------------ 查询
    def find_rounds(
        self,
        *,
        waterway: str,
        start: str | None = None,
        end: str | None = None,
        report_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """时段内精确同航段、含异常且当前已确认的报告轮次。

        只收：航段完全相等（多航段逐项命中）、异常位置非空、状态为「已确认」、
        报告日期落在闭区间 [start, end] 的轮次。未给时段时默认最近两天（含今天）。
        """
        waterway = (waterway or "").strip()
        if not waterway:
            return []
        if not start or not end:
            today = date.today()
            start = start or (today - timedelta(days=1)).isoformat()
            end = end or today.isoformat()
        wanted = {part.strip() for part in waterway.split(",") if part.strip()}
        result = []
        for row in store.rows(ROUND_MODULE):
            if row.get("status") != "已确认":
                continue
            if not _as_list(row.get("异常位置")):
                continue
            segments = {
                part.strip()
                for part in str(row.get("航段", "")).split(",")
                if part.strip()
            }
            if segments != wanted:
                continue
            if not (start <= str(row.get("报告日期", "")) <= end):
                continue
            if report_id and str(row.get("报告编号", "")).casefold() != report_id.strip().casefold():
                continue
            result.append(row)
        return result

    def refs_for_fault(self, fault_code: str) -> list[dict[str, Any]]:
        """反查某故障的全部调查引用凭据（含已撤回轮次的历史凭据）。"""
        return [
            row for row in store.rows(REF_MODULE)
            if str(row.get("故障编号", "")) == str(fault_code).strip()
        ]

    def get_ref(self, ref_id: int) -> dict[str, Any] | None:
        return store.find(REF_MODULE, ref_id)

    # ------------------------------------------------------------- 建立凭据
    def create_reference(
        self,
        *,
        fault_code: str,
        round_id: int,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str, bool]:
        """确认查询结果并形成故障调查引用凭据。

        返回 (凭据, 说明, 是否派单)。撤回轮次/不存在轮次不会形成凭据，
        已存在凭据的故障不重复建立、不另派跟进。
        """
        fault_code = str(fault_code).strip()
        fault = next(
            (row for row in store.rows("fault") if row.get("登记编号") == fault_code),
            None,
        )
        if fault is None:
            return None, f"故障上报 {fault_code} 不存在或已归档", False
        round_row = store.find(ROUND_MODULE, round_id)
        if round_row is None:
            return None, f"巡检报告轮次 {round_id} 不存在或已归档", False
        if round_row.get("status") != "已确认":
            return (
                None,
                f"轮次 {round_row.get('报告编号')} 第{round_row.get('轮次')}轮"
                "当前不是已确认状态，不能建立调查引用",
                False,
            )
        positions = _as_list(round_row.get("异常位置"))
        if not positions:
            return None, "该轮次不含异常位置，不能形成故障调查引用", False
        if _find(store.rows(REF_MODULE), 故障编号=fault_code) is not None:
            existing = _find(store.rows(REF_MODULE), 故障编号=fault_code)
            return (
                None,
                f"故障 {fault_code} 已存在凭据 {existing.get('凭据编号')}，"
                "不重复建立、不另派跟进",
                False,
            )

        with store.edit(REF_MODULE):
            refs = store.rows(REF_MODULE)
            ref_id = _next_id(refs)
            ref = {
                "id": ref_id,
                "status": "引用中",
                "pending": True,
                "abnormal": False,
                "凭据编号": f"IR-{fault_code}-{ref_id:03d}",
                "故障编号": fault_code,
                "报告编号": round_row.get("报告编号"),
                "引用轮次": round_row.get("轮次"),
                "原轮次": round_row.get("轮次"),
                "航段": round_row.get("航段"),
                "异常位置": positions,
                "原异常位置": list(positions),
                "已认领位置": [],
                "改引确认": False,
                "调查办结": False,
                "登记编号": "",
                "负责人": fault.get("负责人", ""),
                "附注": remark or "",
            }
            ref["登记编号"] = ref["凭据编号"]
            refs.append(ref)

        # 为每个异常位置生成原调查实测待办（独立模块写入）。
        with store.edit(TODO_MODULE):
            todos = store.rows(TODO_MODULE)
            for position in positions:
                todo_id = _next_id(todos)
                code = (
                    f"T-{round_row.get('报告编号')}-R{round_row.get('轮次')}-{position}"
                )
                todos.append({
                    "id": todo_id,
                    "status": "待领取",
                    "pending": True,
                    "abnormal": False,
                    "待办编号": code,
                    "报告编号": round_row.get("报告编号"),
                    "轮次": round_row.get("轮次"),
                    "航段": round_row.get("航段"),
                    "异常位置": position,
                    "来源凭据": ref["凭据编号"],
                    "测量号": "",
                    "认领人": "",
                    "类型": "原调查实测",
                    "登记编号": code,
                    "负责人": "",
                    "附注": "由故障调查引用凭据派单",
                })
        return ref, f"已形成故障调查引用凭据 {ref['凭据编号']}，并按异常位置派出待办", True

    # ----------------------------------------------------------------- 改引
    def confirm_rebind(
        self,
        *,
        ref_id: int,
        round_id: int,
    ) -> tuple[dict[str, Any] | None, str]:
        """调查员确认改引到新轮次；未确认前的改引请求一律拒绝。"""
        ref = store.find(REF_MODULE, ref_id)
        if ref is None:
            return None, f"调查引用凭据 {ref_id} 不存在或已归档"
        round_row = store.find(ROUND_MODULE, round_id)
        if round_row is None:
            return None, f"巡检报告轮次 {round_id} 不存在或已归档"
        if round_row.get("status") != "已确认":
            return None, "新轮次尚未确认，不能改引"
        if round_row.get("报告编号") != ref.get("报告编号"):
            return None, "改引只能指向同一报告编号的更新轮次"
        if int(round_row.get("轮次", 0)) <= int(ref.get("引用轮次", 0)):
            return None, "改引目标轮次必须新于当前引用轮次"

        new_positions = _as_list(round_row.get("异常位置"))
        old_positions = _as_list(ref.get("异常位置"))
        removed = [p for p in old_positions if p not in new_positions]
        kept = [p for p in old_positions if p in new_positions]
        credential = ref.get("凭据编号")
        report_id = ref.get("报告编号")

        with store.edit(REF_MODULE):
            live_ref = store.find(REF_MODULE, ref_id)
            live_ref["引用轮次"] = round_row.get("轮次")
            live_ref["异常位置"] = new_positions
            live_ref["改引确认"] = True
            live_ref["status"] = "已改引"
            live_ref["pending"] = False
            live_ref["附注"] = (
                f"{live_ref.get('附注','')} "
                f"[调查员确认改引第{round_row.get('轮次')}轮；删去: {','.join(removed) or '无'}]"
            ).strip()

        with store.edit(TODO_MODULE):
            todos = store.rows(TODO_MODULE)
            # 新版删掉的位置不能再派：停办其待办。
            for todo in todos:
                if (
                    todo.get("来源凭据") == credential
                    and todo.get("异常位置") in removed
                    and todo.get("status") != "已停办"
                ):
                    todo["status"] = "已停办"
                    todo["pending"] = False
                    todo["abnormal"] = True
                    todo["附注"] = (
                        f"{todo.get('附注','')} [新版轮次删去该位置，停办]"
                    ).strip()

            # 从原待办接续：已接受的同项复测不重派，只补齐仍缺待办的保留位置。
            accepted = {
                todo.get("异常位置")
                for todo in todos
                if todo.get("报告编号") == report_id
                and todo.get("异常位置") in kept
                and todo.get("类型") == "巡检复测"
                and todo.get("status") in ACCEPTED_RETEST_STATUS
            }
            for position in kept:
                if position in accepted:
                    # 已接受的同项复测直接接续为改引现场复查，不重派。
                    measure_todo = _find(
                        todos,
                        报告编号=report_id,
                        异常位置=position,
                        类型="巡检复测",
                    )
                    if measure_todo is not None:
                        measure_todo["类型"] = "改引现场复查"
                        measure_todo["来源凭据"] = credential
                        measure_todo["status"] = "已接续"
                        measure_todo["pending"] = False
                        measure_todo["附注"] = (
                            f"{measure_todo.get('附注','')} [改引确认，同项复测接续不重派]"
                        ).strip()
                    continue
                open_todo = _find(
                    todos,
                    报告编号=report_id,
                    异常位置=position,
                    来源凭据=credential,
                )
                if open_todo is not None and open_todo.get("status") != "已停办":
                    continue
                todo_id = _next_id(todos)
                code = f"T-{round_row.get('报告编号')}-R{round_row.get('轮次')}-{position}"
                todos.append({
                    "id": todo_id,
                    "status": "待领取",
                    "pending": True,
                    "abnormal": False,
                    "待办编号": code,
                    "报告编号": round_row.get("报告编号"),
                    "轮次": round_row.get("轮次"),
                    "航段": round_row.get("航段"),
                    "异常位置": position,
                    "来源凭据": credential,
                    "测量号": "",
                    "认领人": "",
                    "类型": "改引现场复查",
                    "登记编号": code,
                    "负责人": "",
                    "附注": "改引确认后从原待办接续",
                })
        return store.find(REF_MODULE, ref_id), (
            f"已改引 {round_row.get('报告编号')} 第{round_row.get('轮次')}轮；"
            f"保留位置 {','.join(new_positions) or '无'}，删去位置 {','.join(removed) or '无'}，"
            "已接受的同项复测接续不重派"
        )

    # ----------------------------------------------------------------- 办结
    def close_investigation(self, ref_id: int) -> tuple[dict[str, Any] | None, str]:
        """调查结案：仅在调查员确认改引之后允许，复测本身不能办结调查。"""
        with store.edit(REF_MODULE):
            ref = store.find(REF_MODULE, ref_id)
            if ref is None:
                return None, f"调查引用凭据 {ref_id} 不存在或已归档"
            if not ref.get("改引确认"):
                return (
                    None,
                    "调查员尚未确认改引，不得结案；复测属于巡检，不能代替改引确认",
                )
            if ref.get("调查办结"):
                return ref, "该调查已办结，无需重复操作"
            ref["调查办结"] = True
            ref["status"] = "已办结"
            ref["pending"] = False
            ref["附注"] = f"{ref.get('附注','')} [调查结案]".strip()
        return store.find(REF_MODULE, ref_id), "故障调查已结案"


class InspectionWorkService:
    """巡检待办、迟到实测回填与巡检复测。"""

    @staticmethod
    def _live_positions(report_id: str) -> list[str]:
        """当前有效轮次仍保留的位置；无有效轮次时返回空表（领取侧据此拒绝）。"""
        positions: list[str] = []
        for row in store.rows(ROUND_MODULE):
            if row.get("报告编号") == report_id and row.get("当前有效"):
                positions.extend(_as_list(row.get("异常位置")))
        return positions

    # ------------------------------------------------------------- 待办领取
    def claim_todo(
        self,
        todo_id: int,
        inspector: str,
    ) -> tuple[dict[str, Any] | None, str]:
        todo = store.find(TODO_MODULE, todo_id)
        if todo is None:
            return None, f"巡检待办 {todo_id} 不存在或已归档"
        if todo.get("status") != "待领取":
            return None, f"待办当前状态为「{todo.get('status')}」，不能领取"
        if todo.get("异常位置") not in self._live_positions(todo.get("报告编号")):
            return None, "该异常位置已被新版轮次删去，不能再派"
        with store.edit(TODO_MODULE):
            live = store.find(TODO_MODULE, todo_id)
            live["认领人"] = inspector.strip() or "巡检员"
            live["status"] = "已认领"
            live["pending"] = True
            live["附注"] = f"{live.get('附注','')} [巡检员 {live['认领人']} 领取]".strip()

        # 在引用凭据上登记已认领位置（跨模块写入，独立提交）。
        if todo.get("来源凭据"):
            with store.edit(REF_MODULE):
                linked = next(
                    (r for r in store.rows(REF_MODULE)
                     if r.get("凭据编号") == todo.get("来源凭据")),
                    None,
                )
                if linked is not None:
                    claimed = _as_list(linked.get("已认领位置"))
                    if todo.get("异常位置") not in claimed:
                        claimed.append(todo.get("异常位置"))
                    linked["已认领位置"] = claimed
        return store.find(TODO_MODULE, todo_id), f"已领取待办 {todo.get('待办编号')}"

    # ----------------------------------------------------- 迟到实测原号回填
    def backfill_measurement(
        self,
        *,
        measurement_no: str,
        reading: str,
        trigger_retest: bool,
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        """按原测量号回填迟到的现场实测；同一测量号只收一次。

        trigger_retest=True 时由原回填直接触发同位置巡检复测（现场班组先测）；
        False 时复测留到调查员改引后与现场复查合办（免重复出船）。
        """
        measurement_no = str(measurement_no).strip()
        reading = str(reading).strip()
        if not measurement_no or not reading:
            return None, "测量号与原始读数均不能为空", None
        measure = _find(store.rows(MEASURE_MODULE), 测量号=measurement_no)
        if measure is None:
            return None, f"测量号 {measurement_no} 无对应原始实测，不能回填", None
        if measure.get("status") != "待回填":
            return None, f"测量号 {measurement_no} 已回填，实测原件只收一次", None

        with store.edit(MEASURE_MODULE):
            live_measure = _find(store.rows(MEASURE_MODULE), 测量号=measurement_no)
            live_measure["回填读数"] = reading
            live_measure["原始读数"] = reading
            live_measure["status"] = "已回填"
            live_measure["pending"] = False
            live_measure["附注"] = (
                f"{live_measure.get('附注','')} [按原现场事实以原测量号回填，轮次撤回不影响原件]"
            ).strip()

        new_todo = None
        dispatch_msg = ""
        with store.edit(TODO_MODULE):
            todos = store.rows(TODO_MODULE)
            todo = _find(todos, 测量号=measurement_no) or _find(
                todos,
                报告编号=measure.get("报告编号"),
                轮次=measure.get("轮次"),
                异常位置=measure.get("异常位置"),
                来源凭据=measure.get("来源凭据"),
            )
            if todo is not None and todo.get("status") != "已停办":
                todo["status"] = "实测已交回"
                todo["pending"] = False
                todo["回填读数"] = reading
                todo["附注"] = (
                    f"{todo.get('附注','')} [迟到实测按原测量号 {measurement_no} 回填]"
                ).strip()
            if trigger_retest:
                new_todo, dispatch_msg = self._dispatch_retest_locked(
                    report_id=measure.get("报告编号"),
                    position=measure.get("异常位置"),
                    trigger="原实测回填触发",
                )

        if new_todo is not None:
            return (
                store.find(MEASURE_MODULE, measure["id"]),
                f"实测按原测量号回填，并已派出巡检复测 {new_todo.get('待办编号')}",
                new_todo,
            )
        if trigger_retest:
            return (
                store.find(MEASURE_MODULE, measure["id"]),
                f"实测按原测量号回填；未另派复测：{dispatch_msg}",
                None,
            )
        return (
            store.find(MEASURE_MODULE, measure["id"]),
            "实测按原测量号回填，复测留待改引后与现场复查合办",
            None,
        )

    # ------------------------------------------------------------- 巡检复测
    def dispatch_retest(
        self,
        *,
        report_id: str,
        position: str,
        trigger: str = "巡检队现场另派",
    ) -> tuple[dict[str, Any] | None, str]:
        """巡检队就实际看见的异常点另派设备复测。

        复测属于巡检：不改动故障调查引用凭据，也不代表 F22 采用新版。
        新版删掉的位置不能再派；同位置已接受的复测不重派。
        """
        with store.edit(TODO_MODULE):
            return self._dispatch_retest_locked(
                report_id=report_id, position=position, trigger=trigger
            )

    def _dispatch_retest_locked(
        self,
        *,
        report_id: str,
        position: str,
        trigger: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """调用方必须已持有 TODO_MODULE 的 edit 块。"""
        report_id = str(report_id).strip()
        position = str(position).strip()
        live_round = next(
            (r for r in store.rows(ROUND_MODULE)
             if r.get("报告编号") == report_id and r.get("当前有效")
             and r.get("status") == "已确认"),
            None,
        )
        if live_round is None:
            return None, "报告无当前有效且已确认的轮次，不能派复测"
        if position not in _as_list(live_round.get("异常位置")):
            return None, f"位置 {position} 已被新版轮次删去，不能再派复测"
        todos = store.rows(TODO_MODULE)
        duplicate = next(
            (t for t in todos
             if t.get("报告编号") == report_id and t.get("异常位置") == position
             and t.get("类型") == "巡检复测"
             and t.get("status") in ACCEPTED_RETEST_STATUS),
            None,
        )
        if duplicate is not None:
            return None, f"同项复测 {duplicate.get('待办编号')} 已接受，不重派"
        todo_id = _next_id(todos)
        code = f"RT-{report_id}-{position}-{todo_id:03d}"
        todo = {
            "id": todo_id,
            "status": "复测中",
            "pending": True,
            "abnormal": False,
            "待办编号": code,
            "报告编号": report_id,
            "轮次": live_round.get("轮次"),
            "航段": live_round.get("航段"),
            "异常位置": position,
            "来源凭据": "",
            "测量号": "",
            "认领人": "巡检队",
            "类型": "巡检复测",
            "登记编号": code,
            "负责人": "巡检队",
            "附注": f"{trigger}；属于巡检，不作为故障采用新版的依据",
        }
        todos.append(todo)
        return todo, f"已派巡检复测 {code}（不影响故障调查引用）"

    def submit_retest(
        self,
        todo_id: int,
        reading: str,
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        """提交复测实际结果，并把实际办理结果回送故障上报（凭据附注留痕）。"""
        reading = str(reading).strip()
        if not reading:
            return None, "复测读数不能为空", None
        todo = store.find(TODO_MODULE, todo_id)
        if todo is None:
            return None, f"巡检待办 {todo_id} 不存在或已归档", None
        if todo.get("类型") != "巡检复测":
            return None, "该待办不是巡检复测，不能按复测提交", None
        if todo.get("status") != "复测中":
            return None, f"复测当前状态为「{todo.get('status')}」，不能重复提交", None

        with store.edit(TODO_MODULE):
            live = store.find(TODO_MODULE, todo_id)
            live["status"] = "复测已提交"
            live["pending"] = False
            live["回填读数"] = reading
            live["附注"] = (
                f"{live.get('附注','')} [复测读数 {reading}，结果回送故障上报]"
            ).strip()

        # 巡检报告凭故障调查引用凭据检索原位置待办：独立派出的复测虽未直接
        # 绑定凭据，也按「同报告 + 原异常位置」解析到对应凭据，用于回送结果。
        credential = todo.get("来源凭据") or next(
            (r.get("凭据编号") for r in store.rows(REF_MODULE)
             if r.get("报告编号") == todo.get("报告编号")
             and todo.get("异常位置") in _as_list(r.get("异常位置"))),
            "",
        )

        with store.edit(MEASURE_MODULE):
            measurements = store.rows(MEASURE_MODULE)
            measure_id = _next_id(measurements)
            measure_no = (
                f"RT-M-{todo.get('报告编号')}-{todo.get('异常位置')}-{measure_id:03d}"
            )
            measure = {
                "id": measure_id,
                "status": "已回填",
                "pending": False,
                "abnormal": False,
                "测量号": measure_no,
                "报告编号": todo.get("报告编号"),
                "轮次": todo.get("轮次"),
                "航段": todo.get("航段"),
                "异常位置": todo.get("异常位置"),
                "来源凭据": todo.get("来源凭据", ""),
                "量测分类": "巡检复测",
                "原始读数": reading,
                "回填读数": reading,
                "实测时间": date.today().isoformat(),
                "登记编号": measure_no,
                "负责人": "巡检队",
                "附注": "巡检复测实际读数；复测属于巡检，不作为故障采用新版的依据",
            }
            measurements.append(measure)

        with store.edit(TODO_MODULE):
            live = store.find(TODO_MODULE, todo_id)
            live["测量号"] = measure_no
            if credential and not live.get("来源凭据"):
                live["来源凭据"] = credential

        # 实际办理结果交给故障上报：在解析到的凭据上留痕，但不改引用轮次。
        linked_ref = None
        if credential:
            with store.edit(REF_MODULE):
                linked_ref = next(
                    (r for r in store.rows(REF_MODULE)
                     if r.get("凭据编号") == credential),
                    None,
                )
                if linked_ref is not None:
                    linked_ref["附注"] = (
                        f"{linked_ref.get('附注','')} "
                        f"[巡检复测结果 {todo.get('报告编号')}/{todo.get('异常位置')}: {reading}]"
                    ).strip()
        return (
            store.find(TODO_MODULE, todo_id),
            f"复测 {todo.get('待办编号')} 已提交，实际办理结果已回送故障上报",
            linked_ref,
        )

    # ------------------------------------------------------------- 轮次撤回
    def withdraw_round(self, round_id: int) -> tuple[dict[str, Any] | None, str]:
        """报告作者撤回轮次；撤回后旧调查凭据仍可反查该轮次。"""
        with store.edit(ROUND_MODULE):
            round_row = store.find(ROUND_MODULE, round_id)
            if round_row is None:
                return None, f"巡检报告轮次 {round_id} 不存在或已归档"
            if round_row.get("status") == "已撤回":
                return None, "该轮次已是撤回状态"
            if not round_row.get("当前有效"):
                return None, "非当前有效轮次不能撤回"
            if any(
                r.get("报告编号") == round_row.get("报告编号")
                and r.get("轮次") == int(round_row.get("轮次", 0)) + 1
                and r.get("status") == "已确认"
                for r in store.rows(ROUND_MODULE)
            ):
                return None, "已有更新轮次确认，旧轮次按历史版本留档，不能重复撤回"
            round_row["status"] = "已撤回"
            round_row["当前有效"] = False
            round_row["pending"] = False
            round_row["abnormal"] = True
        return store.find(ROUND_MODULE, round_id), (
            f"轮次 {round_row.get('报告编号')} 第{round_row.get('轮次')}轮已撤回"
        )

    # ----------------------------------------------------------------- 清单
    def list_todos(self, *, credential: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows(TODO_MODULE)
        if credential:
            rows = [r for r in rows if r.get("来源凭据") == credential]
        return rows

    def list_measurements(self) -> list[dict[str, Any]]:
        return store.rows(MEASURE_MODULE)


investigation_service = InvestigationService()
inspection_work_service = InspectionWorkService()
