import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from . import db
from .config import settings
from .graphs import inspector, ops_employee, rnd_pipeline

_last_shift_key = None
_last_inspector_key = None


async def auto_loop():
    """自动调度：运营 AI 员工 08/14/20 三班，巡检 AI 白天每 2 小时一次"""
    global _last_shift_key, _last_inspector_key
    while True:
        try:
            now = datetime.now()
            for hour, code in ((8, "MORNING"), (14, "AFTERNOON"), (20, "EVENING")):
                key = f"{now.date()}-{code}"
                if now.hour == hour and now.minute < 5 and _last_shift_key != key:
                    _last_shift_key = key
                    await asyncio.to_thread(ops_employee.run_ops, code)
            if 10 <= now.hour <= 18 and now.hour % 2 == 0 and now.minute < 5:
                key = f"{now.date()}-{now.hour}"
                if _last_inspector_key != key:
                    _last_inspector_key = key
                    await asyncio.to_thread(inspector.run_inspector)
        except Exception as exc:  # pragma: no cover
            print("auto schedule error:", exc)
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    task = asyncio.create_task(auto_loop()) if settings.auto_schedule else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Aishop AI Service", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _parse(row: Dict[str, Any]) -> Dict[str, Any]:
    return row


@app.get("/api/ai/health")
def health():
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "mockMode": settings.ai_mock,
            "javaApiBase": settings.java_api_base,
            "autoSchedule": settings.auto_schedule,
            "dailyBudget": settings.daily_budget,
            "todaySpend": db.get_today_spend(),
            "models": {
                "plan": settings.model_plan,
                "code": settings.model_code,
                "ops": settings.model_ops,
                "text": settings.model_text,
            },
        },
    }


@app.post("/api/ai/ops/run")
def ops_run(body: Dict[str, Any] | None = None):
    try:
        code = (body or {}).get("shiftCode")
        return {"code": 0, "message": "ok", "data": ops_employee.run_ops(code)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/ai/ops/shifts")
def ops_shifts():
    rows = db.query_all("SELECT * FROM ai_shift_run ORDER BY id DESC LIMIT 50")
    return {"code": 0, "message": "ok", "data": rows}


@app.get("/api/ai/ops/work-logs")
def ops_work_logs(shiftRunId: int | None = None):
    if shiftRunId:
        rows = db.query_all("SELECT * FROM ai_ops_work_log WHERE shift_run_id = ? ORDER BY id DESC", (shiftRunId,))
    else:
        rows = db.query_all("SELECT * FROM ai_ops_work_log ORDER BY id DESC LIMIT 100")
    return {"code": 0, "message": "ok", "data": rows}


@app.post("/api/ai/inspector/run")
def inspector_run():
    try:
        return {"code": 0, "message": "ok", "data": inspector.run_inspector()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/ai/inspector/runs")
def inspector_runs():
    rows = db.query_all("SELECT * FROM ai_inspector_run ORDER BY id DESC LIMIT 50")
    return {"code": 0, "message": "ok", "data": rows}


@app.post("/api/ai/rnd/tickets")
def rnd_create(body: Dict[str, Any]):
    req = (body or {}).get("requirement")
    if not req:
        raise HTTPException(status_code=400, detail="requirement 不能为空")
    try:
        ticket = rnd_pipeline.start_ticket((body or {}).get("title") or req[:30], req, "HUMAN")
        return {"code": 0, "message": "ok", "data": ticket}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/ai/rnd/tickets")
def rnd_list():
    return {"code": 0, "message": "ok", "data": rnd_pipeline.list_tickets()}


@app.get("/api/ai/rnd/tickets/{ticket_no}")
def rnd_detail(ticket_no: str):
    try:
        return {"code": 0, "message": "ok", "data": rnd_pipeline.get_ticket(ticket_no)}
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/ai/rnd/tickets/{ticket_no}/approve")
def rnd_approve(ticket_no: str, body: Dict[str, Any] | None = None):
    body = body or {}
    try:
        ticket = rnd_pipeline.approve_ticket(
            ticket_no,
            bool(body.get("approved", True)),
            body.get("approvedBy") or "管理员",
            body.get("note") or "",
        )
        return {"code": 0, "message": "ok", "data": ticket}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/ai/releases")
def releases():
    return {"code": 0, "message": "ok", "data": rnd_pipeline.list_releases()}
