"""出航天气核验与船位预留专用接口。

排期页（ScheduleConsole）通过这组接口完成场景化操作；同一批能力也可以经
通用动作接口 ``POST /api/schedule/{id}/actions``（action + params）调用。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.schemas import ActionResult
from app.services import service_for
from app.services.departure import engine
from app.store import store

router = APIRouter(tags=["出航天气核验"])


class ThresholdPayload(BaseModel):
    threshold: Any = None


class RecheckPayload(BaseModel):
    trigger: str | None = None


class CorrectionPayload(BaseModel):
    visibility: Any
    note: str | None = None
    confirm: bool = False
    observed_at: str | None = None
    window_start: str | None = None
    window_end: str | None = None


class ConfirmWithCorrectionPayload(BaseModel):
    visibility: Any
    note: str | None = None
    observed_at: str | None = None
    window_start: str | None = None
    window_end: str | None = None


class ReservationPayload(BaseModel):
    slot_code: str
    team: str | None = None


class ReleasePayload(BaseModel):
    reservation_id: int


class RejudgePayload(BaseModel):
    threshold: Any | None = None


def _latest_check(schedule_id: int) -> dict[str, Any] | None:
    schedule = store.find("schedule", schedule_id)
    checks = (schedule or {}).get("checks") or []
    return checks[-1] if checks else None


@router.get("/api/departure/console")
def departure_console() -> dict[str, Any]:
    """排期工作台一次性读取：排期（含核验历史/回执/预留）、气象、船位板。"""
    return engine.console_state()


@router.get("/api/schedule/{schedule_id}/departure")
def schedule_departure_bundle(schedule_id: int) -> dict[str, Any]:
    bundle = engine.schedule_bundle(schedule_id)
    if bundle is None:
        raise HTTPException(status_code=404, detail=f"巡检排期 {schedule_id} 不存在")
    return bundle


@router.post("/api/schedule/{schedule_id}/threshold", response_model=ActionResult)
def set_threshold(schedule_id: int, payload: ThresholdPayload) -> ActionResult:
    service = service_for("schedule")
    entry, message = service.run_action(
        schedule_id, "设置能见度门槛", {"threshold": payload.threshold}
    )
    return ActionResult(
        ok=entry is not None,
        message=message,
        entry={**(entry or {}), "latest_check": _latest_check(schedule_id)},
    )


@router.post("/api/schedule/{schedule_id}/recheck", response_model=ActionResult)
def recheck(schedule_id: int, payload: RecheckPayload) -> ActionResult:
    service = service_for("schedule")
    entry, message = service.run_action(
        schedule_id, "出航天气核验", {"trigger": payload.trigger or "值班员手动重办核验"}
    )
    return ActionResult(
        ok=entry is not None,
        message=message,
        entry={**(entry or {}), "latest_check": _latest_check(schedule_id)},
    )


@router.post("/api/schedule/{schedule_id}/corrections")
def submit_correction(schedule_id: int, payload: CorrectionPayload) -> dict[str, Any]:
    """登记一条气象更正；``confirm=false`` 时为查证中（待确认），``true`` 时直接确认并判定。"""
    return engine.create_correction(
        schedule_id,
        payload.visibility,
        note=payload.note,
        confirm=payload.confirm,
        observed_at=payload.observed_at,
        window_start=payload.window_start,
        window_end=payload.window_end,
    )


@router.post("/api/schedule/{schedule_id}/confirm-with-correction")
def confirm_schedule_with_correction(
    schedule_id: int, payload: ConfirmWithCorrectionPayload
) -> dict[str, Any]:
    """气象更正与排期确认同时提交：更正保持查证中，排期确认并联动作废旧回执。"""
    return engine.confirm_schedule_with_correction(
        schedule_id,
        payload.visibility,
        note=payload.note,
        observed_at=payload.observed_at,
        window_start=payload.window_start,
        window_end=payload.window_end,
    )


@router.post("/api/schedule/{schedule_id}/reservations", response_model=ActionResult)
def reserve_slot(schedule_id: int, payload: ReservationPayload) -> ActionResult:
    service = service_for("schedule")
    entry, message = service.run_action(
        schedule_id,
        "预留船位",
        {"slot_code": payload.slot_code, "team": payload.team},
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/api/reservations/release", response_model=ActionResult)
def release_reservation(payload: ReleasePayload) -> ActionResult:
    ok, message = engine.release(payload.reservation_id)
    return ActionResult(ok=ok, message=message)


@router.post("/api/departure/rejudge-all", response_model=ActionResult)
def rejudge_all(payload: RejudgePayload) -> ActionResult:
    service = service_for("schedule")
    try:
        checks = service.rejudge_all(payload.threshold)
    except ValueError as exc:
        return ActionResult(ok=False, message=str(exc))
    summary = [
        {
            "schedule_id": item.get("schedule_id"),
            "schedule_code": item.get("schedule_code"),
            "verdict": item.get("verdict"),
            "reading_m": item.get("reading_m"),
            "threshold_m": item.get("threshold_m"),
            "adopted_weather_code": item.get("adopted_weather_code"),
        }
        for item in checks
    ]
    held = [item for item in summary if item["verdict"] == "暂缓出航"]
    return ActionResult(
        ok=True,
        message=f"已重新判定 {len(summary)} 个尚未出航且设置门槛的排期，其中 {len(held)} 个暂缓出航",
        entry={"results": summary},
    )
