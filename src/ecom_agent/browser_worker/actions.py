import re
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import Locator, Page, TimeoutError as PlaywrightTimeoutError
from pydantic import BaseModel, Field, ValidationError

from ecom_agent.browser_worker.session import BrowserSession
from ecom_agent.browser_worker.settings import WorkerSettings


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
            "shop.snapshot": self.shop_snapshot,
            "shop.login": self.shop_login,
            "shop.logout": self.shop_logout,
            "listing.status": self.listing_status,
            "listing.pending_review": self.listing_pending_review,
            "listing.rejected": self.listing_rejected,
            "listing.banned": self.listing_banned,
            "listing.create": self.listing_create,
            "listing.update": self.listing_update,
            "listing.publish": self.listing_publish,
            "listing.off_shelf": self.listing_off_shelf,
            "listing.on_shelf": self.listing_on_shelf,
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
        include_html = payload.get("include_html") is True
        max_rows = payload.get("max_rows", 20)
        if isinstance(max_rows, bool) or not isinstance(max_rows, int) or max_rows < 1:
            raise ActionError("max_rows 必须是正整数")
        max_rows = min(max_rows, 100)
        return await page.evaluate(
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
                    clickables: Array.from(row.querySelectorAll('button, a, [role=button]'))
                        .filter(visible)
                        .filter(el => compact(el).length > 0)
                        .map(elementInfo)
                        .slice(0, 30),
                }));
                const inputs = Array.from(document.querySelectorAll('input, textarea'))
                    .filter(visible)
                    .map(el => ({
                        tag: el.tagName,
                        type: el.type || '',
                        placeholder: el.placeholder || '',
                        cls: String(el.className || '').slice(0, 120),
                    }))
                    .slice(0, 30);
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
                return {
                    url: location.href,
                    title: document.title,
                    headers,
                    row_count: rowEls.length,
                    rows,
                    inputs,
                    buttons,
                    dialogs,
                    pagination: {
                        total_text: totalEl ? compact(totalEl) : null,
                        active_page: activeEl ? compact(activeEl) : null,
                    },
                    body_text_head: compact(document.body).slice(0, 500),
                };
            }""",
            {"includeHtml": include_html, "maxRows": max_rows},
        )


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

    async def _listing_review_list(
        self, url: str, status_label: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        max_pages = payload.get("max_pages", 50)
        if isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1:
            raise ActionError("max_pages 必须是正整数")
        max_pages = min(max_pages, 200)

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
        pages_read = 0
        complete = False

        for page_index in range(1, max_pages + 1):
            pages_read = page_index
            page_headers, page_items, is_empty = await self._read_review_page(page)
            if page_headers:
                headers = page_headers
            for item in page_items:
                if not item.get("status"):
                    item["status"] = status_label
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
            total = len(items)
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
                    )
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

            item: dict[str, Any] = {
                "platform_item_id": id_match.group(1) if id_match else None,
                "title": title or None,
                "image_url": image_url,
                "status": cell_text(status_index) or None,
            }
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
        self._validate_draft(payload)
        raise ActionError(
            "商品创建功能尚未完成自动化表单校准，暂不支持通过工具创建商品"
        )

    async def listing_update(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._required_string(payload, "platform_item_id")
        self._validate_draft(payload)
        raise ActionError(
            "商品编辑功能尚未完成自动化表单校准，暂不支持通过工具修改商品"
        )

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
        )

    async def listing_on_shelf(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_confirm(payload)
        return await self._change_batch(
            payload,
            action_names=("上架",),
            success_markers=("售卖中", "出售中", "在售"),
            confirm_names=("立即上架", "确认上架", "确定", "确认"),
        )

    async def _change_batch(
        self,
        payload: dict[str, Any],
        *,
        action_names: tuple[str, ...],
        success_markers: tuple[str, ...],
        confirm_names: tuple[str, ...],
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
            reason = await self._precheck_listing_action(item_id, action_names)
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
        self, item_id: str, action_names: tuple[str, ...]
    ) -> str | None:
        """只读预检：能唯一定位商品且操作按钮唯一可见时返回 None，否则返回原因。"""
        try:
            rows = await self._open_and_search(item_id)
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
    ) -> dict[str, Any]:
        rows = await self._open_and_search(platform_item_id)
        if len(rows) != 1:
            raise ActionError(
                f"商品 {platform_item_id} 的搜索结果为 {len(rows)} 条，未执行页面操作"
            )
        row = rows[0]
        action = await self._row_action(row, action_names)
        await action.click()
        await self._confirm_dialog(row.page, confirm_names)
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

    async def _open_and_search(self, query: str) -> list[Locator]:
        page = await self.session.open(self.settings.all_list_url)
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

    async def _row_action(
        self, row: Locator, action_names: tuple[str, ...]
    ) -> Locator:
        names = "|".join(re.escape(name) for name in action_names)
        return await self._visible_single(
            row.locator("button, a, [role=button]").filter(
                has_text=re.compile(rf"^\s*(?:{names})\s*$")
            ),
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
