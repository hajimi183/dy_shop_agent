"""运营 AI 员工：一天三班，每班一次全新开工，先看上一班班次日志，再看数据定本班计划，用工具执行并留工作记录。"""

from datetime import datetime
from typing import Any, Dict, List, TypedDict

from langgraph.graph import END, StateGraph

from .. import db
from ..config import settings
from ..java_client import api_get, api_post
from ..llm import COST_PER_CALL, gateway

SHIFT_LABELS = {"MORNING": "早班", "AFTERNOON": "午班", "EVENING": "晚班"}


class OpsState(TypedDict, total=False):
    shift_code: str
    shift_date: str
    shift_run_id: int
    previous_log: str
    kpi: Dict[str, Any]
    plan_text: str
    actions: List[Dict[str, Any]]
    work_logs: List[Dict[str, Any]]
    blocked: List[str]
    summary: str
    error: str


def current_shift_code() -> str:
    hour = datetime.now().hour
    if 5 <= hour < 13:
        return "MORNING"
    if 13 <= hour < 18:
        return "AFTERNOON"
    return "EVENING"


def load_shift_log(state: OpsState) -> OpsState:
    now = datetime.now()
    prev = db.query_one("SELECT id, shift_code, shift_date, summary, finished_at FROM ai_shift_run ORDER BY id DESC LIMIT 1")
    previous_log = "无历史班次日志（首次开班）"
    if prev:
        previous_log = (
            f"上一班次 [{prev['shift_date']} {SHIFT_LABELS.get(prev['shift_code'], prev['shift_code'])}] "
            f"总结：{prev['summary'] or '无'}"
        )
    run_id = db.execute(
        "INSERT INTO ai_shift_run (shift_code, shift_date, status, started_at) VALUES (?,?,?,?)",
        (state.get("shift_code") or current_shift_code(), now.date().isoformat(), "RUNNING", now.isoformat(timespec="seconds")),
    )
    return {"shift_date": now.date().isoformat(), "previous_log": previous_log, "shift_run_id": run_id}


def observe(state: OpsState) -> OpsState:
    try:
        overview = api_get("/api/dashboard/overview") or {}
        shops = api_get("/api/shops") or []
        styles = api_get("/api/styles", params={"status": "CONTENT_READY", "size": 10}) or {}
        listings = api_get("/api/listings", params={"status": "READY_ON_SALE", "size": 10}) or {}
        on_sale_styles = api_get("/api/styles", params={"status": "ON_SALE", "size": 5}) or {}
        whitelist = [s for s in shops if s.get("enabled") and s.get("aiWhitelisted")]
        kpi = {
            "totalTasks": overview.get("totalTasks"),
            "completionRate": overview.get("completionRate"),
            "stylesContentReady": overview.get("stylesContentReady"),
            "listingsReady": overview.get("listingsReady"),
            "listingsTotal": overview.get("listingsTotal"),
            "readyStyles": styles.get("items") or [],
            "readyListings": listings.get("items") or [],
            "onSaleStyles": on_sale_styles.get("items") or [],
            "whitelistedShops": whitelist,
            "todaySpend": db.get_today_spend(),
            "dailyBudget": settings.daily_budget,
        }
        return {"kpi": kpi}
    except Exception as exc:
        return {"kpi": {}, "error": f"读取经营数据失败：{exc}", "blocked": [f"读取经营数据失败：{exc}"]}


def plan(state: OpsState) -> OpsState:
    if state.get("error"):
        return {"plan_text": "因数据读取失败，本班次不执行写操作，仅记录卡点并通知人工。"}
    kpi = state.get("kpi") or {}
    prompt = (
        f"上一班次日志：{state.get('previous_log')}\n"
        f"今日数据：任务总数 {kpi.get('totalTasks')}，完成率 {kpi.get('completionRate')}%，"
        f"待上架款式 {len(kpi.get('readyStyles') or [])} 个，可开售上架单 {len(kpi.get('readyListings') or [])} 个，"
        f"白名单店铺 {len(kpi.get('whitelistedShops') or [])} 个，今日已花费 ¥{kpi.get('todaySpend')}/¥{kpi.get('dailyBudget')}。"
        "请给出本班次工作计划。"
    )
    text = gateway.complete("ops", "你是电商运营 AI 员工，负责选款、上架、开售、种草内容等运营执行工作。", prompt)
    db.add_spend(COST_PER_CALL)
    return {"plan_text": text}


