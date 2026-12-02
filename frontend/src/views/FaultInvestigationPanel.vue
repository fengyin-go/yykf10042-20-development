<template>
  <section class="invest-panel" data-testid="fault-investigation-panel">
    <header class="panel-head">
      <h3>故障调查引用</h3>
      <p class="page-desc">
        按故障时段与航段定位「含异常且当前已确认」的巡检报告轮次，确认后形成可反查报告轮次的调查引用凭据；
        调查员确认改引前不得改绑或结案。
      </p>
    </header>

    <p v-if="message" class="panel-message" :class="messageOk ? 'ok' : 'error-text'" role="status">
      {{ message }}
    </p>

    <form class="analysis-form" @submit.prevent="runQuery">
      <label>航段（精确匹配）
        <input v-model="query.waterway" data-testid="inv-query-waterway" placeholder="如 J2" required />
      </label>
      <label>故障时段起
        <input v-model="query.start" data-testid="inv-query-start" type="date" />
      </label>
      <label>故障时段止
        <input v-model="query.end" data-testid="inv-query-end" type="date" />
      </label>
      <label>报告编号（可选）
        <input v-model="query.report_id" data-testid="inv-query-report" placeholder="如 I18" />
      </label>
      <button class="btn primary" data-testid="inv-query-submit" type="submit" :disabled="loading">
        {{ loading ? '查询中…' : '定位异常报告' }}
      </button>
    </form>
    <p class="hint">查询仅返回时段内精确同航段、含异常且当前已确认的轮次；J20、上周报告、未确认或无异常轮次自动排除。</p>

    <div class="table-scroll">
      <table class="data-table" data-testid="inv-rounds-table">
        <thead>
          <tr>
            <th>报告编号</th><th>轮次</th><th>航段</th><th>报告日期</th>
            <th>异常位置</th><th>状态</th><th>建立调查引用</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="round in rounds" :key="round.id">
            <td>{{ round.报告编号 }}</td>
            <td>第{{ round.轮次 }}轮</td>
            <td>{{ round.航段 }}</td>
            <td>{{ round.报告日期 }}</td>
            <td>{{ round.异常位置.join('、') || '—' }}</td>
            <td>{{ round.status }}</td>
            <td>
              <div class="inline-action">
                <input
                  v-model="faultCodeByRound[round.id]"
                  :data-testid="`inv-ref-fault-${round.id}`"
                  placeholder="故障编号"
                  aria-label="故障编号"
                />
                <button
                  class="link"
                  type="button"
                  :data-testid="`inv-ref-create-${round.id}`"
                  @click="createRef(round)"
                >
                  确认并建凭据
                </button>
              </div>
            </td>
          </tr>
          <tr v-if="!rounds.length">
            <td colspan="7" class="empty-state">暂无符合条件的异常报告轮次</td>
          </tr>
        </tbody>
      </table>
    </div>

    <form class="analysis-form" @submit.prevent="loadRefs()">
      <label>反查故障编号
        <input v-model="faultCode" data-testid="inv-ref-fault-code" placeholder="如 F22" required />
      </label>
      <button class="btn" data-testid="inv-ref-search" type="submit">反查引用凭据</button>
    </form>

    <div class="table-scroll">
      <table class="data-table" data-testid="inv-refs-table">
        <thead>
          <tr>
            <th>凭据编号</th><th>故障</th><th>报告</th><th>原轮次</th><th>当前引用</th>
            <th>原异常位置</th><th>当前位置</th><th>凭据状态</th><th>改引 / 结案</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="ref in references" :key="ref.id">
            <td>{{ ref.凭据编号 }}</td>
            <td>{{ ref.故障编号 }}</td>
            <td>{{ ref.报告编号 }}</td>
            <td>第{{ ref.原轮次 }}轮</td>
            <td>第{{ ref.引用轮次 }}轮</td>
            <td>{{ (ref.原异常位置 || ref.异常位置).join('、') }}</td>
            <td>{{ ref.异常位置.join('、') }}</td>
            <td>{{ ref.status }}</td>
            <td>
              <div class="inline-action">
                <input
                  v-model="rebindRound[ref.id]"
                  :data-testid="`inv-rebind-round-${ref.id}`"
                  placeholder="新轮次号"
                  aria-label="新轮次号"
                />
                <button
                  class="link"
                  type="button"
                  :data-testid="`inv-rebind-${ref.id}`"
                  @click="rebind(ref)"
                >
                  确认改引
                </button>
                <button
                  class="link"
                  type="button"
                  :data-testid="`inv-close-${ref.id}`"
                  @click="close(ref)"
                >
                  结案
                </button>
              </div>
            </td>
          </tr>
          <tr v-if="!references.length">
            <td colspan="9" class="empty-state">暂无调查引用凭据</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="hint">旧凭据在原轮次撤回后仍保留原轮次号与原异常位置；复测属于巡检，不能代替「确认改引」。</p>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  closeInvestigation,
  confirmRebind,
  createReference,
  listReferences,
  queryRounds,
  type InvestigationReference,
  type InvestigationRound,
} from '@/api/investigation'

