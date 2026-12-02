<template>
  <section class="schedule-console" data-module="schedule" data-testid="schedule-console">
    <header class="page-head">
      <div>
        <h2>巡检排期 · 出航天气核验</h2>
        <p class="page-desc">
          值班员为每张巡检排期填入能见度门槛；核验只采用<strong>已确认且覆盖出航时刻</strong>的气象记录，
          结论实时同步排期待办，据此放行或暂缓。查证中的更正可先预留船位，但船位保留不构成出航许可。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记巡检排期
        </button>
        <button class="btn" data-testid="rejudge-all" type="button" :disabled="busy" @click="runRejudgeAll">
          放行范围变更后全部重判
        </button>
        <button class="btn ghost" data-testid="console-reload" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" class="alert alert-error" role="alert" data-testid="console-error">
      {{ errorMessage }}
    </p>
    <p v-else-if="notice" class="alert alert-info" role="status" data-testid="console-notice">
      {{ notice }}
    </p>

    <ol class="scenario-steps" data-testid="scenario-steps" aria-label="A07 场景处置流程">
      <li><b>① 设门槛</b>为 A07（2026-12-02 06:30 出航）填入能见度门槛 <code>800 米</code> 并核验：已确认的 <code>1200 米</code> ≥ 800，放行并签发出航回执。</li>
      <li><b>② 同时提交</b>气象更正 <code>1200→600 米</code> 与排期确认：更正进入查证中，旧回执立即作废，结论为“等待气象确认”。</li>
      <li><b>③ 预留船位</b>更正未办结时 A07 提交预留 <code>泊位-03</code>：排期页同时显示“已保留船位”与“正在等待气象确认”。</li>
      <li><b>④ 同船位竞争</b>另一班 B02（09:00 出航）申请同一船位：A07 持有可继续准备，B02 排队等待。</li>
      <li><b>⑤ 确认 600</b>600 米更正确认后低于门槛 800：A07 无论是否已保留船位，一律暂缓出航。</li>
      <li><b>⑥ 补正 1000</b>补正到 <code>1000 米</code> 并确认后，A07 按原排期继续放行；核验历史可查回 600 米处理结论。</li>
    </ol>

    <div v-if="loading && !state" class="panel loading-panel" data-testid="console-loading">正在读取排期核验数据…</div>

    <template v-else-if="a07">
      <div class="summary-row" data-testid="console-summary">
        <article class="summary-card">
          <span class="summary-label">A07 最新核验</span>
          <strong class="summary-value" :class="verdictClass(a07Latest?.verdict || a07.核验结论)">{{ a07Latest?.verdict || a07.核验结论 || '待核验' }}</strong>
        </article>
        <article class="summary-card">
          <span class="summary-label">A07 本次读数 / 门槛</span>
          <strong class="summary-value mono">{{ a07Latest?.reading_m ?? '—' }} / {{ a07Latest?.threshold_m ?? thresholdOf(a07) ?? '—' }} 米</strong>
        </article>
        <article class="summary-card">
          <span class="summary-label">A07 有效回执</span>
          <strong class="summary-value">{{ validReceipts(a07).length ? validReceipts(a07)[0].code : '无（旧回执已作废）' }}</strong>
        </article>
        <article class="summary-card">
          <span class="summary-label">泊位-03 船位</span>
          <strong class="summary-value">{{ slotSummary('泊位-03') }}</strong>
        </article>
        <article class="summary-card">
          <span class="summary-label">查证中更正</span>
          <strong class="summary-value">{{ pendingCorrectionsA.length }} 条</strong>
        </article>
      </div>

      <div class="cards-grid">
        <!-- ============ A07 主核验卡 ============ -->
        <article class="schedule-card focus-card" :data-testid="`schedule-card-${codeA}`" :data-schedule-code="codeA">
          <div class="card-head">
            <div>
              <h3>
                <span class="code-badge" data-testid="a07-code">A07</span>
                {{ a07.巡检路线 }}
              </h3>
              <p class="card-meta">
                {{ a07.计划日期 }} · 出航时刻 <b class="mono">{{ a07.出航时刻 }}</b> ·
                {{ a07.船员班组 }} · 负责人 {{ a07.负责人 }}
              </p>
            </div>
            <span class="status-pill" :data-status="a07.status">{{ a07.status }}</span>
          </div>

          <!-- 门槛填入 -->
          <div class="gate-row" data-testid="threshold-form">
            <label class="field-inline">
              <span>能见度门槛（米）</span>
              <input v-model="thresholdInput" class="number-input" data-testid="threshold-input" inputmode="numeric" placeholder="例如 800" />
            </label>
            <button class="btn primary" data-testid="save-threshold" type="button" :disabled="busy" @click="saveThresholdA">
              填入门槛并核验
            </button>
            <span class="current-gate" data-testid="threshold-current">
              当前门槛：{{ a07.能见度门槛 || '未设置' }}
            </span>
          </div>

          <!-- 核验结论横幅 -->
          <div
            class="verdict-banner"
            :class="verdictClass(a07Latest?.verdict || a07.核验结论)"
            data-testid="verdict-panel"
            :data-verdict="a07Latest?.verdict || a07.核验结论"
          >
            <div class="verdict-main">
              <span class="verdict-label">出航天气核验结果</span>
              <strong class="verdict-text" data-testid="verdict-text">{{ a07Latest?.verdict || a07.核验结论 || '待核验' }}</strong>
            </div>
            <dl class="verdict-details">
              <div><dt>本次读数</dt><dd class="mono" data-testid="reading-current">{{ a07Latest?.reading_m ?? '—' }} 米</dd></div>
              <div><dt>采用气象记录</dt><dd data-testid="adopted-weather">{{ a07Latest?.adopted_weather_code || '—' }}<template v-if="a07Latest?.adopted_correction_no">（更正 {{ a07Latest.adopted_correction_no }}）</template></dd></div>
              <div><dt>上一次判断读数</dt><dd class="mono" data-testid="reading-previous">{{ a07Latest?.previous_reading_m ?? '—' }} 米</dd></div>
              <div><dt>出航回执</dt><dd data-testid="receipt-status">{{ a07.回执编号 || '无' }}（{{ a07.回执状态 || '无' }}）</dd></div>
            </dl>
            <p class="verdict-reason" data-testid="verdict-reason">{{ a07Latest?.reason || a07.待办提示 }}</p>
          </div>

          <!-- 排期待办同步 -->
          <p class="todo-line" data-testid="todo-hint-A07">
            <span class="todo-tag">排期待办</span>{{ a07.待办提示 || '暂无待办提示' }}
          </p>

          <!-- 气象更正操作 -->
          <fieldset class="correction-box" data-testid="correction-box">
            <legend>气象更正（与排期确认联动）</legend>
            <div class="gate-row">
              <label class="field-inline">
                <span>更正能见度（米）</span>
                <input v-model="correctionVisibility" class="number-input" data-testid="correction-visibility" inputmode="numeric" placeholder="例如 600" />
              </label>
              <label class="field-inline grow">
                <span>更正说明（可选）</span>
                <input v-model="correctionNote" data-testid="correction-note" placeholder="例如：现场观测 600 米，正在查证" />
              </label>
            </div>
            <div class="button-row">
              <button class="btn primary" data-testid="confirm-with-correction" type="button" :disabled="busy" @click="doConfirmWithCorrection">
                确认排期并同时提交更正
              </button>
              <button class="btn" data-testid="submit-correction-pending" type="button" :disabled="busy" @click="doSubmitPending">
                仅提交更正（查证中）
              </button>
              <button class="btn" data-testid="submit-correction-confirm" type="button" :disabled="busy" @click="doSubmitConfirmed">
                提交补正并直接确认
              </button>
              <button class="btn ghost" data-testid="recheck-A07" type="button" :disabled="busy" @click="doRecheck(a07)">
                重新核验（重办）
              </button>
            </div>
            <p class="hint-text">
              「确认排期并同时提交更正」对应 600 米场景：更正先为待确认（查证中），旧回执即时作废；
              补正 1000 米时把读数改为 1000 后点「提交补正并直接确认」。
            </p>

            <div v-if="pendingCorrectionsA.length" class="pending-list" data-testid="pending-corrections">
              <div v-for="w in pendingCorrectionsA" :key="String(w.id)" class="pending-item" :data-testid="`pending-correction-${w.id}`">
                <div class="pending-info">
                  <b>{{ w.登记编号 }}</b>
                  <span class="warn-pill">{{ w.status }} · 查证中</span>
                  <span>能见度 <b class="mono">{{ w.能见度 }}</b> · {{ w.记录日期 }} {{ w.观测时刻 || '' }}</span>
                </div>
                <button class="btn small primary" :data-testid="`confirm-weather-${w.id}`" type="button" :disabled="busy" @click="confirmWeather(w)">
                  确认更正为 {{ w.能见度 }}
                </button>
              </div>
            </div>
          </fieldset>

          <!-- 船位预留 -->
          <fieldset class="slot-box" data-testid="reservation-box-A07">
            <legend>船位预留（未出航班组可先保留船位）</legend>
            <div class="gate-row">
              <label class="field-inline">
                <span>船位编号</span>
                <input v-model="slotInputA" class="text-input" data-testid="slot-input-A07" />
              </label>
              <button class="btn primary" data-testid="reserve-slot-A07" type="button" :disabled="busy" @click="doReserveA">
                提交预留船位
              </button>
              <span class="slot-state" :class="slotStateClass(a07.船位状态)" data-testid="slot-status-A07">
                {{ a07.船位状态 || '未预留' }}
                <template v-if="a07.船位预留编号">（{{ a07.船位预留编号 }}）</template>
              </span>
            </div>
            <p class="hint-text">
              预留成功只代表船位保留、可继续准备；天气核验为「暂缓出航」时，已保留船位也不得出航。
            </p>
          </fieldset>

          <!-- 回执 -->
          <div v-if="a07.receipts?.length" class="receipt-strip" data-testid="receipt-list-A07">
            <span class="block-label">出航回执：</span>
            <span v-for="r in [...(a07.receipts ?? [])].reverse()" :key="String(r.id)" class="receipt-chip"
              :class="r.status === '有效' ? 'receipt-valid' : 'receipt-void'" :data-testid="`receipt-${r.id}`">
              {{ r.code }} · {{ r.status }}<template v-if="r.void_reason">（已作废）</template>
            </span>
          </div>

          <!-- 核验历史 -->
          <div class="history-block" id="history-A07" data-testid="check-history">
            <div class="history-head">
              <h4>核验历史（重办保留上一次读数，并标明本次采用的更正）</h4>
              <button class="btn small" data-testid="view-600-conclusion" type="button" @click="view600">
                查回 600 米处理结论
              </button>
            </div>
            <ul class="check-timeline">
              <li
                v-for="c in [...(a07.checks ?? [])].reverse()"
                :key="c.id"
                class="check-item"
                :class="[verdictClass(c.verdict), { highlight: highlightCheckId === c.id }]"
                :data-testid="`check-item-${c.id}`"
                :data-conclusion-600="c.reading_m === 600 ? 'true' : undefined"
              >
                <div class="check-item-head">
                  <span class="check-id">#{{ c.id }}</span>
                  <span class="verdict-pill" :class="verdictClass(c.verdict)">{{ c.verdict }}</span>
                  <span class="check-time mono">{{ c.created_at }}</span>
                  <span class="check-trigger">{{ c.trigger }}</span>
                </div>
                <div class="check-readings">
                  <span>门槛 <b class="mono">{{ c.threshold_m ?? '—' }}</b> 米</span>
                  <span>本次读数 <b class="mono">{{ c.reading_m ?? '—' }}</b> 米</span>
                  <span>采用 <b>{{ c.adopted_weather_code || '无已确认记录' }}</b><template v-if="c.adopted_correction_no"> · 更正序号 {{ c.adopted_correction_no }}</template></span>
                  <span>上一次读数 <b class="mono">{{ c.previous_reading_m ?? '—' }}</b> 米</span>
                </div>
                <p class="check-reason">{{ c.reason }}</p>
              </li>
            </ul>
          </div>
        </article>

        <!-- ============ B02 另一班卡 ============ -->
        <article class="schedule-card" :data-testid="`schedule-card-${codeB}`" :data-schedule-code="codeB">
          <div class="card-head">
            <div>
              <h3>
                <span class="code-badge secondary" data-testid="b02-code">B02</span>
                {{ b02?.巡检路线 }}
              </h3>
              <p class="card-meta">
                {{ b02?.计划日期 }} · 出航时刻 <b class="mono">{{ b02?.出航时刻 }}</b> ·
                {{ b02?.船员班组 }} · 负责人 {{ b02?.负责人 }}
              </p>
            </div>
            <span class="status-pill">{{ b02?.status }}</span>
          </div>

          <div class="b02-verdict" :class="verdictClass(b02Latest?.verdict || b02?.核验结论)" data-testid="verdict-panel-B02">
            <span class="verdict-label">天气核验</span>
            <strong class="verdict-text">{{ b02Latest?.verdict || b02?.核验结论 || '待核验' }}</strong>
            <p class="verdict-reason">{{ b02Latest?.reason || b02?.待办提示 }}</p>
            <dl class="verdict-details compact">
              <div><dt>门槛</dt><dd class="mono">{{ b02Latest?.threshold_m ?? thresholdOf(b02) ?? '—' }} 米</dd></div>
              <div><dt>读数</dt><dd class="mono">{{ b02Latest?.reading_m ?? '—' }} 米</dd></div>
              <div><dt>采用</dt><dd>{{ b02Latest?.adopted_weather_code || b02?.核验依据 || '—' }}</dd></div>
              <div><dt>回执</dt><dd>{{ b02?.回执编号 || '无' }}（{{ b02?.回执状态 || '无' }}）</dd></div>
            </dl>
          </div>

          <p class="todo-line" data-testid="todo-hint-B02">
            <span class="todo-tag">排期待办</span>{{ b02?.待办提示 }}
          </p>

          <fieldset class="slot-box" data-testid="reservation-box-B02">
            <legend>申请同一船位</legend>
            <div class="gate-row">
              <label class="field-inline">
                <span>船位编号</span>
                <input v-model="slotInputB" class="text-input" data-testid="slot-input-B02" />
              </label>
              <button class="btn primary" data-testid="reserve-slot-B02" type="button" :disabled="busy" @click="doReserveB">
                申请同一船位
              </button>
            </div>
            <span class="slot-state" :class="slotStateClass(b02?.船位状态)" data-testid="slot-status-B02">
              {{ b02?.船位状态 || '未申请船位' }}
              <template v-if="b02?.船位预留编号">（{{ b02.船位预留编号 }}）</template>
            </span>
            <p class="hint-text">A07 已先预留同一船位时，B02 的申请登记为排队等待；船位释放后按排队顺序递补。</p>

            <div v-if="b02?.reservations?.length" class="reservation-mini" data-testid="reservation-list-B02">
              <div v-for="r in [...(b02.reservations ?? [])].reverse()" :key="String(r.id)" class="reservation-row"
                :data-testid="`reservation-B02-${r.id}`">
                <span class="warn-pill" :class="r.status === '已预留' ? 'pill-green' : r.status === '等待船位' ? 'pill-amber' : 'pill-gray'">{{ r.status }}</span>
                <span>{{ r.code }} · {{ r.slot_code }}<template v-if="r.holder_code && r.status === '等待船位'"> · 占用方 {{ r.holder_code }} · 排队第 {{ r.queue_position }} 位</template></span>
              </div>
            </div>
          </fieldset>

          <button class="btn ghost small" data-testid="recheck-B02" type="button" :disabled="busy" @click="b02 && doRecheck(b02)">
            重新核验 B02 天气
          </button>
        </article>
      </div>

      <div class="side-grid">
        <!-- ============ 船位板 ============ -->
        <section class="panel" data-testid="boat-slots">
          <h3>船位看板（当日）</h3>
          <div v-if="!slots.length" class="empty-state">暂无船位预留</div>
          <div v-for="slot in slots" :key="`${slot.date}-${slot.slot_code}`" class="slot-board-card"
            :data-testid="`slot-board-${slot.slot_code}`">
            <div class="slot-board-head">
              <b>{{ slot.slot_code }}</b><span class="mono">{{ slot.date }}</span>
            </div>
            <div v-if="slot.holder" class="slot-holder">
              <span class="pill-green badge">已保留</span>
              <span><b>{{ slot.holder.schedule_code }}</b> 班持有（{{ slot.holder.code }}）</span>
              <button class="btn tiny" :data-testid="`release-${slot.holder.reservation_id}`" type="button"
                :disabled="busy" @click="doRelease(slot.holder!.reservation_id)">释放船位</button>
            </div>
            <div v-else class="slot-free"><span class="pill-gray badge">空闲</span> 尚无有效预留</div>
            <ul v-if="slot.waiters.length" class="slot-waiters">
              <li v-for="w in slot.waiters" :key="w.reservation_id" :data-testid="`slot-waiter-${w.schedule_code}`">
                <span class="pill-amber badge">等待第 {{ w.queue_position }} 位</span>
                <b>{{ w.schedule_code }}</b> 班申请同一船位（{{ w.code }}）
                <button class="btn tiny" :data-testid="`cancel-wait-${w.reservation_id}`" type="button"
                  :disabled="busy" @click="doRelease(w.reservation_id)">取消申请</button>
              </li>
            </ul>
          </div>
        </section>

        <!-- ============ 气象覆盖 ============ -->
        <section class="panel" data-testid="weather-coverage">
          <h3>气象记录与出航时刻覆盖（仅已确认记录参与核验）</h3>
          <div class="table-scroll inner">
            <table class="data-table compact-table">
              <thead>
                <tr><th>登记编号</th><th>记录日期</th><th>观测/覆盖</th><th>能见度</th><th>状态</th><th>适用排期</th><th>对 A07 06:30</th></tr>
              </thead>
              <tbody>
                <tr v-for="w in weather" :key="String(w.id)" :data-testid="`weather-row-${w.id}`" :data-status="w.status">
                  <td>{{ w.登记编号 }}</td>
                  <td class="mono">{{ w.记录日期 }}</td>
                  <td>{{ w.观测时刻 || '—' }}<template v-if="w.覆盖起 || w.覆盖止">（{{ w.覆盖起 }}-{{ w.覆盖止 }}）</template></td>
                  <td><b class="mono">{{ w.能见度 }}</b></td>
                  <td><span class="status-pill" :data-status="w.status">{{ w.status }}</span></td>
                  <td>{{ w.适用排期 || '全部' }}<span v-if="w.记录类型 === '更正'" class="correction-tag">更正{{ w.更正序号 ? `#${w.更正序号}` : '' }}</span></td>
                  <td>
                    <span v-if="coversA07(w)" class="cover-yes" data-testid="cover-a07-yes">覆盖</span>
                    <span v-else class="cover-no" data-testid="cover-a07-no">不覆盖{{ coverReason(w) }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="hint-text">
            WEAT-A07-02 为隔日（2026-12-03）500 米记录，日期不覆盖 A07 当日 06:30，不参与 A07 核验。
          </p>
        </section>
      </div>
    </template>

    <div v-else class="panel loading-panel" data-testid="console-empty">未找到 A07 巡检排期，请先登记编号为 A07 的排期。</div>

    <!-- ============ 全部排期表（保留通用工作台 testid 约定） ============ -->
    <section class="panel table-panel">
      <h3>全部巡检排期与核验同步</h3>
      <div class="table-scroll">
        <table class="data-table" data-testid="schedule-table">
          <thead>
            <tr>
              <th v-for="col in tableColumns" :key="col">{{ col }}</th>
              <th>当前状态 / 核验结论</th>
              <th>可执行动作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in schedules" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
              <td
                v-for="col in tableColumns"
                :key="col"
                :class="{ 'todo-cell': col === '待办提示' }"
                :title="col === '待办提示' ? cell(row, col) : undefined"
              >
                <span v-if="col === '待办提示'" class="todo-clamp">{{ cell(row, col) }}</span>
                <template v-else>{{ cell(row, col) }}</template>
              </td>
              <td>
                <span class="status-pill">{{ row.status }}</span>
                <span v-if="row.核验结论" class="verdict-pill" :class="verdictClass(String(row.核验结论))"
                  :data-testid="`verdict-${row.id}`">{{ row.核验结论 }}</span>
              </td>
              <td class="row-actions">
                <button v-for="action in standardActions" :key="action" class="link" type="button"
                  :data-testid="`action-${row.id}-${action}`" @click="runStandardAction(action, row)">
                  {{ action }}
                </button>
              </td>
            </tr>
            <tr v-if="!schedules.length">
              <td :colspan="tableColumns.length + 2" class="empty-state">暂无巡检排期</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ============ 登记弹窗 ============ -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记巡检排期</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}<em v-if="createRequired.includes(field)" class="req">*</em></span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`"
            :required="createRequired.includes(field)" :placeholder="`请输入${field}`" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" data-testid="create-cancel" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'

import { createEntry, runAction as runGenericAction } from '@/api/backend-service'
import {
  confirmWithCorrection,
  loadConsole,
  recheck as apiRecheck,
  releaseReservation,
  reserveSlot,
  rejudgeAll,
  setThreshold,
  submitCorrection,
  type CheckRecord,
  type ConsoleState,
  type ScheduleRow,
  type WeatherRow,
} from '@/api/departure'

const state = ref<ConsoleState | null>(null)
const loading = ref(false)
const busy = ref(false)
const creating = ref(false)
const errorMessage = ref('')
const notice = ref('')
const highlightCheckId = ref<number | null>(null)

const thresholdInput = ref('800')
const correctionVisibility = ref('600')
const correctionNote = ref('')
const slotInputA = ref('泊位-03')
const slotInputB = ref('泊位-03')

const showCreate = ref(false)
const createValues = ref<Record<string, string>>({})
const createFields = [
  '登记编号', '计划日期', '出航时刻', '巡检路线', '船员班组', '预计耗时',
  '负责人', '船位编号', '能见度门槛', '附注',
]
const createRequired = ['登记编号', '计划日期', '出航时刻', '巡检路线', '船员班组']
const standardActions = ['确认排期', '提交确认', '撤回记录']
const tableColumns = [
  '登记编号', '计划日期', '出航时刻', '巡检路线', '船员班组', '能见度门槛',
  '核验结论', '核验读数', '核验依据', '回执状态', '船位状态', '出航状态', '待办提示',
]

const schedules = computed<ScheduleRow[]>(() => state.value?.schedules ?? [])
const weather = computed<WeatherRow[]>(() => state.value?.weather ?? [])
const slots = computed(() => state.value?.slots ?? [])
const a07 = computed<ScheduleRow | undefined>(() => schedules.value.find((s) => String(s.登记编号) === 'A07'))
const b02 = computed<ScheduleRow | undefined>(() => schedules.value.find((s) => String(s.登记编号) === 'B02'))
const codeA = computed(() => String(a07.value?.登记编号 ?? 'A07'))
const codeB = computed(() => String(b02.value?.登记编号 ?? 'B02'))
const a07Latest = computed<CheckRecord | undefined>(() => a07.value?.checks?.[a07.value.checks.length - 1])
const b02Latest = computed<CheckRecord | undefined>(() => b02.value?.checks?.[b02.value.checks.length - 1])
const pendingCorrectionsA = computed<WeatherRow[]>(() =>
  weather.value.filter(
    (w) =>
      w.记录类型 === '更正' &&
      String(w.适用排期 ?? '') === codeA.value &&
      (w.status === '待确认' || w.status === '草稿'),
  ),
)

let noticeTimer: ReturnType<typeof setTimeout> | undefined
function flash(message: string, isError = false) {
  if (isError) {
    errorMessage.value = message
    notice.value = ''
  } else {
    notice.value = message
    errorMessage.value = ''
    if (noticeTimer) clearTimeout(noticeTimer)
    noticeTimer = setTimeout(() => {
      notice.value = ''
    }, 8000)
  }
}

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    state.value = await loadConsole()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '排期核验数据读取失败'
  } finally {
    loading.value = false
  }
}

async function runGuarded(action: () => Promise<{ ok: boolean; message: string }>, successPrefix = '') {
  busy.value = true
  try {
    const result = await action()
    if (!result.ok) throw new Error(result.message || '操作未成功')
    flash(successPrefix ? `${successPrefix}：${result.message}` : result.message)
    await reload()
  } catch (error) {
    flash(error instanceof Error ? error.message : '操作失败', true)
  } finally {
    busy.value = false
  }
}

function thresholdOf(row?: ScheduleRow): number | null {
  const raw = String(row?.能见度门槛 ?? '')
  const match = raw.match(/(\d+(?:\.\d+)?)/)
  return match ? Math.round(parseFloat(match[1])) : null
}

function validReceipts(row?: ScheduleRow) {
  return (row?.receipts ?? []).filter((r) => r.status === '有效')
}

function slotSummary(code: string): string {
  const board = slots.value.find((s) => s.slot_code === code)
  if (!board) return '未登记'
  if (board.holder) return `${board.holder.schedule_code} 已保留${board.waiters.length ? ` / ${board.waiters.length} 班等待` : ''}`
  return '空闲'
}

function verdictClass(verdict?: string): string {
  switch (verdict) {
    case '放行':
      return 'verdict-pass'
    case '暂缓出航':
      return 'verdict-hold'
    case '等待气象确认':
      return 'verdict-wait'
    case '无法核验':
      return 'verdict-none'
    default:
      return 'verdict-muted'
  }
}

function slotStateClass(stateText?: string): string {
  if (!stateText) return 'slot-muted'
  if (stateText.includes('已保留')) return 'slot-reserved'
  if (stateText.includes('等待')) return 'slot-waiting'
  return 'slot-muted'
}

function cell(row: ScheduleRow, col: string): string {
  const value = row[col]
  if (value === null || value === undefined || value === '') return '—'
  return String(value)
}

// ---- 气象覆盖判定（与后端 record_covers 同规则，仅用于面板展示） ----
function toMeters(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null
  if (typeof value === 'number') return Math.round(value)
  const match = String(value).replace(/\s/g, '').match(/(\d+(?:\.\d+)?)(千米|公里|km|KM|米|m|M)?/)
  if (!match) return null
  const unit = match[2] ?? ''
  const number = parseFloat(match[1])
  return ['千米', '公里', 'km', 'KM'].includes(unit) ? Math.round(number * 1000) : Math.round(number)
}

function clockMinutes(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null
  const match = String(value).match(/(\d{1,2})[:：](\d{2})/)
  return match ? Number(match[1]) * 60 + Number(match[2]) : null
}

function coversDeparture(w: WeatherRow, date: string, clock: string): boolean {
  if (String(w.记录日期 ?? '').slice(0, 10) !== date) return false
  const dep = clockMinutes(clock)
  if (dep === null) return true
  const start = clockMinutes(w.覆盖起)
  const end = clockMinutes(w.覆盖止)
  if (start !== null && end !== null) {
    return start <= end ? start <= dep && dep <= end : dep >= start || dep <= end
  }
  const observed = clockMinutes(w.观测时刻)
  if (observed === null) return true
  return dep >= Math.max(0, observed - 180) && dep <= Math.min(1439, observed + 180)
}

const a07Date = computed(() => String(a07.value?.计划日期 ?? '2026-12-02'))
const a07Clock = computed(() => String(a07.value?.出航时刻 ?? '06:30'))
function coversA07(w: WeatherRow): boolean {
  return coversDeparture(w, a07Date.value, a07Clock.value)
}
function coverReason(w: WeatherRow): string {
  const date = String(w.记录日期 ?? '')
  if (date.slice(0, 10) !== a07Date.value) return '（隔日/异日）'
  return '（时刻不覆盖）'
}

// ---- 动作 ----
function saveThresholdA() {
  if (!a07.value) return
  const value = thresholdInput.value.trim()
  if (!toMeters(value)) {
    flash('请填入有效的能见度门槛（米，例如 800）', true)
    return
  }
  void runGuarded(() => setThreshold(a07.value!.id, value))
}

function doConfirmWithCorrection() {
  if (!a07.value) return
  if (!toMeters(correctionVisibility.value)) {
    flash('请填写更正后的能见度读数（例如 600）', true)
    return
  }
  void runGuarded(() =>
    confirmWithCorrection(a07.value!.id, {
      visibility: correctionVisibility.value.trim(),
      note: correctionNote.value.trim() || undefined,
    }),
  )
}

function doSubmitPending() {
  if (!a07.value) return
  if (!toMeters(correctionVisibility.value)) {
    flash('请填写更正后的能见度读数（例如 600）', true)
    return
  }
  void runGuarded(() =>
    submitCorrection(a07.value!.id, {
      visibility: correctionVisibility.value.trim(),
      note: correctionNote.value.trim() || undefined,
      confirm: false,
    }),
  )
}

function doSubmitConfirmed() {
  if (!a07.value) return
  if (!toMeters(correctionVisibility.value)) {
    flash('请填写补正后的能见度读数（例如 1000）', true)
    return
  }
  void runGuarded(() =>
    submitCorrection(a07.value!.id, {
      visibility: correctionVisibility.value.trim(),
      note: correctionNote.value.trim() || '补正气象记录并确认',
      confirm: true,
    }),
  )
}

function doRecheck(row: ScheduleRow) {
  void runGuarded(() => apiRecheck(row.id))
}

async function confirmWeather(w: WeatherRow) {
  busy.value = true
  try {
    const result = await runGenericAction('weather', Number(w.id), '确认气象')
    if (!result.ok) throw new Error(result.message || '气象确认失败')
    flash(result.message || `气象记录 ${w.登记编号} 已确认，排期已联动重判`)
    await reload()
  } catch (error) {
    flash(error instanceof Error ? error.message : '气象确认失败', true)
  } finally {
    busy.value = false
  }
}

function doReserveA() {
  if (!a07.value) return
  const slot = slotInputA.value.trim()
  if (!slot) return flash('请填写船位编号（例如 泊位-03）', true)
  void runGuarded(() => reserveSlot(a07.value!.id, slot, String(a07.value!.船员班组 ?? '')))
}

function doReserveB() {
  if (!b02.value) return
  const slot = slotInputB.value.trim()
  if (!slot) return flash('请填写船位编号（例如 泊位-03）', true)
  void runGuarded(() => reserveSlot(b02.value!.id, slot, String(b02.value!.船员班组 ?? '')))
}

function doRelease(reservationId: number) {
  void runGuarded(() => releaseReservation(reservationId))
}

function runRejudgeAll() {
  void runGuarded(() => rejudgeAll())
}

async function runStandardAction(action: string, row: ScheduleRow) {
  busy.value = true
  try {
    const result = await runGenericAction('schedule', row.id, action)
    if (!result.ok) throw new Error(result.message || '操作失败')
    flash(result.message)
    await reload()
  } catch (error) {
    flash(error instanceof Error ? error.message : '操作失败', true)
  } finally {
    busy.value = false
  }
}

function view600() {
  const target = (a07.value?.checks ?? []).find((c) => c.reading_m === 600 && c.verdict === '暂缓出航')
  highlightCheckId.value = target?.id ?? null
  void nextTick(() => {
    document.getElementById('history-A07')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}

function openCreate() {
  createValues.value = Object.fromEntries(createFields.map((field) => [field, '']))
  showCreate.value = true
  errorMessage.value = ''
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry('schedule', createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    flash('巡检排期已登记，可在卡片中填入能见度门槛并核验')
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.schedule-console { display: block; }
.alert { border-radius: 8px; padding: 10px 14px; font-size: 13px; margin: 10px 0; border: 1px solid; }
.alert-error { background: #fef3f2; border-color: #fecdca; color: #b42318; }
.alert-info { background: #eef6ff; border-color: #bfd8ff; color: #174ea6; }

.scenario-steps {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 8px 18px;
  margin: 14px 0; padding: 14px 16px 14px 34px; background: #fff;
  border: 1px solid var(--border); border-radius: 10px; font-size: 12.5px; line-height: 1.7; color: #33473e;
}
.scenario-steps b { color: #173c32; }
.scenario-steps code { background: #eef3ee; border-radius: 4px; padding: 0 5px; font-family: 'IBM Plex Mono', monospace; color: #175849; }

.loading-panel, .panel {
  background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 16px;
}
.loading-panel { color: var(--muted); font-size: 13px; text-align: center; padding: 30px; }

.summary-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 16px; }
.summary-card { background: #fff; border: 1px solid var(--border); border-top: 3px solid #708c70; border-radius: 10px; padding: 12px 14px; }
.summary-label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 6px; }
.summary-value { font-size: 17px; line-height: 1.4; word-break: break-all; }
.mono { font-family: 'IBM Plex Mono', ui-monospace, monospace; }

.cards-grid { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(320px, 1fr); gap: 16px; align-items: start; }
.schedule-card { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 18px; margin-bottom: 16px; }
.focus-card { border-color: #9eafa4; box-shadow: 0 6px 24px rgb(23 60 50 / 8%); }
.card-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; margin-bottom: 14px; }
.card-head h3 { margin: 0; font-size: 17px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.card-meta { margin: 6px 0 0; font-size: 12.5px; color: var(--muted); line-height: 1.7; }
.code-badge { display: inline-block; background: #175849; color: #fff; border-radius: 6px; padding: 2px 9px; font-size: 14px; font-weight: 700; letter-spacing: 0.04em; }
.code-badge.secondary { background: #5b6b63; }

.status-pill { display: inline-block; border-radius: 999px; padding: 2px 10px; font-size: 12px; background: #eef1ef; color: #41524a; border: 1px solid var(--border); white-space: nowrap; }
.verdict-pill { display: inline-block; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; margin-left: 6px; border: 1px solid transparent; white-space: nowrap; }
.verdict-pass { background: #e7f6ec; color: #16703a; border-color: #b7e2c4; }
.verdict-hold { background: #fdeceb; color: #b42318; border-color: #f5c2c0; }
.verdict-wait { background: #fdf3e2; color: #9a5b06; border-color: #f3d9a8; }
.verdict-none { background: #eef2ff; color: #35408a; border-color: #c7cdf5; }
.verdict-muted { background: #f1f3f2; color: #50665e; border-color: var(--border); }

.gate-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin: 10px 0; }
.field-inline { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.field-inline.grow { flex: 1; min-width: 180px; }
.number-input, .text-input { border: 1px solid #9eafa4; border-radius: 6px; padding: 8px 10px; font: inherit; min-width: 120px; }
.number-input { width: 110px; }
.text-input { width: 150px; }
.current-gate { font-size: 12.5px; color: #344e40; padding-bottom: 9px; }
.btn.small { min-height: 32px; padding: 4px 10px; font-size: 12.5px; }
.btn.tiny { min-height: 26px; padding: 2px 8px; font-size: 12px; }

.verdict-banner { border-radius: 10px; padding: 14px 16px; margin: 12px 0; border: 1px solid; }
.verdict-banner.verdict-pass { background: #f1faf4; border-color: #b7e2c4; }
.verdict-banner.verdict-hold { background: #fef3f2; border-color: #f5c2c0; }
.verdict-banner.verdict-wait { background: #fff8ec; border-color: #f3d9a8; }
.verdict-banner.verdict-none { background: #f3f5ff; border-color: #c7cdf5; }
.verdict-banner.verdict-muted { background: #f6f8f7; border-color: var(--border); }
.verdict-main { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }
.verdict-label { font-size: 12px; color: var(--muted); }
.verdict-text { font-size: 22px; letter-spacing: 0.02em; }
.verdict-pass .verdict-text { color: #16703a; }
.verdict-hold .verdict-text { color: #b42318; }
.verdict-wait .verdict-text { color: #9a5b06; }
.verdict-none .verdict-text { color: #35408a; }
.verdict-muted .verdict-text { color: #50665e; }
.verdict-details { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 6px 16px; margin: 10px 0 0; }
.verdict-details.compact { grid-template-columns: repeat(2, 1fr); }
.verdict-details dt { font-size: 11.5px; color: var(--muted); }
.verdict-details dd { margin: 2px 0 0; font-size: 13px; font-weight: 600; }
.verdict-reason { margin: 10px 0 0; font-size: 12.5px; line-height: 1.7; color: #33473e; }

.todo-line { font-size: 12.5px; line-height: 1.7; background: #f6f8f5; border-left: 3px solid #708c70; border-radius: 0 8px 8px 0; padding: 8px 12px; margin: 10px 0; }
.todo-tag { display: inline-block; background: #173c32; color: #fff; border-radius: 4px; font-size: 11px; padding: 1px 7px; margin-right: 8px; }

fieldset.correction-box, fieldset.slot-box { border: 1px dashed #b9c8bf; border-radius: 10px; padding: 12px 14px 6px; margin: 14px 0; }
fieldset legend { font-size: 13px; font-weight: 700; color: #173c32; padding: 0 6px; }
.button-row { display: flex; flex-wrap: wrap; gap: 8px; margin: 6px 0 8px; }
.hint-text { font-size: 11.5px; color: var(--muted); line-height: 1.7; margin: 6px 0 10px; }

.pending-list { display: flex; flex-direction: column; gap: 8px; margin: 8px 0 12px; }
.pending-item { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; background: #fff8ec; border: 1px solid #f3d9a8; border-radius: 8px; padding: 8px 12px; }
.pending-info { display: flex; flex-direction: column; gap: 3px; font-size: 12.5px; }
.warn-pill, .badge { display: inline-block; border-radius: 999px; padding: 1px 9px; font-size: 11.5px; font-weight: 700; }
.warn-pill { background: #fdf3e2; color: #9a5b06; border: 1px solid #f3d9a8; align-self: flex-start; }
.pill-green { background: #e7f6ec; color: #16703a; border: 1px solid #b7e2c4; }
.pill-amber { background: #fdf3e2; color: #9a5b06; border: 1px solid #f3d9a8; }
.pill-gray { background: #eef1ef; color: #41524a; border: 1px solid var(--border); }

.slot-state { font-size: 12.5px; font-weight: 600; padding-bottom: 9px; }
.slot-reserved { color: #16703a; }
.slot-waiting { color: #9a5b06; }
.slot-muted { color: var(--muted); }
.reservation-mini { display: flex; flex-direction: column; gap: 6px; margin: 8px 0; }
.reservation-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 12.5px; }

.receipt-strip { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 8px 0 12px; }
.block-label { font-size: 12.5px; color: var(--muted); }
.receipt-chip { border-radius: 6px; padding: 3px 9px; font-size: 12px; font-family: 'IBM Plex Mono', monospace; border: 1px solid; }
.receipt-valid { background: #e7f6ec; border-color: #b7e2c4; color: #16703a; }
.receipt-void { background: #f1f3f2; border-color: var(--border); color: #66756d; text-decoration: line-through; }

.history-block { margin-top: 14px; }
.history-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.history-head h4 { margin: 0 0 8px; font-size: 14px; color: #173c32; }
.check-timeline { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.check-item { border: 1px solid var(--border); border-left-width: 4px; border-radius: 8px; padding: 10px 12px; background: #fcfdfc; }
.check-item.verdict-pass { border-left-color: #22a05a; }
.check-item.verdict-hold { border-left-color: #d92d20; background: #fffafa; }
.check-item.verdict-wait { border-left-color: #e0a12b; background: #fffdf7; }
.check-item.verdict-none { border-left-color: #4754b8; }
.check-item.highlight { outline: 3px solid #ab6e29; outline-offset: 2px; box-shadow: 0 0 0 6px rgb(171 110 41 / 12%); }
.check-item-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; }
.check-id { font-weight: 700; font-family: 'IBM Plex Mono', monospace; color: #173c32; }
.check-time { color: var(--muted); }
.check-trigger { color: #50665e; flex-basis: 100%; }
.check-readings { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 6px 0; font-size: 12.5px; color: #33473e; }
.check-reason { margin: 4px 0 0; font-size: 12.5px; line-height: 1.7; color: #41524a; }

.b02-verdict { border-radius: 10px; padding: 12px 14px; border: 1px solid; margin-bottom: 10px; }
.b02-verdict.verdict-pass { background: #f1faf4; border-color: #b7e2c4; }
.b02-verdict.verdict-hold { background: #fef3f2; border-color: #f5c2c0; }
.b02-verdict.verdict-wait { background: #fff8ec; border-color: #f3d9a8; }
.b02-verdict .verdict-text { font-size: 19px; }

.side-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); gap: 16px; align-items: start; }
.panel h3 { margin: 0 0 12px; font-size: 15px; color: #173c32; }
.slot-board-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; background: #fcfdfc; }
.slot-board-head { display: flex; justify-content: space-between; font-size: 13.5px; margin-bottom: 8px; }
.slot-holder, .slot-free { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12.5px; }
.slot-waiters { list-style: none; margin: 8px 0 0; padding: 8px 0 0; border-top: 1px dashed var(--border); display: flex; flex-direction: column; gap: 6px; }
.slot-waiters li { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12.5px; }
.table-scroll.inner { max-height: 380px; overflow: auto; }
.compact-table th, .compact-table td { padding: 7px 8px; font-size: 12px; white-space: nowrap; }
.cover-yes { color: #16703a; font-weight: 700; }
.cover-no { color: #b42318; font-weight: 700; }
.correction-tag { display: inline-block; margin-left: 4px; background: #fdf3e2; color: #9a5b06; border-radius: 4px; padding: 0 5px; font-size: 11px; }
.table-panel h3 { margin: 0 0 12px; font-size: 15px; color: #173c32; }
.table-panel .data-table { min-width: 1560px; }
.todo-cell { max-width: 260px; }
.todo-clamp {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  line-height: 1.6;
  color: #41524a;
}
.req { color: #b42318; font-style: normal; margin-left: 2px; }

@media (max-width: 1100px) {
  .cards-grid, .side-grid { grid-template-columns: 1fr; }
}
</style>
