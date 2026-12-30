# -*- coding: utf-8 -*-
"""
抖音商城 多商家商品差评采集（固定流程，一条命令复用）

用法:
    python douyin_mall_reviews.py 扳手
    python douyin_mall_reviews.py 扳手 --shops 3 --per-shop 10
    # 按销量排序，取前 3 个商家/商品，每家采集前 10 条差评

流程:
    启动抖音 → 顶部「商城」→ 搜索框输入关键词 → 搜索 → 「销量」排序
    → 依次打开前 N 个商品/商家 → 读取商家名称和商品标题
    → 点「商品评价」→ 点「差评」→ 上滑翻页采集前 M 条 → 导出 CSV

前置:
    1. 手机开启 USB 调试并连接电脑（adb devices 能看到设备）
    2. 手机已解锁、处于可操作状态
    3. 首次自动输入中文时会临时切到 ADBKeyboard 输入法，脚本结束自动切回搜狗
"""
import argparse
import base64
import csv
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

PKG = "com.ss.android.ugc.aweme"
IME_DEFAULT = "com.sohu.inputmethod.sogou.vivo/.SogouIME"
IME_ADB = "com.android.adbkeyboard/.AdbIME"
BASE = os.environ.get("DOUYIN_REVIEW_OUTPUT_DIR") or os.path.dirname(
    os.path.abspath(__file__)
)
os.makedirs(BASE, exist_ok=True)
TMP = os.path.join(tempfile.gettempdir(), "dyauto")
os.makedirs(TMP, exist_ok=True)

TIME_RE = re.compile(r"^(刚刚|\d+(秒|分钟|小时|天|周|个月|月|年)前|\d{2,4}[-/.年]\d{1,2}[-/.月]\d{0,2}.*)$")
JUNK = {"点踩", "回复", "展开", "收起", "追评", "图/视频", "点赞", "分享", "举报", "评价"}
POPUP_FLAGS = ("弹窗", "领取并使用", "收下后将放入", "恭喜获得", "开心收下", "一键领取")
MAX_SHOPS = 10
MAX_PER_SHOP = 30
MAX_TOTAL_REVIEWS = 100

_SCREEN_SIZE = None


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


def adb(*args, timeout=30):
    try:
        r = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
        return r.stdout.decode("utf-8", "ignore")
    except Exception as e:
        log("adb error:", e)
        return ""


def shell(cmd, timeout=30):
    return adb("shell", cmd, timeout=timeout)


def screen_size():
    """读取手机物理分辨率，失败时按常见的 1080x2400 兜底。"""
    global _SCREEN_SIZE
    if _SCREEN_SIZE:
        return _SCREEN_SIZE
    out = shell("wm size")
    m = re.search(r"(\d+)x(\d+)", out or "")
    if m:
        _SCREEN_SIZE = (int(m.group(1)), int(m.group(2)))
    else:
        _SCREEN_SIZE = (1080, 2400)
    return _SCREEN_SIZE


def dump_xml(retries=6, gap=1.0):
    for _ in range(retries):
        out = shell("uiautomator dump /sdcard/ui.xml")
        if "dumped" in out:
            adb("pull", "/sdcard/ui.xml", os.path.join(TMP, "ui.xml"))
            try:
                return ET.parse(os.path.join(TMP, "ui.xml")).getroot()
            except Exception as e:
                log("xml parse error:", e)
        time.sleep(gap)
    return None


