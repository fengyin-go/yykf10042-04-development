"""出航天气核验领域引擎。

把「能见度门槛 + 已确认且覆盖出航时刻的气象记录 + 排期状态」判定为可执行的
出航天气核验结论，并维护核验历史、出航回执与船位预留。

业务规则（对应值班场景）：

1. 核验只使用 ``status == 已确认`` 且覆盖排期出航时刻的气象记录；草稿/待确认的
   更正只能作为「查证中」的待决项，不能作为放行读数。
2. 能见度低于该班填入的门槛时，尚未出航的排期一律 ``暂缓出航``。
3. 存在覆盖出航时刻的查证中更正时，结论为 ``等待气象确认``，并且该排期此前
   任何有效出航回执都立即作废——不允许旧回执仍然有效。
4. 每次重办都追加一条核验记录：保留上一次采用的读数，并写明本次采用的是哪条
   气象记录/更正（登记编号、更正序号、读数）。
5. 船位预留与天气核验相互独立：先预留船位只代表船位保留，不构成出航许可；
   天气不达标时即使已保留船位也不得出航。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.store import store

# 核验结论
VERDICT_PASS = "放行"
VERDICT_HOLD = "暂缓出航"
VERDICT_WAIT = "等待气象确认"
VERDICT_NONE = "无法核验"
VERDICT_NEED_THRESHOLD = "未设门槛"

# 船位预留状态
RESERVED = "已预留"
WAITING = "等待船位"
RELEASED = "已释放"

# 回执状态
RECEIPT_VALID = "有效"
RECEIPT_VOID = "已作废"

_CLOCK_RE = re.compile(r"(\d{1,2})\s*[:：]\s*(\d{2})")
_VIS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(千米|公里|km|KM|K m|米|m|M)?")


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_visibility(value: Any) -> int | None:
    """把 ``1200米`` / ``1200 m`` / ``1.2千米`` / ``600`` 解析为米整数。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(round(float(value)))
    text = str(value).strip()
    if not text:
        return None
    match = _VIS_RE.search(text.replace(" ", ""))
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2) or ""
    if unit in ("千米", "公里", "km", "KM"):
        return int(round(number * 1000))
    return int(round(number))


def parse_clock(value: Any) -> int | None:
    """把 ``06:30`` / ``06：30`` 解析为当天分钟数。"""
    if value is None:
        return None
    match = _CLOCK_RE.search(str(value))
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return hour * 60 + minute


