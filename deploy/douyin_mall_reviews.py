# -*- coding: utf-8 -*-
"""
抖音商城 商品差评采集（固定流程，一条命令复用）

用法:
    python douyin_mall_reviews.py 扳手          # 采关键词“扳手”的第 1 个商品前 10 条差评
    python douyin_mall_reviews.py 书本 20       # 采前 20 条差评

流程:
    启动抖音 → 顶部「商城」→ 搜索框输入关键词 → 搜索 → 「销量」排序
    → 点第 1 个商品 → 点「商品评价」→ 点「差评」→ 上滑翻页采集 → 导出 CSV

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


# ---------------- 3. 按销量排序并进第一个商品 ----------------

def open_first_product():
    ns = snap()
    n = first(ns, lambda n: n["text"] == "销量")
    if not n:
        log("没找到“销量”排序项")
    else:
        tap(n, "销量排序", wait=2.6)

    # 搜索结果页的商品卡片不在控件树里，只能按坐标点；点完校验是否进入详情页
    for x, y in ((330, 1500), (330, 1250), (330, 1750)):
        tap_xy(x, y, "第一个商品", wait=3.4)
        ns = snap()
        if has(ns, "商品评价") or has(ns, "加入购物车") or has(ns, "进店"):
            log("已进入商品详情页")
            return ns
        log("没进详情页，换坐标重试")
    return None


# ---------------- 4. 进商品评价 -> 差评 ----------------

def open_neg_reviews():
    ns = snap()
    row = first(ns, lambda n: n["text"] == "商品评价")
    for _ in range(3):
        if row:
            break
        shell("input swipe 630 2200 630 1500 400")
        time.sleep(1.5)
        ns = snap()
        row = first(ns, lambda n: n["text"] == "商品评价")
    if not row:
        log("没找到商品评价入口")
        return False
    tap(row, "商品评价行", wait=2.8)

    ns = snap()
    tab = first(ns, lambda n: n["text"] == "差评")
    if not tab:
        log("评价页没找到差评 tab")
        return False
    tap(tab, "差评tab", wait=2.8)
    return True


# ---------------- 5. 解析差评并翻页采集 ----------------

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
    for rnd in range(1, 16):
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


def save_csv(keyword, need, items):
    out = os.path.join(BASE, "抖音商城_%s_差评_%d条.csv" % (keyword, need))
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["序号", "用户名", "时间", "已购规格", "评价内容", "浏览", "有用"])
        for i, it in enumerate(items, 1):
            w.writerow([i, it["用户"], it["时间"], it["规格"], it["内容"], it["浏览"], it["有用"]])
    return out


def run(keyword, need):
    ns = launch_to_mall()
    if not search_box_candidate(ns):
        log("未确认进入商城页，继续尝试")
    ns = search_keyword(keyword)
    ns = open_first_product()
    if not ns:
        raise RuntimeError("未能进入第 1 个商品详情页")
    if not open_neg_reviews():
        raise RuntimeError("未能进入差评列表")
    items = collect_reviews(need)
    if not items:
        raise RuntimeError("没有采到差评")
    out = save_csv(keyword, need, items)
    log("共采集 %d 条差评:" % len(items))
    for i, it in enumerate(items, 1):
        log("#%02d %s | %s | %s\n     %s" % (i, it["用户"], it["时间"], it["规格"], it["内容"]))
    log("已保存:", out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="抖音商城 商品差评采集")
    ap.add_argument("keyword", help="搜索关键词，如 扳手 / 书本")
    ap.add_argument("count", nargs="?", type=int, default=10, help="采集条数，默认 10")
    args = ap.parse_args()
    code = 0
    try:
        run(args.keyword, args.count)
    except Exception as e:
        log("失败:", e)
        code = 1
    finally:
        shell("ime set " + IME_DEFAULT)
    sys.exit(code)