const today = new Date().toISOString().slice(0, 10)
const yesterday = new Date(Date.now() - 86_400_000).toISOString().slice(0, 10)

const query = reactive({ waterway: 'J2', start: yesterday, end: today, report_id: '' })
const rounds = ref<InvestigationRound[]>([])
const references = ref<InvestigationReference[]>([])
const faultCode = ref('F22')
const faultCodeByRound = reactive<Record<number, string>>({})
const rebindRound = reactive<Record<number, string>>({})
const message = ref('')
const messageOk = ref(true)
const loading = ref(false)

function notify(text: string, ok: boolean) {
  message.value = text
  messageOk.value = ok
}

async function runQuery() {
  loading.value = true
  try {
    const result = await queryRounds({
      waterway: query.waterway,
      start: query.start || undefined,
      end: query.end || undefined,
      report_id: query.report_id || undefined,
    })
    rounds.value = result.data ?? []
    notify(result.message, result.ok)
  } catch (error) {
    notify(error instanceof Error ? error.message : '查询失败', false)
  } finally {
    loading.value = false
  }
}

async function createRef(round: InvestigationRound) {
  const code = (faultCodeByRound[round.id] || '').trim()
  if (!code) {
    notify('请先填写故障编号（如 F22）', false)
    return
  }
  try {
    const result = await createReference({ fault_code: code, round_id: round.id })
    notify(result.message, result.ok)
    if (result.ok) await loadRefs(code)
  } catch (error) {
    notify(error instanceof Error ? error.message : '建立凭据失败', false)
  }
}

async function loadRefs(code?: string) {
  const target = (code ?? faultCode.value).trim()
  if (!target) {
    notify('请填写故障编号', false)
    return
  }
  faultCode.value = target
  try {
    const result = await listReferences(target)
    references.value = result.data ?? []
    notify(result.message, result.ok)
  } catch (error) {
    notify(error instanceof Error ? error.message : '凭据反查失败', false)
  }
}

async function rebind(ref: InvestigationReference) {
  const roundId = Number((rebindRound[ref.id] || '').trim())
  if (!Number.isInteger(roundId) || roundId <= 0) {
    notify('请填写有效的新轮次号', false)
    return
  }
  try {
    const result = await confirmRebind(ref.id, roundId)
    notify(result.message, result.ok)
    if (result.ok) await loadRefs()
  } catch (error) {
    notify(error instanceof Error ? error.message : '改引失败', false)
  }
}

async function close(ref: InvestigationReference) {
  try {
    const result = await closeInvestigation(ref.id)
    notify(result.message, result.ok)
    if (result.ok) await loadRefs()
  } catch (error) {
    notify(error instanceof Error ? error.message : '结案失败', false)
  }
}

onMounted(() => {
  void runQuery()
  void loadRefs()
})
</script>

<style scoped>
.invest-panel {
  margin-top: 28px;
  padding: 18px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
}
.panel-head h3 {
  margin: 0 0 6px;
}
.inline-action {
  display: flex;
  gap: 6px;
  align-items: center;
  flex-wrap: wrap;
}
.inline-action input {
  width: 7em;
  padding: 6px 8px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
}
.panel-message {
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 13px;
}
.panel-message.ok {
  background: #e6f4ea;
  color: #1e6b3a;
}
.hint {
  color: var(--muted);
  font-size: 12px;
  margin: 8px 0;
}
</style>
