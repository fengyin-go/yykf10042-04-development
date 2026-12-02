"""气象记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

气象记录被确认为「已确认」后，联动重判所有被该记录覆盖出航时刻的巡检排期，
使 600 米更正确认后 A07 立即转为暂缓出航。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.departure import engine


class WeatherService(BaseModuleService):
    MODULE = "weather"
    ENTITY = "气象记录"
    OPERATION_TERM = "确认气象"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "记录日期",
        "风速风向",
        "浪高等级",
        "能见度",
        "观测时刻",
        "覆盖起",
        "覆盖止",
        "有效时段",
        "适用排期",
        "记录类型",
        "更正序号",
        "登记编号",
        "负责人",
        "附注",
    ]
    REQUIRED_FIELDS = ["记录日期", "风速风向", "浪高等级"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认气象": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def run_action(
        self, entry_id: int, action: str, params: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action, params)
        # 确认是气象记录进入「可用于核验」集合的唯一入口，确认后立即联动重判。
        if entry is not None and action == "确认气象":
            engine.reevaluate_affected_by_weather(entry)
        return entry, message
