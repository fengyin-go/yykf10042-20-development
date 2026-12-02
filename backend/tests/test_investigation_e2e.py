#!/usr/bin/env python3
"""故障调查工作流端到端核验（独立内存数据库，不影响运行时数据）。

覆盖题述全链路：
1. 按故障时段+航段查询，只回精确同航段、含异常、当前已确认的报告轮次；
2. 撤回轮次的旧凭据仍可反查原轮次与异常位置；
3. 调查员确认改引前不得改绑/结案，复测不能办结调查；新版删掉的 P2 不能再派；
4. F23 对撤回轮次建引用被拒且不派跟进；
5. 迟到实测按原测量号回填、只收一次；
6. 巡检复测属巡检，不代表 F22 采用新版；
7. 确认改引第 2 轮后从原待办接续，已接受同项复测不重派，旧引用与实测仍可查。
"""
from __future__ import annotations

import os
import sys
import tempfile

DB_DIR = tempfile.mkdtemp(prefix="workbench-e2e-")
os.environ["WORKBENCH_DB"] = os.path.join(DB_DIR, "e2e.sqlite3")

# 隔离环境：确保从仓库后端目录导入，且不读取现场目录中的同名模块。
sys.path.insert(0, "/workspace/backend")

from app.services.investigation import (  # noqa: E402
    inspection_work_service as work,
    investigation_service as inv,
)
from app.store import store  # noqa: E402

PASS = 0
FAIL = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {label}")
    else:
        FAIL += 1
        print(f"  ✗ {label} {detail}")


def section(title: str) -> None:
    print(f"\n=== {title} ===")


# ---------------------------------------------------------------- 1. 查询过滤
section("查询：J2 最近两天，排除 J20 与上周报告")
rows = inv.find_rounds(waterway="J2", start="2026-12-01", end="2026-12-02")
ids = [(r["报告编号"], r["轮次"]) for r in rows]
check("仅命中 I18 第2轮", ids == [("I18", 2)], str(ids))
check("撤回的第1轮不返回", all(r["轮次"] != 1 for r in rows))
check("只含已确认轮次", all(r["status"] == "已确认" for r in rows))
check("只含异常轮次", all(len(r["异常位置"]) > 0 for r in rows))

rows_j20 = inv.find_rounds(waterway="J20", start="2026-12-01", end="2026-12-02")
check("J20 精确航段只回 I19", [(r["报告编号"]) for r in rows_j20] == ["I19"])

rows_wide = inv.find_rounds(waterway="J2", start="2026-11-01", end="2026-12-02")
check("放宽时段后上周 I10 也命中", ("I10", 1) in [(r["报告编号"], r["轮次"]) for r in rows_wide])

rows_i18 = inv.find_rounds(waterway="J2", start="2026-12-01", end="2026-12-02", report_id="i18")
check("报告编号过滤（大小写不敏感）", [(r["报告编号"], r["轮次"]) for r in rows_i18] == [("I18", 2)])

# ------------------------------------------------------- 2. 旧凭据反查原轮次
section("旧调查凭据反查：第1轮撤回后仍可查原轮次与 P1/P2")
refs = inv.refs_for_fault("F22")
check("F22 凭据仍在", len(refs) == 1 and refs[0]["凭据编号"] == "IR-F22-001")
ref = refs[0]
check("凭据记录原轮次=1", ref["原轮次"] == 1 and ref["引用轮次"] == 1)
check("原异常位置 P1、P2 可反查", set(ref["异常位置"]) == {"P1", "P2"})
round1 = store.find("inspection_round", 1)
check("第1轮实体保留为已撤回", round1["status"] == "已撤回" and round1["当前有效"] is False)

# --------------------------------------------- 3. 改引确认前的禁止事项
section("改引确认前：不得改绑/结案，复测不得办结调查")
closed, msg = inv.close_investigation(ref["id"])
check("未改引前结案被拒", closed is None and "尚未确认改引" in msg, msg)

rebind_unconfirmed, msg = inv.confirm_rebind(ref_id=ref["id"], round_id=6)  # I21 待确认
check("改引到未确认轮次被拒", rebind_unconfirmed is None and "尚未确认" in msg, msg)