def _log_action(action: str, target_type: str, target_id: Any, detail: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "action": action,
        "target_type": target_type,
        "target_id": str(target_id),
        "detail": detail,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def act(state: OpsState) -> OpsState:
    actions: List[Dict[str, Any]] = []
    blocked: List[str] = list(state.get("blocked") or [])
    kpi = state.get("kpi") or {}
    if state.get("error"):
        return {"actions": actions, "work_logs": actions, "blocked": blocked}

    whitelist = kpi.get("whitelistedShops") or []
    ready_styles = kpi.get("readyStyles") or []
    ready_listings = kpi.get("readyListings") or []
    spend = 0.0

    def budget_ok() -> bool:
        return db.get_today_spend() + spend < settings.daily_budget

    if not whitelist:
        blocked.append("没有可操作的店铺白名单，本班次跳过写操作")
        return {"actions": actions, "work_logs": actions, "blocked": blocked}

    # 1) 为待上架款式创建上架单（仅白名单店铺）
    for idx, style in enumerate(ready_styles[:2]):
        if not budget_ok():
            blocked.append("触发每日 AI 花费熔断线，停止继续创建上架单")
            break
        shop = whitelist[(style.get("id") or idx) % len(whitelist)]
        try:
            listing = api_post("/api/listings", {
                "shopId": shop["id"],
                "styleId": style["id"],
                "createdBy": "AI_EMPLOYEE",
            })
            spend += COST_PER_CALL
            actions.append(_log_action(
                "CREATE_LISTING", "STYLE", style.get("id"),
                {"styleName": style.get("name"), "shop": shop.get("name"),
                 "listingNo": listing.get("listingNo"), "price": listing.get("price")},
            ))
        except Exception as exc:
            blocked.append(f"款式[{style.get('name')}]创建上架单失败：{exc}")

    # 2) 对合价通过的商品执行开售
    for listing in ready_listings[:3]:
        if not budget_ok():
            blocked.append("触发每日 AI 花费熔断线，停止继续开售")
            break
        try:
            api_post(f"/api/listings/{listing['id']}/on-sale", {"operator": "AI员工"})
            spend += COST_PER_CALL
            actions.append(_log_action(
                "LISTING_ON_SALE", "LISTING", listing.get("id"),
                {"listingNo": listing.get("listingNo"), "styleName": listing.get("styleName"),
                 "shopName": listing.get("shopName"), "price": listing.get("price")},
            ))
        except Exception as exc:
            blocked.append(f"上架单[{listing.get('listingNo')}]开售失败：{exc}")

    # 3) 选款创建种草内容
    on_sale_styles = kpi.get("onSaleStyles") or ready_styles
    if on_sale_styles and budget_ok():
        style = on_sale_styles[0]
        shop = whitelist[(style.get("id") or 0) % len(whitelist)]
        try:
            content = api_post("/api/contents", {
                "shopId": shop["id"],
                "styleId": style["id"],
                "contentType": "SEEDING",
                "brief": "AI员工选款：突出显瘦、百搭、面料舒适卖点，适合通勤与约会场景",
                "createdBy": "AI_EMPLOYEE",
            })
            spend += COST_PER_CALL
            actions.append(_log_action(
                "CREATE_CONTENT", "STYLE", style.get("id"),
                {"styleName": style.get("name"), "shop": shop.get("name"),
                 "contentNo": content.get("contentNo"), "contentType": "SEEDING"},
            ))
        except Exception as exc:
            blocked.append(f"款式[{style.get('name')}]创建种草内容失败：{exc}")

    if not actions:
        actions.append(_log_action("DATA_CHECK", "DASHBOARD", "overview",
                                   {"note": "本班次无待处理上架/开售事项，已完成数据巡检"}))
    if spend > 0:
        db.add_spend(spend)
    return {"actions": actions, "work_logs": actions, "blocked": blocked}


def write_shift_log(state: OpsState) -> OpsState:
    actions = state.get("work_logs") or []
    blocked = state.get("blocked") or []
    try:
        summary = gateway.complete(
            "text", "你是运营 AI 员工的班次记录员。",
            f"班次 {state.get('shift_date')} {SHIFT_LABELS.get(state.get('shift_code'), state.get('shift_code'))}："
            f"执行操作 {len(actions)} 项，卡点 {len(blocked)} 项。操作：{[a['action'] + ':' + a['target_id'] for a in actions]}。"
            f"请写一段简明的班次交接日志。",
        )
    except Exception as exc:
        summary = f"班次执行 {len(actions)} 项操作，卡点 {len(blocked)} 项（总结生成失败：{exc}）"
    run_id = state.get("shift_run_id")
    for action in actions:
        db.execute(
            "INSERT INTO ai_ops_work_log (shift_run_id, action, target_type, target_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (run_id, action["action"], action["target_type"], action["target_id"], str(action.get("detail")), action["created_at"]),
        )
    if blocked:
        try:
            api_post("/api/human-tasks/manual", {
                "taskType": "AI_OPS_BLOCKED",
                "title": "运营 AI 员工班次卡点通知",
                "description": "；".join(blocked)[:1500],
                "assigneeRole": "OPERATOR",
                "cardType": "NOTICE",
                "context": {"shiftRunId": run_id, "blocked": blocked, "actions": len(actions)},
            })
        except Exception:
            pass
    db.execute(
        "UPDATE ai_shift_run SET status = ?, summary = ?, kpi_json = ?, finished_at = ? WHERE id = ?",
        ("SUCCESS", summary, str({k: v for k, v in (state.get("kpi") or {}).items()
                                  if k not in ("readyStyles", "readyListings", "onSaleStyles", "whitelistedShops")}),
         datetime.now().isoformat(timespec="seconds"), run_id),
    )
    return {"summary": summary}


def build_graph():
    builder = StateGraph(OpsState)
    builder.add_node("load_shift_log", load_shift_log)
    builder.add_node("observe", observe)
    builder.add_node("plan", plan)
    builder.add_node("act", act)
    builder.add_node("write_shift_log", write_shift_log)
    builder.set_entry_point("load_shift_log")
    builder.add_edge("load_shift_log", "observe")
    builder.add_edge("observe", "plan")
    builder.add_edge("plan", "act")
    builder.add_edge("act", "write_shift_log")
    builder.add_edge("write_shift_log", END)
    return builder.compile()


graph = build_graph()


def run_ops(shift_code: str | None = None) -> Dict[str, Any]:
    code = shift_code or current_shift_code()
    result = graph.invoke({"shift_code": code})
    return {
        "shiftRunId": result.get("shift_run_id"),
        "shiftCode": code,
        "shiftLabel": SHIFT_LABELS.get(code, code),
        "shiftDate": result.get("shift_date"),
        "previousLog": result.get("previous_log"),
        "plan": result.get("plan_text"),
        "actions": result.get("actions") or [],
        "blocked": result.get("blocked") or [],
        "summary": result.get("summary"),
    }
