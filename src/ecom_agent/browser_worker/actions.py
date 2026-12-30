import asyncio
import re
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx

from playwright.async_api import (
    Error as PlaywrightError,
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ecom_agent.browser_worker.session import (
    BrowserSession,
    HumanTakeoverRequired,
    LoginRequired,
)
from ecom_agent.browser_worker.settings import WorkerSettings

DELIVERY_MODE_OPTIONS = ("现货", "预售", "现货预售混合")
DELIVERY_TIME_OPTIONS = ("当日发", "次日发", "48小时")
UPDATE_CONFIRM_NAMES = (
    "确认修改",
    "确认发布",
    "仍要发布",
    "继续发布",
    "不修改，继续发布",
    "确定发布",
    "提交",
    "确定",
    "确认",
    "发布",
)
ORDER_TAB_ALL = "全部订单"
ORDER_TAB_UNPAID = "待支付"
ORDER_TAB_PENDING_SHIP = "待发货"
ORDER_TAB_SHIP_24H = "24h需发货及揽收"
ORDER_TAB_OVERDUE = "超时未发货及揽收"
ORDER_TAB_SHIPPED = "已发货"
ORDER_TAB_AFTER_SALE = "售后中"
ORDER_TAB_COMPLETED = "已完成"
ORDER_TAB_CLOSED = "已关闭"
ORDER_STATUS_TABS = (
    ORDER_TAB_ALL,
    ORDER_TAB_UNPAID,
    ORDER_TAB_PENDING_SHIP,
    ORDER_TAB_SHIP_24H,
    ORDER_TAB_OVERDUE,
    ORDER_TAB_SHIPPED,
    ORDER_TAB_AFTER_SALE,
    ORDER_TAB_COMPLETED,
    ORDER_TAB_CLOSED,
)
ORDER_STATUS_ALIASES = {
    "全部": ORDER_TAB_ALL,
    "all": ORDER_TAB_ALL,
    "待付款": ORDER_TAB_UNPAID,
    "待收货": ORDER_TAB_SHIPPED,
    "售后": ORDER_TAB_AFTER_SALE,
}
AFTERSALE_STATUS_ALL = "全部"
AFTERSALE_STATUS_OPTIONS = (
    AFTERSALE_STATUS_ALL,
    "全部待审核",
    "未发货退款",
    "已发货退款",
    "退货退款",
    "换货",
    "补寄",
    "维修",
    "全部待收货/发货/取货",
    "退货待收货",
    "换货待收货/发货",
    "退货待取货",
    "待消费者退货",
    "待消费者收货",
    "投诉至监管",
    "催售后",
    "临期6h待处理",
    "仲裁待协商",
    "仲裁待举证",
    "仲裁平台处理中",
)
AFTERSALE_STATUS_ALIASES = {
    "all": AFTERSALE_STATUS_ALL,
    "待审核": "全部待审核",
    "待商家审核": "全部待审核",
    "待收货/发货/取货": "全部待收货/发货/取货",
    "全部待收货": "全部待收货/发货/取货",
}
SHIP_METHOD_SELF = "自行寄件发货"
SHIP_CONFIRM_NAMES = ("确认发货", "继续发货", "确定", "确认")
PLATFORM_ERROR_PATTERN = re.compile(
    r"失败|错误|不能|不可|无效|不合规|不正确|不存在|有误|非法|不合法|异常|超出|至少|最多|超时|请填写|请输入|请检查|请核实|格式"
)


class ActionError(RuntimeError):
    """可返回给调用方的浏览器动作错误。"""


class ListingDraftData(BaseModel):
    external_sku: str = Field(min_length=1)
    title: str = Field(min_length=1)
    price: float = Field(gt=0)
    stock: int = Field(ge=0)
    category_id: str = Field(min_length=1)
    images: list[str] = Field(default_factory=list)
    attributes: dict[str, str] = Field(default_factory=dict)


class ListingSkuUpdateData(BaseModel):
    sku_id: str | None = None
    merchant_code: str | None = None
    price: float | None = Field(default=None, gt=0)
    stock: int | None = Field(default=None, ge=0)


class ListingUpdateData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    platform_item_id: str = Field(min_length=1)
    title: str | None = None
    short_title: str | None = None
    delivery_mode: str | None = None
    delivery_time: str | None = None
    price: float | None = Field(default=None, gt=0)
    stock: int | None = Field(default=None, ge=0)
    skus: list[ListingSkuUpdateData] | None = None
    confirm: bool = False


class ListingCreateData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(min_length=1)
    short_title: str | None = None
    price: float | None = Field(default=None, gt=0)
    stock: int | None = Field(default=None, ge=0)
    delivery_mode: str | None = None
    delivery_time: str | None = None
    main_images: list[str] = Field(default_factory=list)
    detail_images: list[str] = Field(default_factory=list)
    confirm: bool = False


class ListingAttributesData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    platform_item_id: str = Field(min_length=1)
    attributes: dict[str, str] = Field(default_factory=dict)
    confirm: bool = False


class DouyinVideoUploadData(BaseModel):
    """抖音创作者中心视频发布参数。"""

    model_config = ConfigDict(extra="ignore")

    title: str = Field(min_length=1)
    file_path: str | None = None
    video_url: str | None = None
    description: str | None = None
    tags: list[str] = Field(default_factory=list)
    publish_strategy: Literal["immediate", "scheduled"] = "immediate"
    publish_time: str | None = None
    declaration: str | None = "内容由AI生成"
    confirm: bool = False


class OrderShipData(BaseModel):
    order_id: str = Field(min_length=1)
    tracking_number: str = Field(min_length=1)
    logistics_company: str = Field(min_length=1)
    confirm: bool = False


class BrowserActions:
    def __init__(self, session: BrowserSession, settings: WorkerSettings) -> None:
        self.session = session
        self.settings = settings

    async def dispatch(
        self, shop_id: str, action: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        handlers = {
            "browser.open": self.browser_open,
            "browser.snapshot": self.browser_snapshot,
            "browser.click": self.browser_click,
            "browser.fill": self.browser_fill,
            "browser.inspect": self.browser_inspect,
            "browser.upload": self.browser_upload,
            "shop.snapshot": self.shop_snapshot,
            "shop.login": self.shop_login,
            "shop.logout": self.shop_logout,
            "douyin.login": self.douyin_login,
            "douyin.upload_video": self.douyin_upload_video,
            "listing.status": self.listing_status,
            "listing.pending_review": self.listing_pending_review,
            "listing.rejected": self.listing_rejected,
            "listing.banned": self.listing_banned,
            "listing.selling": self.listing_selling,
            "listing.sold_out": self.listing_sold_out,
            "listing.offline": self.listing_offline,
            "listing.approved": self.listing_approved,
            "listing.all": self.listing_all,
            "listing.create": self.listing_create,
            "listing.update": self.listing_update,
            "listing.attributes_update": self.listing_attributes_update,
            "listing.publish": self.listing_publish,
            "listing.off_shelf": self.listing_off_shelf,
            "listing.on_shelf": self.listing_on_shelf,
            "order.list": self.order_list,
            "order.detail": self.order_detail,
            "order.pending_ship": self.order_pending_ship,
            "order.ship": self.order_ship,
            "aftersale.list": self.aftersale_list,
            "aftersale.detail": self.aftersale_detail,
            "aftersale.approve_refund": self.aftersale_approve_refund,
            "coupon.list": self.coupon_list,
            "alliance.status": self.alliance_status,
            "im.conversations": self.im_conversations,
            "im.messages": self.im_messages,
            "im.send_message": self.im_send_message,
            "im.product_property_add": self.im_product_property_add,
            "im.knowledge_doc_upload": self.im_knowledge_doc_upload,
        }
        handler = handlers.get(action)
        if handler is None:
            raise ActionError(f"不支持的浏览器动作：{action}")
        if action == "shop.snapshot":
            return await handler(shop_id, payload)
        return await handler(payload)

    async def browser_open(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = payload.get("url")
        if url is not None:
            if not isinstance(url, str) or urlparse(url).scheme not in {"http", "https"}:
                raise ActionError("browser.open 的 url 必须是 http 或 https 地址")
            await self.session.open(url)
        else:
            await self.session.open()
        return await self.session.snapshot()

    async def browser_snapshot(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self.session.snapshot()

    async def browser_inspect(self, payload: dict[str, Any]) -> dict[str, Any]:
        """只读查看当前或指定页面结构（表头、行、按钮、输入框、弹窗），不点击、不提交。"""
        url = payload.get("url")
        if url is not None:
            if not isinstance(url, str) or urlparse(url).scheme not in {"http", "https"}:
                raise ActionError("browser.inspect 的 url 必须是 http 或 https 地址")
            page = await self.session.open(url)
            await page.wait_for_timeout(1500)
        else:
            page = await self.session.get_page()
        wait_text = payload.get("wait_text")
        if isinstance(wait_text, str) and wait_text.strip():
            try:
                await page.wait_for_function(
                    "text => (document.body.innerText || '').includes(text)",
                    arg=wait_text.strip(),
                    timeout=self.settings.timeout_ms,
                )
            except PlaywrightTimeoutError:
                raise ActionError(f"等待页面出现文本“{wait_text}”超时") from None
        if payload.get("scroll_through") is True:
            # 部分区块使用 content-visibility:auto 或懒渲染，先滚动一遍让整页完成渲染
            await page.evaluate(
                """async () => {
                    const step = Math.max(window.innerHeight * 0.8, 400);
                    const height = Math.max(
                        document.body.scrollHeight,
                        document.documentElement.scrollHeight
                    );
                    for (let y = 0; y <= height; y += step) {
                        window.scrollTo(0, y);
                        await new Promise(resolve => setTimeout(resolve, 120));
                    }
                    window.scrollTo(0, 0);
                    await new Promise(resolve => setTimeout(resolve, 300));
                }"""
            )
        include_html = payload.get("include_html") is True
        max_rows = payload.get("max_rows", 20)
        if isinstance(max_rows, bool) or not isinstance(max_rows, int) or max_rows < 1:
            raise ActionError("max_rows 必须是正整数")
        max_rows = min(max_rows, 100)
        selector_result = None
        selector = payload.get("selector")
        if isinstance(selector, str) and selector.strip():
            locator = page.locator(selector.strip())
            selector_count = await locator.count()
            items = []
            summary = []
            for index in range(min(selector_count, 60)):
                summary.append(
                    await locator.nth(index).evaluate(
                        """el => ({
                            tag: el.tagName,
                            cls: String(el.className || '').slice(0, 140),
                            text: (el.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 80),
                            type: el.type || '',
                            value: (typeof el.value === 'string' ? el.value : '').slice(0, 60),
                            checked: !!el.checked,
                            disabled: !!el.disabled,
                        })"""
                    )
                )
            for index in range(min(selector_count, 2)):
                item = await locator.nth(index).evaluate(
                    """el => {
                        const compact = node => (node.innerText || '')
                            .replace(/\\s+/g, ' ').trim();
                        const ancestors = [];
                        let node = el.parentElement;
                        for (let i = 0; i < 5 && node; i += 1, node = node.parentElement) {
                            ancestors.push({
                                tag: node.tagName,
                                cls: String(node.className || '').slice(0, 120),
                                text: compact(node).slice(0, 140),
                            });
                        }
                        return {
                            tag: el.tagName,
                            cls: String(el.className || '').slice(0, 160),
                            text: compact(el).slice(0, 200),
                            html: (el.outerHTML || '').slice(0, 20000),
                            ancestors,
                        };
                    }"""
                )
                items.append(item)
            selector_result = {
                "selector": selector.strip(),
                "count": selector_count,
                "items": items,
                "all": summary,
            }
        result = await page.evaluate(
            """({ includeHtml, maxRows }) => {
                const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
                const visible = el => {
                    const r = el.getBoundingClientRect();
                    const s = getComputedStyle(el);
                    return r.width > 0 && r.height > 0
                        && s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0';
                };
                const elementInfo = el => {
                    const info = {
                        tag: el.tagName,
                        cls: String(el.className || '').slice(0, 160),
                        text: compact(el).slice(0, 80),
                    };
                    if (includeHtml) info.html = el.outerHTML.slice(0, 400);
                    return info;
                };
                const headers = Array.from(
                    document.querySelectorAll('table thead th, table thead td')
                ).map(compact);
                const rowEls = Array.from(
                    document.querySelectorAll('table tbody tr.ecom-g-table-row')
                );
                const rows = rowEls.slice(0, maxRows).map(row => ({
                    text: compact(row).slice(0, 500),
                    cells: Array.from(row.querySelectorAll('td.ecom-g-table-cell')).map(
                        cell => compact(cell).slice(0, 200)
                    ),
                    clickables: Array.from(row.querySelectorAll('button, a, [role=button]'))
                        .filter(visible)
                        .filter(el => compact(el).length > 0)
                        .map(elementInfo)
                        .slice(0, 30),
                }));
                const formItemOf = el => el.closest(
                    '.ecom-g-form-item, [class*="form-item"], [class*="FormItem"]'
                );
                const inputs = Array.from(document.querySelectorAll('input, textarea'))
                    .filter(visible)
                    .map(el => {
                        const item = formItemOf(el);
                        const label = item
                            ? item.querySelector('label, [class*="label"]')
                            : null;
                        const info = {
                            tag: el.tagName,
                            type: el.type || '',
                            placeholder: el.placeholder || '',
                            value: el.type === 'password' ? '' : String(el.value || '').slice(0, 120),
                            label: label ? compact(label).slice(0, 40) : '',
                            item_text: item ? compact(item).slice(0, 120) : '',
                            cls: String(el.className || '').slice(0, 120),
                            disabled: !!el.disabled,
                            maxlength: el.getAttribute('maxlength') || '',
                        };
                        if (includeHtml) {
                            const chain = [];
                            let node = el.parentElement;
                            for (let i = 0; i < 6 && node; i += 1, node = node.parentElement) {
                                chain.push({
                                    tag: node.tagName,
                                    cls: String(node.className || '').slice(0, 100),
                                    text: compact(node).slice(0, 100),
                                });
                            }
                            info.ancestors = chain;
                            info.html = el.outerHTML.slice(0, 500);
                        }
                        return info;
                    })
                    .slice(0, 120);
                const selects = Array.from(document.querySelectorAll('[class*="select"]'))
                    .filter(visible)
                    .filter(el => {
                        const cls = String(el.className || '');
                        if (!/select/.test(cls)) return false;
                        const child = el.querySelector('[class*="select"]');
                        return !child;
                    })
                    .map(el => {
                        const item = formItemOf(el);
                        const label = item
                            ? item.querySelector('label, [class*="label"]')
                            : null;
                        return {
                            cls: String(el.className || '').slice(0, 120),
                            text: compact(el).slice(0, 80),
                            label: label ? compact(label).slice(0, 40) : '',
                            item_text: item ? compact(item).slice(0, 160) : '',
                        };
                    })
                    .slice(0, 60);
                const checkedControls = Array.from(document.querySelectorAll(
                    '[class*="checked"], [class*="Checked"], [class*="active"]'
                ))
                    .filter(visible)
                    .filter(el => /radio|checkbox|switch/i.test(String(el.className || '')))
                    .map(el => {
                        const item = formItemOf(el);
                        const label = item
                            ? item.querySelector('label, [class*="label"]')
                            : null;
                        return {
                            cls: String(el.className || '').slice(0, 120),
                            text: compact(el).slice(0, 60),
                            label: label ? compact(label).slice(0, 40) : '',
                            item_text: item ? compact(item).slice(0, 160) : '',
                        };
                    })
                    .slice(0, 40);
                const tables = Array.from(document.querySelectorAll('table'))
                    .filter(visible)
                    .map(table => {
                        const info = {
                            cls: String(table.className || '').slice(0, 120),
                            headers: Array.from(table.querySelectorAll('thead th, thead td')).map(compact),
                            row_count: table.querySelectorAll('tbody tr').length,
                            rows: Array.from(table.querySelectorAll('tbody tr'))
                                .slice(0, maxRows)
                                .map(tr => ({
                                    text: compact(tr).slice(0, 300),
                                    cells: Array.from(tr.querySelectorAll('td')).map(
                                        td => compact(td).slice(0, 120)
                                    ),
                                    inputs: Array.from(tr.querySelectorAll('input')).map(
                                        input => String(input.value || '').slice(0, 80)
                                    ),
                                })),
                        };
                        if (includeHtml) info.html = table.outerHTML.slice(0, 4000);
                        return info;
                    })
                    .slice(0, 8);
                const inputRows = Array.from(
                    document.querySelectorAll('[class*="row"], [role=row]')
                )
                    .filter(visible)
                    .filter(el => {
                        const inputs = Array.from(el.querySelectorAll('input')).filter(visible);
                        return inputs.length >= 2 && inputs.length <= 40;
                    })
                    .map(el => {
                        const info = {
                            tag: el.tagName,
                            cls: String(el.className || '').slice(0, 160),
                            text: compact(el).slice(0, 300),
                            inputs: Array.from(el.querySelectorAll('input'))
                                .filter(visible)
                                .map(input => ({
                                    value: String(input.value || '').slice(0, 80),
                                    placeholder: input.placeholder || '',
                                    cls: String(input.className || '').slice(0, 100),
                                    disabled: !!input.disabled,
                                })),
                        };
                        if (includeHtml) info.html = el.outerHTML.slice(0, 3000);
                        return info;
                    })
                    .slice(0, 10);
                const buttons = Array.from(
                    document.querySelectorAll('button, [role=button], a')
                )
                    .filter(visible)
                    .filter(el => {
                        const t = compact(el);
                        return t.length > 0 && t.length <= 20;
                    })
                    .filter(el => !el.closest('table tbody tr.ecom-g-table-row'))
                    .map(elementInfo)
                    .slice(0, 60);
                const dialogs = Array.from(
                    document.querySelectorAll('[role=dialog], [class*=modal], [class*=Modal]')
                )
                    .filter(visible)
                    .filter(el => {
                        const r = el.getBoundingClientRect();
                        return r.width >= 120 && r.height >= 60;
                    })
                    .map(el => {
                        const info = {
                            tag: el.tagName,
                            cls: String(el.className || '').slice(0, 200),
                            text: compact(el).slice(0, 500),
                            buttons: Array.from(el.querySelectorAll('button, [role=button], a'))
                                .filter(visible)
                                .map(elementInfo)
                                .slice(0, 20),
                        };
                        if (includeHtml) info.html = el.outerHTML.slice(0, 8000);
                        return info;
                    })
                    .slice(0, 6);
                const totalEl = document.querySelector('.ecom-g-pagination-total-text');
                const activeEl = document.querySelector('.ecom-g-pagination-item-active');
                const tabWords = /^(全部|售卖中|已售罄|已下架|已封禁|审核中|审核驳回|审核通过|编辑记录|草稿箱|回收站)/;
                const tabs = Array.from(
                    document.querySelectorAll('[role=tab], [class*="tab"], [class*="Tab"]')
                )
                    .filter(visible)
                    .filter(el => {
                        const t = compact(el);
                        return t.length > 0 && t.length <= 20 && tabWords.test(t);
                    })
                    .map(el => ({
                        tag: el.tagName,
                        cls: String(el.className || '').slice(0, 200),
                        text: compact(el).slice(0, 40),
                        html: el.outerHTML.slice(0, 400),
                    }))
                    .slice(0, 60);
                const fileInputs = Array.from(
                    document.querySelectorAll('input[type=file]')
                ).map((el, index) => {
                    const container = el.closest(
                        '[class*="upload"], [class*="Upload"], li, section, div'
                    );
                    let node = el.parentElement;
                    let contextText = '';
                    const chain = [];
                    for (let i = 0; i < 8 && node; i += 1, node = node.parentElement) {
                        const text = compact(node);
                        chain.push({
                            tag: node.tagName,
                            cls: String(node.className || '').slice(0, 80),
                            text: text.slice(0, 100),
                        });
                        if (!contextText && text.length > 6) {
                            contextText = text.slice(0, 160);
                        }
                    }
                    return {
                        index,
                        accept: el.getAttribute('accept') || '',
                        multiple: !!el.multiple,
                        disabled: !!el.disabled,
                        cls: String(el.className || '').slice(0, 120),
                        context: contextText,
                        chain,
                        html: el.outerHTML.slice(0, 300),
                    };
                });
                return {
                    url: location.href,
                    title: document.title,
                    headers,
                    row_count: rowEls.length,
                    rows,
                    inputs,
                    file_inputs: fileInputs,
                    selects,
                    checked_controls: checkedControls,
                    tables,
                    input_rows: inputRows,
                    buttons,
                    dialogs,
                    tabs,
                    pagination: {
                        total_text: totalEl ? compact(totalEl) : null,
                        active_page: activeEl ? compact(activeEl) : null,
                    },
                    body_text_head: compact(document.body).slice(0, 500),
                };
            }""",
            {"includeHtml": include_html, "maxRows": max_rows},
        )
        if selector_result is not None:
            result["selector_result"] = selector_result
        return result


    async def browser_upload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """调试用：给文件输入框设置本地文件（selector 为空时按文件输入框序号）。"""
        page = await self.session.get_page()
        files = payload.get("files")
        if not isinstance(files, list) or not files or not all(
            isinstance(item, str) for item in files
        ):
            raise ActionError("browser.upload 的 files 必须是非空字符串数组")
        selector = payload.get("selector")
        index = payload.get("index")
        if selector:
            locator = await self._visible_single(page.locator(selector), "文件输入框")
        elif isinstance(index, int) and index >= 0:
            locator = page.locator('input[type="file"]').nth(index)
        else:
            raise ActionError("browser.upload 需要 selector 或 index")
        await locator.set_input_files(files)
        await page.wait_for_timeout(1500)
        return {"url": page.url, "files": files, "uploaded": True}

    async def browser_click(self, payload: dict[str, Any]) -> dict[str, Any]:
        selector = self._required_string(payload, "selector")
        self._require_confirm(payload)
        page = await self.session.get_page()
        locator = await self._visible_single(page.locator(selector), "点击元素")
        await locator.click()
        return await self.session.snapshot()

    async def browser_fill(self, payload: dict[str, Any]) -> dict[str, Any]:
        selector = self._required_string(payload, "selector")
        value = payload.get("value")
        if not isinstance(value, str):
            raise ActionError("browser.fill 的 value 必须是字符串")
        page = await self.session.get_page()
        locator = await self._visible_single(page.locator(selector), "输入元素")
        await locator.fill(value)
        if await locator.input_value() != value:
            raise ActionError("输入后回读值不一致，请检查页面控件")
        return {"url": page.url, "selector": selector, "filled": True}

    async def shop_snapshot(
        self, shop_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        await self.session.open(self.settings.product_list_url)
        await self.session.ensure_authenticated()
        snapshot = await self.session.snapshot()
        labels = {
            "banned": ("已封禁",),
            "pending_review": ("审核中", "待审核"),
            "rejected": ("审核驳回", "已驳回"),
        }
        counts = {}
        for key, candidates in labels.items():
            counts[key] = next(
                (
                    value
                    for label in candidates
                    if (value := self._extract_count(snapshot["text"], label)) is not None
                ),
                None,
            )
        return {
            "shop_id": shop_id,
            "authenticated": True,
            "url": snapshot["url"],
            "title": snapshot["title"],
            "counts": counts,
            "counts_complete": all(value is not None for value in counts.values()),
            "text": snapshot["text"],
        }

    async def shop_login(self, payload: dict[str, Any]) -> dict[str, Any]:
        if await self.session.is_authenticated():
            return {"authenticated": True, "message": "店铺当前已登录，无需扫码"}
        qr_url = await self.session.capture_login_qr()
        return {
            "authenticated": False,
            "qr_url": qr_url,
            "message": "请打开二维码地址用手机扫码登录，登录成功后重试刚才的动作",
        }

    async def shop_logout(self, payload: dict[str, Any]) -> dict[str, Any]:
        await self.session.logout()
        return {
            "authenticated": False,
            "message": "已注销服务器浏览器登录态，下次操作需要重新扫码登录",
        }

    async def douyin_login(self, payload: dict[str, Any]) -> dict[str, Any]:
        """检查/生成抖音创作者中心扫码登录二维码；与抖店共用同一个浏览器上下文。"""
        qr_url = await self.session.capture_douyin_creator_qr()
        if qr_url is None:
            return {
                "authenticated": True,
                "message": "抖音创作者中心当前已登录，无需扫码",
            }
        return {
            "authenticated": False,
            "qr_url": qr_url,
            "message": "请打开二维码地址用手机抖音扫码登录创作者中心，登录成功后重试刚才的动作",
        }

    async def _download_video(self, url: str) -> Path:
        """把远程视频（如 OSS 链接）下载到 Worker 临时目录，供上传控件使用。"""
        parsed = urlparse(url)
        suffix = Path(parsed.path).suffix.lower()
        if suffix not in {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".flv"}:
            suffix = ".mp4"
        target_dir = Path(tempfile.gettempdir()) / "ecom-agent-videos"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{int(time.time())}-{uuid.uuid4().hex[:8]}{suffix}"
        try:
            async with httpx.AsyncClient(
                follow_redirects=True,
                timeout=httpx.Timeout(300.0, connect=20.0),
            ) as client:
                async with client.stream("GET", url) as response:
                    if response.status_code != 200:
                        raise ActionError(
                            f"下载视频失败（HTTP {response.status_code}）：{url}"
                        )
                    with target.open("wb") as file:
                        async for chunk in response.aiter_bytes(1024 * 256):
                            file.write(chunk)
        except httpx.HTTPError as exc:
            raise ActionError(f"下载视频失败：{type(exc).__name__}") from exc
        if not target.is_file() or target.stat().st_size < 10_000:
            target.unlink(missing_ok=True)
            raise ActionError("下载的视频为空或文件过小")
        return target

    async def douyin_upload_video(self, payload: dict[str, Any]) -> dict[str, Any]:
        """在共享浏览器上下文里上传本地视频到抖音创作者中心并发布。"""
        self._require_confirm(payload)
        try:
            data = DouyinVideoUploadData.model_validate(payload)
        except ValidationError as exc:
            raise ActionError(f"视频上传参数无效：{exc}") from exc

        title = data.title.strip()
        if not title:
            raise ActionError("作品标题 title 不能为空")
        if len(title) > 30:
            raise ActionError("作品标题最多 30 个字符")
        description = (data.description or "").strip()
        tags: list[str] = []
        for raw_tag in data.tags:
            tag = str(raw_tag).strip().lstrip("#").strip()
            if tag and tag not in tags:
                tags.append(tag)

        if data.file_path and data.file_path.strip():
            video_path = Path(data.file_path.strip()).expanduser()
            if not video_path.is_file():
                raise ActionError(f"视频文件不存在：{data.file_path}")
        else:
            raw_url = (data.video_url or "").strip()
            if not raw_url.lower().startswith(("http://", "https://")):
                raise ActionError("缺少 video_url（http/https 视频链接）或本地 file_path")
            video_path = await self._download_video(raw_url)
        if video_path.suffix.lower() not in {
            ".mp4",
            ".mov",
            ".m4v",
            ".webm",
            ".avi",
            ".mkv",
            ".flv",
        }:
            raise ActionError(f"不支持的视频文件格式：{video_path.suffix or '无后缀'}")
        video_path = video_path.resolve()

        publish_at: datetime | None = None
        if data.publish_strategy == "scheduled":
            raw_time = (data.publish_time or "").strip()
            try:
                publish_at = datetime.strptime(raw_time, "%Y-%m-%d %H:%M")
            except ValueError as exc:
                raise ActionError(
                    "定时发布需要 publish_time，格式为 YYYY-MM-DD HH:MM"
                ) from exc
            if publish_at <= datetime.now():
                raise ActionError("定时发布时间必须晚于当前时间")
        declaration = (data.declaration or "").strip() or None

        page = await self.session.open(self.settings.douyin_upload_url)
        try:
            await page.wait_for_load_state("networkidle", timeout=5_000)
        except PlaywrightTimeoutError:
            pass
        await self.session.ensure_douyin_creator_authenticated()

        upload_input: Locator | None = None
        for selector in (
            "input.upload-btn-input, div[class^='container'] input[accept]",
            "div[class^='container'] input[type='file'], "
            "div[class^='container'] input.upload-input",
            "div[class^='container'] input",
        ):
            candidate = page.locator(selector).first
            try:
                if await candidate.count():
                    upload_input = candidate
                    break
            except PlaywrightError:
                continue
        if upload_input is None:
            if not await self.session.is_douyin_creator_authenticated():
                raise LoginRequired(
                    "请在 Worker 浏览器中完成抖音创作者中心登录，然后重试"
                )
            return {
                "status": "failed",
                "stage": "upload_input",
                "verified": False,
                "url": page.url,
                "message": "上传页未找到视频文件输入框，页面可能已改版",
            }
        await upload_input.set_input_files(str(video_path))

        stage = "open_publish_page"
        try:
            publish_ready = False
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                current_url = page.url
                if (
                    "content/publish" in current_url
                    or "content/post/video" in current_url
                ):
                    publish_ready = True
                    break
                if "creator.douyin.com" not in current_url:
                    raise LoginRequired(
                        "请在 Worker 浏览器中完成抖音创作者中心登录，然后重试"
                    )
                await asyncio.sleep(0.5)
            if not publish_ready:
                return {
                    "status": "failed",
                    "stage": stage,
                    "verified": False,
                    "url": page.url,
                    "message": "上传视频后等待进入发布页超时，可能是视频过大或页面改版",
                }

            stage = "fill_title"
            title_input = page.locator('input[placeholder*="填写作品标题"]').first
            await title_input.wait_for(state="visible", timeout=90_000)
            await title_input.fill(title)

            stage = "fill_description"
            description_editor = page.locator(
                'div.zone-container[contenteditable="true"]'
            ).first
            await description_editor.wait_for(state="visible", timeout=60_000)
            await description_editor.click()
            await page.keyboard.press("Control+KeyA")
            await page.keyboard.press("Delete")
            if description:
                await page.keyboard.type(description)
            for tag in tags:
                await page.keyboard.type(f" #{tag}")
                await page.keyboard.press("Space")
            await page.keyboard.press("Escape")

            stage = "upload_video"
            upload_deadline = time.monotonic() + 300
            failure_retries = 0
            while time.monotonic() < upload_deadline:
                if (
                    await page.locator(
                        '[class^="long-card"] div:has-text("重新上传")'
                    ).count()
                    > 0
                ):
                    break
                if (
                    await page.locator(
                        'div.progress-div > div:has-text("上传失败")'
                    ).count()
                    > 0
                ):
                    failure_retries += 1
                    if failure_retries > 3:
                        return {
                            "status": "failed",
                            "stage": stage,
                            "verified": False,
                            "url": page.url,
                            "message": "视频上传多次失败，已停止重试，请检查视频文件与网络",
                        }
                    await page.locator(
                        'div.progress-div [class^="upload-btn-input"]'
                    ).set_input_files(str(video_path))
                await asyncio.sleep(2)
            else:
                return {
                    "status": "failed",
                    "stage": stage,
                    "verified": False,
                    "url": page.url,
                    "message": "等待视频上传完成超时，请检查视频大小或网络",
                }

            stage = "declaration"
            if declaration:
                applied = await self._douyin_set_declaration(page, declaration)
                if not applied:
                    return {
                        "status": "failed",
                        "stage": stage,
                        "verified": False,
                        "url": page.url,
                        "message": (
                            f"自主声明「{declaration}」设置失败，已停止发布（未提交）"
                        ),
                    }

            stage = "schedule"
            if publish_at is not None:
                await self._douyin_set_schedule_time(page, publish_at)

            stage = "publish"
            publish_deadline = time.monotonic() + 120
            while time.monotonic() < publish_deadline:
                await page.evaluate(
                    "() => { document.querySelectorAll("
                    "'.shepherd-element, .shepherd-modal-overlay-container, "
                    "[class*=\"mention-wrapper\"]').forEach(e => e.remove()); }"
                )
                sms_input = page.locator(
                    'input[placeholder*="验证码"], input[type="tel"], '
                    'input[placeholder*="短信"], input[placeholder*="手机号"]'
                ).first
                if await sms_input.count() and await sms_input.is_visible():
                    raise HumanTakeoverRequired(
                        "发布视频时触发抖音短信验证，请在 Worker 浏览器窗口中人工完成验证后重试"
                    )
                publish_button = page.get_by_role("button", name="发布", exact=True)
                if await publish_button.count():
                    try:
                        await publish_button.click(force=True)
                    except PlaywrightError:
                        pass
                try:
                    await page.wait_for_url(
                        f"{self.settings.douyin_manage_url}**", timeout=3_000
                    )
                    return {
                        "status": "completed",
                        "verified": True,
                        "title": title,
                        "publish_strategy": data.publish_strategy,
                        "publish_time": (
                            publish_at.strftime("%Y-%m-%d %H:%M")
                            if publish_at is not None
                            else None
                        ),
                        "declaration": declaration,
                        "url": page.url,
                        "message": "视频已发布到抖音，已跳转到作品管理页",
                    }
                except PlaywrightTimeoutError:
                    await self._douyin_handle_auto_cover(page)
                    await asyncio.sleep(0.5)
            return {
                "status": "unverified",
                "stage": stage,
                "verified": False,
                "title": title,
                "url": page.url,
                "message": "已尝试点击发布，但未确认跳转到作品管理页，请先人工核对是否发布成功",
            }
        except (PlaywrightTimeoutError, PlaywrightError) as exc:
            return {
                "status": "failed",
                "stage": stage,
                "verified": False,
                "url": page.url,
                "message": f"视频上传流程在「{stage}」阶段失败：{exc}",
            }

    async def _douyin_native_click(self, page: Page, locator: Locator) -> bool:
        """抖音自定义组件只认完整原生事件序列，普通 click 常静默失效。"""
        try:
            await locator.scroll_into_view_if_needed(timeout=5_000)
        except PlaywrightError:
            pass
        try:
            box = await locator.bounding_box()
        except PlaywrightError:
            box = None
        if not box:
            try:
                await locator.click(timeout=8_000)
                return True
            except PlaywrightError:
                return False
        x = box["x"] + box["width"] / 2
        y = box["y"] + box["height"] / 2
        try:
            await page.mouse.move(x, y)
            await asyncio.sleep(0.15)
            await page.mouse.click(x, y)
            await asyncio.sleep(0.2)
            await page.evaluate(
                """({x, y}) => {
                    const el = document.elementFromPoint(x, y);
                    if (!el) return;
                    const opts = {bubbles:true,cancelable:true,composed:true,clientX:x,clientY:y,view:window,pointerId:1,pointerType:'mouse',isPrimary:true,button:0,buttons:1};
                    for (const t of ['pointerover','pointerenter','pointerdown','mousedown','pointerup','mouseup','click']) {
                        const C = t.startsWith('pointer') ? PointerEvent : MouseEvent;
                        try { el.dispatchEvent(new C(t, opts)); } catch(e){ try { el.dispatchEvent(new MouseEvent(t, opts)); } catch(_) {} }
                    }
                }""",
                {"x": x, "y": y},
            )
            return True
        except PlaywrightError:
            return False

    async def _douyin_clear_overlays(self, page: Page) -> None:
        """清掉会拦截点击的话题/@提及下拉、Semi 非模态浮层与新手引导层。"""
        try:
            await page.keyboard.press("Escape")
        except PlaywrightError:
            pass
        try:
            await page.evaluate(
                """() => {
                    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
                    document.querySelectorAll('.shepherd-element,.shepherd-modal-overlay-container').forEach(e=>e.remove());
                    document.querySelectorAll('[class*="mention-wrapper"]').forEach(e=>{ const p=e.closest('.semi-portal'); (p||e).remove(); });
                    document.querySelectorAll('.semi-portal').forEach(e=>{ if(!e.querySelector('.semi-modal, .semi-modal-content')) e.remove(); });
                }"""
            )
        except PlaywrightError:
            pass
        await page.wait_for_timeout(400)

    async def _douyin_set_declaration(self, page: Page, declaration: str) -> bool:
        """在发布页设置「自主声明」（如 内容由AI生成）；失败返回 False。"""
        try:
            await self._douyin_clear_overlays(page)
            entry = None
            for text in (
                "请选择自主声明",
                "请选择声明类型",
                "添加自主声明",
                "自主声明",
                "作品声明",
            ):
                candidate = page.get_by_text(text).first
                if await candidate.count():
                    entry = candidate
                    break
            if entry is not None:
                try:
                    await entry.scroll_into_view_if_needed(timeout=3_000)
                except PlaywrightError:
                    pass
                try:
                    await entry.click(timeout=6_000)
                except PlaywrightError:
                    await self._douyin_native_click(page, entry)
                await page.wait_for_timeout(1_200)
            dialog = page.locator(".semi-modal-content").filter(
                has_text="请选择声明类型"
            ).first
            if await dialog.count() == 0:
                dialog = page.locator(".semi-modal-body").filter(
                    has_text="请选择声明类型"
                ).first
            if await dialog.count() == 0:
                return False
            await dialog.wait_for(state="visible", timeout=6_000)
            option = dialog.locator("label.semi-radio").filter(
                has=page.locator(f'.semi-radio-addon:text-is("{declaration}")')
            ).first
            if await option.count() == 0:
                option = dialog.locator("label.semi-radio").filter(
                    has_text=declaration
                ).first
            if await option.count():
                try:
                    await option.click(timeout=6_000)
                except PlaywrightError:
                    await self._douyin_native_click(page, option)
            else:
                await dialog.get_by_text(declaration, exact=True).first.click(
                    timeout=6_000, force=True
                )
            await page.wait_for_timeout(400)
            confirm_btn = dialog.locator("button.semi-button-primary").filter(
                has_text="确定"
            ).first
            if await confirm_btn.count() == 0:
                confirm_btn = dialog.get_by_role("button", name="确定").first
            if await confirm_btn.count() == 0:
                confirm_btn = page.get_by_role("button", name="确定").first
            try:
                await confirm_btn.click(timeout=6_000)
            except PlaywrightError:
                await self._douyin_native_click(page, confirm_btn)
            try:
                await dialog.wait_for(state="hidden", timeout=6_000)
            except PlaywrightTimeoutError:
                pass
            return True
        except (PlaywrightError, ActionError):
            return False

    async def _douyin_handle_auto_cover(self, page: Page) -> bool:
        """发布时若提示「请设置封面后再发布」，选择推荐封面兜底。"""
        try:
            hint = page.get_by_text("请设置封面后再发布").first
            if not await hint.count() or not await hint.is_visible():
                return False
            recommend_cover = page.locator('[class^="recommendCover-"]').first
            if not await recommend_cover.count():
                return False
            try:
                await recommend_cover.click(timeout=5_000)
            except PlaywrightError:
                await self._douyin_native_click(page, recommend_cover)
            await asyncio.sleep(1)
            confirm_text = page.get_by_text("是否确认应用此封面？").first
            if await confirm_text.count() and await confirm_text.is_visible():
                await page.get_by_role("button", name="确定").click(timeout=5_000)
                await asyncio.sleep(1)
            return True
        except (PlaywrightError, ActionError):
            return False

    async def _douyin_set_schedule_time(self, page: Page, publish_at: datetime) -> None:
        """选择「定时发布」并填写发布时间（YYYY-MM-DD HH:MM）。"""
        label = page.locator("[class^='radio']:has-text('定时发布')").first
        await label.click(timeout=8_000)
        await asyncio.sleep(1)
        input_box = page.locator('.semi-input[placeholder="日期和时间"]').first
        await input_box.click(timeout=8_000)
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.type(publish_at.strftime("%Y-%m-%d %H:%M"))
        await page.keyboard.press("Enter")
        await asyncio.sleep(1)

    async def listing_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        external_sku = self._required_string(payload, "external_sku")
        rows = await self._open_and_search(external_sku)
        matches = [await self._read_listing_row(row) for row in rows]
        return {
            "external_sku": external_sku,
            "found": bool(matches),
            "match_count": len(matches),
            "matches": matches,
        }

    async def listing_pending_review(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._listing_review_list(
            self.settings.pending_review_list_url, "审核中", payload
        )

    async def listing_rejected(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._listing_review_list(
            self.settings.rejected_list_url, "审核驳回", payload
        )

    async def listing_banned(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._listing_review_list(
            self.settings.banned_list_url, "已封禁", payload
        )

    async def listing_selling(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._listing_review_list(
            self.settings.selling_list_url, "售卖中", payload
        )

    async def listing_sold_out(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._listing_review_list(
            self.settings.sold_out_list_url, "已售罄", payload
        )

    async def listing_offline(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._listing_review_list(
            self.settings.off_shelf_list_url, "已下架", payload
        )

    async def listing_approved(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._listing_review_list(
            self.settings.passed_list_url, "审核通过", payload
        )

    async def listing_all(self, payload: dict[str, Any]) -> dict[str, Any]:
        status = payload.get("status")
        if isinstance(status, str):
            status = status.strip()
        status_urls = {
            "已下架": self.settings.off_shelf_list_url,
            "售卖中": self.settings.selling_list_url,
            "已售罄": self.settings.sold_out_list_url,
            "审核中": self.settings.pending_review_list_url,
            "审核驳回": self.settings.rejected_list_url,
            "已封禁": self.settings.banned_list_url,
            "审核通过": self.settings.passed_list_url,
        }
        if status in status_urls:
            return await self._listing_review_list(
                status_urls[status], status, payload
            )
        return await self._listing_review_list(
            self.settings.all_list_url, "全部", payload
        )

    async def _listing_review_list(
        self, url: str, status_label: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        max_pages = payload.get("max_pages", 50)
        if isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1:
            raise ActionError("max_pages 必须是正整数")
        max_pages = min(max_pages, 200)
        status_filter = payload.get("status")
        if status_filter is not None:
            if not isinstance(status_filter, str):
                raise ActionError("status 必须是字符串")
            status_filter = status_filter.strip() or None
            if status_filter == "全部":
                status_filter = None

        page = await self.session.open(url)
        await self.session.ensure_authenticated()
        try:
            await page.wait_for_function(
                """() => {
                    const table = document.querySelector('table');
                    if (!table) return false;
                    if (table.classList.contains('ecom-g-table-empty')) return true;
                    if (document.querySelectorAll(
                        'table tbody tr.ecom-g-table-row td.ecom-g-table-cell'
                    ).length > 0) return true;
                    return /暂无数据|未找到符合条件的商品|共\\s*0\\s*条/.test(
                        document.body.innerText || ''
                    );
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(f"{status_label}列表加载超时，未读取到表格") from None

        items: list[dict[str, Any]] = []
        headers: list[str] = []
        total: int | None = None
        total_read = 0
        pages_read = 0
        complete = False

        for page_index in range(1, max_pages + 1):
            pages_read = page_index
            page_headers, page_items, is_empty = await self._read_review_page(page)
            if page_headers:
                headers = page_headers
            total_read += len(page_items)
            for item in page_items:
                if not item.get("status") and status_label != "全部":
                    item["status"] = status_label
            if status_filter:
                items.extend(
                    item
                    for item in page_items
                    if status_filter in (item.get("status") or "")
                )
            else:
                items.extend(page_items)

            total_text = ""
            total_locator = page.locator(".ecom-g-pagination-total-text")
            if await total_locator.count():
                total_text = await total_locator.first.inner_text()
            total_match = re.search(r"共\s*(\d+)\s*件", total_text)
            if total_match:
                total = int(total_match.group(1))
            elif is_empty:
                total = 0

            if is_empty or not page_items:
                complete = True
                break

            next_button = page.locator(".ecom-g-pagination-next")
            if await next_button.count() == 0:
                complete = True
                break
            next_button = next_button.first
            class_name = await next_button.get_attribute("class") or ""
            if "ecom-g-pagination-disabled" in class_name:
                complete = True
                break

            old_first_id = (
                page_items[0]["platform_item_id"]
                if page_items and page_items[0].get("platform_item_id")
                else None
            )
            next_page = page_index + 1
            await next_button.click()
            try:
                await page.wait_for_function(
                    """({ nextPage, oldFirstId }) => {
                        const active = document.querySelector('.ecom-g-pagination-item-active');
                        if (!active || active.innerText.trim() !== String(nextPage)) return false;
                        const rows = Array.from(
                            document.querySelectorAll('table tbody tr.ecom-g-table-row')
                        );
                        if (!rows.length) return false;
                        if (!oldFirstId) return true;
                        return !(rows[0].innerText || '').includes(oldFirstId);
                    }""",
                    arg={"nextPage": next_page, "oldFirstId": old_first_id},
                    timeout=15_000,
                )
            except PlaywrightTimeoutError:
                raise ActionError(
                    f"翻到第 {next_page} 页超时，已读取前 {pages_read} 页"
                ) from None

        if total is None and complete:
            total = total_read
        if status_filter:
            message = (
                f"共 {len(items)} 条状态包含“{status_filter}”的商品"
                if items
                else f"暂无状态包含“{status_filter}”的商品"
            )
            if total is not None:
                message += f"（列表共 {total} 件商品）"
        elif status_label == "全部":
            message = (
                f"共 {len(items)} 条商品" if items else "暂无商品"
            )
        else:
            message = (
                f"暂无{status_label}商品"
                if not items
                else f"共 {len(items)} 条{status_label}商品"
            )
        if not complete:
            message += "（达到页数上限，可能还有更多）"
        return {
            "url": page.url,
            "status_label": status_label,
            "status_filter": status_filter,
            "headers": headers,
            "total": total,
            "count": len(items),
            "pages_read": pages_read,
            "complete": complete,
            "message": message,
            "items": items,
        }

    async def _read_review_page(
        self, page: Page
    ) -> tuple[list[str], list[dict[str, Any]], bool]:
        raw = await page.evaluate(
            """() => {
                const table = document.querySelector('table');
                const headers = table
                    ? Array.from(table.querySelectorAll('thead th, thead td')).map(
                        el => (el.innerText || '').replace(/\\s+/g, ' ').trim()
                    )
                    : [];
                const rows = Array.from(
                    document.querySelectorAll('table tbody tr.ecom-g-table-row')
                ).map(row => Array.from(
                    row.querySelectorAll('td.ecom-g-table-cell')
                ).map(cell => ({
                    text: (cell.innerText || '').replace(/\\s+/g, ' ').trim(),
                    links: Array.from(cell.querySelectorAll('a[href]')).map(a => ({
                        text: (a.innerText || '').trim(),
                        href: a.href || a.getAttribute('href')
                    })),
                    images: Array.from(cell.querySelectorAll('img')).map(
                        img => img.getAttribute('src') || img.src
                    ),
                    clickables: Array.from(
                        cell.querySelectorAll('button, a, [role=button]')
                    )
                        .map(el => (el.innerText || '').replace(/\\s+/g, ' ').trim())
                        .filter(text => text.length > 0)
                })));
                const bodyText = document.body.innerText || '';
                const empty = !!document.querySelector('table.ecom-g-table-empty')
                    || /暂无数据|未找到符合条件的商品/.test(bodyText);
                return {headers, rows, empty};
            }"""
        )
        headers = raw["headers"]
        is_empty = bool(raw["empty"])

        def column_index(*keywords: str) -> int | None:
            for idx, header in enumerate(headers):
                if any(keyword in header for keyword in keywords):
                    return idx
            return None

        info_index = column_index("商品信息")
        status_index = column_index("审核状态", "商品状态", "状态")
        reason_index = column_index("驳回原因", "下架原因", "封禁原因", "违规原因")
        submitted_index = column_index("送审时间")
        rejected_index = column_index("驳回时间")
        off_shelf_index = column_index("下架时间")
        price_index = column_index("价格")
        stock_index = column_index("总库存", "库存")
        sales_index = column_index("总销量", "销量")
        quality_index = column_index("质量分")
        action_index = column_index("操作")

        status_words = (
            "审核驳回",
            "审核通过",
            "已封禁",
            "已售罄",
            "已下架",
            "售卖中",
            "审核中",
            "待审核",
            "已驳回",
            "草稿",
        )

        def status_from_cells(cells: list[dict[str, Any]]) -> str | None:
            """全部商品页没有独立状态列，从非商品信息列中解析状态词。"""
            for idx, cell in enumerate(cells):
                if idx == info_index:
                    continue
                for word in status_words:
                    if word in cell["text"]:
                        return word
            return None

        def dedupe(values: list[str]) -> list[str]:
            result: list[str] = []
            for value in values:
                if value and value not in result:
                    result.append(value)
            return result

        items = []
        for cells in raw["rows"]:
            if not cells:
                continue

            def cell_text(index: int | None) -> str:
                if index is None or index >= len(cells):
                    return ""
                return cells[index]["text"]

            info_text = cell_text(info_index if info_index is not None else 0)
            id_match = re.search(r"ID\s*[:：]\s*(\d+)", info_text)
            title = info_text[: id_match.start()].strip() if id_match else info_text
            image_url = (
                cells[info_index if info_index is not None else 0]["images"][0]
                if (info_index if info_index is not None else 0) < len(cells)
                and cells[info_index if info_index is not None else 0]["images"]
                else None
            )
            if image_url and image_url.startswith("//"):
                image_url = f"https:{image_url}"

            status_value = (
                cell_text(status_index)
                if status_index is not None
                else status_from_cells(cells)
            )
            item: dict[str, Any] = {
                "platform_item_id": id_match.group(1) if id_match else None,
                "title": title or None,
                "image_url": image_url,
                "status": status_value or None,
            }
            if action_index is not None and action_index < len(cells):
                item["available_actions"] = dedupe(
                    cells[action_index]["clickables"]
                )
            if reason_index is not None:
                item["rejection_reason"] = cell_text(reason_index) or None
                item["rule_links"] = (
                    [link["href"] for link in cells[reason_index]["links"]]
                    if reason_index < len(cells)
                    else []
                )
            if submitted_index is not None:
                item["submitted_at"] = cell_text(submitted_index) or None
            if rejected_index is not None:
                item["rejected_at"] = cell_text(rejected_index) or None
            if off_shelf_index is not None:
                item["off_shelf_at"] = cell_text(off_shelf_index) or None
            if price_index is not None:
                item["price"] = cell_text(price_index) or None
            if stock_index is not None:
                item["total_stock"] = cell_text(stock_index) or None
            if sales_index is not None:
                item["total_sales"] = cell_text(sales_index) or None
            if quality_index is not None:
                item["quality_score"] = cell_text(quality_index) or None
            items.append(item)

        if not items:
            is_empty = True
        return headers, items, is_empty

    async def listing_create(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        try:
            data = ListingCreateData.model_validate(payload)
        except ValidationError as exc:
            raise ActionError(f"商品创建参数无效：{exc}") from exc

        stages: list[str] = []
        errors: list[str] = []
        title = data.title.strip()
        weight = self._char_weight(title)
        if not 15 <= weight <= 60:
            errors.append(
                f"商品标题需为 15-60 个字符（8-30 个汉字），当前为 {weight} 个字符"
            )
        if not data.main_images:
            errors.append("缺少商品主图：main_images 至少需要 1 张（本地路径或图片 URL）")
        if not data.detail_images:
            errors.append(
                "缺少商品详情图：detail_images 至少需要 1 张（本地路径或图片 URL）"
            )
        if data.price is None:
            errors.append("缺少售价：price 必填")
        if data.stock is None:
            errors.append("缺少库存：stock 必填")
        if (
            data.short_title is not None
            and self._char_weight(data.short_title.strip()) > 24
        ):
            errors.append("导购短标题最多 24 个字符（12 个汉字）")
        if (
            data.delivery_mode is not None
            and data.delivery_mode.strip() not in DELIVERY_MODE_OPTIONS
        ):
            errors.append(f"delivery_mode 仅支持：{'、'.join(DELIVERY_MODE_OPTIONS)}")
        if (
            data.delivery_time is not None
            and data.delivery_time.strip() not in DELIVERY_TIME_OPTIONS
        ):
            errors.append(f"delivery_time 仅支持：{'、'.join(DELIVERY_TIME_OPTIONS)}")
        if errors:
            return {
                "status": "failed",
                "verified": False,
                "stage": "precheck",
                "errors": errors,
                "stages": stages,
                "message": "创建参数校验未通过：" + "；".join(errors),
            }

        try:
            main_files = await self._resolve_upload_files(data.main_images, "商品主图")
            detail_files = await self._resolve_upload_files(
                data.detail_images, "商品详情图"
            )
        except ActionError as exc:
            return {
                "status": "failed",
                "verified": False,
                "stage": "images",
                "errors": [str(exc)],
                "stages": stages,
                "message": str(exc),
            }

        page = await self.session.open(self.settings.create_url)
        await self.session.ensure_authenticated()
        try:
            await page.locator('input[placeholder*="60个字符"]').first.wait_for(
                state="visible", timeout=15_000
            )
        except PlaywrightTimeoutError:
            raise ActionError("创建页未找到商品标题输入框，页面可能已改版") from None

        containers = page.locator(".styles_mainUpload__Fcffn")
        if await containers.count() < 2:
            raise ActionError("创建页未找到商品主图/详情图上传区块，页面可能已改版")
        await containers.nth(0).locator('input[type="file"]').first.set_input_files(
            main_files
        )
        await self._wait_for_upload_preview(page, containers.nth(0), "商品主图")
        stages.append(f"已上传商品主图 {len(main_files)} 张")
        await containers.nth(1).locator('input[type="file"]').first.set_input_files(
            detail_files
        )
        await self._wait_for_upload_preview(page, containers.nth(1), "商品详情图")
        stages.append(f"已上传商品详情图 {len(detail_files)} 张")
        await self._settle_create_page(page)
        if await self._dismiss_create_overlays(page):
            stages.append("已关闭意外弹出的素材工具面板")

        title_factory = lambda: page.locator('input[placeholder*="60个字符"]')
        await self._fill_stable(
            page, title_factory, title, "商品标题输入框", timeout_s=12
        )
        try:
            title_target = await self._first_visible(
                title_factory(), "商品标题输入框"
            )
            title_value = (await title_target.input_value()).strip()
        except (ActionError, PlaywrightError) as exc:
            raise ActionError(f"商品标题写入后回读失败：{exc}") from exc
        if title_value != title:
            raise ActionError("商品标题写入后回读不一致，未继续创建")

        category_text = await self._pick_recommended_category(page)
        if category_text:
            stages.append(f"已选择类目：{category_text}")
        await self._dismiss_create_overlays(page)

        continue_factory = lambda: page.locator("button").filter(
            has_text=re.compile(r"确认信息\s*[，,]?\s*继续生成")
        )
        try:
            await self._click_stable(
                page,
                continue_factory,
                "「确认信息，继续生成」按钮",
                timeout_s=25,
                require_enabled=True,
            )
        except ActionError as exc:
            last_disabled = True
            try:
                target_continue = await self._first_visible(
                    continue_factory(), "「确认信息，继续生成」按钮", timeout_s=2
                )
                last_disabled = await target_continue.is_disabled()
            except (ActionError, PlaywrightError):
                last_disabled = False
            if last_disabled:
                detail = await self._create_page_brief(page)
                extra = f"；页面提示：{detail}" if detail else ""
                raise ActionError(
                    "「确认信息，继续生成」按钮仍为不可点击状态，"
                    f"可能仍有必填项（主图 / 详情 / 标题 / 类目）未满足{extra}"
                ) from exc
            raise ActionError(
                "「确认信息，继续生成」按钮点击失败，页面可能持续刷新或已改版"
            ) from exc
        stages.append("已点击「确认信息，继续生成」")

        step2 = await self._wait_for_create_step2(page, timeout_ms=90_000)
        if not step2["ready"]:
            details = list(step2.get("errors") or []) or list(
                step2.get("toasts") or []
            )
            dialogs = step2.get("dialogs") or []
            if dialogs:
                details.extend(f"弹窗：{dialog['text']}" for dialog in dialogs)
            if not details:
                details = [
                    "点击「确认信息，继续生成」后长时间未进入商品信息表单，"
                    "可能生成超时或页面流程改版"
                ]
            return {
                "status": "failed",
                "verified": False,
                "stage": "continue_generate",
                "errors": details,
                "stages": stages,
                "save_feedback": step2,
                "url": step2.get("url") or page.url,
                "message": "继续生成未成功：" + "；".join(details),
            }
        stages.append("已进入商品信息表单")
        await self._scroll_page_through(page)

        step2_title_factory = lambda: page.locator('input[placeholder*="60个字符"]')
        step2_title = await self._first_visible(
            step2_title_factory(), "商品标题输入框"
        )
        if (await step2_title.input_value()).strip() != title:
            await self._fill_stable(
                page, step2_title_factory, title, "商品标题输入框", timeout_s=10
            )
            step2_title = await self._first_visible(
                step2_title_factory(), "商品标题输入框"
            )
            if (await step2_title.input_value()).strip() != title:
                raise ActionError("商品信息表单中标题写入后回读不一致")

        if data.short_title is not None:
            short_title = data.short_title.strip()
            short_factory = lambda: page.locator(
                'input[placeholder*="建议填写简明准确的标题"]'
            )
            await self._fill_stable(
                page,
                short_factory,
                short_title,
                "导购短标题输入框",
                timeout_s=10,
            )
            short_target = await self._first_visible(
                short_factory(), "导购短标题输入框"
            )
            if (await short_target.input_value()).strip() != short_title:
                raise ActionError("导购短标题写入后回读不一致")
            stages.append("已填写导购短标题")

        if data.delivery_mode is not None:
            await self._select_radio_option(
                page, data.delivery_mode.strip(), "发货模式"
            )
            await page.wait_for_timeout(300)
            stages.append(f"已选择发货模式：{data.delivery_mode.strip()}")
        if data.delivery_time is not None:
            await self._select_radio_option(
                page, data.delivery_time.strip(), "现货发货时间"
            )
            stages.append(f"已选择现货发货时间：{data.delivery_time.strip()}")

        price_factory = lambda: page.locator(
            'input.ecom-g-input-number-input[placeholder="请输入"]'
        )
        if data.price is None:
            raise ActionError("缺少售价：price 必填")
        expected_price_text = self._format_number(data.price)
        await self._fill_stable(
            page, price_factory, expected_price_text, "售价输入框", timeout_s=10
        )
        price_input = await self._first_visible(price_factory(), "售价输入框")
        actual_price_raw = (await price_input.input_value()).strip()
        if actual_price_raw != expected_price_text:
            raise ActionError(
                f"售价填写后回读为“{actual_price_raw}”，与期望值 {expected_price_text} 不一致"
            )
        stages.append(f"已填写售价：{expected_price_text} 元")

        stock_factory = lambda: page.locator(
            'input.ecom-g-input-number-input[placeholder="请输入库存"]'
        )
        await self._fill_stable(
            page, stock_factory, str(data.stock), "现货库存输入框", timeout_s=10
        )
        stock_input = await self._first_visible(stock_factory(), "现货库存输入框")
        actual_stock_raw = (await stock_input.input_value()).strip()
        if actual_stock_raw != str(data.stock):
            raise ActionError(
                f"库存填写后回读为“{actual_stock_raw}”，与期望值 {data.stock} 不一致"
            )
        stages.append(f"已填写现货库存：{data.stock}")

        publish_factory = lambda: page.locator("button").filter(
            has_text=re.compile(r"^\s*发布商品\s*$")
        )
        await self._click_stable(
            page, publish_factory, "发布商品按钮", timeout_s=12
        )
        stages.append("已点击发布商品")
        feedback = await self._wait_for_create_feedback(page, timeout_ms=45_000)

        changes: dict[str, Any] = {
            "title": title,
            "short_title": data.short_title,
            "price": data.price,
            "stock": data.stock,
            "delivery_mode": data.delivery_mode,
            "delivery_time": data.delivery_time,
            "main_images": len(main_files),
            "detail_images": len(detail_files),
            "category": category_text,
        }
        base_result = {
            "stages": stages,
            "changes": changes,
            "save_feedback": feedback,
            "url": feedback.get("url") or page.url,
        }

        if feedback["outcome"] in {
            "validation_error",
            "error_toast",
            "dialog_unhandled",
        }:
            details = list(feedback.get("errors") or [])
            if feedback.get("dialogs"):
                details.extend(f"弹窗：{text}" for text in feedback["dialogs"])
            if (
                feedback["outcome"] == "dialog_unhandled"
                and feedback.get("unhandled_dialog")
                and not details
            ):
                details.append(f"出现无法自动处理的弹窗：{feedback['unhandled_dialog']}")
            message = (
                "商品创建未通过平台校验：" + "；".join(details)
                if details
                else "商品创建未成功"
            )
            return {
                **base_result,
                "status": "failed",
                "verified": False,
                "stage": "publish",
                "errors": details or [message],
                "message": message,
            }

        if feedback["outcome"] in {"success", "navigated"}:
            product_id = self._extract_product_id(feedback.get("url") or page.url)
            if not product_id:
                try:
                    product_id = await self._find_product_id_by_title(page, title)
                except Exception:  # noqa: BLE001 - 列表回查失败不掩盖发布结果
                    product_id = None
            if product_id:
                return {
                    **base_result,
                    "status": "completed",
                    "verified": True,
                    "stage": "done",
                    "platform_item_id": product_id,
                    "errors": [],
                    "message": f"商品已发布并提交平台审核，平台商品 ID：{product_id}",
                }
            return {
                **base_result,
                "status": "unverified",
                "verified": False,
                "stage": "done",
                "platform_item_id": None,
                "errors": [],
                "message": (
                    "已观察到发布成功信号，但未在商品列表定位到新商品 ID；"
                    "请人工核对商品管理列表，勿直接重复创建"
                ),
            }

        return {
            **base_result,
            "status": "unverified",
            "verified": False,
            "stage": "publish",
            "errors": [],
            "message": (
                "已点击发布商品，但未确认创建结果（等待超时）；"
                "请先人工核对商品管理列表，勿直接重复创建"
            ),
        }

    async def _resolve_upload_files(
        self, values: list[str], label: str
    ) -> list[str]:
        paths: list[str] = []
        temp_root = Path(tempfile.gettempdir()) / "ecom_agent_uploads"
        for index, raw in enumerate(values):
            value = str(raw).strip()
            if not value:
                continue
            if re.match(r"^https?://", value, re.I):
                temp_root.mkdir(parents=True, exist_ok=True)
                try:
                    async with httpx.AsyncClient(
                        timeout=30, follow_redirects=True
                    ) as client:
                        response = await client.get(value)
                        response.raise_for_status()
                        content = response.content
                except httpx.HTTPError as exc:
                    raise ActionError(
                        f"{label}第 {index + 1} 张图片下载失败：{value}（{exc}）"
                    ) from exc
                if not content:
                    raise ActionError(f"{label}第 {index + 1} 张图片下载为空：{value}")
                content_type = (response.headers.get("content-type") or "").lower()
                match = re.search(r"\.(png|jpe?g|webp)(?:$|[?#])", value, re.I)
                if match:
                    suffix = "." + match.group(1).lower().replace("jpeg", "jpg")
                elif "png" in content_type:
                    suffix = ".png"
                elif "webp" in content_type:
                    suffix = ".webp"
                else:
                    suffix = ".jpg"
                target = temp_root / f"{uuid.uuid4().hex}{suffix}"
                target.write_bytes(content)
                paths.append(str(target.resolve()))
            else:
                path = Path(value).expanduser()
                if not path.is_file():
                    raise ActionError(
                        f"{label}第 {index + 1} 张图片本地文件不存在：{value}"
                    )
                paths.append(str(path.resolve()))
        return paths

    async def _read_create_page_snapshot(self, page: Page) -> dict[str, Any]:
        try:
            return await page.evaluate(
                """() => {
                    const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
                    const visible = el => {
                        const rect = el.getBoundingClientRect();
                        const style = getComputedStyle(el);
                        return rect.width > 0 && rect.height > 0
                            && style.display !== 'none'
                            && style.visibility !== 'hidden'
                            && style.opacity !== '0';
                    };
                    const dialogs = Array.from(
                        document.querySelectorAll('[role=dialog], [class*=modal], [class*=Modal]')
                    )
                        .filter(visible)
                        .filter(el => {
                            const rect = el.getBoundingClientRect();
                            return rect.width >= 120 && rect.height >= 60;
                        })
                        .map(el => ({
                            text: compact(el).slice(0, 500),
                            buttons: Array.from(
                                el.querySelectorAll('button, [role=button], a')
                            )
                                .filter(visible)
                                .map(compact)
                                .filter(text => text.length > 0 && text.length <= 20)
                                .slice(0, 15),
                        }))
                        .slice(0, 5);
                    const toasts = Array.from(
                        document.querySelectorAll(
                            '.ecom-g-message, .ecom-g-message-notice-content, '
                            + '.ecom-g-notification, [class*="toast"], '
                            + '[class*="Toast"], [role=alert]'
                        )
                    )
                        .filter(visible)
                        .map(el => compact(el).slice(0, 200))
                        .filter(text => text.length > 0);
                    const errors = Array.from(
                        document.querySelectorAll(
                            '.ecom-g-form-item-explain-error, [class*="explain-error"]'
                        )
                    )
                        .filter(visible)
                        .map(el => compact(el).slice(0, 200))
                        .filter(text => text.length > 0);
                    return {
                        url: location.href,
                        dialogs,
                        toasts: Array.from(new Set(toasts)),
                        errors: Array.from(new Set(errors)),
                        body_text: ((document.body && document.body.innerText) || '')
                            .replace(/\\s+/g, ' ')
                            .slice(0, 3000),
                    };
                }"""
            )
        except PlaywrightError:
            return {
                "url": page.url,
                "dialogs": [],
                "toasts": [],
                "errors": [],
                "body_text": "",
            }

    async def _wait_for_upload_preview(
        self,
        page: Page,
        container: Locator,
        label: str,
        timeout_ms: int = 60_000,
    ) -> None:
        deadline = time.monotonic() + timeout_ms / 1000
        while time.monotonic() < deadline:
            await asyncio.sleep(0.5)
            try:
                text = (await container.inner_text()).strip()
            except PlaywrightError:
                text = ""
            try:
                image_count = await container.locator("img").count()
            except PlaywrightError:
                image_count = 0
            if image_count > 0 or any(
                keyword in text for keyword in ("清空", "编辑", "删除")
            ):
                return
            snapshot = await self._read_create_page_snapshot(page)
            bad = [
                toast
                for toast in snapshot.get("toasts") or []
                if PLATFORM_ERROR_PATTERN.search(toast)
            ]
            if bad:
                raise ActionError(f"{label}上传失败：{'；'.join(bad)}")
        raise ActionError(f"{label}上传后未出现成功预览（可能格式/尺寸不符合要求或上传超时）")

    async def _pick_recommended_category(self, page: Page) -> str | None:
        manual_re = re.compile(r"^\s*手动选择类目\s*$")
        manual_factory = lambda: page.locator("button").filter(has_text=manual_re)
        try:
            # 等待类目区域渲染；若页面已自动预填类目则无需再点手动选择
            deadline = time.monotonic() + 8
            manual_visible = False
            while time.monotonic() < deadline:
                manual_visible = await self._has_visible(manual_factory())
                if manual_visible:
                    break
                try:
                    body_text = await page.evaluate(
                        "() => (document.body.innerText || '')"
                    )
                except PlaywrightError:
                    body_text = ""
                if "已预填商品类目" in body_text:
                    return None
                await asyncio.sleep(0.3)
            if not manual_visible:
                return None

            await self._click_stable(
                page,
                manual_factory,
                "手动选择类目按钮",
                timeout_s=8,
                require_enabled=False,
            )
            modal = page.locator(".ecom-g-modal-wrap").first
            try:
                await modal.wait_for(state="visible", timeout=8_000)
            except PlaywrightTimeoutError:
                return None
            tag = modal.locator(
                ".style_recomTags__sFSTU .style_recomTag___PtuB"
            ).first
            try:
                await tag.wait_for(state="visible", timeout=15_000)
            except PlaywrightTimeoutError:
                await self._dismiss_create_overlays(page)
                return None
            category_text = (await tag.inner_text()).strip()
            try:
                await tag.click(timeout=5_000)
            except PlaywrightError:
                try:
                    await tag.evaluate("el => el.click()")
                except PlaywrightError:
                    await self._dismiss_create_overlays(page)
                    return None
            await page.wait_for_timeout(400)
            confirm = modal.locator("button.ecom-g-btn-primary").filter(
                has_text=re.compile(r"^\s*确认\s*$")
            ).first
            if not await confirm.count():
                confirm = modal.locator("button").filter(
                    has_text=re.compile(r"^\s*确认\s*$")
                ).first
            deadline = time.monotonic() + 5
            confirm_ready = False
            while time.monotonic() < deadline:
                try:
                    if await confirm.count() and not await confirm.is_disabled():
                        confirm_ready = True
                        break
                except PlaywrightError:
                    pass
                await asyncio.sleep(0.2)
            if not confirm_ready:
                await self._dismiss_create_overlays(page)
                return None
            try:
                await confirm.click(timeout=5_000)
            except PlaywrightError:
                try:
                    await confirm.evaluate("el => el.click()")
                except PlaywrightError:
                    await self._dismiss_create_overlays(page)
                    return None
            try:
                await modal.wait_for(state="hidden", timeout=8_000)
            except PlaywrightTimeoutError:
                pass
            return category_text or "AI 推荐类目"
        except (ActionError, PlaywrightError):
            # 类目按钮/弹窗在页面重渲染中被替换时不再抛错，交由后续「继续生成」按钮状态判断
            await self._dismiss_create_overlays(page)
            return None

    async def _has_visible(self, locator: Locator) -> bool:
        try:
            for index in range(await locator.count()):
                if await locator.nth(index).is_visible():
                    return True
        except PlaywrightError:
            return False
        return False

    async def _first_visible(
        self, locator: Locator, description: str, timeout_s: float = 10.0
    ) -> Locator:
        deadline = time.monotonic() + timeout_s
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                visible = []
                for index in range(await locator.count()):
                    candidate = locator.nth(index)
                    if await candidate.is_visible():
                        visible.append(candidate)
                if len(visible) == 1:
                    return visible[0]
                if len(visible) > 1:
                    last_error = ActionError(
                        f"{description}需要恰好一个可见元素，实际找到 {len(visible)} 个"
                    )
                    await asyncio.sleep(0.25)
                    continue
            except PlaywrightError as exc:
                last_error = exc
            await asyncio.sleep(0.25)
        raise ActionError(f"{description}未找到唯一可见元素：{last_error or '超时'}")

    async def _fill_stable(
        self,
        page: Page,
        locator_factory: Any,
        value: str,
        description: str,
        timeout_s: float = 10.0,
    ) -> None:
        deadline = time.monotonic() + timeout_s
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                target = await self._first_visible(
                    locator_factory(), description, timeout_s=1.5
                )
                try:
                    await target.evaluate(
                        "el => el.scrollIntoView({block: 'center', inline: 'center'})"
                    )
                except PlaywrightError:
                    pass
                await asyncio.sleep(0.12)
                # 重新解析节点，规避页面重渲染导致旧节点脱离 DOM
                target = await self._first_visible(
                    locator_factory(), description, timeout_s=2
                )
                await target.fill(value, timeout=4_000)
                await target.blur()
                return
            except (ActionError, PlaywrightError) as exc:
                last_error = exc
                await asyncio.sleep(0.35)
        raise ActionError(f"{description}填写失败：{last_error or '元素不可用'}")

    async def _click_stable(
        self,
        page: Page,
        locator_factory: Any,
        description: str,
        timeout_s: float = 12.0,
        require_enabled: bool = True,
    ) -> None:
        deadline = time.monotonic() + timeout_s
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                target = await self._first_visible(
                    locator_factory(), description, timeout_s=1.5
                )
                if require_enabled and await target.is_disabled():
                    last_error = ActionError(f"{description}当前为禁用状态")
                    await asyncio.sleep(0.3)
                    continue
                try:
                    await target.evaluate(
                        "el => el.scrollIntoView({block: 'center', inline: 'center'})"
                    )
                except PlaywrightError:
                    pass
                await asyncio.sleep(0.12)
                # 重新解析节点，规避重渲染后点击到旧坐标或旧节点
                target = await self._first_visible(
                    locator_factory(), description, timeout_s=2
                )
                if require_enabled and await target.is_disabled():
                    last_error = ActionError(f"{description}当前为禁用状态")
                    await asyncio.sleep(0.3)
                    continue
                try:
                    await target.click(timeout=3_500)
                except PlaywrightError:
                    # 兜底：DOM 原生 click，避免页面局部刷新造成的 stability 等待
                    await target.evaluate("el => el.click()")
                return
            except (ActionError, PlaywrightError) as exc:
                last_error = exc
                await asyncio.sleep(0.35)
        raise ActionError(f"{description}点击失败：{last_error or '元素不可用'}")

    async def _settle_create_page(self, page: Page, timeout_s: float = 6.0) -> None:
        deadline = time.monotonic() + timeout_s
        last_text: str | None = None
        stable_ticks = 0
        while time.monotonic() < deadline:
            try:
                text = await page.evaluate(
                    "() => (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 2500)"
                )
            except PlaywrightError:
                await asyncio.sleep(0.3)
                continue
            busy = any(
                keyword in text
                for keyword in ("上传中", "处理中", "生成中", "正在生成", "加载中")
            )
            if not busy and text == last_text:
                stable_ticks += 1
                if stable_ticks >= 2:
                    return
            else:
                stable_ticks = 0
            last_text = text
            await asyncio.sleep(0.35)

    async def _create_page_brief(self, page: Page) -> str:
        try:
            snapshot = await self._read_create_page_snapshot(page)
        except Exception:  # noqa: BLE001 - 仅用于错误补充说明
            return ""
        parts: list[str] = []
        for text in snapshot.get("toasts") or []:
            parts.append(text)
        for dialog in snapshot.get("dialogs") or []:
            text = str(dialog.get("text") or "").strip()
            if text:
                parts.append(f"弹窗：{text[:120]}")
        return "；".join(parts[:4])

    async def _dismiss_create_overlays(self, page: Page) -> bool:
        """关闭意外弹出的素材工具（图片剪裁）等遮挡面板，避免阻断后续步骤。"""
        try:
            body_text = await page.evaluate(
                "() => (document.body.innerText || '')"
            )
        except PlaywrightError:
            return False
        if "素材工具" not in body_text and "图片剪裁" not in body_text:
            return False
        try:
            await page.keyboard.press("Escape")
            await page.wait_for_timeout(250)
            still_open = await page.evaluate(
                "() => { const t = document.body.innerText || ''; return t.includes('素材工具') && t.includes('图片剪裁'); }"
            )
            if not still_open:
                return True
        except PlaywrightError:
            pass
        try:
            return bool(
                await page.evaluate(
                    """() => {
                        const visible = el => {
                            const r = el.getBoundingClientRect();
                            const s = getComputedStyle(el);
                            return r.width > 0 && r.height > 0
                                && s.display !== 'none' && s.visibility !== 'hidden';
                        };
                        const roots = Array.from(document.querySelectorAll('div, section'))
                            .filter(visible)
                            .filter(el => {
                                const t = el.innerText || '';
                                return t.includes('素材工具') && t.includes('图片剪裁');
                            });
                        roots.sort((a, b) => (a.innerText || '').length - (b.innerText || '').length);
                        const root = roots[0];
                        if (!root) return false;
                        const closeCandidates = Array.from(
                            root.querySelectorAll('button, [role=button], span, i, svg')
                        )
                            .filter(visible)
                            .filter(el => {
                                const label = [
                                    el.getAttribute('aria-label') || '',
                                    el.getAttribute('title') || '',
                                    String(el.className || ''),
                                ].join(' ');
                                const text = (el.innerText || '').trim();
                                return /close|关闭/i.test(label) || /^(×|✕|x|X)$/.test(text);
                            });
                        if (closeCandidates.length) {
                            closeCandidates[0].click();
                            return true;
                        }
                        return false;
                    }"""
                )
            )
        except PlaywrightError:
            return False

    @staticmethod
    def _dialog_looks_blocking(dialog: dict[str, Any]) -> bool:
        text = dialog.get("text") or ""
        if any(
            keyword in text
            for keyword in ("生成中", "正在生成", "加载中", "请稍候", "正在提交", "提交中")
        ):
            return False
        return True

    async def _wait_for_create_step2(
        self, page: Page, timeout_ms: int = 90_000
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_ms / 1000
        errors: list[str] = []
        toasts: list[str] = []
        dialogs: list[dict[str, Any]] = []
        last_url = page.url
        while time.monotonic() < deadline:
            await asyncio.sleep(0.6)
            short_input = page.locator('input[placeholder*="建议填写简明准确的标题"]')
            try:
                if await short_input.count() and await short_input.first.is_visible():
                    return {
                        "ready": True,
                        "errors": errors,
                        "toasts": toasts,
                        "dialogs": dialogs,
                        "url": page.url,
                    }
            except PlaywrightError:
                pass
            snapshot = await self._read_create_page_snapshot(page)
            last_url = snapshot.get("url") or page.url
            for text in snapshot.get("errors") or []:
                if text not in errors:
                    errors.append(text)
            for text in snapshot.get("toasts") or []:
                if text not in toasts:
                    toasts.append(text)
            for dialog in snapshot.get("dialogs") or []:
                if self._dialog_looks_blocking(dialog) and dialog not in dialogs:
                    dialogs.append(dialog)
            bad_toasts = [
                toast for toast in toasts if PLATFORM_ERROR_PATTERN.search(toast)
            ]
            if errors or bad_toasts:
                return {
                    "ready": False,
                    "errors": errors + bad_toasts,
                    "toasts": toasts,
                    "dialogs": dialogs,
                    "url": last_url,
                }
            if dialogs:
                return {
                    "ready": False,
                    "errors": [f"出现弹窗：{dialog['text']}" for dialog in dialogs],
                    "toasts": toasts,
                    "dialogs": dialogs,
                    "url": last_url,
                }
        return {
            "ready": False,
            "errors": errors,
            "toasts": toasts,
            "dialogs": dialogs,
            "url": last_url,
        }

    async def _wait_for_create_feedback(
        self, page: Page, timeout_ms: int = 45_000
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_ms / 1000
        dialogs: list[str] = []
        toasts: list[str] = []
        errors: list[str] = []
        confirm_clicks = 0
        last_url = page.url
        start_url = page.url
        while time.monotonic() < deadline:
            await asyncio.sleep(0.4)
            snapshot = await self._read_create_page_snapshot(page)
            last_url = snapshot.get("url") or page.url
            for text in snapshot.get("errors") or []:
                if text not in errors:
                    errors.append(text)
            for text in snapshot.get("toasts") or []:
                if text not in toasts:
                    toasts.append(text)
            body_text = snapshot.get("body_text") or ""
            success_signal = any(
                re.search(r"成功|已提交|已发布|已保存", text) for text in toasts
            ) or bool(
                re.search(
                    r"发布成功|商品发布成功|提交成功|创建成功|已提交审核|发布完成",
                    body_text,
                )
            )
            failed_toasts = [
                text for text in toasts if PLATFORM_ERROR_PATTERN.search(text)
            ]
            if errors:
                return {
                    "outcome": "validation_error",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                    "url": last_url,
                }
            if failed_toasts:
                return {
                    "outcome": "error_toast",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": failed_toasts,
                    "url": last_url,
                }
            visible_dialogs = snapshot.get("dialogs") or []
            if visible_dialogs:
                for dialog in visible_dialogs:
                    text = dialog.get("text") or ""
                    if text and text not in dialogs:
                        dialogs.append(text)
                if success_signal or any(
                    re.search(
                        r"发布成功|提交成功|创建成功|已提交审核",
                        dialog.get("text") or "",
                    )
                    for dialog in visible_dialogs
                ):
                    return {
                        "outcome": "success",
                        "dialogs": dialogs,
                        "toasts": toasts,
                        "errors": errors,
                        "url": last_url,
                    }
                confirm_options = [
                    button
                    for dialog in visible_dialogs
                    for button in dialog.get("buttons") or []
                ]
                if any(button in UPDATE_CONFIRM_NAMES for button in confirm_options):
                    if confirm_clicks >= 3:
                        return {
                            "outcome": "dialog_unhandled",
                            "dialogs": dialogs,
                            "toasts": toasts,
                            "errors": errors,
                            "url": last_url,
                            "unhandled_dialog": "；".join(dialogs),
                        }
                    try:
                        await self._confirm_dialog(page, UPDATE_CONFIRM_NAMES)
                    except ActionError:
                        return {
                            "outcome": "dialog_unhandled",
                            "dialogs": dialogs,
                            "toasts": toasts,
                            "errors": errors,
                            "url": last_url,
                            "unhandled_dialog": "；".join(dialogs),
                        }
                    confirm_clicks += 1
                    await asyncio.sleep(0.3)
                    continue
                if any(
                    self._dialog_looks_blocking(dialog)
                    for dialog in visible_dialogs
                ):
                    return {
                        "outcome": "dialog_unhandled",
                        "dialogs": dialogs,
                        "toasts": toasts,
                        "errors": errors,
                        "url": last_url,
                        "unhandled_dialog": "；".join(dialogs),
                    }
            if success_signal:
                return {
                    "outcome": "success",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                    "url": last_url,
                }
            if "/ffa/g/" not in last_url or (
                last_url != start_url
                and ("product_id=" in last_url or "/list" in last_url)
            ):
                return {
                    "outcome": "navigated",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                    "url": last_url,
                }
        return {
            "outcome": "timeout",
            "dialogs": dialogs,
            "toasts": toasts,
            "errors": errors,
            "url": last_url,
        }

    @staticmethod
    def _extract_product_id(url: str) -> str | None:
        match = re.search(r"(?:product_id|productId|id)=(\d{6,})", url or "")
        return match.group(1) if match else None

    async def _find_product_id_by_title(self, page: Page, title: str) -> str | None:
        query = re.sub(r"\s+", "", title)[:10]
        if not query:
            return None
        rows = await self._open_and_search(query, self.settings.all_list_url)
        for index in range(min(len(rows), 5)):
            info = await self._read_listing_row(rows[index])
            if info["platform_item_id"]:
                return info["platform_item_id"]
        return None

    async def listing_update(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        try:
            data = ListingUpdateData.model_validate(payload)
        except ValidationError as exc:
            raise ActionError(f"商品编辑参数无效：{exc}") from exc

        platform_item_id = data.platform_item_id.strip()
        if not platform_item_id.isdigit():
            raise ActionError("platform_item_id 必须是纯数字的平台商品 ID")
        if data.skus is not None and (
            data.price is not None or data.stock is not None
        ):
            raise ActionError(
                "price/stock 与 skus 不能同时提供：单规格商品用 price/stock，多规格商品用 skus"
            )

        changes: dict[str, Any] = {}
        if data.title is not None:
            title = data.title.strip()
            if not title:
                raise ActionError("title 不能为空")
            weight = self._char_weight(title)
            if not 15 <= weight <= 60:
                raise ActionError(
                    f"商品标题需为 15-60 个字符（8-30 个汉字），当前为 {weight} 个字符"
                )
            changes["title"] = title
        if data.short_title is not None:
            short_title = data.short_title.strip()
            weight = self._char_weight(short_title)
            if weight > 24:
                raise ActionError(
                    f"导购短标题最多 24 个字符（12 个汉字），当前为 {weight} 个字符"
                )
            changes["short_title"] = short_title
        if data.delivery_mode is not None:
            delivery_mode = data.delivery_mode.strip()
            if delivery_mode not in DELIVERY_MODE_OPTIONS:
                raise ActionError(
                    f"delivery_mode 仅支持：{'、'.join(DELIVERY_MODE_OPTIONS)}"
                )
            changes["delivery_mode"] = delivery_mode
        if data.delivery_time is not None:
            delivery_time = data.delivery_time.strip()
            if delivery_time not in DELIVERY_TIME_OPTIONS:
                raise ActionError(
                    f"delivery_time 仅支持：{'、'.join(DELIVERY_TIME_OPTIONS)}"
                )
            changes["delivery_time"] = delivery_time
        if data.price is not None:
            changes["price"] = data.price
        if data.stock is not None:
            changes["stock"] = data.stock

        sku_changes: list[dict[str, Any]] = []
        if data.skus is not None:
            if not data.skus:
                raise ActionError("skus 不能为空数组")
            for item in data.skus:
                if item.price is None and item.stock is None:
                    raise ActionError("skus 中每一项至少提供 price 或 stock 之一")
                sku_changes.append(
                    {
                        "sku_id": item.sku_id.strip() if item.sku_id else None,
                        "merchant_code": item.merchant_code.strip()
                        if item.merchant_code
                        else None,
                        "price": item.price,
                        "stock": item.stock,
                    }
                )

        if not changes and not sku_changes:
            raise ActionError("未提供任何要修改的字段")

        edit_url = (
            f"{self.settings.create_url}?product_id={platform_item_id}&entrance=edit"
        )
        page = await self.session.open(edit_url)
        await self.session.ensure_authenticated()
        await self._wait_for_edit_page(page)
        await self._scroll_page_through(page)
        await self._wait_for_edit_rows(page)
        before = await self._read_edit_form(page)

        if "title" in changes:
            title_input = await self._visible_single(
                page.locator('input[placeholder*="15-60个字符"]'), "商品标题输入框"
            )
            await title_input.scroll_into_view_if_needed()
            await title_input.fill(changes["title"])
            await title_input.blur()
            if (await title_input.input_value()).strip() != changes["title"]:
                raise ActionError("商品标题写入后回读不一致，未继续保存")
        if "short_title" in changes:
            short_input = await self._visible_single(
                page.locator('input[placeholder*="建议填写简明准确的标题"]'),
                "导购短标题输入框",
            )
            await short_input.scroll_into_view_if_needed()
            await short_input.fill(changes["short_title"])
            await short_input.blur()
            if (await short_input.input_value()).strip() != changes["short_title"]:
                raise ActionError("导购短标题写入后回读不一致，未继续保存")
        if "delivery_mode" in changes:
            await self._select_radio_option(page, changes["delivery_mode"], "发货模式")
            await page.wait_for_timeout(300)
        if "delivery_time" in changes:
            await self._select_radio_option(
                page, changes["delivery_time"], "现货发货时间"
            )

        rows = page.locator("tr.ecom-g-table-row")
        targets = self._resolve_sku_targets(before["skus"], changes, sku_changes)
        for row_index, target in targets:
            row = rows.nth(row_index)
            sku_before = before["skus"][row_index]
            if target["price"] is not None:
                await self._fill_sku_price(row, target["price"])
            if target["stock"] is not None:
                await self._fill_sku_stock(
                    page, row, row_index, target["stock"], sku_before
                )

        expected: dict[str, Any] = {
            key: changes[key]
            for key in ("title", "short_title", "delivery_mode", "delivery_time")
            if key in changes
        }
        if targets:
            expected["skus"] = [
                {
                    "sku_id": before["skus"][row_index]["sku_id"],
                    "merchant_code": before["skus"][row_index]["merchant_code"],
                    "price": target["price"],
                    "stock": target["stock"],
                }
                for row_index, target in targets
            ]

        publish = await self._visible_single(
            page.locator("button").filter(has_text=re.compile(r"^\s*发布商品\s*$")),
            "发布商品按钮",
        )
        await publish.scroll_into_view_if_needed()
        await publish.click()
        feedback = await self._wait_for_update_feedback(page)

        await asyncio.sleep(1.0)
        after: dict[str, Any] | None = None
        readback_error: str | None = None
        try:
            page = await self.session.open(edit_url)
            await self.session.ensure_authenticated()
            await self._wait_for_edit_page(page)
            await self._scroll_page_through(page)
            await self._wait_for_edit_rows(page)
            after = await self._read_edit_form(page)
        except (ActionError, PlaywrightError) as exc:
            readback_error = str(exc)

        mismatches = self._compare_update_result(expected, after)
        verified = after is not None and not mismatches
        if verified:
            status = "completed"
            message = "商品修改已保存，并重新打开编辑页回读确认"
        elif feedback["outcome"] in {
            "validation_error",
            "error_toast",
            "dialog_unhandled",
        }:
            status = "failed"
            details = list(feedback.get("errors") or [])
            if (
                feedback["outcome"] == "dialog_unhandled"
                and feedback.get("unhandled_dialog")
            ):
                details.append(
                    f"出现无法自动确认的弹窗：{feedback['unhandled_dialog']}"
                )
            message = (
                "修改未通过平台校验：" + "；".join(details)
                if details
                else "修改未保存成功"
            )
        else:
            status = "unverified"
            parts: list[str] = []
            if readback_error:
                parts.append(f"回读编辑页失败：{readback_error}")
            if mismatches:
                parts.append("回读结果与期望不一致：" + "；".join(mismatches))
            if feedback["outcome"] == "timeout" and not parts:
                parts.append("等待保存结果超时")
            if not parts:
                parts.append("未观察到明确的保存成功信号")
            message = (
                "已点击发布商品，但未确认修改生效："
                + "；".join(parts)
                + "；请先人工核对，勿直接重试"
            )
        return {
            "platform_item_id": platform_item_id,
            "status": status,
            "verified": verified,
            "changes": {
                **changes,
                **({"skus": sku_changes} if sku_changes else {}),
            },
            "before": before,
            "expected": expected,
            "after": after,
            "mismatches": mismatches,
            "save_feedback": feedback,
            "readback_error": readback_error,
            "url": page.url,
            "message": message,
        }

    async def listing_attributes_update(
        self, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_confirm(payload)
        try:
            data = ListingAttributesData.model_validate(payload)
        except ValidationError as exc:
            raise ActionError(f"类目属性修改参数无效：{exc}") from exc

        platform_item_id = data.platform_item_id.strip()
        if not platform_item_id.isdigit():
            raise ActionError("platform_item_id 必须是纯数字的平台商品 ID")
        attributes = {
            str(key).strip(): str(value).strip()
            for key, value in data.attributes.items()
            if str(key).strip()
        }
        if not attributes:
            raise ActionError("attributes 不能为空，至少提供一个类目属性")

        edit_url = (
            f"{self.settings.create_url}?product_id={platform_item_id}&entrance=edit"
        )
        page = await self.session.open(edit_url)
        await self.session.ensure_authenticated()
        await self._wait_for_edit_page(page)
        await self._scroll_page_through(page)
        await self._wait_for_edit_rows(page)
        before = await self._read_edit_attributes(page)
        if not before:
            raise ActionError("商品编辑页未读取到类目属性区域")
        unknown = [label for label in attributes if label not in before]
        if unknown:
            raise ActionError(
                "商品编辑页不存在这些类目属性："
                + "、".join(unknown)
                + "；当前可选属性："
                + "、".join(before.keys())
            )

        expected: dict[str, str] = {}
        for label, value in attributes.items():
            if (before.get(label) or "").strip() == value:
                expected[label] = value
                continue
            actual = await self._set_edit_attribute(page, label, value)
            expected[label] = actual

        publish = await self._visible_single(
            page.locator("button").filter(has_text=re.compile(r"^\s*发布商品\s*$")),
            "发布商品按钮",
        )
        await publish.scroll_into_view_if_needed()
        await publish.click()
        feedback = await self._wait_for_update_feedback(page)

        await asyncio.sleep(1.0)
        after: dict[str, str] | None = None
        readback_error: str | None = None
        try:
            page = await self.session.open(edit_url)
            await self.session.ensure_authenticated()
            await self._wait_for_edit_page(page)
            await self._scroll_page_through(page)
            await self._wait_for_edit_rows(page)
            after = await self._read_edit_attributes(page)
        except (ActionError, PlaywrightError) as exc:
            readback_error = str(exc)

        mismatches: list[str] = []
        if after is not None:
            for label, value in expected.items():
                actual = (after.get(label) or "").strip()
                if actual != value:
                    mismatches.append(f"{label}：期望 {value!r}，回读 {actual!r}")
        verified = after is not None and not mismatches
        if verified:
            status = "completed"
            message = "商品类目属性已保存，并重新打开编辑页回读确认"
        elif feedback["outcome"] in {
            "validation_error",
            "error_toast",
            "dialog_unhandled",
        }:
            status = "failed"
            details = list(feedback.get("errors") or [])
            if (
                feedback["outcome"] == "dialog_unhandled"
                and feedback.get("unhandled_dialog")
            ):
                details.append(
                    f"出现无法自动确认的弹窗：{feedback['unhandled_dialog']}"
                )
            message = (
                "类目属性修改未通过平台校验：" + "；".join(details)
                if details
                else "类目属性修改未保存成功"
            )
        else:
            status = "unverified"
            parts: list[str] = []
            if readback_error:
                parts.append(f"回读编辑页失败：{readback_error}")
            if mismatches:
                parts.append("回读结果与期望不一致：" + "；".join(mismatches))
            if feedback["outcome"] == "timeout" and not parts:
                parts.append("等待保存结果超时")
            if not parts:
                parts.append("未观察到明确的保存成功信号")
            message = (
                "已点击发布商品，但未确认类目属性修改生效："
                + "；".join(parts)
                + "；请先人工核对，勿直接重试"
            )
        return {
            "platform_item_id": platform_item_id,
            "status": status,
            "verified": verified,
            "changes": {"attributes": attributes},
            "before_attributes": before,
            "expected": expected,
            "after_attributes": after,
            "mismatches": mismatches,
            "save_feedback": feedback,
            "readback_error": readback_error,
            "url": page.url,
            "message": message,
        }

    async def _read_edit_attributes(self, page: Page) -> dict[str, str]:
        raw = await page.evaluate(
            """() => {
                const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
                const result = {};
                for (const item of document.querySelectorAll(
                    '.style_categoryPropertiesItemNew__kP5wv'
                )) {
                    const field = item.querySelector('[attr-field-id]');
                    if (!field) continue;
                    const label = (field.getAttribute('attr-field-id') || '').trim();
                    if (!label) continue;
                    const input = field.querySelector('input.ecom-g-input');
                    if (input) {
                        result[label] = String(input.value || '').trim();
                        continue;
                    }
                    const select = field.querySelector('.ecom-g-select');
                    if (select) {
                        const selected = select.querySelector(
                            '.ecom-g-select-selection-item'
                        );
                        result[label] = selected ? compact(selected) : '';
                        continue;
                    }
                    result[label] = '';
                }
                return result;
            }"""
        )
        return raw

    async def _set_edit_attribute(
        self, page: Page, label: str, value: str
    ) -> str:
        escaped = label.replace('"', '\\"')
        item = await self._visible_single(
            page.locator(
                f'.style_categoryPropertiesItemNew__kP5wv:has([attr-field-id="{escaped}"])'
            ),
            f"类目属性“{label}”",
        )
        text_inputs = item.locator("input.ecom-g-input")
        if await text_inputs.count() > 0:
            input_el = await self._visible_single(
                text_inputs, f"类目属性“{label}”输入框"
            )
            await input_el.scroll_into_view_if_needed()
            await input_el.fill(value)
            await input_el.blur()
            await page.wait_for_timeout(200)
            actual = (await input_el.input_value()).strip()
            if actual != value:
                raise ActionError(
                    f"类目属性“{label}”写入后回读不一致（当前：{actual!r}）"
                )
            return actual

        select_el = item.locator(".ecom-g-select")
        if await select_el.count() > 0:
            select = await self._visible_single(
                select_el, f"类目属性“{label}”下拉框"
            )
            await select.scroll_into_view_if_needed()
            search = select.locator("input.ecom-g-select-selection-search-input")
            await select.click()
            await page.wait_for_timeout(300)
            if await search.count() > 0 and value.strip():
                try:
                    await search.first.fill(value.strip())
                    await page.wait_for_timeout(500)
                except PlaywrightError:
                    pass
            options = page.locator(
                ".ecom-g-select-dropdown:visible .ecom-g-select-item-option"
            )
            try:
                await options.first.wait_for(state="visible", timeout=5_000)
            except PlaywrightTimeoutError:
                raise ActionError(
                    f"类目属性“{label}”下拉未出现候选选项（输入：{value}）"
                ) from None
            texts: list[str] = []
            for index in range(await options.count()):
                option = options.nth(index)
                if await option.is_visible():
                    texts.append((await option.inner_text()).strip())
            target = value.strip()
            exact = [i for i, text in enumerate(texts) if text == target]
            partial = [i for i, text in enumerate(texts) if target and target in text]
            matches = exact or partial
            if not matches:
                raise ActionError(
                    f"类目属性“{label}”未匹配到“{value}”，当前候选："
                    + ("、".join(texts[:15]) or "无")
                )
            if len(matches) > 1 and not exact:
                raise ActionError(
                    f"类目属性“{label}”匹配到多个候选："
                    + "、".join(texts[i] for i in matches)
                )
            await options.nth(matches[0]).click()
            await page.wait_for_timeout(300)
            visible_options = page.locator(
                ".ecom-g-select-dropdown:visible .ecom-g-select-item-option"
            )
            if await visible_options.count() > 0:
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(150)
            after = await self._read_edit_attributes(page)
            actual = (after.get(label) or "").strip()
            if not actual:
                raise ActionError(f"类目属性“{label}”选择后未读回选中值")
            return actual

        raise ActionError(f"类目属性“{label}”未找到可填写的输入框或下拉框")

    @staticmethod
    def _char_weight(text: str) -> int:
        return sum(1 if ord(char) < 128 else 2 for char in text)

    @staticmethod
    def _format_number(value: float) -> str:
        number = float(value)
        if number.is_integer():
            return str(int(number))
        return f"{number:.2f}".rstrip("0").rstrip(".")

    async def _scroll_page_through(self, page: Page) -> None:
        await page.evaluate(
            """async () => {
                const step = Math.max(window.innerHeight * 0.8, 400);
                const height = Math.max(
                    document.body.scrollHeight,
                    document.documentElement.scrollHeight
                );
                for (let y = 0; y <= height; y += step) {
                    window.scrollTo(0, y);
                    await new Promise(resolve => setTimeout(resolve, 120));
                }
                window.scrollTo(0, 0);
                await new Promise(resolve => setTimeout(resolve, 300));
            }"""
        )

    async def _wait_for_edit_page(self, page: Page) -> None:
        try:
            await page.wait_for_function(
                """() => {
                    const input = document.querySelector(
                        'input[placeholder*="15-60个字符"]'
                    );
                    return !!input && (input.value || '').trim().length > 0;
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("商品编辑页加载超时，未读取到商品标题") from None

    async def _wait_for_edit_rows(self, page: Page) -> None:
        try:
            await page.wait_for_function(
                "() => document.querySelectorAll('tr.ecom-g-table-row').length > 0",
                timeout=10_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(
                "商品编辑页未加载出规格价格库存行，无法修改规格价格与库存"
            ) from None

    async def _read_edit_form(self, page: Page) -> dict[str, Any]:
        raw = await page.evaluate(
            """() => {
                const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
                const titleInput = document.querySelector(
                    'input[placeholder*="15-60个字符"]'
                );
                const shortInput = document.querySelector(
                    'input[placeholder*="建议填写简明准确的标题"]'
                );
                const checkedRadios = Array.from(
                    document.querySelectorAll('label.ecom-g-radio-wrapper')
                )
                    .filter(el => /checked/.test(String(el.className || '')))
                    .map(el => compact(el));
                const rows = Array.from(
                    document.querySelectorAll('tr.ecom-g-table-row')
                ).map(row => {
                    const priceInput = row.querySelector(
                        'td.attr-column-field_price input'
                    );
                    const stockCell = row.querySelector(
                        'td.attr-column-field_stock_info'
                    );
                    const salableCell = row.querySelector(
                        'td.attr-column-field_salable_stock_info'
                    );
                    const skuIdCell = row.querySelector(
                        'td.attr-column-field_sku_id'
                    );
                    const codeInput = row.querySelector(
                        'td.attr-column-field_code input'
                    );
                    const stockText = stockCell ? compact(stockCell) : '';
                    const salableText = salableCell ? compact(salableCell) : '';
                    const stockMatch = stockText.match(/^\\d+/);
                    const salableMatch = salableText.match(/^\\d+/);
                    return {
                        sku_id: skuIdCell ? compact(skuIdCell) : '',
                        merchant_code: codeInput
                            ? String(codeInput.value || '').trim()
                            : '',
                        price: priceInput ? String(priceInput.value || '').trim() : '',
                        stock: stockMatch ? Number(stockMatch[0]) : null,
                        salable_stock: salableMatch ? Number(salableMatch[0]) : null,
                    };
                });
                return {
                    title: titleInput ? String(titleInput.value || '').trim() : '',
                    short_title: shortInput
                        ? String(shortInput.value || '').trim()
                        : '',
                    checked_radios: checkedRadios,
                    rows,
                };
            }"""
        )
        delivery_mode = next(
            (text for text in raw["checked_radios"] if text in DELIVERY_MODE_OPTIONS),
            None,
        )
        delivery_time = next(
            (text for text in raw["checked_radios"] if text in DELIVERY_TIME_OPTIONS),
            None,
        )
        skus: list[dict[str, Any]] = []
        for row in raw["rows"]:
            price_raw = row["price"]
            try:
                price_value: float | str | None = float(price_raw)
            except ValueError:
                price_value = price_raw or None
            skus.append(
                {
                    "sku_id": row["sku_id"] or None,
                    "merchant_code": row["merchant_code"] or None,
                    "price": price_value,
                    "stock": row["stock"],
                    "salable_stock": row["salable_stock"],
                }
            )
        return {
            "title": raw["title"],
            "short_title": raw["short_title"],
            "delivery_mode": delivery_mode,
            "delivery_time": delivery_time,
            "skus": skus,
        }

    async def _select_radio_option(
        self, page: Page, text: str, description: str
    ) -> None:
        option = await self._visible_single(
            page.locator("label.ecom-g-radio-wrapper").filter(
                has_text=re.compile(rf"^\s*{re.escape(text)}\s*$")
            ),
            f"{description}选项“{text}”",
        )
        class_name = await option.get_attribute("class") or ""
        if "ecom-g-radio-wrapper-checked" in class_name:
            return
        if "ecom-g-radio-wrapper-disabled" in class_name:
            raise ActionError(f"{description}“{text}”在当前商品为置灰不可选状态")
        await option.scroll_into_view_if_needed()
        await option.click()
        try:
            await page.wait_for_function(
                """text => Array.from(
                    document.querySelectorAll('label.ecom-g-radio-wrapper')
                ).some(el => /checked/.test(String(el.className || ''))
                    && (el.innerText || '').replace(/\\s+/g, ' ').trim() === text)""",
                arg=text,
                timeout=3_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(f"{description}“{text}”点击后未进入选中状态") from None

    def _resolve_sku_targets(
        self,
        before_skus: list[dict[str, Any]],
        changes: dict[str, Any],
        sku_changes: list[dict[str, Any]],
    ) -> list[tuple[int, dict[str, Any]]]:
        targets: list[tuple[int, dict[str, Any]]] = []
        if sku_changes:
            used: set[int] = set()
            for change in sku_changes:
                sku_id = change["sku_id"]
                merchant_code = change["merchant_code"]
                if not sku_id and not merchant_code:
                    if len(before_skus) != 1:
                        raise ActionError(
                            "商品有多个规格，skus 中每一项必须提供 sku_id 或 merchant_code"
                        )
                    matches = [0]
                else:
                    matches = [
                        index
                        for index, sku in enumerate(before_skus)
                        if (sku_id and sku["sku_id"] == sku_id)
                        or (
                            merchant_code
                            and sku["merchant_code"] == merchant_code
                        )
                    ]
                if not matches:
                    available = "；".join(
                        f"sku_id={sku['sku_id']}，商家编码={sku['merchant_code'] or '空'}"
                        for sku in before_skus
                    )
                    raise ActionError(
                        f"未找到匹配规格（sku_id={sku_id}，商家编码={merchant_code}）；"
                        f"页面现有规格：{available}"
                    )
                if len(matches) > 1:
                    raise ActionError(
                        f"规格标识匹配到 {len(matches)} 个规格，请提供唯一的 sku_id"
                    )
                index = matches[0]
                if index in used:
                    raise ActionError("skus 中包含重复的规格，未执行修改")
                used.add(index)
                targets.append(
                    (index, {"price": change["price"], "stock": change["stock"]})
                )
            return targets

        if "price" in changes or "stock" in changes:
            if len(before_skus) != 1:
                raise ActionError(
                    f"商品有 {len(before_skus)} 个规格，请使用 skus 按 sku_id 或 merchant_code 指定规格"
                )
            targets.append(
                (0, {"price": changes.get("price"), "stock": changes.get("stock")})
            )
        return targets

    async def _fill_sku_price(self, row: Locator, price: float) -> None:
        price_input = await self._visible_single(
            row.locator("td.attr-column-field_price input"), "规格价格输入框"
        )
        await price_input.scroll_into_view_if_needed()
        expected_value = self._format_number(price)
        await price_input.fill(expected_value)
        await price_input.blur()
        actual_raw = (await price_input.input_value()).strip()
        try:
            actual = float(actual_raw)
        except ValueError:
            actual = None
        if actual is None or abs(actual - price) > 1e-6:
            raise ActionError(
                f"规格价格填写后回读为“{actual_raw}”，与期望价格 {expected_value} 不一致"
            )

    async def _fill_sku_stock(
        self,
        page: Page,
        row: Locator,
        row_index: int,
        target_stock: int,
        sku_before: dict[str, Any],
    ) -> None:
        current_stock = sku_before["stock"]
        if not isinstance(current_stock, int):
            raise ActionError("无法读取当前规格现货库存，未执行库存修改")
        delta = target_stock - current_stock
        if delta == 0:
            return
        salable_before = sku_before.get("salable_stock")
        if not isinstance(salable_before, int):
            raise ActionError("无法读取当前可售库存，未执行库存修改")
        stock_cell = row.locator("td.attr-column-field_stock_info")
        direction = "增" if delta > 0 else "减"
        option = await self._visible_single(
            stock_cell.locator("label.ecom-g-radio-button-wrapper").filter(
                has_text=re.compile(rf"^\s*{direction}\s*$")
            ),
            f"库存{direction}按钮",
        )
        class_name = await option.get_attribute("class") or ""
        if "ecom-g-radio-button-wrapper-checked" not in class_name:
            await option.scroll_into_view_if_needed()
            await option.click()
        stock_input = await self._visible_single(
            stock_cell.locator('input[type="number"]'), "库存数量输入框"
        )
        await stock_input.scroll_into_view_if_needed()
        await stock_input.fill(str(abs(delta)))
        await stock_input.blur()
        expected_salable = salable_before + delta
        try:
            await page.wait_for_function(
                """({ rowIndex, expected }) => {
                    const rows = document.querySelectorAll('tr.ecom-g-table-row');
                    const cell = rows[rowIndex] && rows[rowIndex].querySelector(
                        'td.attr-column-field_salable_stock_info'
                    );
                    if (!cell) return false;
                    const text = (cell.innerText || '').replace(/\\s+/g, ' ').trim();
                    const match = text.match(/^(\\d+)/);
                    return !!match && Number(match[1]) === expected;
                }""",
                arg={"rowIndex": row_index, "expected": expected_salable},
                timeout=3_000,
            )
        except PlaywrightTimeoutError:
            cell_text = (await stock_cell.inner_text()).strip()
            raise ActionError(
                f"填写库存{direction} {abs(delta)} 后，可售库存未变为预期的 "
                f"{expected_salable}（库存单元格：{cell_text}）"
            ) from None

    async def _wait_for_update_feedback(
        self, page: Page, timeout_ms: int = 30_000
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_ms / 1000
        dialogs: list[str] = []
        toasts: list[str] = []
        errors: list[str] = []
        confirm_clicks = 0
        last_url = page.url
        while time.monotonic() < deadline:
            await asyncio.sleep(0.3)
            try:
                state = await page.evaluate(
                    """() => {
                        const compact = el => (el.innerText || '')
                            .replace(/\\s+/g, ' ').trim();
                        const visible = el => {
                            const rect = el.getBoundingClientRect();
                            const style = getComputedStyle(el);
                            return rect.width > 0 && rect.height > 0
                                && style.display !== 'none'
                                && style.visibility !== 'hidden'
                                && style.opacity !== '0';
                        };
                        const dialogs = Array.from(
                            document.querySelectorAll('[role=dialog]')
                        )
                            .filter(visible)
                            .map(el => ({
                                text: compact(el).slice(0, 500),
                                buttons: Array.from(
                                    el.querySelectorAll('button, [role=button], a')
                                )
                                    .filter(visible)
                                    .map(compact)
                                    .filter(text => text.length > 0 && text.length <= 20),
                            }));
                        const toasts = Array.from(
                            document.querySelectorAll(
                                '.ecom-g-message, .ecom-g-message-notice-content, '
                                + '.ecom-g-notification, [class*="toast"], '
                                + '[class*="Toast"], [role=alert]'
                            )
                        )
                            .filter(visible)
                            .map(el => compact(el).slice(0, 200))
                            .filter(text => text.length > 0);
                        const errors = Array.from(
                            document.querySelectorAll(
                                '.ecom-g-form-item-explain-error, '
                                + '[class*="explain-error"]'
                            )
                        )
                            .filter(visible)
                            .map(el => compact(el).slice(0, 200))
                            .filter(text => text.length > 0);
                        return {
                            url: location.href,
                            dialogs,
                            toasts: Array.from(new Set(toasts)),
                            errors: Array.from(new Set(errors)),
                            body_text: ((document.body && document.body.innerText) || '')
                                .replace(/\\s+/g, ' ')
                                .slice(0, 3000),
                        };
                    }"""
                )
            except PlaywrightError:
                await asyncio.sleep(0.5)
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout=5_000)
                except PlaywrightError:
                    pass
                continue

            last_url = state["url"]
            for text in state["errors"]:
                if text not in errors:
                    errors.append(text)
            for text in state["toasts"]:
                if text not in toasts:
                    toasts.append(text)

            if state["dialogs"]:
                for dialog in state["dialogs"]:
                    text = dialog["text"]
                    if text and text not in dialogs:
                        dialogs.append(text)
                confirm_options = [
                    button
                    for dialog in state["dialogs"]
                    for button in dialog["buttons"]
                ]
                if any(button in UPDATE_CONFIRM_NAMES for button in confirm_options):
                    if confirm_clicks >= 3:
                        return {
                            "outcome": "dialog_unhandled",
                            "dialogs": dialogs,
                            "toasts": toasts,
                            "errors": errors,
                            "url": last_url,
                            "unhandled_dialog": "；".join(dialogs),
                        }
                    try:
                        await self._confirm_dialog(page, UPDATE_CONFIRM_NAMES)
                    except ActionError:
                        return {
                            "outcome": "dialog_unhandled",
                            "dialogs": dialogs,
                            "toasts": toasts,
                            "errors": errors,
                            "url": last_url,
                            "unhandled_dialog": "；".join(dialogs),
                        }
                    confirm_clicks += 1
                    await asyncio.sleep(0.3)
                    continue
                return {
                    "outcome": "dialog_unhandled",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                    "url": last_url,
                    "unhandled_dialog": "；".join(dialogs),
                }

            if errors:
                return {
                    "outcome": "validation_error",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                    "url": last_url,
                }
            if any(
                re.search(r"成功|已提交|已发布|已保存|修改完成", text)
                for text in toasts
            ) or re.search(
                r"发布成功|修改成功|提交成功|保存成功|线上商品数据已更新",
                state.get("body_text", ""),
            ):
                return {
                    "outcome": "success",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                    "url": last_url,
                }
            failed_toasts = [
                text
                for text in toasts
                if re.search(
                    r"失败|错误|不能|不可|超出|至少|最多|请填写|请输入|格式|异常",
                    text,
                )
            ]
            if failed_toasts:
                return {
                    "outcome": "error_toast",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": failed_toasts,
                    "url": last_url,
                }
            if "/ffa/g/create" not in state["url"]:
                return {
                    "outcome": "navigated",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                    "url": last_url,
                }

        return {
            "outcome": "timeout",
            "dialogs": dialogs,
            "toasts": toasts,
            "errors": errors,
            "url": last_url,
        }

    def _compare_update_result(
        self, expected: dict[str, Any], after: dict[str, Any] | None
    ) -> list[str]:
        if after is None:
            return ["未能重新读取编辑页"]
        mismatches: list[str] = []
        if "title" in expected and after.get("title") != expected["title"]:
            mismatches.append(
                f"商品标题期望“{expected['title']}”，实际“{after.get('title')}”"
            )
        if "short_title" in expected and (after.get("short_title") or "") != (
            expected["short_title"] or ""
        ):
            mismatches.append(
                f"导购短标题期望“{expected['short_title']}”，"
                f"实际“{after.get('short_title') or ''}”"
            )
        if "delivery_mode" in expected and after.get("delivery_mode") != expected[
            "delivery_mode"
        ]:
            mismatches.append(
                f"发货模式期望“{expected['delivery_mode']}”，"
                f"实际“{after.get('delivery_mode')}”"
            )
        if "delivery_time" in expected and after.get("delivery_time") != expected[
            "delivery_time"
        ]:
            mismatches.append(
                f"现货发货时间期望“{expected['delivery_time']}”，"
                f"实际“{after.get('delivery_time')}”"
            )
        if "skus" in expected:
            after_skus = after.get("skus") or []
            for want in expected["skus"]:
                got = None
                if want.get("sku_id"):
                    got = next(
                        (sku for sku in after_skus if sku.get("sku_id") == want["sku_id"]),
                        None,
                    )
                if got is None and want.get("merchant_code"):
                    got = next(
                        (
                            sku
                            for sku in after_skus
                            if sku.get("merchant_code") == want["merchant_code"]
                        ),
                        None,
                    )
                if got is None and len(after_skus) == 1:
                    got = after_skus[0]
                label = want.get("sku_id") or want.get("merchant_code") or "规格"
                if got is None:
                    mismatches.append(f"回读编辑页未找到规格 {label}")
                    continue
                if want.get("price") is not None:
                    try:
                        price_ok = (
                            abs(float(got.get("price")) - float(want["price"])) <= 1e-6
                        )
                    except (TypeError, ValueError):
                        price_ok = False
                    if not price_ok:
                        mismatches.append(
                            f"规格 {label} 价格期望 {want['price']}，"
                            f"实际 {got.get('price')}"
                        )
                if want.get("stock") is not None and got.get("stock") != want["stock"]:
                    mismatches.append(
                        f"规格 {label} 库存期望 {want['stock']}，"
                        f"实际 {got.get('stock')}"
                    )
        return mismatches

    async def listing_publish(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        platform_item_id = self._required_string(payload, "platform_item_id")
        return await self._change_listing_state(
            platform_item_id,
            action_names=("提交审核", "发布"),
            success_markers=("审核中", "待审核"),
            confirm_names=("确认提交", "提交审核", "确定", "确认"),
        )

    async def listing_off_shelf(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        return await self._change_batch(
            payload,
            action_names=("下架",),
            success_markers=("已下架",),
            confirm_names=("仍要下架", "立即下架", "确认下架", "确定", "确认"),
            list_url=self.settings.selling_list_url,
            expect_removed=True,
        )

    async def listing_on_shelf(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        return await self._change_batch(
            payload,
            action_names=("上架",),
            success_markers=("售卖中", "出售中", "在售"),
            confirm_names=("立即上架", "确认上架", "确定", "确认"),
            list_url=self.settings.off_shelf_list_url,
            expect_removed=True,
        )

    async def order_pending_ship(self, payload: dict[str, Any]) -> dict[str, Any]:
        max_pages = self._order_max_pages(payload)
        page = await self._open_orders_page()
        tab_total = await self._select_order_tab(page, ORDER_TAB_PENDING_SHIP)
        return await self._collect_order_tab(
            page, ORDER_TAB_PENDING_SHIP, tab_total, max_pages
        )

    async def order_list(self, payload: dict[str, Any]) -> dict[str, Any]:
        status = payload.get("status")
        if not isinstance(status, str) or not status.strip():
            raise ActionError(
                "status 必填且只能填一个订单状态，可选："
                + "、".join(ORDER_STATUS_TABS)
            )
        tab = self._normalize_order_tab(status)
        max_pages = self._order_max_pages(payload)
        page = await self._open_orders_page()
        tab_total = await self._select_order_tab(page, tab)
        return await self._collect_order_tab(page, tab, tab_total, max_pages)

    @staticmethod
    def _order_max_pages(payload: dict[str, Any]) -> int:
        max_pages = payload.get("max_pages", 50)
        if (
            isinstance(max_pages, bool)
            or not isinstance(max_pages, int)
            or max_pages < 1
        ):
            raise ActionError("max_pages 必须是正整数")
        return min(max_pages, 200)

    @staticmethod
    def _normalize_order_tab(status: str) -> str:
        text = status.strip()
        alias = ORDER_STATUS_ALIASES.get(text) or ORDER_STATUS_ALIASES.get(text.lower())
        if alias:
            return alias
        for tab in ORDER_STATUS_TABS:
            if text.lower() == tab.lower():
                return tab
        raise ActionError(
            f"不支持的订单状态“{status}”，可选："
            + "、".join(ORDER_STATUS_TABS)
        )

    async def _collect_order_tab(
        self, page: Page, tab: str, tab_total: int | None, max_pages: int
    ) -> dict[str, Any]:
        orders: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        pages_read = 0
        complete = False
        for page_index in range(1, max_pages + 1):
            pages_read = page_index
            page_orders = await self._read_order_page(page)
            for order in page_orders:
                order_id = order.get("order_id")
                if order_id and order_id in seen_ids:
                    continue
                if order_id:
                    seen_ids.add(order_id)
                orders.append(order)
            if tab_total is not None and len(orders) >= tab_total:
                complete = True
                break
            next_button = page.locator(
                ".aurora-pagination-next, .aurora-pagination-item-next"
            )
            if await next_button.count() == 0:
                complete = tab_total is None or len(orders) >= tab_total
                break
            button = next_button.first
            class_name = await button.get_attribute("class") or ""
            aria_disabled = await button.get_attribute("aria-disabled")
            if "disabled" in class_name or aria_disabled == "true":
                complete = tab_total is None or len(orders) >= tab_total
                break
            first_before = page_orders[0]["order_id"] if page_orders else None
            await button.click()
            await page.wait_for_timeout(500)
            try:
                await page.wait_for_function(
                    """oldFirst => {
                        const rows = document.querySelectorAll(
                            'table tbody tr.aurora-table-row-level-0'
                        );
                        if (!rows.length) return false;
                        const first = rows[0].getAttribute('data-row-key') || '';
                        return !!first && first !== oldFirst;
                    }""",
                    arg=first_before,
                    timeout=10_000,
                )
            except PlaywrightTimeoutError:
                raise ActionError(
                    f"{tab}订单翻到第 {page_index + 1} 页超时"
                ) from None
            await self._wait_order_list_settled(page)

        label = "" if tab == ORDER_TAB_ALL else tab
        if not orders:
            if tab_total in (None, 0):
                message = f"暂无{label}订单"
            else:
                message = (
                    f"{tab}标签显示 {tab_total} 条，但未读取到订单数据（页面可能未加载完成）"
                )
        else:
            message = f"共 {len(orders)} 条{label}订单"
            if tab_total is not None and len(orders) < tab_total:
                message += (
                    f"（{tab}标签显示 {tab_total} 条，实际读取 {len(orders)} 条，可能还有更多）"
                )
            elif not complete:
                message += "（达到页数上限，可能还有更多）"
        return {
            "url": page.url,
            "tab": tab,
            "total_from_tab": tab_total,
            "count": len(orders),
            "pages_read": pages_read,
            "complete": complete,
            "orders": orders,
            "message": message,
        }

    async def order_detail(self, payload: dict[str, Any]) -> dict[str, Any]:
        order_id = payload.get("order_id")
        order_id = str(order_id).strip() if order_id is not None else ""
        if not re.fullmatch(r"\d{5,}", order_id):
            raise ActionError("order_id 必须是纯数字的平台订单编号")
        page = await self.session.open(
            f"{self.settings.order_detail_url}?id={order_id}"
        )
        await self.session.ensure_authenticated()
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('订单编号') && text.includes('交易信息');
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(f"订单详情页加载超时（订单 {order_id}）") from None
        await page.wait_for_timeout(500)
        text = await self._visible_page_text(page)
        return {
            "url": page.url,
            "order_id": order_id,
            "order": self._parse_order_detail_text(order_id, text),
            "text": text[:8000],
        }

    async def aftersale_list(self, payload: dict[str, Any]) -> dict[str, Any]:
        status_raw = payload.get("status", AFTERSALE_STATUS_ALL)
        if not isinstance(status_raw, str) or not status_raw.strip():
            raise ActionError(
                "status 必须是字符串，可选："
                + "、".join(AFTERSALE_STATUS_OPTIONS)
            )
        status = self._normalize_aftersale_status(status_raw)
        max_pages = self._order_max_pages(payload)
        page = await self.session.open(self.settings.aftersale_list_url)
        await self.session.ensure_authenticated()
        try:
            await page.wait_for_function(
                """() => document.querySelectorAll('.item-y3c2IR').length > 0
                    || /共\\s*\\d+\\s*条售后单|暂无数据/.test(
                        (document.body && document.body.innerText) || '')""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("售后工作台加载超时，未找到售后单列表") from None
        await page.wait_for_timeout(500)
        if status != AFTERSALE_STATUS_ALL:
            item = await self._visible_single(
                page.locator(".item-y3c2IR").filter(
                    has_text=re.compile(
                        rf"^\s*{re.escape(status)}(?:\s*\d+)?\s*$"
                    )
                ),
                f"售后快捷筛选“{status}”",
            )
            await item.click()
            await page.wait_for_timeout(300)
            query = await self._visible_single(
                page.locator("button").filter(
                    has_text=re.compile(r"^\s*查询\s*$")
                ),
                "售后查询按钮",
            )
            await query.click()
            await page.wait_for_timeout(500)
            try:
                await page.wait_for_function(
                    """() => !document.querySelector(
                        '.aurora-spin-spinning, .aurora-table-loading, '
                        + '[class*="table-loading"]'
                    )""",
                    timeout=8_000,
                )
            except PlaywrightTimeoutError:
                pass
            await page.wait_for_timeout(300)
        await self._wait_order_list_settled(page)
        total = await page.evaluate(
            """() => {
                const el = document.querySelector('.aurora-pagination-total-text');
                const m = ((el && el.innerText) || '').match(/共\\s*(\\d+)\\s*条/);
                return m ? Number(m[1]) : null;
            }"""
        )
        aftersales: list[dict[str, Any]] = []
        seen: set[str] = set()
        pages_read = 0
        complete = False
        for page_index in range(1, max_pages + 1):
            pages_read = page_index
            page_items = await self._read_aftersale_page(page)
            for item in page_items:
                after_sale_id = item.get("after_sale_id")
                if after_sale_id and after_sale_id in seen:
                    continue
                if after_sale_id:
                    seen.add(after_sale_id)
                aftersales.append(item)
            if total is not None and len(aftersales) >= total:
                complete = True
                break
            next_button = page.locator(".aurora-pagination-next")
            if await next_button.count() == 0:
                complete = total is None or len(aftersales) >= total
                break
            button = next_button.first
            class_name = await button.get_attribute("class") or ""
            if "disabled" in class_name:
                complete = total is None or len(aftersales) >= total
                break
            first_before = page_items[0]["after_sale_id"] if page_items else None
            await button.click()
            await page.wait_for_timeout(500)
            try:
                await page.wait_for_function(
                    """oldId => {
                        const rows = document.querySelectorAll(
                            'table tbody tr.aurora-table-row-level-0'
                        );
                        if (!rows.length) return false;
                        const key = rows[0].getAttribute('data-row-key') || '';
                        return !!key && key !== ('parent_' + oldId) && key !== oldId;
                    }""",
                    arg=first_before,
                    timeout=10_000,
                )
            except PlaywrightTimeoutError:
                raise ActionError(
                    f"售后单列表翻到第 {page_index + 1} 页超时"
                ) from None
            await self._wait_order_list_settled(page)

        label = "" if status == AFTERSALE_STATUS_ALL else status
        if not aftersales:
            if total in (None, 0):
                message = f"暂无{label}售后单" if label else "暂无售后单"
            else:
                message = (
                    f"{status}筛选显示 {total} 条，但未读取到售后单数据（页面可能未加载完成）"
                )
        else:
            message = (
                f"共 {len(aftersales)} 条{label}售后单"
                if label
                else f"共 {len(aftersales)} 条售后单"
            )
            if total is not None and len(aftersales) < total:
                message += (
                    f"（页面显示共 {total} 条，实际读取 {len(aftersales)} 条，可能还有更多）"
                )
            elif not complete:
                message += "（达到页数上限，可能还有更多）"
        return {
            "url": page.url,
            "status": status,
            "total_from_page": total,
            "count": len(aftersales),
            "pages_read": pages_read,
            "complete": complete,
            "aftersales": aftersales,
            "message": message,
        }

    async def aftersale_detail(self, payload: dict[str, Any]) -> dict[str, Any]:
        after_sale_id = payload.get("after_sale_id")
        after_sale_id = (
            str(after_sale_id).strip() if after_sale_id is not None else ""
        )
        if not re.fullmatch(r"\d{5,}", after_sale_id):
            raise ActionError("after_sale_id 必须是纯数字的平台售后编号")
        page = await self.session.open(
            f"{self.settings.aftersale_detail_url}"
            f"?aftersale_id={after_sale_id}&source=aftersale_workbench_list"
        )
        await self.session.ensure_authenticated()
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('售后编号')
                        && (text.includes('售后信息') || text.includes('售后记录'));
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(
                f"售后详情页加载超时（售后编号 {after_sale_id}）"
            ) from None
        await page.wait_for_timeout(500)
        text = await self._visible_page_text(page)
        return {
            "url": page.url,
            "after_sale_id": after_sale_id,
            "aftersale": self._parse_aftersale_detail_text(after_sale_id, text),
            "text": text[:10000],
        }

    async def aftersale_approve_refund(
        self, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_confirm(payload)
        after_sale_id = str(payload.get("after_sale_id") or "").strip()
        if not re.fullmatch(r"\d{5,}", after_sale_id):
            raise ActionError("after_sale_id 必须是纯数字的平台售后编号")
        page = await self.session.open(
            f"{self.settings.aftersale_detail_url}"
            f"?aftersale_id={after_sale_id}&source=aftersale_workbench_list"
        )
        await self.session.ensure_authenticated()
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('售后编号')
                        && (text.includes('售后信息') || text.includes('售后记录'));
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(
                f"售后详情页加载超时（售后编号 {after_sale_id}）"
            ) from None
        await page.wait_for_timeout(500)
        text = await self._visible_page_text(page)
        if after_sale_id not in text:
            raise ActionError(
                f"售后详情页未显示售后编号 {after_sale_id}，可能打开的不是目标售后单"
            )
        agree_button = page.locator('button[data-guide="refund_audit_agree"]')
        if await agree_button.count() == 0 or not await agree_button.first.is_visible():
            buttons = await page.evaluate(
                """() => Array.from(document.querySelectorAll('button'))
                    .filter(el => {
                        const rect = el.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                    })
                    .map(el => ((el.innerText || '').replace(/\\s+/g, ' ').trim()))
                    .filter(Boolean)"""
            )
            raise ActionError(
                "当前售后单没有可用的「直接退款」按钮，可能已处理或不在待商家审核状态；"
                f"页面可见按钮：{'、'.join(buttons)}"
            )
        await agree_button.first.click()
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('同意退款')
                        && text.includes('请确认是否同意退款');
                }""",
                timeout=6_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("点击「直接退款」后未出现同意退款确认弹窗") from None
        await page.wait_for_timeout(300)
        confirm_button = page.locator(
            ".aurora-modal-confirm-btns button.aurora-btn-primary"
        )
        if await confirm_button.count() == 0:
            confirm_button = page.locator(
                ".aurora-modal-confirm-btns button"
            ).filter(has_text=re.compile(r"^\s*确认\s*$"))
        if await confirm_button.count() == 0:
            raise ActionError("未找到同意退款确认弹窗的「确认」按钮")
        await confirm_button.first.click()
        await page.wait_for_timeout(1_200)
        try:
            toast_texts = await page.evaluate(
                """() => Array.from(document.querySelectorAll(
                        '.ecom-g-message, .ecom-g-notification, [role=alert]'
                    ))
                    .map(el => ((el.innerText || '').replace(/\\s+/g, ' ').trim()))
                    .filter(Boolean)"""
            )
        except PlaywrightError:
            toast_texts = []
        list_page = await self.session.open(self.settings.aftersale_list_url)
        await self.session.ensure_authenticated()
        try:
            await list_page.wait_for_function(
                """() => document.querySelectorAll('.item-y3c2IR').length > 0
                    || /共\\s*\\d+\\s*条售后单|暂无数据/.test(
                        (document.body && document.body.innerText) || '')""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            pass
        await list_page.wait_for_timeout(800)
        await self._wait_order_list_settled(list_page)
        items = await self._read_aftersale_page(list_page)
        target = next(
            (
                item
                for item in items
                if item.get("after_sale_id") == after_sale_id
            ),
            None,
        )
        status_text = ""
        actions: list[str] = []
        if target:
            products = target.get("products") or []
            if products:
                status_text = str(products[0].get("after_sale_status") or "")
                actions = list(products[0].get("available_actions") or [])
            else:
                status_text = str(target.get("after_sale_status") or "")
                actions = list(target.get("available_actions") or [])
        verified = bool(target) and (
            "待商家处理" not in status_text and "待商家审核" not in status_text
        )
        return {
            "platform": "douyin_shop",
            "after_sale_id": after_sale_id,
            "status": "completed" if verified else "unverified",
            "verified": verified,
            "after_sale_status": status_text,
            "available_actions": actions,
            "toasts": toast_texts[:5],
            "url": list_page.url,
            "message": (
                f"已点击直接退款，回读售后状态：{status_text}"
                if verified
                else "已点击直接退款，但回读售后列表仍未确认状态变化，请人工核对"
            ),
        }

    @staticmethod
    def _normalize_aftersale_status(status: str) -> str:
        text = status.strip()
        lowered = text.lower()
        alias = AFTERSALE_STATUS_ALIASES.get(text) or AFTERSALE_STATUS_ALIASES.get(
            lowered
        )
        if alias:
            return alias
        for option in AFTERSALE_STATUS_OPTIONS:
            if lowered == option.lower():
                return option
        raise ActionError(
            f"不支持的售后状态“{status}”，可选："
            + "、".join(AFTERSALE_STATUS_OPTIONS)
        )

    @staticmethod
    async def _visible_page_text(page: Page) -> str:
        return await page.evaluate(
            "() => ((document.body && document.body.innerText) || '').trim()"
        )

    @staticmethod
    def _parse_order_detail_text(order_id: str, text: str) -> dict[str, Any]:
        def find(pattern: str) -> str | None:
            match = re.search(pattern, text)
            return match.group(1).strip() if match else None

        return {
            "order_id": find(r"订单编号\s*\n?\s*(\d+)") or order_id,
            "order_time": find(
                r"下单时间\s*\n?\s*([0-9]{4}[-/][0-9]{2}[-/][0-9]{2}\s+[0-9:]+)"
            ),
            "pay_time": find(
                r"付款时间\s*\n?\s*([0-9]{4}[-/][0-9]{2}[-/][0-9]{2}\s+[0-9:]+)"
            ),
            "order_type": find(r"订单类型\s*\n?\s*([^\n]+)"),
            "pay_method": find(r"支付方式\s*\n?\s*([^\n]+)"),
            "refund_amount": find(r"退款金额\s*\n?\s*[¥￥]\s*([0-9.]+)"),
            "buyer_nickname": find(r"买家昵称\s*\n?\s*([^\n]+)"),
            "merchant_remark": find(r"商家备注\s*\n?\s*([^\n]+)"),
            "receiver": find(r"收货信息\s*\n?\s*([^\n]+)"),
            "merchant_income": find(r"商家收入金额\s*\n?\s*[¥￥]\s*([0-9.]+)"),
            "consumer_paid": find(r"消费者实付\s*\n?\s*[¥￥]\s*([0-9.]+)"),
            "product_total": find(r"商品总价\s*\n?\s*[¥￥]\s*([0-9.]+)"),
            "freight": find(r"运费\s*\n?\s*[¥￥]\s*([0-9.]+)"),
        }

    @staticmethod
    def _parse_aftersale_detail_text(
        after_sale_id: str, text: str
    ) -> dict[str, Any]:
        def find(pattern: str) -> str | None:
            match = re.search(pattern, text)
            return match.group(1).strip() if match else None

        return {
            "after_sale_id": find(r"售后编号\s*\n?\s*(\d+)") or after_sale_id,
            "order_id": find(r"订单编号\s*\n?\s*(\d+)"),
            "after_sale_type": find(r"(未发货退款|已发货退款|退货退款|换货|补寄|维修)"),
            "reason": find(r"售后原因\s*\n?\s*([^\n]+)"),
            "apply_time": find(
                r"申请时间\s*\n?\s*([0-9]{4}[-/][0-9]{2}[-/][0-9]{2}\s+[0-9:]+)"
            ),
            "apply_quantity": find(r"申请件数\s*\n?\s*(\d+)\s*件"),
            "order_time": find(
                r"下单时间\s*\n?\s*([0-9]{4}[-/][0-9]{2}[-/][0-9]{2}\s+[0-9:]+)"
            ),
            "ship_status": find(r"发货状态\s*\n?\s*([^\n]+)"),
            "refund_amount": find(r"退款金额[：:]?\s*\n?\s*[¥￥]\s*([0-9.]+)"),
            "receiver": find(r"收货信息\s*\n?\s*([^\n]+)"),
        }

    async def _read_aftersale_page(self, page: Page) -> list[dict[str, Any]]:
        raw = await page.evaluate(
            """() => {
                const compact = el => (el.innerText || '')
                    .replace(/\\s+/g, ' ').trim();
                const visible = el => {
                    const rect = el.getBoundingClientRect();
                    const style = getComputedStyle(el);
                    return rect.width > 0 && rect.height > 0
                        && style.display !== 'none'
                        && style.visibility !== 'hidden'
                        && style.opacity !== '0';
                };
                const table = document.querySelector('table');
                const headers = table
                    ? Array.from(table.querySelectorAll('thead th, thead td'))
                        .filter(th => !/selection-column/.test(String(th.className || '')))
                        .map(compact)
                    : [];
                const columnIndex = (...keywords) => {
                    for (let i = 0; i < headers.length; i += 1) {
                        if (keywords.some(k => headers[i].includes(k))) return i;
                    }
                    return -1;
                };
                const idx = {
                    product: columnIndex('商品信息', '商品'),
                    order: columnIndex('订单信息'),
                    after: columnIndex('售后信息'),
                    status: columnIndex('售后状态'),
                    dispute: columnIndex('纠纷仲裁', '仲裁'),
                    logistics: columnIndex('物流信息', '物流'),
                    actions: columnIndex('操作'),
                };
                const defaults = {
                    product: 0,
                    order: 1,
                    after: 2,
                    status: 3,
                    dispute: 4,
                    logistics: 5,
                    actions: 6,
                };
                for (const key of Object.keys(defaults)) {
                    if (idx[key] < 0) idx[key] = defaults[key];
                }
                const out = [];
                let current = null;
                const rows = Array.from(
                    document.querySelectorAll('table tbody tr.aurora-table-row')
                );
                for (const row of rows) {
                    const cls = String(row.className || '');
                    if (/pair-header-row|row-level-0/.test(cls)) {
                        const key = row.getAttribute('data-row-key') || '';
                        const text = compact(row);
                        let meta = {};
                        const holder = row.querySelector('[data-kora-json]');
                        if (holder) {
                            try {
                                meta = JSON.parse(
                                    holder.getAttribute('data-kora-json') || '{}'
                                );
                            } catch (err) {
                                meta = {};
                            }
                        }
                        const orderMatch = text.match(/订单编号\\s*[:：]?\\s*(\\d+)/);
                        const saleMatch = text.match(/售后编号\\s*[:：]?\\s*(\\d+)/);
                        const typeEl = row.querySelector(
                            '.rowHeaderWrap-Dr4H9v .tag-gBX073, '
                            + '.rowHeaderWrap-Dr4H9v .aurora-tag'
                        );
                        current = {
                            after_sale_id: meta.after_sale_id
                                || (saleMatch ? saleMatch[1] : key.replace(/^parent_/, '')),
                            order_id: meta.order_id
                                || (orderMatch ? orderMatch[1] : null),
                            after_sale_type: typeEl ? compact(typeEl) : null,
                            after_sale_status_code: meta.after_sale_status || null,
                            platform_intervene_code: meta.platform_intervene || null,
                            header_text: text.slice(0, 300),
                            products: [],
                        };
                        out.push(current);
                        continue;
                    }
                    if (!current) continue;
                    const cells = Array.from(row.querySelectorAll('td')).filter(
                        td => !/selection-column/.test(String(td.className || ''))
                    );
                    const cellText = key => {
                        const cell = cells[idx[key]];
                        return cell ? compact(cell) : '';
                    };
                    const productCell = cells[idx.product];
                    const productText = cellText('product');
                    const lines = productCell
                        ? (productCell.innerText || '')
                            .split('\\n')
                            .map(item => item.trim())
                            .filter(Boolean)
                        : [];
                    const titleEl = productCell
                        ? productCell.querySelector('[class*="name-"]')
                        : null;
                    const title = titleEl ? compact(titleEl) : (lines[0] || '');
                    const specEl = productCell
                        ? productCell.querySelector('[class*="spec-"]')
                        : null;
                    const spec = specEl
                        ? compact(specEl)
                        : (lines[1] && lines[1] !== title ? lines[1] : '');
                    const merchantMatch = productText.match(
                        /商家编码\\s*[:：]\\s*(\\S+)/
                    );
                    const productIdMatch = productText.match(
                        /商品ID\\s*[:：]\\s*(\\d+)/
                    );
                    const tags = productCell
                        ? Array.from(productCell.querySelectorAll('.aurora-tag'))
                            .map(compact)
                            .filter(text => text.length > 0 && text.length <= 24)
                        : [];
                    const orderInfo = cellText('order');
                    const payMatch = orderInfo.match(/应付金额\\s*[¥￥]?\\s*([0-9.]+)/);
                    const buyMatch = orderInfo.match(/购买件数\\s*(\\d+)\\s*件/);
                    const afterInfo = cellText('after');
                    const refundMatch = afterInfo.match(
                        /售后退款\\s*[¥￥]?\\s*([0-9.]+)/
                    );
                    const applyQtyMatch = afterInfo.match(
                        /申请件数\\s*(\\d+)\\s*件/
                    );
                    const reasonMatch = afterInfo.match(
                        /申请原因\\s*(.*?)\\s*申请时间/
                    );
                    const timeMatch = afterInfo.match(
                        /申请时间\\s*([0-9]{4}[-/][0-9]{2}[-/][0-9]{2}\\s+[0-9:]+)/
                    );
                    const statusText = cellText('status');
                    const statusMatch = statusText.match(
                        /^(.*?)\\s*钱款去向(.*)$/
                    );
                    const actionCell = cells[idx.actions];
                    const actions = actionCell
                        ? Array.from(
                            actionCell.querySelectorAll('button, a, [role=button]')
                        )
                            .filter(visible)
                            .map(compact)
                            .filter(text => text.length > 0 && text.length <= 20)
                        : [];
                    current.products.push({
                        title: title || null,
                        spec: spec || null,
                        merchant_code: merchantMatch ? merchantMatch[1] : null,
                        product_id: productIdMatch ? productIdMatch[1] : null,
                        tags,
                        payable_amount: payMatch ? payMatch[1] : null,
                        purchased_quantity: buyMatch ? Number(buyMatch[1]) : null,
                        refund_amount: refundMatch ? refundMatch[1] : null,
                        apply_quantity: applyQtyMatch
                            ? Number(applyQtyMatch[1])
                            : null,
                        reason: reasonMatch ? reasonMatch[1].trim() : null,
                        apply_time: timeMatch ? timeMatch[1].trim() : null,
                        after_sale_status: statusMatch
                            ? statusMatch[1].trim()
                            : (statusText || null),
                        money_flow: statusMatch
                            ? (statusMatch[2].trim() || null)
                            : null,
                        dispute: cellText('dispute') || null,
                        logistics: cellText('logistics') || null,
                        available_actions: Array.from(new Set(actions)),
                    });
                }
                return out;
            }"""
        )
        return raw

    async def coupon_list(self, payload: dict[str, Any]) -> dict[str, Any]:
        category = payload.get("category")
        if category is not None and not isinstance(category, str):
            raise ActionError("category 必须是字符串")
        category = category.strip() if isinstance(category, str) else ""
        if category and category not in {"基础优惠券", "复购券", "人群惊喜券"}:
            raise ActionError("category 仅支持：基础优惠券、复购券、人群惊喜券")
        max_pages = self._order_max_pages(payload)
        page = await self.session.open(self.settings.coupon_list_url)
        await self.session.ensure_authenticated()
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('优惠券活动管理')
                        && (text.includes('优惠券创建')
                            || document.querySelectorAll('table').length > 0);
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("优惠券管理页加载超时，未找到优惠券列表") from None
        await page.wait_for_timeout(800)
        if category:
            tab = await self._visible_single(
                page.get_by_text(category, exact=True),
                f"优惠券分类“{category}”",
            )
            await tab.click()
            await page.wait_for_timeout(800)
            try:
                await page.wait_for_function(
                    """() => !document.querySelector(
                        '.ecom-g-spin-spinning, .auxo-spin-spinning, '
                        + '.aurora-spin-spinning, .ecom-g-table-loading, '
                        + '[class*="table-loading"]'
                    )""",
                    timeout=8_000,
                )
            except PlaywrightTimeoutError:
                pass
            await page.wait_for_timeout(300)

        coupons: list[dict[str, Any]] = []
        headers: list[str] = []
        pages_read = 0
        complete = False
        for page_index in range(1, max_pages + 1):
            pages_read = page_index
            page_state = await page.evaluate(
                """() => {
                    const compact = el => (el.innerText || '')
                        .replace(/\\s+/g, ' ').trim();
                    const tables = Array.from(document.querySelectorAll('table'));
                    const table = tables.find(t => t.querySelector('thead')) || tables[0];
                    if (!table) return { headers: [], rows: [] };
                    const headers = Array.from(
                        table.querySelectorAll('thead th, thead td')
                    ).filter(th => !/selection-column/.test(String(th.className || '')))
                        .map(compact);
                    const rows = Array.from(table.querySelectorAll('tbody tr'))
                        .map(row => Array.from(row.querySelectorAll('td'))
                            .filter(td => !/selection-column/.test(String(td.className || '')))
                            .map(compact))
                        .filter(cells => cells.length > 0)
                        .filter(cells => !(
                            cells.length === 1
                            && /^(暂无数据|暂无优惠券|没有找到|未找到)$/.test(cells[0])
                        ))
                        .filter(cells => cells.some(text => text.length > 0));
                    return { headers, rows };
                }"""
            )
            if page_state["headers"]:
                headers = page_state["headers"]
            page_items: list[dict[str, Any]] = []
            for cells in page_state["rows"]:
                if headers:
                    item = {
                        headers[index] if index < len(headers) and headers[index]
                        else f"column_{index + 1}": cells[index]
                        for index in range(len(cells))
                    }
                else:
                    item = {"text": " ".join(cells)}
                page_items.append(item)
            coupons.extend(page_items)
            next_button = page.locator(
                ".ecom-g-pagination-next, .aurora-pagination-next, "
                ".auxo-pagination-next"
            )
            if await next_button.count() == 0 or not page_items:
                complete = True
                break
            button = next_button.first
            class_name = await button.get_attribute("class") or ""
            aria_disabled = await button.get_attribute("aria-disabled")
            if "disabled" in class_name or aria_disabled == "true":
                complete = True
                break
            await button.click()
            await page.wait_for_timeout(700)
            try:
                await page.wait_for_function(
                    """() => !document.querySelector(
                        '.ecom-g-spin-spinning, .auxo-spin-spinning, '
                        + '.aurora-spin-spinning, .ecom-g-table-loading, '
                        + '[class*="table-loading"]'
                    )""",
                    timeout=8_000,
                )
            except PlaywrightTimeoutError:
                pass
        message = (
            f"共读取 {len(coupons)} 条优惠券"
            if coupons
            else "暂无优惠券数据"
        )
        if not complete:
            message += "（达到页数上限，可能还有更多）"
        return {
            "url": page.url,
            "category": category or "全部",
            "headers": headers,
            "count": len(coupons),
            "pages_read": pages_read,
            "complete": complete,
            "coupons": coupons,
            "message": message,
        }

    async def alliance_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        page = await self.session.open(self.settings.alliance_url)
        await self.session.ensure_authenticated()
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('精选联盟')
                        && (text.includes('立即入驻')
                            || text.includes('入驻需满足以下条件')
                            || text.includes('投商品')
                            || text.includes('找合作'));
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("精选联盟页面加载超时") from None
        await page.wait_for_timeout(800)
        text = await self._visible_page_text(page)
        needs_apply = "立即入驻" in text or "入驻需满足以下条件" in text
        conditions: list[str] = []
        for line in text.splitlines():
            item = line.strip()
            if not item:
                continue
            if any(
                keyword in item
                for keyword in (
                    "体验分",
                    "违规",
                    "经营风险",
                    "保证金",
                    "个人店",
                    "营业时间",
                    "未满",
                    "暂不支持",
                )
            ):
                conditions.append(item)
        message = (
            "当前店铺尚未开通精选联盟，页面显示入驻条件与限制："
            + ("；".join(conditions) if conditions else "需满足页面入驻条件")
            if needs_apply
            else "已进入精选联盟商家首页"
        )
        return {
            "url": page.url,
            "title": await page.title(),
            "alliance_state": "needs_apply" if needs_apply else "active",
            "conditions": conditions[:20],
            "text": text[:5000],
            "message": message,
        }

    async def im_conversations(self, payload: dict[str, Any]) -> dict[str, Any]:
        scope = str(payload.get("scope") or "当前会话").strip()
        if scope not in {"当前会话", "最近联系"}:
            raise ActionError("scope 仅支持：当前会话、最近联系")
        go_online = bool(payload.get("go_online", False))
        page = await self._open_im_workspace()
        if go_online:
            await self._ensure_im_online(page)
        online = await self._im_is_online(page)
        await self._select_im_scope(page, scope)
        conversations = await self._read_im_conversations(page)
        message = (
            f"{scope}共 {len(conversations)} 个会话"
            if conversations
            else f"{scope}暂无会话"
        )
        return {
            "url": page.url,
            "online": online,
            "scope": scope,
            "count": len(conversations),
            "conversations": conversations,
            "message": message,
        }

    async def im_messages(self, payload: dict[str, Any]) -> dict[str, Any]:
        scope = str(payload.get("scope") or "当前会话").strip()
        if scope not in {"当前会话", "最近联系"}:
            raise ActionError("scope 仅支持：当前会话、最近联系")
        buyer = payload.get("buyer")
        if buyer is not None and not isinstance(buyer, str):
            raise ActionError("buyer 必须是买家昵称字符串")
        buyer = buyer.strip() if isinstance(buyer, str) else ""
        limit = payload.get("limit", 50)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ActionError("limit 必须是正整数")
        limit = min(limit, 200)
        page = await self._open_im_workspace()
        online = await self._im_is_online(page)
        await self._select_im_scope(page, scope)
        conversations = await self._read_im_conversations(page)
        if buyer and not self._match_im_conversations(conversations, buyer):
            if scope == "当前会话":
                await self._select_im_scope(page, "最近联系")
                recent = await self._read_im_conversations(page)
                if self._match_im_conversations(recent, buyer):
                    scope = "最近联系"
                    conversations = recent
        if not conversations:
            return {
                "url": page.url,
                "online": online,
                "scope": scope,
                "buyer": buyer or None,
                "message_count": 0,
                "total_count": 0,
                "messages": [],
                "message": f"{scope}暂无会话",
            }
        selected = await self._click_im_conversation(page, buyer, conversations)
        await page.wait_for_timeout(500)
        messages = await self._read_im_messages(page)
        total_count = len(messages)
        if len(messages) > limit:
            messages = messages[-limit:]
        return {
            "url": page.url,
            "online": online,
            "scope": scope,
            "buyer": selected,
            "message_count": len(messages),
            "total_count": total_count,
            "messages": messages,
            "message": f"共读取 {len(messages)} 条消息",
        }

    async def im_send_message(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        buyer = payload.get("buyer")
        if not isinstance(buyer, str) or not buyer.strip():
            raise ActionError("buyer 必填，请填写要回复的买家昵称")
        buyer = buyer.strip()
        content = payload.get("message")
        if not isinstance(content, str) or not content.strip():
            raise ActionError("message 必填，不能为空")
        content = content.strip()
        if len(content) > 800:
            raise ActionError("message 最多 800 个字符（飞鸽输入框限制 0/800）")
        page = await self._open_im_workspace()
        online = await self._ensure_im_online(page)
        if not online:
            raise ActionError("飞鸽客服当前处于离线状态，无法发送消息")
        await self._select_im_scope(page, "当前会话")
        conversations = await self._read_im_conversations(page)
        scope = "当前会话"
        if not self._match_im_conversations(conversations, buyer):
            await self._select_im_scope(page, "最近联系")
            recent = await self._read_im_conversations(page)
            if self._match_im_conversations(recent, buyer):
                scope = "最近联系"
                conversations = recent
        if not conversations:
            raise ActionError(f"{scope}暂无会话，无法给“{buyer}”发送消息")
        selected = await self._click_im_conversation(page, buyer, conversations)
        before_messages = await self._read_im_messages(page)
        before_count = len(before_messages)
        textarea = await self._visible_single(
            page.locator('[data-qa-id="qa-send-message-textarea"]'),
            "飞鸽消息输入框",
        )
        await textarea.click()
        await textarea.fill(content)
        await page.wait_for_timeout(250)
        if await textarea.input_value() != content:
            raise ActionError("飞鸽消息输入框写入后内容不一致，已取消发送")
        send_button = await self._visible_single(
            page.locator('[data-qa-id="qa-send-message-button"]'),
            "飞鸽发送按钮",
        )
        await send_button.click()
        verified = False
        after_messages: list[dict[str, Any]] = before_messages
        for _ in range(12):
            await page.wait_for_timeout(500)
            after_messages = await self._read_im_messages(page)
            matched = [
                item
                for item in after_messages
                if item.get("sender") == "seller"
                and str(item.get("text") or "").strip() == content
            ]
            if matched:
                verified = True
                break
            new_rows = after_messages[before_count:]
            if any(
                item.get("sender") == "seller" and content in str(item.get("text") or "")
                for item in new_rows
            ):
                verified = True
                break
        status = "completed" if verified else "unverified"
        return {
            "platform": "feige",
            "status": status,
            "verified": verified,
            "buyer": selected,
            "scope": scope,
            "content": content,
            "online": online,
            "before_count": before_count,
            "after_count": len(after_messages),
            "recent_messages": after_messages[-5:],
            "url": page.url,
            "message": (
                "消息已发送并在聊天记录中确认"
                if verified
                else "已点击发送，但未在聊天记录中确认到该消息，请人工核对"
            ),
        }

    async def im_product_property_add(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        raw_product_id = payload.get("product_id")
        product_id = str(raw_product_id).strip() if raw_product_id is not None else ""
        if not re.fullmatch(r"\d{5,25}", product_id):
            raise ActionError(
                "product_id 必须是纯数字的抖店商品 ID，例如 3861867836339257408"
            )
        raw_key = payload.get("property_key")
        property_key = raw_key.strip() if isinstance(raw_key, str) else ""
        if not property_key:
            raise ActionError("property_key 必填，请填写通用属性名称，例如 长度多长")
        if len(property_key) > 20:
            raise ActionError("property_key 最多 20 个字符（飞鸽通用属性名称限制 0/20）")
        raw_value = payload.get("property_value")
        property_value = raw_value.strip() if isinstance(raw_value, str) else ""
        if not property_value:
            raise ActionError("property_value 必填，请填写通用属性值，例如 13cm")
        if len(property_value) > 500:
            raise ActionError(
                "property_value 最多 500 个字符（飞鸽通用属性值限制 0/500）"
            )

        page = await self._open_im_knowledge_base()
        edit = await page.evaluate(
            """async ({ productId, propertyKey, propertyValue }) => {
                const url = 'https://pigeon.jinritemai.com/backstage/knowledge_lib/property/edit'
                    + '?biz_type=4&PIGEON_BIZ_TYPE=2';
                const resp = await fetch(url, {
                    method: 'POST',
                    credentials: 'include',
                    headers: { 'content-type': 'application/json' },
                    body: JSON.stringify({
                        keyType: 1,
                        action: 4,
                        productId,
                        propertyKey,
                        content: propertyValue,
                    }),
                });
                const text = await resp.text();
                let data = null;
                try { data = JSON.parse(text); } catch (e) {}
                return { status: resp.status, data, text: text.slice(0, 500) };
            }""",
            {
                "productId": product_id,
                "propertyKey": property_key,
                "propertyValue": property_value,
            },
        )
        data = edit.get("data")
        if not isinstance(data, dict):
            raise ActionError(
                f"飞鸽通用属性保存接口返回异常（HTTP {edit.get('status')}）：{edit.get('text')}"
            )
        if data.get("code") != 0:
            detail = data.get("msg") or data.get("statusMsg") or ""
            raise ActionError(
                f"飞鸽通用属性保存失败：code={data.get('code')} {detail}".strip()
            )

        properties = await self._read_product_properties(page, product_id)
        verified = any(
            item.get("property_key") == property_key
            and item.get("property_value") == property_value
            for item in properties
        )
        return {
            "platform": "feige",
            "status": "completed" if verified else "unverified",
            "verified": verified,
            "product_id": product_id,
            "property_key": property_key,
            "property_value": property_value,
            "properties": properties,
            "url": page.url,
            "message": (
                f"已在商品 {product_id} 的通用属性中保存「{property_key}：{property_value}」并回读确认"
                if verified
                else f"保存接口已返回成功，但回读通用属性列表未确认到「{property_key}：{property_value}」，请人工核对"
            ),
        }

    async def im_knowledge_doc_upload(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        raw_path = payload.get("file_path")
        file_path = raw_path.strip().strip('"') if isinstance(raw_path, str) else ""
        if not file_path:
            raise ActionError("file_path 必填，请填写 Worker 电脑上要上传的文档绝对路径")
        path = Path(file_path)
        if not path.is_file():
            raise ActionError(f"文件不存在：{file_path}")
        allowed_exts = {".doc", ".docx", ".xlsx", ".pdf", ".ppt", ".pptx", ".txt", ".md"}
        if path.suffix.lower() not in allowed_exts:
            raise ActionError(
                f"不支持的文档格式：{path.suffix}；仅支持 {'/'.join(sorted(allowed_exts))}"
            )
        if path.stat().st_size > 10 * 1024 * 1024:
            raise ActionError("文档超过 10MB 限制（飞鸽本地上传最大 10MB）")
        scope = str(payload.get("scope") or "product").strip()
        if scope not in {"all", "product"}:
            raise ActionError("scope 仅支持 all（不限商品）或 product（指定商品）")
        product_id = ""
        if scope == "product":
            raw_pid = payload.get("product_id")
            product_id = str(raw_pid).strip() if raw_pid is not None else ""
            if not re.fullmatch(r"\d{5,25}", product_id):
                raise ActionError(
                    "scope=product 时 product_id 必填，且必须是纯数字的抖店商品 ID"
                )

        page = await self._open_im_doc_management()
        await self._dismiss_kb_popups(page)
        upload_btn = page.get_by_role("button", name="上传文档")
        if await upload_btn.count() == 0:
            raise ActionError("未找到「上传文档」按钮，页面结构可能已变化")
        await upload_btn.first.click()
        await page.wait_for_timeout(1500)
        await self._dismiss_kb_popups(page)

        file_inputs = page.locator("input[type=file]")
        if await file_inputs.count() == 0:
            raise ActionError("未找到文件上传控件，页面结构可能已变化")
        await file_inputs.first.set_input_files(str(path))
        await page.wait_for_timeout(2000)
        text = await self._kb_drawer_text(page)
        if "已有同名文档" in text:
            raise ActionError(
                f"已存在同名文档《{path.name}》，飞鸽要求先删除旧文档后才能重新上传"
            )
        if path.name not in text and path.stem not in text:
            raise ActionError(
                f"设置上传文件后页面未显示文件名《{path.name}》，上传控件可能异常"
            )

        await self._click_kb_text(page, "不限商品" if scope == "all" else "指定商品")
        await page.wait_for_timeout(600)
        if scope == "product":
            select_btn = page.get_by_role("button", name="选择商品")
            if await select_btn.count() == 0:
                raise ActionError("未找到「选择商品」按钮")
            await select_btn.first.click()
            await page.wait_for_timeout(2000)
            search = page.locator('input[placeholder="输入商品名称/ID搜索"]')
            if await search.count() == 0:
                raise ActionError("未找到选择商品弹窗的搜索框")
            await search.first.fill(product_id)
            await page.wait_for_timeout(1800)
            picked = await page.evaluate(
                """(pid) => {
                    const vis = (e) => {
                        const r = e.getBoundingClientRect();
                        const st = getComputedStyle(e);
                        return st.display !== 'none' && st.visibility !== 'hidden'
                            && r.width > 0 && r.height > 0;
                    };
                    const modals = [...document.querySelectorAll('.auxo-modal')].filter(vis);
                    const modal = modals.length ? modals[modals.length - 1] : document;
                    const cards = [...modal.querySelectorAll('*')].filter(
                        e => (e.innerText || '').includes(pid)
                            && e.getBoundingClientRect().width > 100
                            && e.getBoundingClientRect().height > 30
                            && e.getBoundingClientRect().height < 400
                    );
                    for (const card of cards) {
                        const cb = card.querySelector('input[type=checkbox]');
                        if (cb) {
                            if (!cb.checked) cb.click();
                            return true;
                        }
                    }
                    return false;
                }""",
                product_id,
            )
            if not picked:
                raise ActionError(
                    f"在选择商品弹窗中未找到商品 ID {product_id}，请确认商品 ID 是否正确"
                )
            await page.wait_for_timeout(700)
            confirm = page.get_by_role("button", name="确定")
            if await confirm.count() == 0:
                raise ActionError("未找到选择商品弹窗的「确定」按钮")
            await confirm.last.click()
            await page.wait_for_timeout(1500)
            text = await self._kb_drawer_text(page)
            if "已选商品(0)" in text or (
                "已选商品" not in text and product_id not in text
            ):
                raise ActionError(
                    f"选择商品后未确认已选商品包含 {product_id}，已停止上传"
                )
        else:
            await page.wait_for_timeout(500)

        next_btn = page.get_by_role("button", name="下一步")
        if await next_btn.count() == 0:
            raise ActionError("未找到上传文档弹窗的「下一步」按钮")
        await next_btn.last.click()
        state_text = ""
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            await page.wait_for_timeout(1000)
            text = await self._kb_drawer_text(page)
            if "正在解析中" in text:
                state_text = next(
                    (line.strip() for line in text.splitlines() if "正在解析中" in line),
                    "正在解析中",
                )
                break
            if any(
                marker in text
                for marker in ("上传失败", "解析失败", "网络异常", "请求失败")
            ):
                raise ActionError(f"上传文档失败：{text[-300:].strip()}")
        if not state_text:
            tail = (await self._kb_drawer_text(page))[-300:].strip()
            raise ActionError(
                f"点击下一步后 60 秒内未出现「正在解析中」，页面当前提示：{tail}"
            )
        return {
            "platform": "feige",
            "status": "completed",
            "verified": True,
            "scope": scope,
            "product_id": product_id or None,
            "file_name": path.name,
            "state_text": state_text,
            "url": page.url,
            "message": (
                f"文档《{path.name}》已上传（"
                f"{'不限商品' if scope == 'all' else '指定商品 ' + product_id}），"
                "页面显示正在解析中；解析完成后需要到「文档管理」查看解析结果并手动采纳才会生效"
            ),
        }

    async def _open_im_doc_management(self) -> Page:
        page = await self.session.open(self.settings.im_knowledge_doc_url)
        parsed = urlparse(page.url)
        hostname = parsed.hostname or ""
        if "im.jinritemai.com" not in hostname or "login" in parsed.path.lower():
            raise LoginRequired("请在 Worker 浏览器中完成飞鸽客服登录，然后重试")
        body = page.locator("body")
        text = await body.inner_text() if await body.count() else ""
        if any(
            marker in text
            for marker in ("扫码登录", "登录已失效", "登录状态过期", "请重新登录")
        ):
            raise LoginRequired("请在 Worker 浏览器中完成飞鸽客服登录，然后重试")
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('文档管理') && text.includes('上传文档');
                }""",
                timeout=45_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("飞鸽文档管理页面加载超时") from None
        await page.wait_for_timeout(1000)
        return page

    async def _dismiss_kb_popups(self, page: Page) -> None:
        for label in ("知道了", "我知道了"):
            button = page.get_by_text(label, exact=True)
            for index in range(min(await button.count(), 3)):
                try:
                    if await button.nth(index).is_visible():
                        await button.nth(index).click(timeout=1_500)
                        await page.wait_for_timeout(300)
                except (PlaywrightError, PlaywrightTimeoutError):
                    pass

    async def _kb_drawer_text(self, page: Page) -> str:
        return await page.evaluate(
            """() => {
                const vis = (e) => {
                    const r = e.getBoundingClientRect();
                    const st = getComputedStyle(e);
                    return st.display !== 'none' && st.visibility !== 'hidden'
                        && r.width > 0 && r.height > 0;
                };
                const drawers = [...document.querySelectorAll('.auxo-drawer')].filter(vis);
                const drawer = drawers.length ? drawers[drawers.length - 1] : null;
                return drawer
                    ? (drawer.innerText || '')
                    : ((document.body && document.body.innerText) || '');
            }"""
        )

    async def _click_kb_text(self, page: Page, label: str) -> None:
        point = await page.evaluate(
            """(label) => {
                const vis = (e) => {
                    const r = e.getBoundingClientRect();
                    const st = getComputedStyle(e);
                    return st.display !== 'none' && st.visibility !== 'hidden'
                        && r.width > 0 && r.height > 0;
                };
                const drawers = [...document.querySelectorAll('.auxo-drawer')].filter(vis);
                const scope = drawers.length ? drawers[drawers.length - 1] : document;
                for (const el of scope.querySelectorAll('*')) {
                    if (el.children.length === 0 && (el.textContent || '').trim() === label) {
                        const r = el.getBoundingClientRect();
                        return {
                            x: Math.round(r.left + r.width / 2),
                            y: Math.round(r.top + r.height / 2),
                        };
                    }
                }
                return null;
            }""",
            label,
        )
        if point is None:
            raise ActionError(f"未找到「{label}」选项，页面结构可能已变化")
        await page.mouse.click(point["x"], point["y"])

    async def _read_product_properties(
        self, page: Page, product_id: str
    ) -> list[dict[str, Any]]:
        result = await page.evaluate(
            """async (productId) => {
                const url = 'https://pigeon.jinritemai.com/backstage/knowledge_lib/property/property_list'
                    + '?biz_type=4&PIGEON_BIZ_TYPE=2&productId=' + encodeURIComponent(productId)
                    + '&tabName=2';
                const resp = await fetch(url, { credentials: 'include' });
                const text = await resp.text();
                let data = null;
                try { data = JSON.parse(text); } catch (e) {}
                return { status: resp.status, data, text: text.slice(0, 500) };
            }""",
            product_id,
        )
        data = result.get("data")
        if not isinstance(data, dict) or data.get("code") != 0:
            raise ActionError(
                f"读取商品通用属性列表失败（HTTP {result.get('status')}）：{result.get('text')}"
            )
        items = (data.get("data") or {}).get("propertyInfoList") or []
        return [
            {
                "property_key": str(item.get("propertyKey") or ""),
                "property_value": str(item.get("propertyValue") or ""),
            }
            for item in items
            if item.get("keyType") == 1
        ]

    async def _open_im_knowledge_base(self) -> Page:
        page = await self.session.open(self.settings.im_knowledge_base_url)
        parsed = urlparse(page.url)
        hostname = parsed.hostname or ""
        if "im.jinritemai.com" not in hostname or "login" in parsed.path.lower():
            raise LoginRequired("请在 Worker 浏览器中完成飞鸽客服登录，然后重试")
        body = page.locator("body")
        text = await body.inner_text() if await body.count() else ""
        if any(
            marker in text
            for marker in ("扫码登录", "登录已失效", "登录状态过期", "请重新登录")
        ):
            raise LoginRequired("请在 Worker 浏览器中完成飞鸽客服登录，然后重试")
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('知识库') && text.includes('商品知识')
                        && text.includes('问答知识');
                }""",
                timeout=45_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("飞鸽知识库页面加载超时") from None
        await page.wait_for_timeout(800)
        return page

    async def _open_im_workspace(self) -> Page:
        page = await self.session.open(self.settings.im_workspace_url)
        parsed = urlparse(page.url)
        hostname = parsed.hostname or ""
        if "im.jinritemai.com" not in hostname or "login" in parsed.path.lower():
            raise LoginRequired("请在 Worker 浏览器中完成飞鸽客服登录，然后重试")
        body = page.locator("body")
        text = await body.inner_text() if await body.count() else ""
        if any(
            marker in text
            for marker in ("扫码登录", "登录已失效", "登录状态过期", "请重新登录")
        ):
            raise LoginRequired("请在 Worker 浏览器中完成飞鸽客服登录，然后重试")
        try:
            await page.wait_for_function(
                """() => {
                    const text = (document.body && document.body.innerText) || '';
                    return text.includes('当前会话')
                        && (text.includes('会话搜索')
                            || text.includes('发 送')
                            || text.includes('暂无会话中用户'));
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("飞鸽客服工作台加载超时") from None
        await page.wait_for_timeout(800)
        await self._dismiss_im_overlays(page)
        await page.wait_for_timeout(300)
        return page

    async def _dismiss_im_overlays(self, page: Page) -> None:
        for _ in range(4):
            clicked = False
            for label in ("关闭弹窗", "跳过该步"):
                button = page.locator("button:visible").filter(
                    has_text=re.compile(rf"^\s*{label}\s*$")
                )
                if await button.count() > 0:
                    try:
                        await button.first.click(timeout=2_000)
                        await page.wait_for_timeout(400)
                        clicked = True
                        break
                    except (PlaywrightError, PlaywrightTimeoutError):
                        pass
            if not clicked:
                break

    async def _im_is_online(self, page: Page) -> bool:
        return await page.evaluate(
            """() => {
                const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
                const buttons = Array.from(document.querySelectorAll('button'));
                return !buttons.some(button => {
                    const rect = button.getBoundingClientRect();
                    return rect.width > 0 && rect.height > 0
                        && compact(button) === '立即上线';
                });
            }"""
        )

    async def _ensure_im_online(self, page: Page) -> bool:
        if await self._im_is_online(page):
            return True
        button = page.locator("button:visible").filter(
            has_text=re.compile(r"^\s*立即上线\s*$")
        )
        if await button.count() > 0:
            await button.first.click()
            await page.wait_for_timeout(1_000)
            await self._dismiss_im_overlays(page)
        return await self._im_is_online(page)

    async def _select_im_scope(self, page: Page, scope: str) -> None:
        tab = await self._visible_single(
            page.locator(".auxo-tabs-tab").filter(
                has_text=re.compile(rf"^\s*{re.escape(scope)}(?:\(\d+\))?\s*$")
            ),
            f"飞鸽“{scope}”标签",
        )
        await tab.click()
        await page.wait_for_timeout(700)

    async def _read_im_conversations(self, page: Page) -> list[dict[str, Any]]:
        raw = await page.evaluate(
            """() => {
                const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
                const items = Array.from(
                    document.querySelectorAll('.Zp7bklkS6VsCDNXr8niG')
                ).map(item => {
                    const titleEl = item.querySelector('.MP1bk3ccfHC9V2SnPCGD');
                    const nameEl = item.querySelector('.Jv6FtqUv5VoYARd2pp4y');
                    const timeEl = item.querySelector('.FDBMBK87T0SHSZ_4swP6');
                    const previewEl = item.querySelector('.lF_M7QiFB0ukHWpMfQde');
                    const name = (titleEl && titleEl.getAttribute('title'))
                        || (nameEl ? compact(nameEl) : '');
                    return {
                        buyer: name,
                        time: timeEl ? compact(timeEl) : '',
                        last_message: previewEl ? compact(previewEl) : '',
                        raw_text: compact(item),
                    };
                }).filter(item => item.buyer);
                const unique = [];
                const seen = new Set();
                for (const item of items) {
                    const key = item.buyer + '|' + item.time + '|' + item.last_message;
                    if (seen.has(key)) continue;
                    seen.add(key);
                    unique.push(item);
                }
                return unique;
            }"""
        )
        return raw

    @staticmethod
    def _match_im_conversations(
        conversations: list[dict[str, Any]], buyer: str
    ) -> list[dict[str, Any]]:
        exact = [item for item in conversations if item.get("buyer") == buyer]
        if exact:
            return exact
        return [
            item for item in conversations if buyer in str(item.get("buyer") or "")
        ]

    async def _click_im_conversation(
        self,
        page: Page,
        buyer: str,
        conversations: list[dict[str, Any]],
    ) -> str:
        if buyer:
            matches = self._match_im_conversations(conversations, buyer)
            if not matches:
                names = "、".join(
                    str(item.get("buyer") or "") for item in conversations
                )
                raise ActionError(
                    f"未找到买家“{buyer}”的会话，当前会话：{names or '无'}"
                )
            exact = [item for item in matches if item.get("buyer") == buyer]
            if len(matches) > 1 and not exact:
                raise ActionError(
                    f"买家“{buyer}”匹配到多个会话："
                    + "、".join(str(item.get("buyer") or "") for item in matches)
                )
            selected = (exact or matches)[0]["buyer"]
        else:
            selected = str(conversations[0]["buyer"])
        escaped = selected.replace('"', '\\"')
        item = await self._visible_single(
            page.locator(
                f'.Zp7bklkS6VsCDNXr8niG:has(.MP1bk3ccfHC9V2SnPCGD[title="{escaped}"])'
            ),
            f"飞鸽会话“{selected}”",
        )
        await item.click()
        await page.wait_for_timeout(600)
        try:
            await page.wait_for_function(
                """expected => {
                    const ta = document.querySelector(
                        '[data-qa-id="qa-send-message-textarea"]'
                    );
                    return !!ta
                        && (ta.getAttribute('placeholder') || '').includes(expected);
                }""",
                arg=selected,
                timeout=8_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(f"点击会话“{selected}”后聊天窗口未就绪") from None
        return selected

    async def _read_im_messages(self, page: Page) -> list[dict[str, Any]]:
        raw = await page.evaluate(
            """() => {
                const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
                const rows = Array.from(
                    document.querySelectorAll('.Ie29C7uLyEjZzd8JeS8A')
                );
                return rows.map((row, index) => {
                    const bubble = row.querySelector('.leaveMessage');
                    const timeEl = row.querySelector(
                        '[class*="O4UWWFoQxgMq4AWHMq25"]'
                    );
                    const rawText = compact(row);
                    let sender = 'system';
                    let text = rawText;
                    if (bubble) {
                        sender = bubble.classList.contains('messageIsMe')
                            ? 'seller'
                            : 'buyer';
                        text = compact(bubble);
                    } else if (/邀请下单/.test(rawText)) {
                        sender = 'seller_card';
                    } else if (/系统消息/.test(rawText)) {
                        sender = 'system';
                    }
                    if (/^系统消息\\s/.test(rawText)) sender = 'system';
                    let time = timeEl ? compact(timeEl) : '';
                    if (!time) {
                        const match = rawText.match(
                            /(?:昨天|今天|\\d{4}[-/]\\d{2}[-/]\\d{2})?\\s*\\d{1,2}:\\d{2}(?::\\d{2})?/
                        );
                        time = match ? match[0].trim() : '';
                    }
                    let senderLabel = null;
                    if (/^智能客服\\s/.test(rawText)) senderLabel = '智能客服';
                    else if (/^客服.+接入|^人工客服/.test(rawText)) senderLabel = '人工客服';
                    return {
                        index: index + 1,
                        sender,
                        sender_label: senderLabel,
                        text,
                        time,
                        read: rawText.includes('已读'),
                        raw_text: rawText,
                    };
                }).filter(item => item.text.length > 0);
            }"""
        )
        return raw

    async def order_ship(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        try:
            data = OrderShipData.model_validate(payload)
        except ValidationError as exc:
            raise ActionError(f"订单发货参数无效：{exc}") from exc
        order_id = data.order_id.strip()
        if not order_id.isdigit():
            raise ActionError("order_id 必须是纯数字的平台订单编号")
        tracking_number = data.tracking_number.strip()
        if not re.fullmatch(r"[0-9A-Za-z-]{5,40}", tracking_number):
            raise ActionError(
                "tracking_number 必须是 5-40 位数字、字母或连字符组成的物流单号"
            )
        logistics_company = data.logistics_company.strip()
        if not logistics_company:
            raise ActionError("logistics_company 不能为空")

        page = await self._open_orders_page()
        await self._select_order_tab(page, ORDER_TAB_PENDING_SHIP)
        start, end = await self._locate_order_block(page, order_id)
        rows = page.locator("table tbody tr.aurora-table-row")
        ship_buttons = []
        for index in range(start + 1, end):
            row = rows.nth(index)
            candidates = row.locator("button").filter(
                has_text=re.compile(r"^\s*发货\s*$")
            )
            for i in range(await candidates.count()):
                candidate = candidates.nth(i)
                if await candidate.is_visible():
                    ship_buttons.append(candidate)
        if not ship_buttons:
            raise ActionError(
                f"订单 {order_id} 在待发货列表中未找到可用的“发货”按钮"
            )
        if len(ship_buttons) != 1:
            raise ActionError(
                f"订单 {order_id} 找到 {len(ship_buttons)} 个“发货”按钮，无法确定发货对象，未执行操作"
            )
        await ship_buttons[0].scroll_into_view_if_needed()
        await ship_buttons[0].click()

        try:
            await page.wait_for_function(
                """() => {
                    const dialog = document.querySelector(
                        '.aurora-drawer-section[role=dialog]'
                    );
                    if (!dialog) return false;
                    if (!(dialog.innerText || '').includes('选择发货方式')) return false;
                    return !dialog.querySelector('.aurora-spin-spinning');
                }""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("发货弹窗加载超时，未读取到发货方式表单") from None
        await page.wait_for_timeout(300)
        dialog = await self._visible_single(
            page.locator(".aurora-drawer-section[role=dialog]"), "发货弹窗"
        )
        sender_address = await dialog.evaluate(
            """el => {
                const select = el.querySelector('#address_id')
                    ? el.querySelector('#address_id').closest('.aurora-select')
                    : null;
                if (!select) return '';
                const value = select.querySelector('.aurora-select-content-value');
                return ((value && value.innerText) || '')
                    .replace(/\\s+/g, ' ')
                    .trim();
            }"""
        )
        if not sender_address:
            raise ActionError("发货弹窗未默认选出发货地址，未执行发货")

        await self._select_dialog_radio(dialog, SHIP_METHOD_SELF)
        tracking_locator = dialog.locator("#packages_0_logistics_code")
        try:
            await tracking_locator.wait_for(state="visible", timeout=5_000)
        except PlaywrightTimeoutError:
            raise ActionError(
                "选择自行寄件发货后未出现物流单号输入框"
            ) from None
        tracking_input = await self._visible_single(
            tracking_locator, "物流单号输入框"
        )
        await tracking_input.scroll_into_view_if_needed()
        await tracking_input.fill(tracking_number)
        await tracking_input.blur()
        if (await tracking_input.input_value()).strip() != tracking_number:
            raise ActionError("物流单号写入后回读不一致，未提交发货")
        chosen_company = await self._select_logistics_company(
            page, dialog, logistics_company
        )

        method_label = dialog.locator("label.aurora-radio-wrapper").filter(
            has_text=re.compile(rf"^\s*{re.escape(SHIP_METHOD_SELF)}\s*$")
        )
        method_class = await method_label.first.get_attribute("class") or ""
        if "aurora-radio-wrapper-checked" not in method_class:
            raise ActionError("发货方式未处于“自行寄件发货”选中状态，未提交发货")
        if (await tracking_input.input_value()).strip() != tracking_number:
            raise ActionError("提交前回读物流单号不一致，未提交发货")

        submit = await self._visible_single(
            dialog.locator(".aurora-drawer-footer button.aurora-btn-primary"),
            "发货提交按钮",
        )
        await submit.scroll_into_view_if_needed()
        await submit.click()
        feedback = await self._wait_for_ship_feedback(page)

        await asyncio.sleep(1.0)
        after: dict[str, Any] | None = None
        readback_error: str | None = None
        try:
            page = await self.session.open(self.settings.order_list_url)
            await self.session.ensure_authenticated()
            await self._select_order_tab(page, ORDER_TAB_ALL)
            after = await self._read_order_status_from_all(
                page, order_id, tracking_number
            )
        except (ActionError, PlaywrightError) as exc:
            readback_error = str(exc)

        statuses = (after or {}).get("order_statuses") or []
        shipped_status = any(
            any(
                word in status
                for word in ("已发货", "待揽收", "已揽收", "运输中", "已签收")
            )
            and "待发货" not in status
            for status in statuses
        )
        verified = bool(after) and (
            shipped_status or bool((after or {}).get("tracking_number_visible"))
        )
        platform_errors: list[str] = []
        if verified:
            status = "completed"
            message = (
                f"订单 {order_id} 已发货（{chosen_company}，物流单号 {tracking_number}），"
                "并已回读订单状态确认"
            )
        elif feedback["outcome"] in {
            "validation_error",
            "error_toast",
            "dialog_error",
            "dialog_unhandled",
        }:
            status = "failed"
            platform_errors = list(feedback.get("errors") or [])
            if (
                feedback["outcome"] == "dialog_unhandled"
                and feedback.get("unhandled_dialog")
            ):
                platform_errors.append(
                    f"出现无法自动确认的弹窗：{feedback['unhandled_dialog']}"
                )
            message = (
                "发货未通过平台校验，平台提示：" + "；".join(platform_errors)
                if platform_errors
                else "发货未成功，平台未返回具体原因"
            )
        else:
            status = "unverified"
            parts: list[str] = []
            if readback_error:
                parts.append(f"回读订单失败：{readback_error}")
            if after is None:
                parts.append("未能在全部订单中重新读取到该订单")
            elif not verified:
                parts.append(
                    "回读订单状态为：" + ("；".join(statuses) or "未知")
                )
            if feedback["outcome"] == "timeout" and not parts:
                parts.append("等待发货结果超时")
            if not parts:
                parts.append("未观察到明确的发货成功信号")
            message = (
                "已提交发货，但未确认发货生效："
                + "；".join(parts)
                + "；请先人工核对，勿直接重试"
            )
        return {
            "order_id": order_id,
            "status": status,
            "verified": verified,
            "errors": platform_errors,
            "delivery_method": SHIP_METHOD_SELF,
            "logistics_company": chosen_company,
            "tracking_number": tracking_number,
            "sender_address": sender_address,
            "after": after,
            "save_feedback": feedback,
            "readback_error": readback_error,
            "url": page.url,
            "message": message,
        }

    async def _open_orders_page(self) -> Page:
        page = await self.session.open(self.settings.order_list_url)
        await self.session.ensure_authenticated()
        try:
            await page.wait_for_function(
                """() => Array.from(document.querySelectorAll('.aurora-tabs-tab'))
                    .some(el => (el.innerText || '').includes('待发货'))""",
                timeout=15_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError("订单管理页加载超时，未找到待发货标签") from None
        return page

    async def _select_order_tab(self, page: Page, tab_name: str) -> int | None:
        tab = await self._visible_single(
            page.locator(".aurora-tabs-tab").filter(
                has_text=re.compile(rf"^\s*{re.escape(tab_name)}(?:\s*\d+)?\s*$")
            ),
            f"订单标签“{tab_name}”",
        )
        class_name = await tab.get_attribute("class") or ""
        if "aurora-tabs-tab-active" not in class_name:
            await tab.click()
            await page.wait_for_timeout(500)
        try:
            await page.wait_for_function(
                """name => {
                    const active = document.querySelector('.aurora-tabs-tab-active');
                    return !!active && (active.innerText || '').includes(name);
                }""",
                arg=tab_name,
                timeout=10_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(f"切换到订单标签“{tab_name}”超时") from None
        await self._wait_order_list_settled(page)
        tab_text = (await tab.inner_text()).strip()
        match = re.search(r"(\d+)\s*$", tab_text)
        return int(match.group(1)) if match else None

    async def _wait_order_list_settled(self, page: Page) -> None:
        previous: list[str] | None = None
        for _ in range(25):
            state = await page.evaluate(
                """() => {
                    const headers = Array.from(
                        document.querySelectorAll(
                            'table tbody tr.aurora-table-row-level-0'
                        )
                    );
                    const tables = Array.from(document.querySelectorAll('table'));
                    return {
                        ids: headers.map(el => el.getAttribute('data-row-key') || ''),
                        loading: !!document.querySelector(
                            '.aurora-spin-spinning, .aurora-table-loading, '
                            + '[class*="table-loading"]'
                        ),
                        empty: tables.some(
                            table => table.classList.contains('aurora-table-empty')
                                || /暂无数据|暂无订单|没有找到|未找到/.test(
                                    table.innerText || ''
                                )
                        ),
                    };
                }"""
            )
            ids = state["ids"]
            if not state["loading"] and (ids or state["empty"]):
                if ids == previous:
                    return
                previous = ids
            await page.wait_for_timeout(350)
        raise ActionError("订单列表加载超时")

    async def _read_order_page(self, page: Page) -> list[dict[str, Any]]:
        raw = await page.evaluate(
            """() => {
                const compact = el => (el.innerText || '')
                    .replace(/\\s+/g, ' ').trim();
                const visible = el => {
                    const rect = el.getBoundingClientRect();
                    const style = getComputedStyle(el);
                    return rect.width > 0 && rect.height > 0
                        && style.display !== 'none'
                        && style.visibility !== 'hidden'
                        && style.opacity !== '0';
                };
                const table = document.querySelector('table');
                const headerCells = table
                    ? Array.from(table.querySelectorAll('thead th, thead td'))
                    : [];
                const headers = headerCells
                    .filter(th => !/selection-column/.test(String(th.className || '')))
                    .map(th => compact(th));
                const columnIndex = (...keywords) => {
                    for (let i = 0; i < headers.length; i += 1) {
                        if (keywords.some(k => headers[i].includes(k))) return i;
                    }
                    return -1;
                };
                const idx = {
                    product: columnIndex('商品信息', '商品'),
                    priceQty: columnIndex('单价/数量', '单价'),
                    afterSale: columnIndex('售后状态'),
                    status: columnIndex('订单状态'),
                    income: columnIndex('商家收入金额', '收入金额', '收入'),
                    receiver: columnIndex('收货信息', '收货'),
                    actions: columnIndex('操作'),
                };
                const defaults = {
                    product: 0,
                    priceQty: 1,
                    afterSale: 2,
                    status: 3,
                    income: 4,
                    receiver: 5,
                    actions: 6,
                };
                for (const key of Object.keys(defaults)) {
                    if (idx[key] < 0) idx[key] = defaults[key];
                }
                const orders = [];
                let current = null;
                const rows = Array.from(
                    document.querySelectorAll('table tbody tr.aurora-table-row')
                );
                for (const row of rows) {
                    const cls = String(row.className || '');
                    if (/pair-header-row|row-level-0/.test(cls)) {
                        const key = row.getAttribute('data-row-key') || '';
                        const text = compact(row);
                        const idMatch = text.match(/订单编号\\s*[:：]?\\s*(\\d+)/);
                        const timeMatch = text.match(
                            /下单时间\\s*[:：]?\\s*([0-9]{4}-[0-9]{2}-[0-9]{2}\\s+[0-9:]+)/
                        );
                        current = {
                            order_id: idMatch ? idMatch[1] : (key || null),
                            order_time: timeMatch ? timeMatch[1].trim() : null,
                            header_text: text.slice(0, 500),
                            products: [],
                        };
                        orders.push(current);
                        continue;
                    }
                    if (!current) continue;
                    const cells = Array.from(row.querySelectorAll('td')).filter(
                        td => !/selection-column/.test(String(td.className || ''))
                    );
                    const cellText = key => {
                        const cell = cells[idx[key]];
                        return cell ? compact(cell) : '';
                    };
                    const productCell = cells[idx.product];
                    const lines = productCell
                        ? (productCell.innerText || '')
                            .split('\\n')
                            .map(item => item.trim())
                            .filter(Boolean)
                        : [];
                    const titleEl = productCell
                        ? productCell.querySelector('[class*="style_name"]')
                        : null;
                    const title = titleEl ? compact(titleEl) : (lines[0] || '');
                    let spec = '';
                    const titleIndex = lines.findIndex(line => line === title);
                    const afterTitle = titleIndex >= 0 ? titleIndex + 1 : 1;
                    if (afterTitle < lines.length) {
                        const candidate = lines[afterTitle];
                        if (
                            !/^(商家编码|商品单ID)[:：]/.test(candidate)
                            && !/^\\+\\d+$/.test(candidate)
                        ) {
                            spec = candidate;
                        }
                    }
                    const productText = cellText('product');
                    const merchantMatch = productText.match(
                        /商家编码\\s*[:：]\\s*(\\S+)/
                    );
                    const itemIdMatch = productText.match(
                        /商品单ID\\s*[:：]\\s*(\\d+)/
                    );
                    const priceQty = cellText('priceQty');
                    const priceMatch = priceQty.match(/¥\\s*([0-9.,]+)/);
                    const qtyMatch = priceQty.match(/[xX×]\\s*(\\d+)/);
                    const statusCell = cells[idx.status];
                    const statusPrimary = statusCell
                        ? statusCell.querySelector('[class*="primary"]')
                        : null;
                    const statusFull = cellText('status');
                    const orderStatus = statusPrimary
                        ? compact(statusPrimary)
                        : (statusFull.split(' ')[0] || '');
                    const deadlineText = statusPrimary
                        ? statusFull.replace(compact(statusPrimary), '').trim()
                        : statusFull;
                    const propIndexes = lines
                        .map((line, i) =>
                            /^(商家编码|商品单ID)[:：]/.test(line) ? i : -1
                        )
                        .filter(i => i >= 0);
                    const tagStart = propIndexes.length
                        ? Math.max(...propIndexes) + 1
                        : lines.length;
                    const tags = lines
                        .slice(tagStart)
                        .filter(
                            line => !/^\\+\\d+$/.test(line)
                                && line !== title
                                && line !== spec
                        );
                    const actionCell = cells[idx.actions];
                    const actions = actionCell
                        ? Array.from(
                            actionCell.querySelectorAll('button, a, [role=button]')
                        )
                            .filter(visible)
                            .map(compact)
                            .filter(text => text.length > 0 && text.length <= 20)
                        : [];
                    current.products.push({
                        title: title || null,
                        spec: spec || null,
                        merchant_code: merchantMatch ? merchantMatch[1] : null,
                        product_order_id: itemIdMatch ? itemIdMatch[1] : null,
                        price: priceMatch ? priceMatch[1] : null,
                        quantity: qtyMatch ? Number(qtyMatch[1]) : null,
                        after_sale_status: cellText('afterSale') || null,
                        order_status: orderStatus || null,
                        ship_deadline_text: deadlineText || null,
                        income: cellText('income') || null,
                        receiver: cellText('receiver') || null,
                        tags,
                        available_actions: Array.from(new Set(actions)),
                    });
                }
                return orders;
            }"""
        )
        return raw

    async def _locate_order_block(self, page: Page, order_id: str) -> tuple[int, int]:
        info = await page.evaluate(
            """orderId => {
                const rows = Array.from(
                    document.querySelectorAll('table tbody tr.aurora-table-row')
                );
                let start = rows.findIndex(
                    row => row.getAttribute('data-row-key') === orderId
                );
                if (start < 0) {
                    start = rows.findIndex(
                        row => /pair-header-row|row-level-0/.test(
                            String(row.className || '')
                        ) && (row.textContent || '').includes(orderId)
                    );
                }
                if (start < 0) return { start: -1, end: -1 };
                let end = start + 1;
                while (
                    end < rows.length
                    && !/pair-header-row|row-level-0/.test(
                        String(rows[end].className || '')
                    )
                ) {
                    end += 1;
                }
                return { start, end };
            }""",
            order_id,
        )
        if info["start"] < 0:
            raise ActionError(
                f"待发货列表中未找到订单 {order_id}（可能已发货、不存在或不在待发货标签中）"
            )
        if info["end"] <= info["start"] + 1:
            raise ActionError(f"订单 {order_id} 未找到商品行")
        return info["start"], info["end"]

    async def _select_dialog_radio(self, dialog: Locator, text: str) -> None:
        option = await self._visible_single(
            dialog.locator("label.aurora-radio-wrapper").filter(
                has_text=re.compile(rf"^\s*{re.escape(text)}\s*$")
            ),
            f"发货方式“{text}”",
        )
        class_name = await option.get_attribute("class") or ""
        if "aurora-radio-wrapper-checked" in class_name:
            return
        if "aurora-radio-wrapper-disabled" in class_name:
            raise ActionError(f"发货方式“{text}”在当前订单为置灰不可选状态")
        await option.scroll_into_view_if_needed()
        await option.click()
        try:
            await dialog.page.wait_for_function(
                """text => Array.from(
                    document.querySelectorAll(
                        '.aurora-drawer-section label.aurora-radio-wrapper'
                    )
                ).some(el => /checked/.test(String(el.className || ''))
                    && (el.innerText || '').replace(/\\s+/g, ' ').trim() === text)""",
                arg=text,
                timeout=3_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(f"发货方式“{text}”点击后未进入选中状态") from None

    @staticmethod
    def _normalize_company_name(name: str) -> str:
        return re.sub(r"[（(]\s*常用\s*[)）]", "", name).strip()

    async def _select_logistics_company(
        self, page: Page, dialog: Locator, company: str
    ) -> str:
        company_input = dialog.locator("#packages_0_company_code")
        try:
            await company_input.wait_for(state="visible", timeout=5_000)
        except PlaywrightTimeoutError:
            raise ActionError("发货弹窗未出现物流公司选择框") from None
        await company_input.click()
        await page.wait_for_timeout(250)
        await company_input.fill(company)
        await page.wait_for_timeout(600)
        options = page.locator(
            ".aurora-select-dropdown:visible .aurora-select-item-option"
        )
        try:
            await options.first.wait_for(state="visible", timeout=5_000)
        except PlaywrightTimeoutError:
            raise ActionError(f"物流公司下拉未出现候选选项（输入：{company}）") from None
        texts: list[str] = []
        for index in range(await options.count()):
            texts.append((await options.nth(index).inner_text()).strip())
        normalized = [self._normalize_company_name(text) for text in texts]
        target = self._normalize_company_name(company)
        matches = [i for i, name in enumerate(normalized) if name == target]
        if not matches:
            matches = [i for i, name in enumerate(normalized) if target in name]
        if len(matches) == 1:
            chosen_index = matches[0]
        elif not matches:
            available = "、".join(normalized[:15])
            raise ActionError(
                f"未找到物流公司“{company}”，当前候选：{available or '无'}"
            )
        else:
            available = "、".join(normalized[i] for i in matches)
            raise ActionError(
                f"物流公司“{company}”匹配到多个候选：{available}；请填写更完整的物流公司名称"
            )
        chosen_text = texts[chosen_index]
        await options.nth(chosen_index).scroll_into_view_if_needed()
        await options.nth(chosen_index).click()
        try:
            await page.wait_for_function(
                """text => {
                    const input = document.querySelector('#packages_0_company_code');
                    const select = input ? input.closest('.aurora-select') : null;
                    if (!select) return false;
                    const value = select.querySelector('.aurora-select-content-value');
                    const content = ((value && value.innerText) || '')
                        .replace(/\\s+/g, ' ').trim();
                    return content === text || content.includes(text);
                }""",
                arg=chosen_text,
                timeout=3_000,
            )
        except PlaywrightTimeoutError:
            raise ActionError(
                f"物流公司“{chosen_text}”选择后回读不一致，未提交发货"
            ) from None
        return chosen_text

    @staticmethod
    def _clean_dialog_text(text: str) -> str:
        stripped = text.strip()
        cleaned = re.sub(
            r"(?:\s*(?:我知道了|知道了|确定|确认|关闭|好的|取消|去查看|查看详情|继续发货))+$",
            "",
            stripped,
        ).strip()
        return cleaned or stripped

    async def _wait_for_ship_feedback(
        self, page: Page, timeout_ms: int = 30_000
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_ms / 1000
        dialogs: list[str] = []
        toasts: list[str] = []
        errors: list[str] = []
        confirm_clicks = 0
        while time.monotonic() < deadline:
            await asyncio.sleep(0.3)
            try:
                state = await page.evaluate(
                    """() => {
                        const compact = el => (el.innerText || '')
                            .replace(/\\s+/g, ' ').trim();
                        const visible = el => {
                            const rect = el.getBoundingClientRect();
                            const style = getComputedStyle(el);
                            return rect.width > 0 && rect.height > 0
                                && style.display !== 'none'
                                && style.visibility !== 'hidden'
                                && style.opacity !== '0';
                        };
                        const drawer = Array.from(
                            document.querySelectorAll(
                                '.aurora-drawer-section[role=dialog]'
                            )
                        ).find(el => visible(el)
                            && (el.innerText || '').includes('选择发货方式'));
                        const errors = Array.from(
                            document.querySelectorAll(
                                '.aurora-form-item-explain-error, '
                                + '[class*="form-item-explain-error"], '
                                + '[class*="explain-error"]'
                            )
                        )
                            .filter(visible)
                            .map(compact)
                            .filter(text => text.length > 0);
                        const toasts = Array.from(
                            document.querySelectorAll(
                                '.aurora-message, .aurora-message-notice, '
                                + '.auxo-message, .auxo-message-notice, '
                                + '.aurora-notification, .auxo-notification, '
                                + '[class*="message-notice"], [class*="MessageNotice"], '
                                + '[class*="toast"], [class*="Toast"], '
                                + '[class*="notification-notice"], '
                                + '.aurora-alert, .auxo-alert, [class*="alert-error"], '
                                + '[role=alert], [role=status]'
                            )
                        )
                            .filter(visible)
                            .map(el => compact(el).slice(0, 200))
                            .filter(text => text.length > 0);
                        const otherDialogs = Array.from(
                            document.querySelectorAll('[role=dialog]')
                        )
                            .filter(visible)
                            .filter(el => !(el.innerText || '').includes('选择发货方式'))
                            .map(el => ({
                                text: compact(el).slice(0, 400),
                                buttons: Array.from(
                                    el.querySelectorAll('button, [role=button], a')
                                )
                                    .filter(visible)
                                    .map(compact)
                                    .filter(
                                        text => text.length > 0 && text.length <= 20
                                    ),
                            }));
                        return {
                            drawer_open: !!drawer,
                            errors: Array.from(new Set(errors)),
                            toasts: Array.from(new Set(toasts)),
                            other_dialogs: otherDialogs,
                        };
                    }"""
                )
            except PlaywrightError:
                await asyncio.sleep(0.5)
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout=5_000)
                except PlaywrightError:
                    pass
                continue

            for text in state["errors"]:
                if text not in errors:
                    errors.append(text)
            for text in state["toasts"]:
                if text not in toasts:
                    toasts.append(text)

            if state["other_dialogs"]:
                dialog_texts = [
                    self._clean_dialog_text(dialog["text"])
                    for dialog in state["other_dialogs"]
                    if dialog["text"]
                ]
                for text in dialog_texts:
                    if text and text not in dialogs:
                        dialogs.append(text)
                error_dialog_texts = [
                    text
                    for text in dialog_texts
                    if text
                    and PLATFORM_ERROR_PATTERN.search(text)
                    and not re.search(r"成功|已发货", text)
                ]
                if error_dialog_texts:
                    for text in error_dialog_texts:
                        if text not in errors:
                            errors.append(text)
                    return {
                        "outcome": "dialog_error",
                        "dialogs": dialogs,
                        "toasts": toasts,
                        "errors": errors,
                    }
                dialog_locator = page.locator("[role=dialog]").filter(
                    has_not_text="选择发货方式"
                )
                visible_dialogs = []
                for index in range(await dialog_locator.count()):
                    candidate = dialog_locator.nth(index)
                    if await candidate.is_visible():
                        visible_dialogs.append(candidate)
                if len(visible_dialogs) == 1 and confirm_clicks < 3:
                    names = "|".join(re.escape(name) for name in SHIP_CONFIRM_NAMES)
                    confirm = visible_dialogs[0].locator(
                        "button, a, [role=button]"
                    ).filter(has_text=re.compile(rf"^\s*(?:{names})\s*$"))
                    visible_buttons = []
                    for index in range(await confirm.count()):
                        button = confirm.nth(index)
                        if await button.is_visible():
                            visible_buttons.append(button)
                    if len(visible_buttons) == 1:
                        await visible_buttons[0].click()
                        confirm_clicks += 1
                        await asyncio.sleep(0.4)
                        continue
                return {
                    "outcome": "dialog_unhandled",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                    "unhandled_dialog": "；".join(dialogs),
                }

            if errors:
                return {
                    "outcome": "validation_error",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                }
            if any(
                re.search(r"成功|已发货|发货完成|操作完成", text)
                for text in toasts
            ):
                return {
                    "outcome": "success",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                }
            failed_toasts = [
                text for text in toasts if PLATFORM_ERROR_PATTERN.search(text)
            ]
            if failed_toasts:
                return {
                    "outcome": "error_toast",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": failed_toasts,
                }
            if not state["drawer_open"]:
                return {
                    "outcome": "drawer_closed",
                    "dialogs": dialogs,
                    "toasts": toasts,
                    "errors": errors,
                }
        return {
            "outcome": "timeout",
            "dialogs": dialogs,
            "toasts": toasts,
            "errors": errors,
        }

    async def _read_order_status_from_all(
        self, page: Page, order_id: str, tracking_number: str
    ) -> dict[str, Any] | None:
        info = await page.evaluate(
            """({ orderId, tracking }) => {
                const compact = el => (el.innerText || '')
                    .replace(/\\s+/g, ' ').trim();
                const table = document.querySelector('table');
                const headerCells = table
                    ? Array.from(table.querySelectorAll('thead th, thead td'))
                    : [];
                const headers = headerCells
                    .filter(th => !/selection-column/.test(String(th.className || '')))
                    .map(th => compact(th));
                let statusIndex = headers.findIndex(
                    text => text.includes('订单状态')
                );
                if (statusIndex < 0) statusIndex = 3;
                const rows = Array.from(
                    document.querySelectorAll('table tbody tr.aurora-table-row')
                );
                let start = rows.findIndex(
                    row => row.getAttribute('data-row-key') === orderId
                );
                if (start < 0) {
                    start = rows.findIndex(
                        row => /pair-header-row|row-level-0/.test(
                            String(row.className || '')
                        ) && (row.textContent || '').includes(orderId)
                    );
                }
                if (start < 0) return null;
                let end = start + 1;
                while (
                    end < rows.length
                    && !/pair-header-row|row-level-0/.test(
                        String(rows[end].className || '')
                    )
                ) {
                    end += 1;
                }
                const statuses = [];
                let rowText = '';
                for (let i = start + 1; i < end; i += 1) {
                    const cells = Array.from(
                        rows[i].querySelectorAll('td')
                    ).filter(
                        td => !/selection-column/.test(String(td.className || ''))
                    );
                    const statusCell = cells[statusIndex];
                    if (statusCell) statuses.push(compact(statusCell));
                    rowText += ' ' + compact(rows[i]);
                }
                return {
                    order_id: orderId,
                    product_count: Math.max(0, end - start - 1),
                    order_statuses: statuses,
                    tracking_number_visible: (rowText || '').includes(tracking),
                    row_text: rowText.trim().slice(0, 600),
                };
            }""",
            {"orderId": order_id, "tracking": tracking_number},
        )
        if info is None:
            return None
        return {
            "order_id": info["order_id"],
            "product_count": info["product_count"],
            "order_statuses": info["order_statuses"],
            "tracking_number_visible": info["tracking_number_visible"],
            "row_text": info["row_text"],
        }

    async def _change_batch(
        self,
        payload: dict[str, Any],
        *,
        action_names: tuple[str, ...],
        success_markers: tuple[str, ...],
        confirm_names: tuple[str, ...],
        list_url: str | None = None,
        expect_removed: bool = False,
    ) -> dict[str, Any]:
        raw_ids = payload.get("platform_item_ids")
        if not isinstance(raw_ids, list) or not raw_ids or not all(
            isinstance(item_id, str) and item_id.strip() for item_id in raw_ids
        ):
            raise ActionError("platform_item_ids 必须是非空字符串数组")
        item_ids = [item_id.strip() for item_id in raw_ids]
        if len(item_ids) != len(set(item_ids)):
            raise ActionError("platform_item_ids 不能包含重复商品，已停止批量操作")
        action_label = "/".join(action_names)

        # 阶段 1：全量只读预检，任一商品不通过则整批不执行
        precheck_failures = []
        for item_id in item_ids:
            reason = await self._precheck_listing_action(
                item_id, action_names, list_url
            )
            if reason is not None:
                precheck_failures.append(
                    {"platform_item_id": item_id, "status": "failed", "error": reason}
                )
        if precheck_failures:
            failed_ids = "、".join(item["platform_item_id"] for item in precheck_failures)
            return {
                "status": "precheck_failed",
                "executed": False,
                "retry_safe": True,
                "results": precheck_failures,
                "message": f"预检未通过，整批未执行：{failed_ids} 存在问题",
            }

        # 阶段 2：逐个执行，单条失败不中断，全部跑完再汇总
        results = []
        for item_id in item_ids:
            try:
                result = await self._change_listing_state(
                    item_id,
                    action_names=action_names,
                    success_markers=success_markers,
                    confirm_names=confirm_names,
                    list_url=list_url,
                    expect_removed=expect_removed,
                )
            except ActionError as exc:
                results.append(
                    {"platform_item_id": item_id, "status": "failed", "error": str(exc)}
                )
                continue
            results.append(result)

        success_ids = [
            item["platform_item_id"] for item in results if item["status"] == "completed"
        ]
        failed_items = [item for item in results if item["status"] != "completed"]
        if not failed_items:
            return {
                "status": "completed",
                "results": results,
                "message": f"{'、'.join(success_ids)} {action_label}成功",
            }

        failed_ids = "、".join(item["platform_item_id"] for item in failed_items)
        parts = []
        if success_ids:
            parts.append(f"{'、'.join(success_ids)} {action_label}成功")
        parts.append(f"{failed_ids} {action_label}失败")
        return {
            "status": "partial_failed",
            "retry_safe": False,
            "results": results,
            "message": "；".join(parts),
        }

    async def _precheck_listing_action(
        self,
        item_id: str,
        action_names: tuple[str, ...],
        list_url: str | None = None,
    ) -> str | None:
        """只读预检：能唯一定位商品且操作按钮唯一可见时返回 None，否则返回原因。"""
        try:
            rows = await self._open_and_search(item_id, list_url)
            if len(rows) != 1:
                return f"搜索结果为 {len(rows)} 条"
            await self._row_action(rows[0], action_names)
        except ActionError as exc:
            return str(exc)
        return None

    async def _change_listing_state(
        self,
        platform_item_id: str,
        *,
        action_names: tuple[str, ...],
        success_markers: tuple[str, ...],
        confirm_names: tuple[str, ...],
        list_url: str | None = None,
        expect_removed: bool = False,
    ) -> dict[str, Any]:
        rows = await self._open_and_search(platform_item_id, list_url)
        if len(rows) != 1:
            raise ActionError(
                f"商品 {platform_item_id} 的搜索结果为 {len(rows)} 条，未执行页面操作"
            )
        row = rows[0]
        action = await self._row_action(row, action_names)
        await action.click()
        await self._confirm_dialog(row.page, confirm_names)
        if expect_removed:
            verified = await self._wait_for_row_removed(
                row.page, platform_item_id
            )
            if not verified:
                # 列表未自动刷新时，重新打开状态分类页确认该商品已不在此分类
                try:
                    remaining = await self._open_and_search(
                        platform_item_id, list_url
                    )
                    verified = len(remaining) == 0
                except ActionError:
                    verified = False
        else:
            verified = await self._wait_for_row_markers(
                row.page, platform_item_id, success_markers
            )
        return {
            "platform_item_id": platform_item_id,
            "status": "completed" if verified else "unverified",
            "verified": verified,
            "retry_safe": False,
            "message": (
                "页面状态已确认"
                if verified
                else "已执行点击，但未观察到目标状态；请先人工核对，勿直接重试"
            ),
        }

    async def _open_and_search(
        self, query: str, list_url: str | None = None
    ) -> list[Locator]:
        page = await self.session.open(list_url or self.settings.all_list_url)
        await self.session.ensure_authenticated()
        search = await self._visible_single(
            page.locator(
                'input[placeholder*="商品名称"]:visible, '
                'input[placeholder*="商品ID"]:visible, '
                'input[placeholder*="商家编码"]:visible'
            ),
            "商品搜索框",
        )
        await search.fill(query)
        await search.press("Enter")
        rows = page.locator(".ecom-g-table-row, tbody tr").filter(has_text=query)
        try:
            await rows.first.wait_for(state="visible", timeout=self.settings.timeout_ms)
        except PlaywrightTimeoutError:
            empty = page.get_by_text(
                re.compile(
                    "暂无数据|没有找到|无相关商品|未找到符合条件的商品|共\\s*0\\s*条"
                )
            )
            if await empty.count() and await empty.first.is_visible():
                return []
            raise ActionError(
                "搜索后未观察到商品行或空结果提示，无法判断查询是否完成；未执行后续操作"
            ) from None
        return [rows.nth(index) for index in range(await rows.count())]

    async def _read_listing_row(self, row: Locator) -> dict[str, Any]:
        text = (await row.inner_text()).strip()
        item_match = re.search(r"(?:商品\s*)?ID\s*[:：]\s*(\d{5,})", text)
        statuses = (
            "售卖中",
            "出售中",
            "在售",
            "已下架",
            "审核中",
            "待审核",
            "审核驳回",
            "已驳回",
            "已封禁",
            "审核通过",
            "草稿",
        )
        status = next((value for value in statuses if value in text), None)
        rejection = None
        rejection_match = re.search(r"(?:驳回原因|失败原因)\s*[:：]\s*([^\n]+)", text)
        if rejection_match:
            rejection = rejection_match.group(1).strip()
        return {
            "platform_item_id": item_match.group(1) if item_match else None,
            "status": status,
            "rejection_reason": rejection,
            "text": text[:2000],
        }

    async def _confirm_dialog(
        self, page: Page, confirm_names: tuple[str, ...]
    ) -> None:
        dialogs = page.get_by_role("dialog")
        visible = []
        for _ in range(10):
            visible = [
                dialogs.nth(index)
                for index in range(await dialogs.count())
                if await dialogs.nth(index).is_visible()
            ]
            if visible:
                break
            await page.wait_for_timeout(500)
        if not visible:
            return
        if len(visible) != 1:
            raise ActionError("操作后出现多个确认弹窗，未继续点击")
        names = "|".join(re.escape(name) for name in confirm_names)
        confirm = await self._visible_single(
            visible[0]
            .locator("button, a, [role=button]")
            .filter(has_text=re.compile(rf"^\s*(?:{names})\s*$")),
            "弹窗确认按钮",
        )
        await confirm.click()

    async def _wait_for_row_markers(
        self, page: Page, platform_item_id: str, markers: tuple[str, ...]
    ) -> bool:
        try:
            await page.wait_for_function(
                """
                ({ itemId, markers }) => Array.from(
                    document.querySelectorAll('.ecom-g-table-row, tbody tr')
                ).some(row => (row.textContent || '').includes(itemId)
                    && markers.some(marker => (row.textContent || '').includes(marker)))
                """,
                arg={"itemId": platform_item_id, "markers": list(markers)},
                timeout=self.settings.timeout_ms,
            )
        except PlaywrightTimeoutError:
            return False
        return True

    async def _wait_for_row_removed(
        self, page: Page, platform_item_id: str, timeout_ms: int = 5_000
    ) -> bool:
        try:
            await page.wait_for_function(
                """itemId => !Array.from(
                    document.querySelectorAll('table tbody tr.ecom-g-table-row')
                ).some(row => (row.textContent || '').includes(itemId))""",
                arg=platform_item_id,
                timeout=timeout_ms,
            )
        except PlaywrightTimeoutError:
            return False
        return True

    async def _row_action(
        self, row: Locator, action_names: tuple[str, ...]
    ) -> Locator:
        names = "|".join(re.escape(name) for name in action_names)
        locator = row.locator("button, a, [role=button]").filter(
            has_text=re.compile(rf"^\s*(?:{names})\s*$")
        )
        try:
            await locator.first.wait_for(state="visible", timeout=5_000)
        except PlaywrightTimeoutError:
            pass
        return await self._visible_single(
            locator,
            f"商品行操作（{'/'.join(action_names)}）",
        )

    async def _visible_single(self, locator: Locator, description: str) -> Locator:
        visible = [
            locator.nth(index)
            for index in range(await locator.count())
            if await locator.nth(index).is_visible()
        ]
        if len(visible) != 1:
            raise ActionError(
                f"{description}需要恰好一个可见元素，实际找到 {len(visible)} 个；未执行操作"
            )
        return visible[0]

    def _validate_draft(self, payload: dict[str, Any]) -> None:
        try:
            ListingDraftData.model_validate(payload.get("draft"))
        except ValidationError as exc:
            raise ActionError(f"商品草稿参数无效：{exc}") from exc

    def _require_confirm(self, payload: dict[str, Any]) -> None:
        if payload.get("confirm") is not True:
            raise ActionError(
                "该动作可能修改页面或商品状态，必须在 payload 中显式设置 confirm=true"
            )

    def _required_string(self, payload: dict[str, Any], key: str) -> str:
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ActionError(f"{key} 必须是非空字符串")
        return value.strip()

    def _extract_count(self, text: str, label: str) -> int | None:
        match = re.search(rf"{re.escape(label)}\s*[（(]?\s*(\d+)", text)
        return int(match.group(1)) if match else None
