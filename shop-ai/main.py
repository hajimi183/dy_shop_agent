import os
import re
from typing import Any, Dict, List, TypedDict

import httpx
from fastapi import FastAPI
from langgraph.graph import StateGraph, START, END

import llm

JAVA_BASE = os.getenv("JAVA_BASE_URL", "http://127.0.0.1:8090").rstrip("/")
client = httpx.Client(base_url=JAVA_BASE, timeout=90)

app = FastAPI(title="shop-ai", description="电商自动化 AI 中台 · AI 员工班次 / 研发流水线 / 巡检（LangGraph）")


def _post(path: str, body: dict) -> dict:
    resp = client.post(path, json=body)
    resp.raise_for_status()
    return resp.json()


def _get(path: str, params: dict = None) -> dict:
    resp = client.get(path, params=params or {})
    resp.raise_for_status()
    return resp.json()


# =====================================================================
# 1. AI 员工班次（LangGraph）
# =====================================================================
class ShiftState(TypedDict, total=False):
    task_id: int
    employee_id: Any
    shift: Dict[str, Any]
    handoff: str
    plan: List[Dict[str, Any]]
    work_log: List[Dict[str, Any]]
    spent: float
    spent_limit: float
    result: str


def _shift_start(state: ShiftState) -> ShiftState:
    body = {"task_id": state["task_id"], "employee_id": state.get("employee_id")}
    shift = _post("/api/internal/ai/employee/start", body)
    return {"shift": shift, "spent": 0.0, "work_log": [], "spent_limit": shift.get("spent_limit", 500)}


def _shift_handoff(state: ShiftState) -> ShiftState:
    s = state["shift"]
    handoff = _get("/api/internal/ai/employee/handoff", {
        "task_id": state["task_id"], "shift_id": s["shift_id"], "shift_no": s["shift_no"],
    })
    return {"handoff": handoff.get("handoff", "")}


def _shift_numbers(state: ShiftState) -> ShiftState:
    data = _get("/api/internal/ai/employee/numbers", {"task_id": state["task_id"]})
    return {"plan": data.get("plan", [])}


def _shift_act(state: ShiftState) -> ShiftState:
    limit = float(state.get("spent_limit", 500))
    spent = float(state.get("spent", 0.0))
    work_log = list(state.get("work_log", []))
    cost_map = {"outfit": 0.2, "images": 2.0, "title": 0.1, "listing": 0.5}
    for item in state.get("plan", []):
        cost = cost_map.get(item.get("action"), 0.1)
        if spent + cost > limit:
            work_log.append({"action": item.get("action"), "status": "熔断",
                             "summary": f"触及花钱熔断线 {limit}，本班停手"})
            break
        spent += cost
        res = _post("/api/internal/ai/employee/tool", {"task_id": state["task_id"], **item})
        work_log.append({
            "action": item.get("action"), "status": res.get("status", "done"),
            "summary": res.get("summary", ""), "result": res.get("result"),
        })
    return {"work_log": work_log, "spent": spent}


def _shift_finish(state: ShiftState) -> ShiftState:
    s = state["shift"]
    res = _post("/api/internal/ai/employee/handoff", {
        "task_id": state["task_id"], "shift_id": s["shift_id"], "shift_no": s["shift_no"],
        "employee_id": s.get("employee_id"), "plan": state.get("plan", []),
        "work_log": state.get("work_log", []), "spent": state.get("spent", 0.0),
    })
    return {"result": res.get("handoff", "")}


def _build_shift_graph():
    g = StateGraph(ShiftState)
    g.add_node("start", _shift_start)
    g.add_node("load_handoff", _shift_handoff)
    g.add_node("read_numbers", _shift_numbers)
    g.add_node("act", _shift_act)
    g.add_node("finish", _shift_finish)
    g.add_edge(START, "start")
    g.add_edge("start", "load_handoff")
    g.add_edge("load_handoff", "read_numbers")
    g.add_edge("read_numbers", "act")
    g.add_edge("act", "finish")
    g.add_edge("finish", END)
    return g.compile()


SHIFT_GRAPH = _build_shift_graph()


# =====================================================================
# 2. 研发 AI 流水线（LangGraph）
# =====================================================================
class DevState(TypedDict, total=False):
    task_id: int
    ticket_id: int
    ticket: Dict[str, Any]
    intake: Dict[str, Any]
    plan: str
    diff: str
    small_change: bool
    test_result: str
    approval: Dict[str, Any]
    status: str


def _dev_intake(state: DevState) -> DevState:
    ticket = _get(f"/api/internal/ai/dev/tickets/{state['ticket_id']}")
    intake = llm.dev_intake(ticket.get("title", ""), ticket.get("description", ""))
    res = _post("/api/internal/ai/dev/intake", {
        "task_id": state["task_id"], "ticket_id": state["ticket_id"], "intake": intake,
    })
    ticket.update(res)
    return {"ticket": ticket, "intake": intake}


def _dev_design(state: DevState) -> DevState:
    plan = llm.dev_design(state.get("ticket", {}))
    _post("/api/internal/ai/dev/design", {
        "task_id": state["task_id"], "ticket_id": state["ticket_id"], "plan": plan,
    })
    return {"plan": plan}


def _dev_execute(state: DevState) -> DevState:
    code = llm.dev_code(state.get("ticket", {}))
    _post("/api/internal/ai/dev/execute", {
        "task_id": state["task_id"], "ticket_id": state["ticket_id"],
        "diff": code["diff"], "small_change": code["small_change"],
    })
    return {"diff": code["diff"], "small_change": code["small_change"]}