# -------------------------------------------------- 4. F23 对撤回轮次不派单
section("F23 提交旧查询行：撤回轮次不形成凭据、不派跟进")
before_todos = len(store.rows("inspection_todo"))
bad_ref, msg, dispatched = inv.create_reference(fault_code="F23", round_id=1)
check("对撤回轮次建凭据被拒", bad_ref is None and not dispatched, msg)
check("没有新增任何待办", len(store.rows("inspection_todo")) == before_todos)
check("F23 名下无凭据", inv.refs_for_fault("F23") == [])

# -------------------------------------------------- 5. 迟到实测原号回填
section("迟到实测：按原测量号 M-P1-001 回填，只收一次")
measure, msg, todo = work.backfill_measurement(
    measurement_no="M-P1-001", reading="电压 11.8V / 灯器闪烁失步", trigger_retest=False
)
check("回填成功", measure is not None and measure["回填读数"].startswith("电压 11.8V"), msg)
check("保留原测量号", measure["测量号"] == "M-P1-001")
linked = store.find("inspection_todo", 1)
check("原待办转为实测已交回", linked["status"] == "实测已交回")
again, msg, _ = work.backfill_measurement(
    measurement_no="M-P1-001", reading="重复读数", trigger_retest=False
)
check("同测量号二次回填被拒（只收一次）", again is None and "只收一次" in msg, msg)
unknown, msg, _ = work.backfill_measurement(
    measurement_no="M-NOPE-999", reading="x", trigger_retest=False
)
check("无原件的测量号不能回填", unknown is None and "无对应原始实测" in msg, msg)

# -------------------------------------------------- 6. 巡检复测的边界
section("巡检复测：P1 可派、P2 禁派、同项不重派、不触动故障引用")
retest, msg = work.dispatch_retest(report_id="I18", position="P1", trigger="原回填后班组现场另派")
check("P1 复测派出", retest is not None and retest["类型"] == "巡检复测", msg)
check("复测不绑定故障凭据", retest["来源凭据"] == "")
ref_before = store.find("investigation_ref", 1)
check("F22 引用轮次未因复测改变", ref_before["引用轮次"] == 1 and ref_before["改引确认"] is False)

p2, msg = work.dispatch_retest(report_id="I18", position="P2")
check("新版删掉的 P2 不能再派", p2 is None and "删去" in msg, msg)

dup, msg = work.dispatch_retest(report_id="I18", position="P1")
check("同项复测不重派", dup is None and "不重派" in msg, msg)

submitted, msg, linked_ref = work.submit_retest(retest["id"], reading="复测 12.1V 恢复正常")
check("复测提交成功", submitted is not None and submitted["status"] == "复测已提交", msg)
check("复测生成独立测量号且只一份", submitted["测量号"].startswith("RT-M-"))
check("实际办理结果回送故障上报留痕", linked_ref is not None and "复测 12.1V" in linked_ref["附注"])
closed, msg = inv.close_investigation(ref["id"])
check("复测后仍不能结案", closed is None and "尚未确认改引" in msg, msg)

# 回填时若同项复测已存在，不再重派，且阻塞原因要透出。
with store.edit("field_measurement"):
    ms = store.rows("field_measurement")
    extra_id = max(int(m["id"]) for m in ms) + 1
    ms.append({
        "id": extra_id, "status": "待回填", "pending": True, "abnormal": False,
        "测量号": "M-P1-002", "报告编号": "I18", "轮次": 1, "航段": "J2",
        "异常位置": "P1", "来源凭据": "IR-F22-001", "量测分类": "原始实测",
        "原始读数": "", "回填读数": "", "实测时间": "2026-12-01",
        "登记编号": "M-P1-002", "负责人": "巡检员", "附注": "第二份待回填原件",
    })
m2, msg, todo2 = work.backfill_measurement(
    measurement_no="M-P1-002", reading="补测 11.9V", trigger_retest=True
)
check("回填成功但复测不重派", m2 is not None and todo2 is None and "不重派" in msg, msg)

# -------------------------------------------------- 7. 调查员确认改引
section("确认改引第 2 轮：从原待办接续，同项复测不重派")
rebound, msg = inv.confirm_rebind(ref_id=ref["id"], round_id=2)
check("改引成功", rebound is not None and rebound["引用轮次"] == 2 and rebound["改引确认"] is True, msg)
check("凭据位置更新为 P1", rebound["异常位置"] == ["P1"])

