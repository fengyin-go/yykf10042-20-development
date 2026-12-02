import { request } from './client'

/** 故障调查工作流接口回执。 */
export type WorkflowResult<T = unknown> = {
  ok: boolean
  message: string
  data: T | null
  dispatched?: boolean
}

export type InvestigationRound = {
  id: number
  status: string
  报告编号: string
  轮次: number
  航段: string
  报告日期: string
  异常位置: string[]
  当前有效: boolean
  登记编号: string
  负责人: string
  附注: string
}

export type InvestigationReference = {
  id: number
  status: string
  凭据编号: string
  故障编号: string
  报告编号: string
  原轮次: number
  引用轮次: number
  航段: string
  异常位置: string[]
  原异常位置: string[]
  改引确认: boolean
  调查办结: boolean
  负责人: string
  附注: string
}

export type InspectionTodo = {
  id: number
  status: string
  待办编号: string
  报告编号: string
  轮次: number
  航段: string
  异常位置: string
  来源凭据: string
  测量号: string
  认领人: string
  类型: string
  负责人: string
  回填读数?: string
  附注: string
}

export type FieldMeasurement = {
  id: number
  status: string
  测量号: string
  报告编号: string
  轮次: number
  航段: string
  异常位置: string
  量测分类: string
  原始读数: string
  回填读数: string
  实测时间: string
  负责人: string
  附注: string
}

async function postJson<T>(path: string, body: unknown): Promise<WorkflowResult<T>> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!response.ok) throw new Error('接口请求失败')
  return (await response.json()) as WorkflowResult<T>
}

async function getJson<T>(path: string): Promise<WorkflowResult<T>> {
  const response = await request(path)
  if (!response.ok) throw new Error('接口请求失败')
  return (await response.json()) as WorkflowResult<T>
}

/** 按故障时段和航段定位异常巡检报告（精确同航段、含异常、当前已确认）。 */
export function queryRounds(payload: {
  waterway: string
  start?: string
  end?: string
  report_id?: string
}): Promise<WorkflowResult<InvestigationRound[]>> {
  return postJson('/api/investigation/rounds/query', payload)
}

/** 确认查询结果，形成可反查报告轮次的故障调查引用凭据。 */
export function createReference(payload: {
  fault_code: string
  round_id: number
  remark?: string
}): Promise<WorkflowResult<InvestigationReference>> {
  return postJson('/api/investigation/references', payload)
}

/** 反查故障的引用凭据（轮次撤回后仍可查原轮次与异常位置）。 */
export function listReferences(faultCode: string): Promise<WorkflowResult<InvestigationReference[]>> {
  return getJson(`/api/investigation/references/${encodeURIComponent(faultCode)}`)
}

/** 调查员确认改引新轮次。 */
export function confirmRebind(
  refId: number,
  roundId: number,
): Promise<WorkflowResult<InvestigationReference>> {
  return postJson(`/api/investigation/references/${refId}/rebind`, { round_id: roundId })
}

/** 故障调查结案（未确认改引前会被后端拒绝）。 */
export function closeInvestigation(refId: number): Promise<WorkflowResult<InvestigationReference>> {
  return postJson(`/api/investigation/references/${refId}/close`, {})
}

/** 巡检报告凭凭据检索原位置待办。 */
export function listTodos(credential?: string): Promise<WorkflowResult<InspectionTodo[]>> {
  const query = credential ? `?credential=${encodeURIComponent(credential)}` : ''
  return getJson(`/api/investigation/todos${query}`)
}

/** 巡检员从待办领取异常位置。 */
export function claimTodo(
  todoId: number,
  inspector: string,
): Promise<WorkflowResult<InspectionTodo>> {
  return postJson(`/api/investigation/todos/${todoId}/claim`, { inspector })
}

/** 迟到实测按原测量号回填（只收一次），可选择同时触发复测。 */
export function backfillMeasurement(payload: {
  measurement_no: string
  reading: string
  trigger_retest: boolean
}): Promise<WorkflowResult> {
  return postJson('/api/investigation/measurements/backfill', payload)
}

/** 巡检队就实际看见的异常点另派设备复测（属巡检，不代表故障采用新版）。 */
export function dispatchRetest(payload: {
  report_id: string
  position: string
  trigger?: string
}): Promise<WorkflowResult<InspectionTodo>> {
  return postJson('/api/investigation/retests', payload)
}

/** 提交复测实际结果，办理结果回送故障上报。 */
export function submitRetest(
  todoId: number,
  reading: string,
): Promise<WorkflowResult> {
  return postJson(`/api/investigation/retests/${todoId}/submit`, { reading })
}

/** 现场量测原件清单（按原测量号关联）。 */
export function listMeasurements(): Promise<WorkflowResult<FieldMeasurement[]>> {
  return getJson('/api/investigation/measurements')
}