def _dev_test(state: DevState) -> DevState:
    result = llm.dev_test(state.get("ticket", {}))
    _post("/api/internal/ai/dev/test", {
        "task_id": state["task_id"], "ticket_id": state["ticket_id"], "test_result": result,
    })
    return {"test_result": result}


def _dev_approval(state: DevState) -> DevState:
    res = _post("/api/internal/ai/dev/approval", {
        "task_id": state["task_id"], "ticket_id": state["ticket_id"],
        "small_change": state.get("small_change", False),
        "diff": state.get("diff", ""), "test_result": state.get("test_result", ""),
    })
    return {"approval": res, "status": res.get("status", "")}


def _build_dev_graph():
    g = StateGraph(DevState)
    g.add_node("intake", _dev_intake)
    g.add_node("design", _dev_design)
    g.add_node("execute", _dev_execute)
    g.add_node("test", _dev_test)
    g.add_node("approval", _dev_approval)
    g.add_edge(START, "intake")
    g.add_edge("intake", "design")
    g.add_edge("design", "execute")
    g.add_edge("execute", "test")
    g.add_edge("test", "approval")
    g.add_edge("approval", END)
    return g.compile()


DEV_GRAPH = _build_dev_graph()


# =====================================================================
# 3. 巡检 AI（LangGraph）
# =====================================================================
class InspectState(TypedDict, total=False):
    task_id: int
    failed: List[Dict[str, Any]]
    threshold: int
    groups: List[Dict[str, Any]]
    actions: List[Dict[str, Any]]
    result: Dict[str, Any]


def _inspect_scan(state: InspectState) -> InspectState:
    data = _get("/api/internal/ai/inspect/failed")
    return {"failed": data.get("tasks", []), "threshold": int(data.get("threshold", 2))}


def _inspect_classify(state: InspectState) -> InspectState:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for t in state.get("failed", []):
        err = t.get("error") or "未知错误"
        key = re.sub(r"\d+", "N", str(err))[:80]
        groups.setdefault(key, []).append(t)
    out = []
    for key, items in groups.items():
        if len(items) < state.get("threshold", 2):
            continue
        cls = llm.classify_error(items[0].get("error") or key)
        out.append({
            "type": "notify_ops" if cls["category"] == "external" else "ticket",
            "error_key": key, "error": items[0].get("error") or key,
            "count": len(items), "task_ids": [i.get("id") for i in items],
            "advice": cls["advice"], "category": cls["category"],
        })
    return {"groups": out}


def _inspect_act(state: InspectState) -> InspectState:
    res = _post("/api/internal/ai/inspect/act", {"task_id": state["task_id"], "actions": state.get("groups", [])})
    return {"actions": res.get("actions", [])}


def _inspect_report(state: InspectState) -> InspectState:
    summary = (f"巡检完成：24h 失败任务 {len(state.get('failed', []))} 个，"
               f"达到阈值并归类 {len(state.get('groups', []))} 类，处置 {len(state.get('actions', []))} 项")
    res = _post("/api/internal/ai/inspect/done", {
        "task_id": state["task_id"], "summary": summary, "actions": state.get("actions", []),
    })
    return {"result": {"summary": summary, "actions": state.get("actions", []), "done": res}}


def _build_inspect_graph():
    g = StateGraph(InspectState)
    g.add_node("scan", _inspect_scan)
    g.add_node("classify", _inspect_classify)
    g.add_node("act", _inspect_act)
    g.add_node("report", _inspect_report)
    g.add_edge(START, "scan")
    g.add_edge("scan", "classify")
    g.add_edge("classify", "act")
    g.add_edge("act", "report")
    g.add_edge("report", END)
    return g.compile()


INSPECT_GRAPH = _build_inspect_graph()


# =====================================================================
# HTTP 入口（由 Java 业务中台调用）
# =====================================================================
@app.get("/ai/health")
def health():
    return {"ok": True, "framework": "langgraph", "java": JAVA_BASE}


@app.post("/ai/employee/shift")
def run_shift(payload: dict):
    state: ShiftState = {"task_id": int(payload["task_id"]), "employee_id": payload.get("employee_id")}
    final = SHIFT_GRAPH.invoke(state)
    return {
        "shift": final.get("shift", {}), "plan": final.get("plan", []),
        "work_log": final.get("work_log", []), "handoff": final.get("result", ""),
        "spent": final.get("spent", 0), "framework": "langgraph",
    }


@app.post("/ai/dev/pipeline")
def run_dev_pipeline(payload: dict):
    state: DevState = {"task_id": int(payload["task_id"]), "ticket_id": int(payload["ticket_id"])}
    final = DEV_GRAPH.invoke(state)
    return {
        "ticket_no": final.get("ticket", {}).get("ticket_no"),
        "status": final.get("status"), "plan": final.get("plan"),
        "diff": final.get("diff"), "small_change": final.get("small_change"),
        "test_result": final.get("test_result"), "approval": final.get("approval", {}),
        "framework": "langgraph",
    }


@app.post("/ai/inspect")
def run_inspect(payload: dict):
    state: InspectState = {"task_id": int(payload["task_id"])}
    final = INSPECT_GRAPH.invoke(state)
    result = final.get("result", {})
    return {"summary": result.get("summary", ""), "actions": result.get("actions", []), "framework": "langgraph"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8001)
