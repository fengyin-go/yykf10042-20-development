# 航标巡检调度中心

接收巡检任务请求，分配可过期的航道巡检租约并核对完成回执与设备状态上报。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/investigation.py  故障调查专用工作流接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/investigation.py  报告轮次/调查引用凭据/待办/实测/复测
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 航标登记 | `beacon` | 航标 | 航标编号、航标类型、安装位置 |
| 航段划分 | `waterway` | 航段 | 航段名称、起点坐标、终点坐标 |
| 巡检路线 | `route` | 巡检路线 | 路线名称、包含航段、巡检周期 |
| 巡检排期 | `schedule` | 巡检排期 | 计划日期、巡检路线、船员班组 |
| 船员档案 | `crew` | 船员 | 船员姓名、技术等级、证书编号 |
| 巡检报告 | `inspection` | 巡检报告 | 报告日期、巡检路线、巡检结果 |
| 维修记录 | `maintenance` | 维修记录 | 维修日期、维修内容、更换部件 |
| 故障上报 | `fault` | 故障上报 | 故障时间、故障现象、影响范围 |
| 备件管理 | `sparepart` | 备件 | 备件名称、规格型号、现有数量 |
| 气象记录 | `weather` | 气象记录 | 记录日期、风速风向、浪高等级 |
| 船舶轨迹 | `vessel` | 船舶轨迹 | 船舶名称、轨迹时间、途经航段 |
| 航行通告 | `notice` | 航行通告 | 通告编号、发布单位、发布时间 |
| 灯光检测 | `light` | 灯光检测 | 检测日期、光强读数、闪烁频率 |
| 电源状态 | `power` | 电源状态 | 航标编号、电池电压、太阳能板功率 |
| 信号测试 | `signal` | 信号测试 | 测试时间、信号频率、信号强度 |
| 浮标定位 | `position` | 浮标定位 | 浮标编号、当前经度、当前纬度 |
| 塔台巡检 | `tower` | 塔台巡检 | 塔台编号、结构评估、防腐状态 |
| 电池日志 | `battery` | 电池日志 | 电池编号、安装日期、预期寿命 |
| 太阳能板 | `panel` | 太阳能板 | 板体编号、额定功率、清洁日期 |
| 通信检查 | `commcheck` | 通信检查 | 检查时间、通信设备、信号质量 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
- `store.edit(module)` 只提交该模块的记录，跨模块写入必须拆成多个顺序执行的 edit 块。

## 故障调查工作流

故障上报（`fault`）与巡检报告（`inspection`）之间通过四个调查域对象建立关系，
全部接口挂在 `/api/investigation` 前缀下，业务规则在 `app/services/investigation.py`：

| 领域对象 | 存储模块 | 说明 |
| --- | --- | --- |
| 报告轮次 | `inspection_round` | 同一报告编号的多轮版本，撤回轮次留档，可反查 |
| 调查引用凭据 | `investigation_ref` | 确认查询时形成，记录原轮次/原异常位置快照 |
| 巡检待办 | `inspection_todo` | 原调查实测、巡检复测、改引现场复查、停办 |
| 现场量测 | `field_measurement` | 按原测量号关联的实测/复测原件，只收一次 |

关键规则：

- `POST /api/investigation/rounds/query` 仅返回时段内**精确同航段、含异常且当前已确认**
  的轮次；不同航段（如 J20）、上周报告、未确认或无异常轮次一律排除。
- 原轮次撤回后，旧凭据仍可经 `GET /api/investigation/references/{故障编号}`
  反查原报告轮次与原异常位置。
- 调查员确认改引（`references/{id}/rebind`）前，`references/{id}/close` 一律拒绝，
  巡检复测不能代替改引确认；新版删掉的异常位置不能再派（待办置为「已停办」）。
- 迟到实测走 `measurements/backfill` 按原测量号回填，同一测量号只收一次；
  `trigger_retest` 控制由原回填立即触发复测，还是留到改引后与现场复查合办。
- 复测（`retests`）属于巡检，不改动故障引用；同项已接受复测不重派，
  改引确认时直接接续为「改引现场复查」；复测实际结果回送凭据留痕。

故障上报页面底部为调查面板（查询/建凭据/改引/结案），巡检报告页面底部为
待办与现场量测面板（凭据检索待办/领取/回填/复测/原件清单）。
