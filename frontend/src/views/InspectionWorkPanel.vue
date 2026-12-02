<template>
  <section class="invest-panel" data-testid="inspection-work-panel">
    <header class="panel-head">
      <h3>巡检待办与现场量测</h3>
      <p class="page-desc">
        凭故障调查引用凭据检索原位置待办，受理迟到实测的原测量号回填（只收一次）与巡检复测；
        复测属于巡检，不作为故障上报采用新版的依据。
      </p>
    </header>

    <p v-if="message" class="panel-message" :class="messageOk ? 'ok' : 'error-text'" role="status">
      {{ message }}
    </p>

    <form class="analysis-form" @submit.prevent="loadTodos">
      <label>凭据编号（留空查全部）
        <input v-model="credential" data-testid="work-credential" placeholder="如 IR-F22-001" />
      </label>
      <button class="btn primary" data-testid="work-todo-query" type="submit">检索原位置待办</button>
    </form>

    <div class="table-scroll">
      <table class="data-table" data-testid="work-todo-table">
        <thead>
          <tr>
            <th>待办编号</th><th>报告/轮次</th><th>航段</th><th>异常位置</th><th>类型</th>
            <th>来源凭据</th><th>测量号</th><th>认领人</th><th>状态</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="todo in todos" :key="todo.id">
            <td>{{ todo.待办编号 }}</td>
            <td>{{ todo.报告编号 }} 第{{ todo.轮次 }}轮</td>
            <td>{{ todo.航段 }}</td>
            <td>{{ todo.异常位置 }}</td>
            <td>{{ todo.类型 }}</td>
            <td>{{ todo.来源凭据 || '—' }}</td>
            <td>{{ todo.测量号 || '—' }}</td>
            <td>{{ todo.认领人 || '—' }}</td>
            <td>{{ todo.status }}</td>
            <td>
              <div class="row-actions">
                <button
                  v-if="todo.status === '待领取'"
                  class="link"
                  type="button"
                  :data-testid="`work-claim-${todo.id}`"
                  @click="claim(todo)"
                >
                  领取
                </button>
                <button
                  v-if="todo.类型 === '巡检复测' && todo.status === '复测中'"
                  class="link"
                  type="button"
                  :data-testid="`work-retest-submit-${todo.id}`"
                  @click="openRetest(todo)"
                >
                  提交复测
                </button>
                <span v-else-if="todo.status !== '待领取'">—</span>
              </div>
            </td>
          </tr>
          <tr v-if="!todos.length">
            <td colspan="10" class="empty-state">暂无巡检待办</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="form-grid">
      <form class="analysis-form" @submit.prevent="backfill">
        <h4>迟到实测按原测量号回填</h4>
        <label>原测量号
          <input v-model="backfillForm.measurement_no" data-testid="work-backfill-no" placeholder="如 M-P1-001" required />
        </label>
        <label>现场原始读数
          <input v-model="backfillForm.reading" data-testid="work-backfill-reading" placeholder="实测读数" required />
        </label>
        <label class="check">
          <input v-model="backfillForm.trigger_retest" data-testid="work-backfill-trigger" type="checkbox" />
          回填后立即触发同位置复测（现场班组先测）
        </label>
        <button class="btn primary" data-testid="work-backfill-submit" type="submit">按原号回填</button>
        <p class="hint">不勾选时复测留到调查员改引后与现场复查合办，避免重复出船；同一测量号只收一次。</p>
      </form>

      <form class="analysis-form" @submit.prevent="dispatch">
        <h4>巡检队另派设备复测</h4>
        <label>报告编号
          <input v-model="retestForm.report_id" data-testid="work-retest-report" placeholder="如 I18" required />
        </label>
        <label>实际看见的异常位置
          <input v-model="retestForm.position" data-testid="work-retest-position" placeholder="如 P1" required />
        </label>
        <button class="btn primary" data-testid="work-retest-dispatch" type="submit">派出复测</button>
        <p class="hint">新版删掉的位置（如 P2）后端会拒绝；同项已接受的复测不重派，且不改变故障引用。</p>
      </form>
    </div>

    <h4>现场量测原件（按原测量号关联）</h4>
    <div class="table-scroll">
      <table class="data-table" data-testid="work-measure-table">
        <thead>
          <tr>
            <th>测量号</th><th>分类</th><th>报告/轮次</th><th>航段</th><th>位置</th>
            <th>原始读数</th><th>回填读数</th><th>实测时间</th><th>状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="measure in measurements" :key="measure.测量号">
            <td>{{ measure.测量号 }}</td>
            <td>{{ measure.量测分类 }}</td>
            <td>{{ measure.报告编号 }} 第{{ measure.轮次 }}轮</td>
            <td>{{ measure.航段 }}</td>
            <td>{{ measure.异常位置 }}</td>
            <td>{{ measure.原始读数 || '—' }}</td>
            <td>{{ measure.回填读数 || '—' }}</td>
            <td>{{ measure.实测时间 }}</td>
            <td>{{ measure.status }}</td>
          </tr>
          <tr v-if="!measurements.length">
            <td colspan="9" class="empty-state">暂无现场量测原件</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="retestTarget" class="modal-backdrop" data-testid="work-retest-modal">
      <form class="modal" @submit.prevent="submitRetestReading">
        <h3>提交复测读数（{{ retestTarget.待办编号 }}）</h3>
        <label class="create-field">
          <span>实际复测读数</span>
          <input v-model="retestReading" data-testid="work-retest-reading" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="retestTarget = null">取消</button>
          <button class="btn primary" data-testid="work-retest-confirm" type="submit">提交并回送故障上报</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  backfillMeasurement,
  claimTodo,
  dispatchRetest,
  listMeasurements,
  listTodos,
  submitRetest as submitRetestApi,
  type FieldMeasurement,
  type InspectionTodo,
} from '@/api/investigation'