def clock_text(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def default_window(departure_clock: Any) -> tuple[str, str]:
    """围绕出航时刻给更正记录一个 ±60 分钟的覆盖窗口。"""
    dep = parse_clock(departure_clock) or 6 * 60 + 30
    return clock_text(max(0, dep - 60)), clock_text(min(24 * 60 - 1, dep + 60))


def coverage_window(row: dict[str, Any]) -> tuple[int, int] | None:
    """返回气象记录的覆盖窗口（分钟）；无显式窗口时用观测时刻 ±3 小时兜底。"""
    start = parse_clock(row.get("覆盖起"))
    end = parse_clock(row.get("覆盖止"))
    if start is not None and end is not None:
        return start, end
    period = str(row.get("有效时段") or "")
    clocks = _CLOCK_RE.findall(period)
    if len(clocks) >= 2:
        return int(clocks[0][0]) * 60 + int(clocks[0][1]), int(clocks[1][0]) * 60 + int(clocks[1][1])
    observed = parse_clock(row.get("观测时刻"))
    if observed is not None:
        return max(0, observed - 180), min(24 * 60 - 1, observed + 180)
    return None


def record_covers(row: dict[str, Any], date_str: str, departure_minutes: int | None) -> bool:
    """气象记录是否覆盖指定日期与出航时刻（日期必须严格一致，隔日记录不覆盖）。"""
    record_date = str(row.get("记录日期") or "").strip()[:10]
    if not record_date or record_date != date_str:
        return False
    if departure_minutes is None:
        return True
    window = coverage_window(row)
    if window is None:
        return True
    start, end = window
    if start <= end:
        return start <= departure_minutes <= end
    # 跨午夜窗口
    return departure_minutes >= start or departure_minutes <= end


def applies_to_schedule(row: dict[str, Any], schedule: dict[str, Any]) -> bool:
    """气象记录的适用排期匹配：``适用排期`` 为空表示对当天所有排期生效。"""
    scope = str(row.get("适用排期") or "").strip()
    if not scope:
        return True
    tokens = re.split(r"[,，、/\s]+", scope)
    candidates = {str(schedule.get("登记编号") or ""), str(schedule.get("id") or "")}
    return any(token and token in candidates for token in tokens)


def schedule_date(schedule: dict[str, Any]) -> str:
    return str(schedule.get("计划日期") or "").strip()[:10]


def latest_check(schedule: dict[str, Any]) -> dict[str, Any] | None:
    checks = schedule.get("checks") or []
    return checks[-1] if checks else None


def _weather_brief(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "weather_id": row.get("id"),
        "weather_code": row.get("登记编号") or "",
        "visibility_m": parse_visibility(row.get("能见度")),
        "visibility_text": str(row.get("能见度") or ""),
        "status": row.get("status"),
        "correction_no": int(row.get("更正序号") or 0),
        "record_type": row.get("记录类型") or "常规观测",
        "observed_at": row.get("观测时刻") or "",
        "cover": f"{row.get('覆盖起','')}-{row.get('覆盖止','')}".strip("-"),
    }


def build_check(
    schedule: dict[str, Any],
    weather_rows: list[dict[str, Any]],
    trigger: str,
) -> dict[str, Any]:
    """纯判定：根据排期与气象快照构造一条核验记录（不落库）。"""
    code = str(schedule.get("登记编号") or schedule.get("id") or "")
    date_str = schedule_date(schedule)
    departure_clock = str(schedule.get("出航时刻") or "")
    dep_minutes = parse_clock(departure_clock)
    threshold = parse_visibility(schedule.get("能见度门槛"))

    covering = [
        row
        for row in weather_rows
        if record_covers(row, date_str, dep_minutes) and applies_to_schedule(row, schedule)
    ]
    confirmed = [row for row in covering if row.get("status") == "已确认"]
    # 最新确认的更正（更正序号最大，其次 id 最大）取代先前读数。
    confirmed.sort(key=lambda row: (int(row.get("更正序号") or 0), int(row.get("id") or 0)))
    adopted = confirmed[-1] if confirmed else None
    pending = [
        row
        for row in covering
        if row.get("status") in ("草稿", "待确认") and parse_visibility(row.get("能见度")) is not None
    ]
    pending.sort(key=lambda row: (int(row.get("更正序号") or 0), int(row.get("id") or 0)))

    previous = latest_check(schedule)
    reading = parse_visibility(adopted.get("能见度")) if adopted else None

    check: dict[str, Any] = {
        "id": None,  # 由 apply_judgment 分配
        "schedule_id": schedule.get("id"),
        "schedule_code": code,
        "created_at": now_text(),
        "trigger": trigger,
        "计划日期": date_str,
        "出航时刻": departure_clock,
        "threshold_m": threshold,
        "reading_m": reading,
        "reading_text": str(adopted.get("能见度") or "") if adopted else "",
        "adopted_weather_id": adopted.get("id") if adopted else None,
        "adopted_weather_code": str(adopted.get("登记编号") or "") if adopted else "",
        "adopted_correction_no": int(adopted.get("更正序号") or 0) if adopted else 0,
        "adopted_record_type": str(adopted.get("记录类型") or "常规观测") if adopted else "",
        "previous_reading_m": previous.get("reading_m") if previous else None,
        "previous_check_id": previous.get("id") if previous else None,
        "pending_corrections": [_weather_brief(row) for row in pending],
        "verdict": "",
        "reason": "",
        "receipt_action": "none",
    }

    dep_label = f"{date_str} {departure_clock}".strip()
    if threshold is None:
        check["verdict"] = VERDICT_NEED_THRESHOLD
        check["reason"] = "尚未填入该班能见度门槛，无法作出出航天气核验；请先填写门槛（如 800 米）。"
        check["receipt_action"] = "none"
        return check

    if adopted is None or reading is None:
        check["verdict"] = VERDICT_NONE
        check["reason"] = (
            f"没有已确认且覆盖出航时刻（{dep_label}）的气象记录；"
            "查证中的记录不得作为放行依据，尚未出航任务暂缓。"
        )
        check["receipt_action"] = "void_all"
        return check

    adopted_label = check["adopted_weather_code"] or f"气象记录#{adopted.get('id')}"
    if pending:
        pending_desc = "、".join(
            f"{item['weather_code'] or '更正'}（{item['visibility_m']}米，{item['status']}）"
            for item in check["pending_corrections"]
        )
        proposed = "、".join(str(item["visibility_m"]) for item in check["pending_corrections"])
        check["verdict"] = VERDICT_WAIT
        check["reason"] = (
            f"气象更正正在查证：{pending_desc}；已确认并覆盖 {dep_label} 的依据为 "
            f"{adopted_label} 读数 {reading} 米（门槛 {threshold} 米）。"
            f"更正（拟 {proposed} 米）办结前不得放行，旧出航回执作废，可先行办理船位等准备。"
        )
        check["receipt_action"] = "void_all"
        return check

    if reading < threshold:
        check["verdict"] = VERDICT_HOLD
        check["reason"] = (
            f"本次采用已确认且覆盖 {dep_label} 的{check['adopted_record_type']}记录 "
            f"{adopted_label}：能见度 {reading} 米，低于 A07 该班门槛 {threshold} 米；"
            "尚未出航，按规则暂缓出航，船位预留不能替代天气放行。"
        )
        check["receipt_action"] = "void_all"
        return check

    check["verdict"] = VERDICT_PASS
    check["reason"] = (
        f"本次采用已确认且覆盖 {dep_label} 的{check['adopted_record_type']}记录 "
        f"{adopted_label}：能见度 {reading} 米，不低于门槛 {threshold} 米，"
        "核验通过，可按原排期出航。"
    )
    check["receipt_action"] = "issue"
    return check


def _void_receipts(schedule: dict[str, Any], reason: str) -> list[str]:
    voided: list[str] = []
    for receipt in schedule.get("receipts") or []:
        if receipt.get("status") == RECEIPT_VALID:
            receipt["status"] = RECEIPT_VOID
            receipt["voided_at"] = now_text()
            receipt["void_reason"] = reason
            voided.append(str(receipt.get("code") or receipt.get("id")))
    return voided


def _sync_schedule_todo(schedule: dict[str, Any], check: dict[str, Any], receipt_code: str, receipt_status: str) -> None:
    schedule["能见度门槛"] = f"{check['threshold_m']}米" if check["threshold_m"] is not None else str(
        schedule.get("能见度门槛") or ""
    )
    schedule["核验结论"] = check["verdict"]
    schedule["核验读数"] = f"{check['reading_m']}米" if check["reading_m"] is not None else "—"
    schedule["核验依据"] = check["adopted_weather_code"]
    schedule["上一次核验读数"] = (
        f"{check['previous_reading_m']}米" if check["previous_reading_m"] is not None else "—"
    )
    schedule["最新核验时间"] = check["created_at"]
    schedule["回执编号"] = receipt_code
    schedule["回执状态"] = receipt_status
    # 排期待办文案自带结论词，值班员在列表/待办里不展开核验记录也能看清状态。
    schedule["待办提示"] = f"【{check['verdict']}】{check['reason']}"


def apply_judgment(rows: list[dict[str, Any]], schedule_id: int, check: dict[str, Any]) -> dict[str, Any]:
    """把判定结果追加进排期的核验历史，并联动回执与排期待办字段（须在 schedule 写事务内）。"""
    schedule = next((row for row in rows if row.get("id") == schedule_id), None)
    if schedule is None:
        raise KeyError(f"巡检排期 {schedule_id} 不存在")

    checks = schedule.setdefault("checks", [])
    check["id"] = max((int(item.get("id") or 0) for item in checks), default=0) + 1
    check["schedule_id"] = schedule_id
    checks.append(check)

    receipts = schedule.setdefault("receipts", [])
    receipt_code = str(schedule.get("回执编号") or "")
    receipt_status = str(schedule.get("回执状态") or "无")

    action = check["receipt_action"]
    if action == "void_all":
        voided = _void_receipts(schedule, f"核验结论变更为「{check['verdict']}」：{check['reason']}")
        if voided:
            receipt_code = voided[-1]
        receipt_status = RECEIPT_VOID if any(r.get("status") == RECEIPT_VOID for r in receipts) else receipt_status
        if not receipts:
            receipt_status = "无"
    elif action == "issue":
        _void_receipts(schedule, f"新核验（{check['id']}）通过并签发新回执，旧回执被取代")
        seq = len(receipts) + 1
        code = f"HC-{check['schedule_code']}-{seq:03d}"
        receipt = {
            "id": max((int(r.get("id") or 0) for r in receipts), default=0) + 1,
            "code": code,
            "check_id": check["id"],
            "schedule_code": check["schedule_code"],
            "status": RECEIPT_VALID,
            "issued_at": check["created_at"],
            "verdict": check["verdict"],
            "visibility_m": check["reading_m"],
            "threshold_m": check["threshold_m"],
            "adopted_weather_code": check["adopted_weather_code"],
        }
        receipts.append(receipt)
        receipt_code = code
        receipt_status = RECEIPT_VALID

    _sync_schedule_todo(schedule, check, receipt_code, receipt_status)
    # 暂缓出航视为风险异常，汇入运营概览的异常量；恢复放行后清除。
    schedule["abnormal"] = check["verdict"] == VERDICT_HOLD
    return check


def evaluate_entry(rows: list[dict[str, Any]], schedule: dict[str, Any], trigger: str) -> dict[str, Any]:
    """在当前 schedule 写事务内对单条排期判定并落历史。"""
    weather_rows = store.rows("weather")
    check = build_check(schedule, weather_rows, trigger)
    return apply_judgment(rows, int(schedule["id"]), check)


def _new_nested_id(items: list[dict[str, Any]]) -> int:
    return max((int(item.get("id") or 0) for item in items), default=0) + 1


def apply_reservation(
    rows: list[dict[str, Any]],
    schedule: dict[str, Any],
    slot_code: str,
    team: str | None = None,
) -> tuple[dict[str, Any], str]:
    """为排期申请船位；同船位已有有效预留时，后申请班进入排队等待。"""
    slot_code = slot_code.strip()
    code = str(schedule.get("登记编号") or schedule.get("id"))
    date_str = schedule_date(schedule)
    schedule.setdefault("reservations", [])

    own_active = next(
        (
            item
            for item in schedule["reservations"]
            if item.get("slot_code") == slot_code
            and item.get("date") == date_str
            and item.get("status") in (RESERVED, WAITING)
        ),
        None,
    )
    if own_active is not None and own_active.get("status") == RESERVED:
        schedule["船位编号"] = slot_code
        schedule["船位状态"] = f"已保留 {slot_code}"
        schedule["船位预留编号"] = own_active.get("code", "")
        return own_active, f"{code} 此前已预留 {slot_code}（{own_active.get('code')}），船位仍然保留"

    holder_schedule: dict[str, Any] | None = None
    holder_reservation: dict[str, Any] | None = None
    for other in rows:
        for item in other.get("reservations") or []:
            if (
                item.get("slot_code") == slot_code
                and item.get("date") == date_str
                and item.get("status") == RESERVED
            ):
                holder_schedule, holder_reservation = other, item
                break
        if holder_reservation is not None:
            break

    if holder_reservation is not None and holder_schedule is not None and holder_schedule.get("id") != schedule.get("id"):
        waiters = [
            item
            for other in rows
            for item in other.get("reservations") or []
            if item.get("slot_code") == slot_code
            and item.get("date") == date_str
            and item.get("status") == WAITING
        ]
        reservation = {
            "id": _new_nested_id(schedule["reservations"]),
            "code": f"CW-{code}-W{len(waiters) + 1:02d}",
            "slot_code": slot_code,
            "date": date_str,
            "schedule_id": schedule.get("id"),
            "schedule_code": code,
            "team": team or str(schedule.get("船员班组") or ""),
            "status": WAITING,
            "queue_position": len(waiters) + 1,
            "holder_code": str(holder_schedule.get("登记编号") or holder_schedule.get("id")),
            "created_at": now_text(),
            "note": f"同一船位 {slot_code} 已被 {holder_schedule.get('登记编号')} 预留，申请班排队等待",
        }
        schedule["reservations"].append(reservation)
        schedule["船位编号"] = slot_code
        schedule["船位状态"] = f"等待船位（{reservation['holder_code']} 已预留）"
        schedule["船位预留编号"] = reservation["code"]
        message = (
            f"{slot_code} 已由 {reservation['holder_code']} 班预留；{code} 的申请登记为"
            f"排队等待（第 {reservation['queue_position']} 位）。"
            f"核对结论：{reservation['holder_code']} 可继续准备，{code} 等待船位释放。"
        )
        return reservation, message

    reservation = {
        "id": _new_nested_id(schedule["reservations"]),
        "code": f"CW-{code}-01",
        "slot_code": slot_code,
        "date": date_str,
        "schedule_id": schedule.get("id"),
        "schedule_code": code,
        "team": team or str(schedule.get("船员班组") or ""),
        "status": RESERVED,
        "queue_position": 0,
        "holder_code": code,
        "created_at": now_text(),
        "note": "船位已保留，可开展出航前准备；天气核验结论决定能否出航",
    }
    schedule["reservations"].append(reservation)
    schedule["船位编号"] = slot_code
    schedule["船位状态"] = f"已保留 {slot_code}"
    schedule["船位预留编号"] = reservation["code"]
    return reservation, f"{code} 已成功预留 {slot_code}（{reservation['code']}）：船位已保留，可继续准备；是否出航仍以天气核验为准"


def release_reservation(rows: list[dict[str, Any]], reservation_id: int) -> tuple[bool, str]:
    target_schedule = None
    target = None
    for schedule in rows:
        for item in schedule.get("reservations") or []:
            if int(item.get("id") or 0) == int(reservation_id):
                target_schedule, target = schedule, item
                break
        if target is not None:
            break
    if target is None:
        return False, f"船位预留 {reservation_id} 不存在"
    if target.get("status") == RELEASED:
        return True, f"预留 {target.get('code')} 已是释放状态"

    was_holder = target.get("status") == RESERVED
    slot_code = target["slot_code"]
    date_str = target["date"]
    target["status"] = RELEASED
    target["released_at"] = now_text()
    if target_schedule.get("船位预留编号") == target.get("code"):
        target_schedule["船位状态"] = "未预留"
        target_schedule["船位预留编号"] = ""

    promoted: dict[str, Any] | None = None
    if was_holder:
        waiters = [
            (other, item)
            for other in rows
            for item in other.get("reservations") or []
            if item.get("slot_code") == slot_code
            and item.get("date") == date_str
            and item.get("status") == WAITING
        ]
        waiters.sort(key=lambda pair: (int(pair[1].get("queue_position") or 99), int(pair[1].get("id") or 0)))
        if waiters:
            holder_schedule, waiter = waiters[0]
            waiter["status"] = RESERVED
            waiter["queue_position"] = 0
            waiter["holder_code"] = str(holder_schedule.get("登记编号") or holder_schedule.get("id"))
            waiter["promoted_at"] = now_text()
            holder_schedule["船位状态"] = f"已保留 {slot_code}"
            holder_schedule["船位预留编号"] = waiter["code"]
            promoted = waiter
            for other, item in waiters[1:]:
                item["queue_position"] = max(1, int(item.get("queue_position") or 1) - 1)

    if promoted is not None:
        return True, f"预留 {target.get('code')} 已释放；{promoted.get('schedule_code')} 递补获得 {slot_code}"
    return True, f"预留 {target.get('code')} 已释放，{slot_code} 当前空闲"


def build_slot_board(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    board: dict[tuple[str, str], dict[str, Any]] = {}

    def ensure(slot_code: str, date_str: str) -> dict[str, Any]:
        key = (slot_code, date_str)
        if key not in board:
            board[key] = {"slot_code": slot_code, "date": date_str, "holder": None, "waiters": [], "reservations": []}
        return board[key]

    for schedule in rows:
        date_str = schedule_date(schedule)
        seeded_slot = str(schedule.get("船位编号") or "").strip()
        if seeded_slot:
            ensure(seeded_slot, date_str)
        for item in schedule.get("reservations") or []:
            slot = str(item.get("slot_code") or "").strip()
            if not slot:
                continue
            entry = ensure(slot, str(item.get("date") or date_str))
            entry["reservations"].append(
                {
                    "id": item.get("id"),
                    "code": item.get("code"),
                    "schedule_code": item.get("schedule_code"),
                    "team": item.get("team"),
                    "status": item.get("status"),
                    "queue_position": item.get("queue_position", 0),
                    "created_at": item.get("created_at"),
                }
            )
            if item.get("status") == RESERVED:
                entry["holder"] = {
                    "reservation_id": item.get("id"),
                    "code": item.get("code"),
                    "schedule_code": item.get("schedule_code"),
                    "team": item.get("team"),
                    "created_at": item.get("created_at"),
                }
            elif item.get("status") == WAITING:
                entry["waiters"].append(
                    {
                        "reservation_id": item.get("id"),
                        "code": item.get("code"),
                        "schedule_code": item.get("schedule_code"),
                        "team": item.get("team"),
                        "queue_position": item.get("queue_position"),
                        "created_at": item.get("created_at"),
                    }
                )
    for entry in board.values():
        entry["waiters"].sort(key=lambda w: (int(w.get("queue_position") or 99), int(w.get("reservation_id") or 0)))
    return sorted(board.values(), key=lambda item: (item["date"], item["slot_code"]))


class DepartureEngine:
    """对外事务编排：写 schedule 聚合，读 weather 快照。"""

    # ---- 只读组装 ----
    def console_state(self) -> dict[str, Any]:
        schedules = store.rows("schedule")
        weather = store.rows("weather")
        return {
            "schedules": schedules,
            "weather": weather,
            "slots": build_slot_board(schedules),
            "generated_at": now_text(),
        }

    def schedule_bundle(self, schedule_id: int) -> dict[str, Any] | None:
        schedule = store.find("schedule", schedule_id)
        if schedule is None:
            return None
        return {
            "schedule": schedule,
            "checks": schedule.get("checks") or [],
            "receipts": schedule.get("receipts") or [],
            "reservations": schedule.get("reservations") or [],
            "weather": store.rows("weather"),
            "slots": build_slot_board(store.rows("schedule")),
        }

    def latest_check_of(self, schedule_id: int) -> dict[str, Any] | None:
        schedule = store.find("schedule", schedule_id)
        return latest_check(schedule) if schedule else None

    # ---- 判定落库 ----
    def reevaluate(self, schedule_ids: list[int] | None = None, trigger: str = "放行范围变更后重新判定") -> list[dict[str, Any]]:
        with store.edit("schedule"):
            rows = store.rows("schedule")
            weather_rows = store.rows("weather")
            targets = [
                row
                for row in rows
                if (schedule_ids is None or int(row.get("id") or 0) in schedule_ids)
                and row.get("出航状态") != "已出航"
            ]
            results = []
            for schedule in targets:
                # 只对已经填过门槛或显式要求重判的排期生成核验记录
                if parse_visibility(schedule.get("能见度门槛")) is None and schedule_ids is None:
                    continue
                results.append(evaluate_entry(rows, schedule, trigger))
            return results

    def reevaluate_affected_by_weather(self, weather_row: dict[str, Any]) -> list[dict[str, Any]]:
        """气象记录确认后，重判所有被该记录覆盖的未出航排期。"""
        date_str = str(weather_row.get("记录日期") or "").strip()[:10]
        with store.edit("schedule"):
            rows = store.rows("schedule")
            weather_rows = store.rows("weather")
            affected = []
            for schedule in rows:
                if schedule.get("出航状态") == "已出航":
                    continue
                dep = parse_clock(schedule.get("出航时刻"))
                if record_covers(weather_row, schedule_date(schedule), dep) and applies_to_schedule(weather_row, schedule):
                    affected.append(schedule)
            results = []
            for schedule in affected:
                trigger = f"气象记录 {weather_row.get('登记编号') or weather_row.get('id')} 确认，联动重新判定"
                results.append(evaluate_entry(rows, schedule, trigger))
            return results

    # ---- 船位 ----
    def reserve(self, schedule_id: int, slot_code: str, team: str | None = None) -> tuple[dict[str, Any] | None, str]:
        with store.edit("schedule"):
            rows = store.rows("schedule")
            schedule = next((row for row in rows if row.get("id") == schedule_id), None)
            if schedule is None:
                return None, f"巡检排期 {schedule_id} 不存在"
            reservation, message = apply_reservation(rows, schedule, slot_code, team)
            return reservation, message

    def release(self, reservation_id: int) -> tuple[bool, str]:
        with store.edit("schedule"):
            rows = store.rows("schedule")
            return release_reservation(rows, reservation_id)

    # ---- 气象更正编排（路由层只做参数解析，业务流程在这里） ----
    def _register_correction(
        self,
        schedule: dict[str, Any],
        visibility: Any,
        note: str | None,
        observed_at: str | None,
        window_start: str | None,
        window_end: str | None,
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """登记一条「更正」气象记录并提交到待确认（查证中），不触发核验。"""
        from app.services import service_for

        meters = parse_visibility(visibility)
        if meters is None:
            return None, ["能见度读数无法识别，请填写如 600、600米 或 1.2千米"]
        code = str(schedule.get("登记编号") or schedule.get("id"))
        weather_service = service_for("weather")
        existing = [
            row
            for row in store.rows("weather")
            if str(row.get("适用排期") or "") == code and str(row.get("记录类型") or "") == "更正"
        ]
        seq = len(existing) + 1
        weather_code = f"WEAT-{code}-C{seq:02d}"
        dep_clock = str(schedule.get("出航时刻") or "06:30")
        default_start, default_end = default_window(dep_clock)
        values = {
            "记录日期": schedule_date(schedule),
            "风速风向": "现场实测（气象更正）",
            "浪高等级": "2级（现场观测）",
            "能见度": f"{meters}米",
            "登记编号": weather_code,
            "负责人": str(schedule.get("负责人") or "值班员"),
            "附注": note or f"{code} 出航天气更正：能见度更正为 {meters} 米",
            "观测时刻": observed_at or dep_clock,
            "覆盖起": window_start or default_start,
            "覆盖止": window_end or default_end,
            "适用排期": code,
            "记录类型": "更正",
            "更正序号": seq,
        }
        weather, missing = weather_service.create_entry(values)
        if missing:
            return None, missing
        weather_service.run_action(int(weather["id"]), "提交确认")
        return store.find("weather", int(weather["id"])), []

    def create_correction(
        self,
        schedule_id: int,
        visibility: Any,
        note: str | None = None,
        confirm: bool = False,
        observed_at: str | None = None,
        window_start: str | None = None,
        window_end: str | None = None,
    ) -> dict[str, Any]:
        schedule = store.find("schedule", schedule_id)
        if schedule is None:
            return {"ok": False, "message": f"巡检排期 {schedule_id} 不存在"}
        weather, missing = self._register_correction(
            schedule, visibility, note, observed_at, window_start, window_end
        )
        if weather is None:
            return {"ok": False, "message": f"气象更正登记失败：{'、'.join(missing)}"}
        meters = parse_visibility(visibility)
        if confirm:
            from app.services import service_for

            service_for("weather").run_action(int(weather["id"]), "确认气象")
            status_text = "已确认"
        else:
            self.reevaluate(
                [schedule_id],
                trigger=f"气象更正 {weather.get('登记编号')}（{meters}米）提交，等待查证确认",
            )
            status_text = "待确认（查证中）"
        check = self.latest_check_of(schedule_id)
        return {
            "ok": True,
            "message": f"气象更正 {weather.get('登记编号')} 已提交（{status_text}），读数 {meters} 米；核验结论：{check['verdict'] if check else '未生成'}",
            "weather": weather,
            "check": check,
        }

    def confirm_schedule_with_correction(
        self,
        schedule_id: int,
        visibility: Any,
        note: str | None = None,
        observed_at: str | None = None,
        window_start: str | None = None,
        window_end: str | None = None,
    ) -> dict[str, Any]:
        """气象更正与排期确认同时提交：更正先入待确认，再确认排期并联动判定一次。"""
        schedule = store.find("schedule", schedule_id)
        if schedule is None:
            return {"ok": False, "message": f"巡检排期 {schedule_id} 不存在"}
        weather, missing = self._register_correction(
            schedule, visibility, note or "与排期确认同时提交的现场更正",
            observed_at, window_start, window_end,
        )
        if weather is None:
            return {"ok": False, "message": f"气象更正登记失败：{'、'.join(missing)}"}
        meters = parse_visibility(visibility)
        from app.services import service_for

        schedule_service = service_for("schedule")
        entry, message = schedule_service.run_action(
            schedule_id,
            "确认排期",
            {
                "correction_weather_code": weather.get("登记编号"),
                "check_trigger": f"气象更正 {weather.get('登记编号')}（{meters}米）与排期确认同时提交，联动核验",
            },
        )
        check = self.latest_check_of(schedule_id)
        return {
            "ok": entry is not None,
            "message": f"气象更正 {weather.get('登记编号')}（{meters}米，查证中）与排期确认已同时提交；{message}；核验结论：{check['verdict'] if check else ''}",
            "weather": weather,
            "schedule": entry,
            "check": check,
        }


engine = DepartureEngine()
