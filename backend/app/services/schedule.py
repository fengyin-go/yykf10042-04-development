"""巡检排期领域服务：字段、状态和动作来自业务配置，出航天气核验在本服务内联动。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.departure import (
    apply_reservation,
    evaluate_entry,
    engine,
    parse_visibility,
    release_reservation,
)
from app.store import store


class ScheduleService(BaseModuleService):
    MODULE = "schedule"
    ENTITY = "巡检排期"
    OPERATION_TERM = "确认排期"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "计划日期",
        "出航时刻",
        "巡检路线",
        "船员班组",
        "预计耗时",
        "登记编号",
        "负责人",
        "船位编号",
        "能见度门槛",
        "核验结论",
        "核验读数",
        "上一次核验读数",
        "核验依据",
        "回执编号",
        "回执状态",
        "船位状态",
        "出航状态",
        "最新核验时间",
        "待办提示",
        "附注",
    ]
    REQUIRED_FIELDS = ["计划日期", "巡检路线", "船员班组"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认排期": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # 出航天气核验场景扩展动作（经统一动作接口分派，参数放在 payload.params）。
    CHECK_ACTIONS = {"出航天气核验", "重新核验", "重办核验"}
    THRESHOLD_ACTION = "设置能见度门槛"
    RESERVE_ACTIONS = {"预留船位", "申请船位", "申请同一船位"}
    RELEASE_SLOT_ACTION = "释放船位"
    REGISTER_DEPARTURE_ACTION = "登记出航"

    def _run_action(
        self, entry_id: int, action: str, params: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        params = params or {}
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        rows = store.rows(self.MODULE)

        if action == self.THRESHOLD_ACTION:
            raw_threshold = (
                params.get("threshold")
                or params.get("threshold_m")
                or params.get("visibility_threshold")
                or params.get("能见度门槛")
            )
            meters = parse_visibility(raw_threshold)
            if meters is None:
                return None, "请填入有效的能见度门槛（单位米，例如 800）"
            entry["能见度门槛"] = f"{meters}米"
            check = evaluate_entry(rows, entry, f"值班员填入能见度门槛 {meters} 米并核验")
            return entry, (
                f"已为 {entry.get('登记编号') or entry_id} 填入能见度门槛 {meters} 米，"
                f"出航天气核验结论：{check['verdict']}（读数 {check['reading_m'] if check['reading_m'] is not None else '—'} 米）"
            )

        if action in self.CHECK_ACTIONS:
            trigger = str(params.get("trigger") or "值班员重办出航天气核验")
            check = evaluate_entry(rows, entry, trigger)
            previous = check["previous_reading_m"]
            return entry, (
                f"重办核验完成：{check['verdict']}；本次采用 {check['adopted_weather_code'] or '无已确认记录'}"
                f"（{check['reading_m'] if check['reading_m'] is not None else '—'} 米），"
                f"上一次判断读数 {previous if previous is not None else '—'} 米"
            )

        if action in self.RESERVE_ACTIONS:
            slot = str(params.get("slot_code") or entry.get("船位编号") or "").strip()
            if not slot:
                return None, "请填写要预留或申请的船位编号（例如 泊位-03）"
            _reservation, message = apply_reservation(
                rows, entry, slot, str(params.get("team") or "") or None
            )
            return entry, message

        if action == self.RELEASE_SLOT_ACTION:
            try:
                reservation_id = int(params.get("reservation_id") or 0)
            except (TypeError, ValueError):
                reservation_id = 0
            ok, message = release_reservation(rows, reservation_id)
            return (entry if ok else None), message

        if action == self.REGISTER_DEPARTURE_ACTION:
            entry["出航状态"] = "已出航"
            from app.services.departure import now_text

            entry["实际出航时间"] = params.get("departed_at") or now_text()
            return entry, f"{entry.get('登记编号') or entry_id} 已登记实际出航；放行范围重判不再纳入该班"

        # 标准状态流转（确认排期 / 提交确认 / 撤回记录）
        entry, message = super()._run_action(entry_id, action, params)
        if entry is not None and action == "确认排期":
            # 排期确认与气象核验联动：若已有查证中更正，结论为等待并作废旧回执。
            trigger = str(params.get("check_trigger") or "排期确认时联动出航天气核验")
            check = evaluate_entry(rows, entry, trigger)
            message = f"{message}；出航天气核验同步：{check['verdict']}"
        return entry, message

    def rejudge_all(self, threshold: Any = None) -> list[dict[str, Any]]:
        """放行范围（门槛）变更后，重判所有已设门槛且尚未出航的排期。"""
        if threshold is not None and str(threshold).strip():
            meters = parse_visibility(threshold)
            if meters is None:
                raise ValueError("门槛读数无法识别")
            with store.edit(self.MODULE):
                rows = store.rows(self.MODULE)
                for row in rows:
                    if row.get("出航状态") == "已出航":
                        continue
                    if str(row.get("计划日期") or "").strip():
                        row["能见度门槛"] = f"{meters}米"
        return engine.reevaluate(None, trigger="放行范围变更，重新判定尚未出航的排期")