const credential = ref('IR-F22-001')
const todos = ref<InspectionTodo[]>([])
const measurements = ref<FieldMeasurement[]>([])
const message = ref('')
const messageOk = ref(true)
const backfillForm = reactive({ measurement_no: 'M-P1-001', reading: '', trigger_retest: false })
const retestForm = reactive({ report_id: 'I18', position: 'P1' })
const retestTarget = ref<InspectionTodo | null>(null)
const retestReading = ref('')

function notify(text: string, ok: boolean) {
  message.value = text
  messageOk.value = ok
}

async function loadTodos() {
  try {
    const result = await listTodos(credential.value.trim() || undefined)
    todos.value = result.data ?? []
    notify(result.message, result.ok)
  } catch (error) {
    notify(error instanceof Error ? error.message : '待办读取失败', false)
  }
}

async function loadMeasurements() {
  try {
    const result = await listMeasurements()
    measurements.value = result.data ?? []
  } catch (error) {
    notify(error instanceof Error ? error.message : '量测原件读取失败', false)
  }
}

async function claim(todo: InspectionTodo) {
  try {
    const result = await claimTodo(todo.id, '巡检员')
    notify(result.message, result.ok)
    if (result.ok) await loadTodos()
  } catch (error) {
    notify(error instanceof Error ? error.message : '领取失败', false)
  }
}

async function backfill() {
  try {
    const result = await backfillMeasurement({
      measurement_no: backfillForm.measurement_no.trim(),
      reading: backfillForm.reading.trim(),
      trigger_retest: backfillForm.trigger_retest,
    })
    notify(result.message, result.ok)
    if (result.ok) {
      backfillForm.reading = ''
      await Promise.all([loadTodos(), loadMeasurements()])
    }
  } catch (error) {
    notify(error instanceof Error ? error.message : '回填失败', false)
  }
}

async function dispatch() {
  try {
    const result = await dispatchRetest({
      report_id: retestForm.report_id.trim(),
      position: retestForm.position.trim(),
    })
    notify(result.message, result.ok)
    if (result.ok) await loadTodos()
  } catch (error) {
    notify(error instanceof Error ? error.message : '复测派单失败', false)
  }
}

function openRetest(todo: InspectionTodo) {
  retestTarget.value = todo
  retestReading.value = ''
}

async function submitRetestReading() {
  if (!retestTarget.value) return
  try {
    const result = await submitRetestApi(retestTarget.value.id, retestReading.value.trim())
    notify(result.message, result.ok)
    retestTarget.value = null
    if (result.ok) await Promise.all([loadTodos(), loadMeasurements()])
  } catch (error) {
    notify(error instanceof Error ? error.message : '复测提交失败', false)
  }
}

onMounted(() => {
  void loadTodos()
  void loadMeasurements()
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
.panel-head h3,
h4 {
  margin: 14px 0 8px;
}
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 14px;
  margin: 16px 0;
}
.form-grid .analysis-form {
  margin: 0;
  flex-direction: column;
  align-items: flex-start;
}
.check {
  flex-direction: row !important;
  align-items: center;
  gap: 6px;
}
.check input {
  width: auto;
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
  margin: 6px 0 0;
}
</style>