def parse(root):
    ns = []
    if root is None:
        return ns
    for n in root.iter("node"):
        b = re.findall(r"\d+", n.get("bounds", ""))
        if len(b) != 4:
            continue
        x1, y1, x2, y2 = map(int, b)
        ns.append(dict(
            text=(n.get("text") or "").strip(),
            desc=(n.get("content-desc") or "").strip(),
            rid=(n.get("resource-id") or "").split("/")[-1],
            cls=(n.get("class") or "").split(".")[-1],
            click=n.get("clickable") == "true",
            x1=x1, y1=y1, x2=x2, y2=y2,
            cx=(x1 + x2) // 2, cy=(y1 + y2) // 2))
    return ns


def snap(retries=6):
    return parse(dump_xml(retries=retries))


def first(ns, pred):
    for n in ns:
        if pred(n):
            return n
    return None


def has(ns, s):
    return any(s in n["text"] or s in n["desc"] for n in ns)


def node_text(n):
    return (n.get("text") or n.get("desc") or "").strip()


def tap(n, label="", wait=1.4):
    shell("input tap %d %d" % (n["cx"], n["cy"]))
    log("tap %-10s (%d,%d) %r %r" % (label, n["cx"], n["cy"], n["text"][:16], n["desc"][:16]))
    time.sleep(wait)


def tap_xy(x, y, label="", wait=1.4):
    shell("input tap %d %d" % (x, y))
    log("tap %-10s (%d,%d) [坐标]" % (label, x, y))
    time.sleep(wait)


def shot(name):
    shell("screencap -p /sdcard/screen.png")
    adb("pull", "/sdcard/screen.png", os.path.join(TMP, name + ".png"))


# ---------------- 1. 启动抖音并进入商城 ----------------

def launch_to_mall():
    log("启动抖音")
    shell("am force-stop " + PKG)
    time.sleep(1.0)
    shell("monkey -p %s -c android.intent.category.LAUNCHER 1" % PKG)
    time.sleep(5.0)
    ns = snap(retries=8)
    tab = first(ns, lambda n: "商城" in n["text"] or "商城" in n["desc"])
    if tab:
        tap(tab, "商城tab", wait=3.0)
    else:
        tap_xy(850, 205, "商城tab-兜底", wait=3.0)

    # 等商城页就绪，期间处理弹窗（优惠券、活动等）
    for i in range(10):
        ns = snap()
        if first(ns, lambda n: any(k in n["desc"] or k in n["text"] for k in POPUP_FLAGS)):
            log("发现弹窗，按返回关闭")
            shell("input keyevent 4")
            time.sleep(1.6)
            continue
        if search_box_candidate(ns):
            return ns
        time.sleep(1.0)
    # 还没到商城就再点一次
    ns = snap()
    tab = first(ns, lambda n: "商城" in n["text"] or "商城" in n["desc"])
    if tab:
        tap(tab, "商城tab重试", wait=3.0)
    return snap()


def search_box_candidate(ns):
    """商城首页顶部搜索框（占位文字节点）"""
    cand = [n for n in ns if 260 <= n["cy"] <= 460 and n["cx"] < 830
            and (n["text"] or n["desc"]) and "按钮" not in n["desc"]]
    cand.sort(key=lambda n: n["cx"])
    return cand[0] if cand else None


# ---------------- 2. 搜索并输入关键词 ----------------

def search_keyword(keyword):
    ns = snap()
    box = search_box_candidate(ns)
    if box:
        tap(box, "搜索框", wait=2.2)
    else:
        tap_xy(420, 358, "搜索框-兜底", wait=2.2)

    ns = snap()
    if not first(ns, lambda n: n["cls"] == "EditText"):
        log("搜索页未出现输入框，重试点击搜索框")
        box = search_box_candidate(ns)
        if box:
            tap(box, "搜索框重试", wait=2.0)
        ns = snap()

    # 切到 ADBKeyboard 并清空后输入关键词
    shell("ime enable " + IME_ADB)
    shell("ime set " + IME_ADB)
    time.sleep(0.4)
    shell("am broadcast -a ADB_CLEAR_TEXT")
    time.sleep(0.4)
    b64 = base64.b64encode(keyword.encode("utf-8")).decode()
    shell("am broadcast -a ADB_INPUT_B64 --es msg " + b64)
    time.sleep(0.9)
    ns = snap()
    if not first(ns, lambda n: n["text"] == keyword):
        ed = first(ns, lambda n: n["cls"] == "EditText")
        if ed:
            tap(ed, "输入框重试", wait=0.8)
        shell("am broadcast -a ADB_INPUT_B64 --es msg " + b64)
        time.sleep(0.8)
        ns = snap()
    log("关键词已输入:", keyword, "OK" if first(ns, lambda n: n["text"] == keyword) else "未确认")

    btn = first(ns, lambda n: n["text"] == "搜索" and n["cx"] > 700) or first(ns, lambda n: n["text"] == "搜索")
    if btn:
        tap(btn, "搜索按钮", wait=3.0)
    else:
        shell("input keyevent 66")
        time.sleep(3.0)

    # 等排序栏出现
    for _ in range(8):
        ns = snap()
        if first(ns, lambda n: n["text"] == "销量"):
            return ns
        time.sleep(1.0)
    return snap()


# ---------------- 3. 页面判断与商家/商品信息提取 ----------------

UI_EXACT = {
    "综合", "销量", "价格", "筛选", "直播", "达人", "店铺", "商品", "搜索",
    "历史搜索", "取消", "全部", "返回", "客服", "收藏", "分享", "举报",
    "商品评价", "加入购物车", "立即购买", "进店", "进店铺", "进入店铺", "逛店",
    "评价", "详情", "推荐", "规格", "已选", "发货", "运费", "服务", "保障",
    "参数", "图文", "视频", "展开", "收起", "购买", "优惠", "领券", "包邮",
    "赠品", "运费险", "7天无理由", "正品保障", "假一赔四", "极速退款",
    "购物车", "消息", "首页", "朋友", "推荐关注", "我的订单", "直播中",
}
SHOP_SUFFIXES = (
    "旗舰店", "专营店", "专卖店", "官方店", "企业店", "工厂店", "商行",
    "百货", "超市", "工作室", "五金店", "工具店", "贸易", "商贸",
    "车品", "汽配", "家居",
)


def looks_ui(text):
    t = (text or "").strip()
    if not t:
        return True
    if t in UI_EXACT:
        return True
    if any(k in t for k in ("¥", "￥", "已售", "人付款", "人买过", "好评率", "评价(", "条评价")):
        return True
    if t.startswith("已售") or t.endswith("人付款") or t.endswith("元"):
        return True
    return False


def in_product_detail(ns):
    return has(ns, "商品评价") or has(ns, "加入购物车") or has(ns, "进店")


def in_search_results(ns):
    if has(ns, "商品评价") or has(ns, "加入购物车"):
        return False
    return has(ns, "销量") and (has(ns, "综合") or has(ns, "筛选") or has(ns, "直播"))


def extract_shop_name(ns):
    """从商品详情页提取商家名称：优先取「进店」按钮同一行左侧文字，其次按店铺后缀匹配。"""
    texts = [n for n in ns if 2 <= len(node_text(n)) <= 30]
    store_btns = [
        n for n in ns
        if any(k in (n["text"] + n["desc"]) for k in ("进店", "进店铺", "进入店铺", "逛店"))
    ]
    for btn in sorted(store_btns, key=lambda n: -n["y1"]):
        row = []
        for n in texts:
            if n is btn or n["x1"] >= btn["x1"]:
                continue
            t = node_text(n)
            if not t or looks_ui(t) or "进店" in t:
                continue
            if abs(n["cy"] - btn["cy"]) <= 100:
                row.append(n)
        if row:
            row.sort(key=lambda n: abs(btn["x1"] - n["x2"]))
            return node_text(row[0])

    shop_cands = []
    for n in texts:
        t = node_text(n)
        if looks_ui(t):
            continue
        if t in ("进店", "进店铺", "进入店铺", "店铺", "旗舰店", "专营店", "专卖店"):
            continue
        if t.endswith("店") or any(t.endswith(s) for s in SHOP_SUFFIXES):
            if any(k in t for k in ("商品", "评价", "客服", "购物车", "店铺推荐", "进店")):
                continue
            shop_cands.append(n)
    if shop_cands:
        # 店铺名称通常位于页面上半部分，优先取较靠上且较完整的文本
        shop_cands.sort(key=lambda n: (0 if n["y1"] < 1700 else 1, -len(node_text(n))))
        return node_text(shop_cands[0])
    return ""


def extract_product_title(ns, shop_name=""):
    """从商品详情页提取商品标题（页面正文里最长的非 UI 文本）。"""
    w, h = screen_size()
    exclude = (
        "¥", "￥", "已售", "人付款", "人买过", "好评", "评价", "包邮",
        "免运费", "运费", "发货", "服务", "保障", "参数", "规格", "选择",
        "购物车", "客服", "收藏", "分享", "举报", "优惠", "券", "赠",
        "无理由", "正品", "假一赔", "极速", "旗舰店", "专营店", "专卖店",
        "商行", "百货", "超市", "店铺销量", "产地", "型号", "材质",
        "商品类型", "ㆍ", "现在下单", "预计", "送达", "好物立减",
        "狂欢季", "可再享", "专享", "立即购买", "加购", "人正在看",
        "人加购", "高清", "视频", "图集",
    )
    cands = []
    for n in ns:
        t = node_text(n)
        if not (6 <= len(t) <= 90):
            continue
        if t == shop_name or looks_ui(t):
            continue
        if any(k in t for k in exclude):
            continue
        if n["y1"] < 100 or n["y1"] > int(h * 0.88):
            continue
        if n["x2"] - n["x1"] < 60:
            continue
        cands.append((len(t), n))
    if not cands:
        return ""
    cands.sort(key=lambda pair: (-pair[0], pair[1]["y1"]))
    return node_text(cands[0][1])


# ---------------- 4. 搜索结果候选与返回 ----------------

def _point_key(x, y):
    return (round(x / 120), round(y / 120))


def _dedupe_points(points):
    seen = set()
    out = []
    for x, y, label in points:
        key = _point_key(x, y)
        if key in seen:
            continue
        seen.add(key)
        out.append((x, y, label))
    return out


def title_candidates(ns):
    """搜索结果页中可能是商品标题的文本节点，按从上到下、从左到右排序。"""
    w, h = screen_size()
    keywords = (
        "综合", "销量", "价格", "筛选", "直播", "达人", "店铺", "搜索",
        "历史", "取消", "商品", "评价", "运费", "包邮", "已售", "人付款",
        "好评", "粉丝", "关注", "直播中", "进店", "看直播", "全部", "榜单",
    )
    pts = []
    for n in ns:
        t = (n["text"] or "").strip()
        if len(t) < 8:
            continue
        if any(k in t for k in keywords):
            continue
        if any(s in t for s in ("¥", "￥", "折", "元", "人付款")):
            continue
        if n["y1"] < 430 or n["y2"] > h - 90:
            continue
        if n["x2"] - n["x1"] < 40:
            continue
        pts.append((n["cx"], n["cy"], "标题-" + t[:12]))
    pts.sort(key=lambda p: (p[1], p[0]))
    return _dedupe_points(pts[:12])


def grid_candidates():
    """搜索结果卡片不在控件树时的坐标兜底（贴合常见 1080x2400 双列布局）。"""
    w, h = screen_size()
    out = []
    for ratio_y in (0.625, 0.78, 0.88):
        y = int(h * ratio_y)
        for ratio_x in (0.30, 0.72):
            x = int(w * ratio_x)
            out.append((x, y, "网格"))
    return out


def back_to_search_results(max_back=5):
    """从详情/评价层返回搜索结果页，返回页面节点；失败返回 None。"""
    for _ in range(max_back):
        ns = snap(retries=2)
        if in_search_results(ns):
            return ns
        shell("input keyevent 4")
        time.sleep(1.0)
    ns = snap(retries=2)
    return ns if in_search_results(ns) else None


def tap_sales_sort():
    """在搜索结果页点击「销量」排序，保证按销量排名采集。"""
    ns = snap()
    n = first(ns, lambda n: n["text"] == "销量")
    if not n:
        log("没找到“销量”排序项，继续使用当前排序")
        return ns
    tap(n, "销量排序", wait=2.6)
    # 排序后商品列表会刷新，等页面稳定
    for _ in range(4):
        ns = snap(retries=2)
        if in_search_results(ns):
            return ns
        time.sleep(0.8)
    return ns


# ---------------- 5. 进商品评价 -> 差评 ----------------

def _find_neg_tab(ns):
    return first(ns, lambda n: n["text"] == "差评") or first(
        ns, lambda n: n["text"].startswith("差评") and len(n["text"]) <= 10
    )


def open_neg_reviews():
    """从商品详情初始页点「商品评价」进入评价页，再切到「差评」tab。"""
    ns = snap(retries=3)
    if has(ns, "暂无评价"):
        log("该商品暂无评价")
        return False
    tab = _find_neg_tab(ns)
    if tab:
        tap(tab, "差评tab", wait=2.8)
        return True

    row = first(ns, lambda n: n["text"] == "商品评价")
    if not row:
        row = first(ns, lambda n: "商品评价" in n["text"])
    for _ in range(3):
        if row:
            break
        if has(ns, "暂无评价"):
            log("该商品暂无评价")
            return False
        shell("input swipe 630 2250 630 1000 500")
        time.sleep(1.7)
        ns = snap(retries=3)
        row = first(ns, lambda n: n["text"] == "商品评价")
        if not row:
            row = first(ns, lambda n: "商品评价" in n["text"])
    if not row:
        log("没找到商品评价入口")
        return False
    tap(row, "商品评价行", wait=2.8)

    cur = snap(retries=3)
    tab = _find_neg_tab(cur)
    if not tab:
        # 少数页面会先落在评价预览区，需要点一下「评价」页签或轻微上滑露出筛选
        eval_tab = first(cur, lambda n: n["text"] == "评价" and n["click"])
        if eval_tab:
            tap(eval_tab, "评价tab", wait=2.2)
            cur = snap(retries=3)
            tab = _find_neg_tab(cur)
    if not tab:
        shell("input swipe 630 2200 630 1400 400")
        time.sleep(1.3)
        cur = snap(retries=3)
        tab = _find_neg_tab(cur)
    if not tab:
        log("评价页没找到差评 tab")
        return False
    tap(tab, "差评tab", wait=2.8)
    return True


# ---------------- 6. 解析差评并翻页采集 ----------------

def review_layer(ns):
    """评价页是叠在商品详情页之上的第二层窗口，按文档顺序从 商品评价(vu2) 节点截取"""
    for i, n in enumerate(ns):
        if n["rid"] == "vu2" and n["text"] == "商品评价":
            return ns[i:]
    return ns


def extract_items(ns):
    layer = review_layer(ns)
    nodes = [n for n in layer if n["text"] and n["y1"] >= 900]
    nodes.sort(key=lambda n: (n["y1"], n["x1"]))
    items = []
    cur = None
    for n in nodes:
        t = n["text"].strip()
        if not t:
            continue
        if "*" in t and n["click"] and len(t) <= 16:
            if cur:
                items.append(cur)
            cur = {"用户": t, "时间": "", "规格": "", "内容": [], "浏览": "", "有用": ""}
            continue
        if cur is None:
            continue
        if not cur["时间"] and len(t) <= 12 and TIME_RE.match(t):
            cur["时间"] = t
        elif t.startswith("已购"):
            cur["规格"] = t[2:].strip()
        elif t.startswith("浏览"):
            cur["浏览"] = re.sub(r"^浏览\s*", "", t).strip()
        elif t.startswith("有用"):
            m = re.search(r"(\d[\d,\.万]*)$", t)
            cur["有用"] = m.group(1) if m else ""
        elif t in JUNK:
            continue
        else:
            cur["内容"].append(t)
    if cur:
        items.append(cur)
    out = []
    for it in items:
        it["内容"] = " ".join(it["内容"]).replace("\n", " ").strip()
        if it["内容"]:
            out.append(it)
    return out


def collect_reviews(need):
    all_items = []
    seen = set()
    stale = 0
    max_rounds = max(18, need * 2 + 6)
    for rnd in range(1, max_rounds + 1):
        ns = snap()
        got = 0
        for it in extract_items(ns):
            key = (it["用户"], it["时间"], it["内容"][:30])
            if key in seen:
                continue
            seen.add(key)
            all_items.append(it)
            got += 1
        log("第 %d 轮: 新增 %d 条, 累计 %d 条" % (rnd, got, len(all_items)))
        if len(all_items) >= need:
            break
        if got == 0:
            stale += 1
            if stale >= 3:
                log("连续 3 轮没有新评价，提前结束")
                break
        else:
            stale = 0
        shell("input swipe 630 2250 630 800 %d" % random.randint(420, 650))
        time.sleep(random.uniform(1.4, 2.2))
    return all_items[:need]


# ---------------- 7. 依次采集前 N 家商家/商品 ----------------

def collect_top_shops(keyword, shops_limit, per_shop):
    ns = launch_to_mall()
    if not search_box_candidate(ns):
        log("未确认进入商城页，继续尝试")
    ns = search_keyword(keyword)
    for _ in range(4):
        if in_search_results(ns):
            break
        time.sleep(1.0)
        ns = snap()
    if in_search_results(ns):
        ns = tap_sales_sort()
        # 排序刷新后回到结果页顶部，避免坐标偏移
        for _ in range(3):
            shell("input swipe 630 600 630 2200 250")
            time.sleep(0.5)
        ns = snap(retries=3)

    results = []
    used_points = set()
    seen_shops = set()
    encountered_rank = 0
    attempts = 0
    scrolls = 0
    max_attempts = max(16, shops_limit * 10)

    while len(results) < shops_limit and attempts < max_attempts and scrolls <= 8:
        current = snap()
        if not in_search_results(current):
            current = back_to_search_results()
        if not current:
            log("无法回到搜索结果页，提前结束")
            break

        candidates = [
            p for p in title_candidates(current)
            if _point_key(p[0], p[1]) not in used_points
        ]
        if not candidates:
            candidates = [
                p for p in grid_candidates()
                if _point_key(p[0], p[1]) not in used_points
            ]
        if not candidates:
            log("当前屏幕候选商品已试完，向下滚动加载更多")
            w, h = screen_size()
            shell("input swipe 630 %d 630 %d 500" % (int(h * 0.82), int(h * 0.36)))
            time.sleep(2.0)
            scrolls += 1
            used_points.clear()
            continue

        x, y, label = candidates[0]
        used_points.add(_point_key(x, y))
        tap_xy(x, y, label, wait=3.2)
        attempts += 1
        detail = snap()
        if not in_product_detail(detail):
            log("候选点未进入商品详情，返回重试")
            back_to_search_results()
            continue

        # 先记录初始详情页的信息；此时不要下滑，避免破坏「商品评价」入口位置
        product_title = extract_product_title(detail)
        shop_name = extract_shop_name(detail)
        log("进入商品详情：标题=%r 商家=%r" % (product_title[:30], shop_name))

        if not open_neg_reviews():
            log("该商品未进入差评列表，跳过")
            back_to_search_results()
            continue

        items = collect_reviews(per_shop)

        # 评价页关闭后回到商品详情，下滑读取商家名称（评价区上方会展示店铺卡片）
        if not shop_name:
            shell("input keyevent 4")
            time.sleep(1.4)
            cur = snap(retries=2)
            shop_name = extract_shop_name(cur)
            for _ in range(2):
                if shop_name:
                    break
                shell("input swipe 630 2250 630 850 500")
                time.sleep(1.7)
                cur = snap(retries=2)
                shop_name = extract_shop_name(cur)

        if items:
            if shop_name and shop_name in seen_shops:
                log("同一商家已采集，跳过：", shop_name)
                back_to_search_results()
                continue
            encountered_rank += 1
            rank = encountered_rank
            for it in items:
                it["shop_rank"] = rank
                it["shop_name"] = shop_name
                it["product_title"] = product_title
            results.append({
                "rank": rank,
                "shop_name": shop_name or ("未知商家%d" % rank),
                "product_title": product_title or ("商品%d" % rank),
                "reviews": items,
            })
            if shop_name:
                seen_shops.add(shop_name)
            elif product_title:
                seen_shops.add(product_title)
            log(
                "已采集第 %d 家：%s / %s，差评 %d 条"
                % (rank, shop_name or "未知商家", product_title[:24] or "未知商品", len(items))
            )
        else:
            log("该商品未采到差评，跳过：%s" % (shop_name or product_title))

        back_to_search_results()

    return results


# ---------------- 8. 导出 CSV ----------------

def save_csv(keyword, shops_limit, per_shop, shops_data):
    out = os.path.join(
        BASE,
        "抖音商城_%s_前%d家_每家%d条差评.csv" % (keyword, shops_limit, per_shop),
    )
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([
            "商品排名", "商家名称", "商品标题",
            "序号", "用户名", "时间", "已购规格", "评价内容", "浏览", "有用",
        ])
        for shop in shops_data:
            for i, it in enumerate(shop["reviews"], 1):
                w.writerow([
                    shop["rank"], shop["shop_name"], shop["product_title"],
                    i, it["用户"], it["时间"], it["规格"], it["内容"], it["浏览"], it["有用"],
                ])
    return out


def run(keyword, shops_limit, per_shop):
    shops_data = collect_top_shops(keyword, shops_limit, per_shop)
    if not shops_data:
        raise RuntimeError("没有采集到任何商家的差评")
    out = save_csv(keyword, shops_limit, per_shop, shops_data)
    total = sum(len(s["reviews"]) for s in shops_data)
    log("共采集 %d 家商家 / %d 条差评:" % (len(shops_data), total))
    for shop in shops_data:
        log(
            "商家 #%d %s | %s | %d 条"
            % (shop["rank"], shop["shop_name"], shop["product_title"], len(shop["reviews"]))
        )
        for i, it in enumerate(shop["reviews"], 1):
            log("  #%02d %s | %s | %s\n       %s" % (i, it["用户"], it["时间"], it["规格"], it["内容"]))
    log("已保存:", out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="抖音商城 多商家商品差评采集")
    ap.add_argument("keyword", help="搜索关键词，如 扳手 / 书本")
    ap.add_argument("--shops", type=int, default=3, help="按销量排序取前几个商家/商品，默认 3（1~10）")
    ap.add_argument("--per-shop", type=int, default=10, help="每个商家采集前几条差评，默认 10（1~30）")
    args = ap.parse_args()
    if args.shops < 1 or args.shops > MAX_SHOPS:
        ap.error("--shops 必须在 1~%d 之间" % MAX_SHOPS)
    if args.per_shop < 1 or args.per_shop > MAX_PER_SHOP:
        ap.error("--per-shop 必须在 1~%d 之间" % MAX_PER_SHOP)
    if args.shops * args.per_shop > MAX_TOTAL_REVIEWS:
        ap.error("--shops × --per-shop 不能超过 %d 条" % MAX_TOTAL_REVIEWS)
    code = 0
    try:
        run(args.keyword, args.shops, args.per_shop)
    except Exception as e:
        log("失败:", e)
        code = 1
    finally:
        shell("ime set " + IME_DEFAULT)
    sys.exit(code)
