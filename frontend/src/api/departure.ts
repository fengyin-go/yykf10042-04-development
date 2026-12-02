/** 出航天气核验 + 船位预留场景接口封装。 */
import { request } from './client'

export type Verdict = '放行' | '暂缓出航' | '等待气象确认' | '无法核验' | '未设门槛' | string

export interface WeatherBrief {
  weather_id: number | null
  weather_code: string
  visibility_m: number | null
  visibility_text: string
  status: string
  correction_no: number
  record_type: string
  observed_at: string
  cover: string
}

export interface CheckRecord {
  id: number
  schedule_id: number
  schedule_code: string
  created_at: string
  trigger: string
  计划日期: string
  出航时刻: string
  threshold_m: number | null
  reading_m: number | null
  reading_text: string
  adopted_weather_id: number | null
  adopted_weather_code: string
  adopted_correction_no: number
  adopted_record_type: string
  previous_reading_m: number | null
  previous_check_id: number | null
  pending_corrections: WeatherBrief[]
  verdict: Verdict
  reason: string
  receipt_action: string
  [key: string]: unknown
}

export interface ReceiptRecord {
  id: number
  code: string
  check_id: number
  schedule_code: string
  status: '有效' | '已作废' | string
  issued_at?: string
  voided_at?: string
  void_reason?: string
  verdict?: string
  visibility_m?: number
  threshold_m?: number
  adopted_weather_code?: string
  [key: string]: unknown
}

export interface ReservationRecord {
  id: number
  code: string
  slot_code: string
  date: string
  schedule_id: number
  schedule_code: string
  team?: string
  status: '已预留' | '等待船位' | '已释放' | string
  queue_position: number
  holder_code?: string
  created_at: string
  released_at?: string
  promoted_at?: string
  note?: string
  [key: string]: unknown
}

export interface ScheduleRow {
  id: number
  status: string
  pending?: boolean
  abnormal?: boolean
  计划日期?: string
  出航时刻?: string
  巡检路线?: string
  船员班组?: string
  预计耗时?: string
  登记编号?: string
  负责人?: string
  船位编号?: string
  能见度门槛?: string
  核验结论?: string
  核验读数?: string
  上一次核验读数?: string
  核验依据?: string
  回执编号?: string
  回执状态?: string
  船位状态?: string
  船位预留编号?: string
  出航状态?: string
  最新核验时间?: string
  待办提示?: string
  附注?: string
  checks?: CheckRecord[]
  receipts?: ReceiptRecord[]
  reservations?: ReservationRecord[]
  [key: string]: unknown
}

export interface WeatherRow {
  id: number
  status: string
  pending?: boolean
  abnormal?: boolean
  记录日期?: string
  风速风向?: string
  浪高等级?: string
  能见度?: string | number
  观测时刻?: string
  覆盖起?: string
  覆盖止?: string
  有效时段?: string
  适用排期?: string
  记录类型?: string
  更正序号?: number
  登记编号?: string
  负责人?: string
  附注?: string
  [key: string]: unknown
}

export interface SlotBoardEntry {
  slot_code: string
  date: string
  holder: {
    reservation_id: number
    code: string
    schedule_code: string
    team?: string
    created_at: string
  } | null
  waiters: {
    reservation_id: number
    code: string
    schedule_code: string
    team?: string
    queue_position: number
    created_at: string
  }[]
  reservations: ReservationRecord[]
}

export interface ConsoleState {
  schedules: ScheduleRow[]
  weather: WeatherRow[]
  slots: SlotBoardEntry[]
  generated_at: string
}

export interface ScenarioActionResult {
  ok: boolean
  message: string
  entry?: ScheduleRow & { latest_check?: CheckRecord }
  check?: CheckRecord
  weather?: WeatherRow
  schedule?: ScheduleRow
  results?: unknown[]
  [key: string]: unknown
}

export async function fetchJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}，数据未更新`)
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  const data = (await response.json().catch(() => null)) as (T & { detail?: unknown }) | null
  if (!response.ok) {
    const detail = data?.detail ?? `接口返回 ${response.status}`
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  return data as T
}

export function loadConsole(): Promise<ConsoleState> {
  return fetchJson<ConsoleState>('/api/departure/console')
}

export function setThreshold(scheduleId: number, threshold: number | string): Promise<ScenarioActionResult> {
  return postJson(`/api/schedule/${scheduleId}/threshold`, { threshold })
}

export function recheck(scheduleId: number, trigger?: string): Promise<ScenarioActionResult> {
  return postJson(`/api/schedule/${scheduleId}/recheck`, { trigger })
}

export function submitCorrection(
  scheduleId: number,
  payload: { visibility: number | string; note?: string; confirm: boolean },
): Promise<ScenarioActionResult> {
  return postJson(`/api/schedule/${scheduleId}/corrections`, payload)
}

export function confirmWithCorrection(
  scheduleId: number,
  payload: { visibility: number | string; note?: string },
): Promise<ScenarioActionResult> {
  return postJson(`/api/schedule/${scheduleId}/confirm-with-correction`, payload)
}

export function reserveSlot(
  scheduleId: number,
  slotCode: string,
  team?: string,
): Promise<ScenarioActionResult> {
  return postJson(`/api/schedule/${scheduleId}/reservations`, { slot_code: slotCode, team })
}

export function releaseReservation(reservationId: number): Promise<ScenarioActionResult> {
  return postJson('/api/reservations/release', { reservation_id: reservationId })
}

export function rejudgeAll(threshold?: number | string): Promise<ScenarioActionResult> {
  return postJson('/api/departure/rejudge-all', threshold === undefined ? {} : { threshold })
}