todos = store.rows("inspection_todo")
p2_todo = next(t for t in todos if t["异常位置"] == "P2")
check("P2 待办保持停办", p2_todo["status"] == "已停办")
retest_todo = next(t for t in todos if t["id"] == retest["id"])
check("已接受复测接续为改引现场复查", retest_todo["类型"] == "改引现场复查"
      and retest_todo["status"] == "已接续")
check("接续复测挂上原凭据", retest_todo["来源凭据"] == "IR-F22-001")
r2_new = [t for t in todos if t["轮次"] == 2 and t["类型"] == "改引现场复查"
          and t["id"] != retest["id"]]
check("没有重复派出 P1 新待办", r2_new == [])

# -------------------------------------------------- 8. 改引后结案
section("改引确认后结案 F22")
closed, msg = inv.close_investigation(ref["id"])
check("结案成功", closed is not None and closed["调查办结"] is True and closed["status"] == "已办结", msg)
closed2, _ = inv.close_investigation(ref["id"])
check("重复结案幂等提示", closed2 is not None)

# -------------------------------------------------- 9. 历史可追溯
section("历史追溯：原报告引用、原测量号原件仍可查")
refs2 = inv.refs_for_fault("F22")
check("原轮次 1 仍记录在凭据", refs2[0]["原轮次"] == 1 and refs2[0]["引用轮次"] == 2)
check("原异常位置 P1/P2 快照可反查", set(refs2[0]["原异常位置"]) == {"P1", "P2"})
check("当前位置只剩 P1", refs2[0]["异常位置"] == ["P1"])
m1 = next(m for m in store.rows("field_measurement") if m["测量号"] == "M-P1-001")
check("M-P1-001 原件与回填读数仍在", m1["status"] == "已回填" and "11.8V" in m1["回填读数"])
check("量测分类保留为原始实测", m1["量测分类"] == "原始实测")
rt = [m for m in store.rows("field_measurement") if m["量测分类"] == "巡检复测"]
check("复测原件独立留存", len(rt) == 1)

# -------------------------------------------------- 10. 待办领取流程
section("待办领取：凭据检索原位置待办，领取有状态约束")
# 用另一故障 F24 对 R2 建凭据，生成一条新的待领取待办。
from app.services import SERVICES  # noqa: E402
created, missing = SERVICES["fault"].create_entry({
    "故障时间": "2026-12-02", "故障现象": "复查用故障", "影响范围": "J2",
    "紧急程度": "一般", "登记编号": "F24", "负责人": "调查员",
})
check("F24 登记成功", created is not None and missing == [])
new_ref, msg, dispatched = inv.create_reference(fault_code="F24", round_id=2)
check("F24 凭据形成并派单", new_ref is not None and dispatched, msg)
fresh = next(t for t in store.rows("inspection_todo")
             if t["来源凭据"] == new_ref["凭据编号"] and t["status"] == "待领取")
claimed, msg = work.claim_todo(fresh["id"], "巡检员小王")
check("待领取待办可认领", claimed is not None and claimed["status"] == "已认领", msg)
check("凭据登记已认领位置",
      next(r for r in inv.refs_for_fault("F24"))["已认领位置"] == ["P1"])
again_claim, msg = work.claim_todo(fresh["id"], "别人")
check("已认领待办不能重复领取", again_claim is None and "不能领取" in msg, msg)
cred_todos = work.list_todos(credential="IR-F22-001")
check("凭据可检索其名下全部原位置待办", len(cred_todos) >= 2
      and {t["异常位置"] for t in cred_todos} == {"P1", "P2"})

# -------------------------------------------------- 11. 轮次撤回守卫
section("轮次撤回守卫")
w, msg = work.withdraw_round(1)
check("已撤回轮次不能重复撤回", w is None and "已是撤回状态" in msg, msg)
w, msg = work.withdraw_round(6)  # I21 待确认、非当前有效
check("非当前有效轮次不能撤回", w is None and "非当前有效" in msg, msg)

# -------------------------------------------------- 12. 重复凭据守卫
section("同一故障不重复建凭据、不重复派跟进")
dup_ref, msg, dispatched = inv.create_reference(fault_code="F22", round_id=2)
check("F22 重复建凭据被拒", dup_ref is None and dispatched is False, msg)

print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
