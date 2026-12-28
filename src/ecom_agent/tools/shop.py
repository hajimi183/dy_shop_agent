from typing import Any, Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ecom_agent.browser.client import run_action

DEFAULT_SHOP_ID = "default"


class ListingDraft(BaseModel):
    """提交给抖音商城的商品草稿。"""

    external_sku: str = Field(description="本地商品编号，用于幂等判断与状态查询")
    title: str = Field(description="商品标题")
    price: float = Field(description="售价，单位元")
    stock: int = Field(description="库存数量")
    category_id: str = Field(description="平台类目 ID")
    images: list[str] = Field(
        default_factory=list, description="主图对象键或 URL，按展示顺序"
    )
    attributes: dict[str, str] = Field(
        default_factory=dict, description="类目属性键值，缺省时不填写"
    )


class ShopSnapshotInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )


class ShopLoginInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )


class ShopLogoutInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )


class ListingStatusInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    external_sku: str = Field(description="本地商品编号")


class ListingReviewListInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    max_pages: int = Field(
        default=50, ge=1, le=200, description="最多读取页数，默认 50 页"
    )


class ListingAllInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    status: str | None = Field(
        default=None,
        description="可选状态筛选，如 已下架/售卖中/已售罄/审核中/审核驳回/已封禁；省略返回全部商品",
    )
    max_pages: int = Field(
        default=50, ge=1, le=200, description="最多读取页数，默认 50 页"
    )


class ListingCreateInput(BaseModel):
    """在抖店创建商品并提交发布；关键字段会先触发人工确认弹窗。"""

    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    title: str = Field(
        description="商品标题：15-60 个字符（8-30 个汉字），由人工确认填写"
    )
    short_title: str | None = Field(
        default=None,
        description="导购短标题，最多 24 个字符（12 个汉字），可选",
    )
    price: float | None = Field(
        default=None, description="售价，单位元，必须大于 0；由人工确认填写"
    )
    stock: int | None = Field(
        default=None, description="现货库存数量（整数）；由人工确认填写"
    )
    delivery_mode: str | None = Field(
        default=None,
        description="发货模式：现货 / 预售 / 现货预售混合（可选，页面置灰的选项不可选）",
    )
    delivery_time: str | None = Field(
        default=None, description="现货发货时间：当日发 / 次日发 / 48小时（可选）"
    )
    main_images: list[str] = Field(
        default_factory=list,
        description="商品主图：至少 1 张，传本地文件绝对路径或图片 URL 列表",
    )
    detail_images: list[str] = Field(
        default_factory=list,
        description="商品详情图：至少 1 张，传本地文件绝对路径或图片 URL 列表",
    )
    hint: str | None = Field(
        default=None,
        description=(
            "给人工确认弹窗的动态提示，例如上次平台校验报错或最新规范要求"
            "（如“标题必须是8位数字”）；会展示给用户，用户填写的值会覆盖模型参数"
        ),
    )
    field_hints: dict[str, str] | None = Field(
        default=None,
        description=(
            "按字段给出的动态要求，例如 {'title': '必须包含品牌词且为8-30个汉字'}，"
            "会显示在人工确认弹窗对应字段的说明中"
        ),
    )
    confirm: bool = Field(
        default=False, description="明确确认发布商品时必须为 true（人工确认后自动置 true）"
    )


class ListingSkuUpdate(BaseModel):
    """按规格修改价格与库存；sku_id 与 merchant_code 至少提供一个（单规格商品可都省略）。"""

    sku_id: str | None = Field(
        default=None, description="平台 SKUID，与 merchant_code 二选一"
    )
    merchant_code: str | None = Field(
        default=None, description="商家编码（erp 编码），与 sku_id 二选一"
    )
    price: float | None = Field(
        default=None, description="该规格的新售价，单位元，必须大于 0"
    )
    stock: int | None = Field(
        default=None, description="该规格新的现货库存绝对值，不能小于 0"
    )


class ListingUpdateInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    platform_item_id: str = Field(description="平台商品 ID")
    title: str | None = Field(
        default=None, description="新商品标题，需 8-30 个汉字（15-60 个字符）"
    )
    short_title: str | None = Field(
        default=None,
        description="新导购短标题，最多 12 个汉字（24 个字符），传空字符串表示清空",
    )
    delivery_mode: str | None = Field(
        default=None,
        description="新发货模式：现货 / 预售 / 现货预售混合（仅页面未置灰的选项可选）",
    )
    delivery_time: str | None = Field(
        default=None, description="新现货发货时间：当日发 / 次日发 / 48小时"
    )
    price: float | None = Field(
        default=None, description="单规格商品的新售价，单位元；多规格商品请用 skus"
    )
    stock: int | None = Field(
        default=None, description="单规格商品新的现货库存绝对值；多规格商品请用 skus"
    )
    skus: list[ListingSkuUpdate] | None = Field(
        default=None,
        description="多规格商品按规格修改价格与库存；与 price/stock 不能同时使用",
    )
    hint: str | None = Field(
        default=None,
        description="给人工确认弹窗的动态提示（如上次平台校验报错或新的格式要求）",
    )
    field_hints: dict[str, str] | None = Field(
        default=None, description="按字段给出的动态要求，会显示在确认弹窗对应字段说明中"
    )
    confirm: bool = Field(
        default=False, description="明确确认修改并保存商品时必须为 true"
    )


class ListingAttributesInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    platform_item_id: str = Field(description="平台商品 ID")
    attributes: dict[str, str] = Field(
        description=(
            "要修改或补全的类目属性键值对象，例如 "
            '{"型号": "LY-001", "生产企业名称": "XX工具厂", "产地": "浙江省"}；'
            "只传需要修改的属性，属性名必须与商品编辑页类目属性名称一致"
        )
    )
    hint: str | None = Field(
        default=None, description="给人工确认弹窗的动态提示"
    )
    field_hints: dict[str, str] | None = Field(
        default=None, description="按字段给出的动态要求，会显示在确认弹窗对应字段说明中"
    )
    confirm: bool = Field(
        default=False, description="明确确认修改类目属性并保存时必须为 true"
    )


class ListingPublishInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    platform_item_id: str = Field(description="平台商品 ID")
    hint: str | None = Field(default=None, description="给人工确认弹窗的动态提示")
    confirm: bool = Field(default=False, description="明确确认提交审核时必须为 true")


class ListingBatchInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    platform_item_ids: list[str] = Field(description="平台商品 ID 列表")
    hint: str | None = Field(default=None, description="给人工确认弹窗的动态提示")
    confirm: bool = Field(default=False, description="明确确认批量上下架时必须为 true")


class OrderListInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    status: str = Field(
        description=(
            "必填，只填一个订单状态标签：全部订单 / 待支付 / 待发货 / "
            "24h需发货及揽收 / 超时未发货及揽收 / 已发货 / 售后中 / 已完成 / 已关闭。"
            "需要查询多个状态时请按状态分别调用本工具，不要合并传入"
        )
    )
    max_pages: int = Field(
        default=50, ge=1, le=200, description="最多读取页数，默认 50 页"
    )


class OrderDetailInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    order_id: str = Field(description="平台订单编号（纯数字）")


class AftersaleListInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    status: str = Field(
        default="全部",
        description=(
            "可选，售后快捷筛选状态，默认 全部：全部待审核 / 未发货退款 / 已发货退款 / "
            "退货退款 / 换货 / 补寄 / 维修 / 全部待收货/发货/取货 / 退货待收货 / "
            "换货待收货/发货 / 退货待取货 / 待消费者退货 / 待消费者收货 / 投诉至监管 / "
            "催售后 / 临期6h待处理 / 仲裁待协商 / 仲裁待举证 / 仲裁平台处理中"
        ),
    )
    max_pages: int = Field(
        default=50, ge=1, le=200, description="最多读取页数，默认 50 页"
    )


class AftersaleDetailInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    after_sale_id: str = Field(description="平台售后编号（纯数字，可从售后列表获取）")


class AftersaleApproveRefundInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    after_sale_id: str = Field(description="平台售后编号（纯数字，可从售后列表获取）")
    hint: str | None = Field(
        default=None, description="给人工确认弹窗的动态提示"
    )
    field_hints: dict[str, str] | None = Field(
        default=None, description="按字段给出的动态要求，会显示在确认弹窗对应字段说明中"
    )
    confirm: bool = Field(
        default=False, description="明确确认同意该售后单退款时必须为 true"
    )


class CouponListInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    category: str | None = Field(
        default=None,
        description="可选优惠券分类：基础优惠券 / 复购券 / 人群惊喜券；省略查询全部",
    )
    max_pages: int = Field(
        default=20, ge=1, le=200, description="最多读取页数，默认 20 页"
    )


class ShopActionInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )


class ImConversationsInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    scope: str = Field(
        default="当前会话",
        description="会话范围：当前会话（默认） / 最近联系",
    )
    go_online: bool = Field(
        default=False,
        description="是否在离线时自动点击「立即上线」切换为在线，默认 false 只查询",
    )


class ImMessagesInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    buyer: str | None = Field(
        default=None,
        description="买家昵称（如 用户6636261840708），省略时读取第一个会话",
    )
    scope: str = Field(
        default="当前会话",
        description="会话范围：当前会话（默认） / 最近联系；当前会话找不到买家时会自动尝试最近联系",
    )
    limit: int = Field(
        default=50, ge=1, le=200, description="最多返回最近多少条消息，默认 50 条"
    )


class ImSendMessageInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    buyer: str = Field(description="要回复的买家昵称，必须与飞鸽会话列表一致")
    message: str = Field(description="要发送给买家的消息内容，最多 800 字")
    hint: str | None = Field(
        default=None, description="给人工确认弹窗的动态提示"
    )
    field_hints: dict[str, str] | None = Field(
        default=None, description="按字段给出的动态要求，会显示在确认弹窗对应字段说明中"
    )
    confirm: bool = Field(
        default=False, description="明确确认向该买家发送这条消息时必须为 true"
    )


class OrderPendingShipInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    max_pages: int = Field(
        default=50, ge=1, le=200, description="最多读取页数，默认 50 页"
    )


class ImKnowledgeDocUploadInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    file_path: str = Field(
        min_length=1,
        description=(
            "Worker 电脑上要上传的文档绝对路径，例如 "
            "C:\\Users\\30331\\Desktop\\扳手_商品知识问答.xlsx；"
            "支持 .doc/.docx/.xlsx/.pdf/.ppt/.pptx/.txt/.md，最大 10MB"
        ),
    )
    scope: Literal["all", "product"] = Field(
        default="product",
        description="关联商品范围：all=不限商品；product=指定商品（需同时传 product_id）",
    )
    product_id: str | None = Field(
        default=None,
        max_length=25,
        description="scope=product 时必填，纯数字抖店商品 ID，例如 3861867836339257408",
    )
    hint: str | None = Field(
        default=None, description="给人工确认弹窗的动态提示"
    )
    field_hints: dict[str, str] | None = Field(
        default=None, description="按字段给出的动态要求，会显示在确认弹窗对应字段说明中"
    )
    confirm: bool = Field(
        default=False,
        description="明确确认向飞鸽知识库上传该文档时必须为 true",
    )


class ImProductPropertyAddInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    product_id: str = Field(
        min_length=5,
        max_length=25,
        description="抖店商品 ID（纯数字），例如 3861867836339257408",
    )
    property_key: str = Field(
        min_length=1,
        max_length=20,
        description="通用属性名称，最多 20 个字符，例如「长度多长」",
    )
    property_value: str = Field(
        min_length=1,
        max_length=500,
        description="通用属性值，最多 500 个字符，例如「13cm」",
    )
    hint: str | None = Field(
        default=None, description="给人工确认弹窗的动态提示"
    )
    field_hints: dict[str, str] | None = Field(
        default=None, description="按字段给出的动态要求，会显示在确认弹窗对应字段说明中"
    )
    confirm: bool = Field(
        default=False,
        description="明确确认向该商品知识库写入这条通用属性时必须为 true",
    )


class OrderShipInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    order_id: str = Field(description="平台订单编号（订单管理列表里的订单编号）")
    tracking_number: str = Field(
        description="物流单号，5-40 位数字/字母/连字符，由用户提供"
    )
    logistics_company: str = Field(
        description=(
            "物流公司名称，如 中通快递、圆通速递、韵达快递、申通快递、极兔速递、"
            "顺丰速运、邮政EMS；由用户提供，工具会按名称在下拉候选中匹配（自动忽略“(常用)”后缀）"
        )
    )
    hint: str | None = Field(
        default=None,
        description="给人工确认弹窗的动态提示（如上次平台报错：物流单号需 12 位数字）",
    )
    field_hints: dict[str, str] | None = Field(
        default=None, description="按字段给出的动态要求，会显示在确认弹窗对应字段说明中"
    )
    confirm: bool = Field(
        default=False, description="明确确认给该订单发货时必须为 true"
    )


@tool("shop_snapshot", args_schema=ShopSnapshotInput)
async def shop_snapshot(shop_id: str = DEFAULT_SHOP_ID) -> dict[str, Any]:
    """读取店铺已封禁、审核中、审核驳回数量，以及登录态是否有效。"""
    return await run_action(shop_id=shop_id, action="shop.snapshot", payload={})


@tool("shop_login", args_schema=ShopLoginInput)
async def shop_login(shop_id: str = DEFAULT_SHOP_ID) -> dict[str, Any]:
    """获取抖店登录二维码地址；未登录或登录过期时用它扫码登录。"""
    return await run_action(shop_id=shop_id, action="shop.login", payload={})


@tool("shop_logout", args_schema=ShopLogoutInput)
async def shop_logout(shop_id: str = DEFAULT_SHOP_ID) -> dict[str, Any]:
    """注销服务器浏览器上的抖店登录态，清除本地登录 Cookie 与存储；仅在用户明确要求退出登录时调用。"""
    return await run_action(shop_id=shop_id, action="shop.logout", payload={})


@tool("listing_status", args_schema=ListingStatusInput)
async def listing_status(external_sku: str, shop_id: str = DEFAULT_SHOP_ID) -> dict[str, Any]:
    """按本地商品编号查询平台商品状态与驳回原因。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.status",
        payload={"external_sku": external_sku},
    )


@tool("listing_pending_review", args_schema=ListingReviewListInput)
async def listing_pending_review(
    shop_id: str = DEFAULT_SHOP_ID, max_pages: int = 50
) -> dict[str, Any]:
    """读取所有审核中商品：商品 ID、标题、主图、审核状态、送审时间，自动翻页。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.pending_review",
        payload={"max_pages": max_pages},
    )


@tool("listing_rejected", args_schema=ListingReviewListInput)
async def listing_rejected(
    shop_id: str = DEFAULT_SHOP_ID, max_pages: int = 50
) -> dict[str, Any]:
    """读取所有审核驳回商品：商品 ID、标题、主图、驳回原因、规则链接、送审/驳回时间，自动翻页。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.rejected",
        payload={"max_pages": max_pages},
    )


@tool("listing_banned", args_schema=ListingReviewListInput)
async def listing_banned(
    shop_id: str = DEFAULT_SHOP_ID, max_pages: int = 50
) -> dict[str, Any]:
    """读取所有已封禁商品：商品 ID、标题、主图、价格、库存、销量、质量分、下架时间，自动翻页。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.banned",
        payload={"max_pages": max_pages},
    )


@tool("listing_selling", args_schema=ListingReviewListInput)
async def listing_selling(
    shop_id: str = DEFAULT_SHOP_ID, max_pages: int = 50
) -> dict[str, Any]:
    """读取售卖中商品及数量：商品 ID、标题、主图、状态、价格、库存、销量、质量分、可执行操作（含 下架），自动翻页。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.selling",
        payload={"max_pages": max_pages},
    )


@tool("listing_sold_out", args_schema=ListingReviewListInput)
async def listing_sold_out(
    shop_id: str = DEFAULT_SHOP_ID, max_pages: int = 50
) -> dict[str, Any]:
    """读取已售罄商品及数量：商品 ID、标题、主图、状态、价格、库存、销量、质量分、可执行操作，自动翻页。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.sold_out",
        payload={"max_pages": max_pages},
    )


@tool("listing_offline", args_schema=ListingReviewListInput)
async def listing_offline(
    shop_id: str = DEFAULT_SHOP_ID, max_pages: int = 50
) -> dict[str, Any]:
    """读取已下架商品及数量（这些商品可上架）：商品 ID、标题、主图、状态、价格、库存、销量、质量分、可执行操作（含 上架），自动翻页。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.offline",
        payload={"max_pages": max_pages},
    )


@tool("listing_approved", args_schema=ListingReviewListInput)
async def listing_approved(
    shop_id: str = DEFAULT_SHOP_ID, max_pages: int = 50
) -> dict[str, Any]:
    """读取审核通过商品及数量：商品 ID、标题、主图、状态、价格、库存、销量、质量分、可执行操作，自动翻页。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.approved",
        payload={"max_pages": max_pages},
    )


@tool("listing_all", args_schema=ListingAllInput)
async def listing_all(
    status: str | None = None,
    max_pages: int = 50,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """读取全部商品并自动翻页：商品 ID、标题、状态、价格、库存、销量、质量分，以及行内可执行操作 available_actions（是否含 上架/下架）。想找可上架商品时传 status="已下架"（或"已售罄"），或直接看 available_actions 是否包含"上架"。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.all",
        payload={"status": status, "max_pages": max_pages},
    )


@tool("listing_create", args_schema=ListingCreateInput)
async def listing_create(
    title: str,
    short_title: str | None = None,
    price: float | None = None,
    stock: int | None = None,
    delivery_mode: str | None = None,
    delivery_time: str | None = None,
    main_images: list[str] | None = None,
    detail_images: list[str] | None = None,
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """在抖店创建商品并提交发布：先上传商品主图和详情图（本地路径或图片 URL）、填写标题并选择类目，再在商品信息表单里填写导购短标题、售价、库存、发货模式与现货发货时间，点击发布商品。所有关键字段会先触发人工确认弹窗，由用户逐个确认或填写。平台校验失败时 status=failed，errors 原样返回平台提示；若页面流程变化/弹窗卡住，返回 stuck=true 及截图转文字说明，请据此修正参数重试或停止并告知用户需要调整 Playwright 逻辑。"""
    payload: dict[str, Any] = {
        "title": title,
        "main_images": main_images or [],
        "detail_images": detail_images or [],
        "confirm": confirm,
    }
    optional_fields = {
        "short_title": short_title,
        "price": price,
        "stock": stock,
        "delivery_mode": delivery_mode,
        "delivery_time": delivery_time,
    }
    for key, value in optional_fields.items():
        if value is not None:
            payload[key] = value
    return await run_action(shop_id=shop_id, action="listing.create", payload=payload)


@tool("listing_update", args_schema=ListingUpdateInput)
async def listing_update(
    platform_item_id: str,
    title: str | None = None,
    short_title: str | None = None,
    delivery_mode: str | None = None,
    delivery_time: str | None = None,
    price: float | None = None,
    stock: int | None = None,
    skus: list[ListingSkuUpdate] | None = None,
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """编辑已有商品并保存：可修改商品标题、导购短标题、价格、发货模式、现货发货时间，以及对应规格的价格与库存（stock 是改后的目标库存绝对值，不是增减量）。单规格用 price/stock，多规格用 skus（按 sku_id 或商家编码）。仅在 confirm=true 时执行，保存后会自动重新打开编辑页回读校验。降价超过平台阈值时平台会弹出“价格低于此前价格60%”资损提醒，confirm=true 时工具会自动确认继续发布，调用前必须已获得用户明确同意。"""
    payload: dict[str, Any] = {
        "platform_item_id": platform_item_id,
        "confirm": confirm,
    }
    optional_fields = {
        "title": title,
        "short_title": short_title,
        "delivery_mode": delivery_mode,
        "delivery_time": delivery_time,
        "price": price,
        "stock": stock,
    }
    for key, value in optional_fields.items():
        if value is not None:
            payload[key] = value
    if skus is not None:
        payload["skus"] = [
            item.model_dump(exclude_none=True)
            if isinstance(item, ListingSkuUpdate)
            else item
            for item in skus
        ]
    return await run_action(shop_id=shop_id, action="listing.update", payload=payload)


@tool("listing_attributes_update", args_schema=ListingAttributesInput)
async def listing_attributes_update(
    platform_item_id: str,
    attributes: dict[str, str],
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """修改或补全商品类目属性并保存（如 型号、生产企业名称、产地、商品类型、主材质、尺寸、含包装最大尺寸/重量 等，具体以商品编辑页类目属性为准）：打开编辑页填写文本输入或下拉选择属性，点发布商品，成功后重新打开编辑页回读确认。高风险操作，仅在 confirm=true 时执行；平台校验失败会原样返回错误。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.attributes_update",
        payload={
            "platform_item_id": platform_item_id,
            "attributes": attributes,
            "confirm": confirm,
        },
    )


@tool("listing_publish", args_schema=ListingPublishInput)
async def listing_publish(
    platform_item_id: str,
    confirm: bool = False,
    hint: str | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """把商品草稿提交平台审核；仅在 confirm=true 时执行。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.publish",
        payload={"platform_item_id": platform_item_id, "confirm": confirm},
    )


@tool("listing_off_shelf", args_schema=ListingBatchInput)
async def listing_off_shelf(
    platform_item_ids: list[str],
    confirm: bool = False,
    hint: str | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """批量下架商品，仅在 confirm=true 时执行，返回逐条结果与失败原因。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.off_shelf",
        payload={"platform_item_ids": platform_item_ids, "confirm": confirm},
    )


@tool("listing_on_shelf", args_schema=ListingBatchInput)
async def listing_on_shelf(
    platform_item_ids: list[str],
    confirm: bool = False,
    hint: str | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """批量重新上架商品，仅在 confirm=true 时执行，返回逐条结果与失败原因。"""
    return await run_action(
        shop_id=shop_id,
        action="listing.on_shelf",
        payload={"platform_item_ids": platform_item_ids, "confirm": confirm},
    )


@tool("order_list", args_schema=OrderListInput)
async def order_list(
    status: str,
    shop_id: str = DEFAULT_SHOP_ID,
    max_pages: int = 50,
) -> dict[str, Any]:
    """按单个订单状态查询订单列表并自动翻页，返回该状态订单数量及订单列表。status 必填且一次只能传一个状态标签：全部订单 / 待支付 / 待发货 / 24h需发货及揽收 / 超时未发货及揽收 / 已发货 / 售后中 / 已完成 / 已关闭（可用别名：全部、待付款、待收货、售后）。每个订单包含订单编号、下单时间、商品标题/规格/商家编码/商品单ID/单价/数量/售后状态/订单状态/承诺发货时效/商家收入金额/收货信息/可执行操作。用户问多个状态时分别调用，不要用一次调用合并多个状态。"""
    return await run_action(
        shop_id=shop_id,
        action="order.list",
        payload={"status": status, "max_pages": max_pages},
    )


@tool("order_detail", args_schema=OrderDetailInput)
async def order_detail(
    order_id: str, shop_id: str = DEFAULT_SHOP_ID
) -> dict[str, Any]:
    """按平台订单编号查询单个订单详情：订单与交易信息、退款/金额、买家与收货信息、商品信息、物流信息，以及页面可见文本 text。只读，不改订单。"""
    return await run_action(
        shop_id=shop_id,
        action="order.detail",
        payload={"order_id": order_id},
    )


@tool("aftersale_list", args_schema=AftersaleListInput)
async def aftersale_list(
    status: str = "全部",
    max_pages: int = 50,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """读取售后工作台售后单列表并自动翻页：售后编号、订单编号、售后类型、商品标题/规格/商家编码/标签、应付金额/购买件数、售后退款金额/申请件数/申请原因/申请时间、售后状态、纠纷仲裁、物流信息、可执行操作。status 可指定快捷筛选（如 全部待审核/未发货退款/已发货退款/退货退款/换货/补寄/维修 等），默认 全部。只读，不处理售后。"""
    return await run_action(
        shop_id=shop_id,
        action="aftersale.list",
        payload={"status": status, "max_pages": max_pages},
    )


@tool("aftersale_detail", args_schema=AftersaleDetailInput)
async def aftersale_detail(
    after_sale_id: str, shop_id: str = DEFAULT_SHOP_ID
) -> dict[str, Any]:
    """按平台售后编号查询售后单详情：售后类型/原因/申请时间、订单与物流信息、退款金额与退款记录、售后记录时间线，以及页面可见文本 text。只读，不处理售后。"""
    return await run_action(
        shop_id=shop_id,
        action="aftersale.detail",
        payload={"after_sale_id": after_sale_id},
    )


@tool("aftersale_approve_refund", args_schema=AftersaleApproveRefundInput)
async def aftersale_approve_refund(
    after_sale_id: str,
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """同意售后单退款（高风险写操作，必须 confirm=true）：打开售后详情点「直接退款」并确认，然后回读售后列表状态核对。仅适用于待商家审核且带「直接退款」按钮的售后单；返回 status（completed/unverified）、verified、after_sale_status、available_actions、toasts、url、message。会先触发人工确认弹窗。"""
    return await run_action(
        shop_id=shop_id,
        action="aftersale.approve_refund",
        payload={
            "after_sale_id": after_sale_id,
            "confirm": confirm,
        },
    )


@tool("coupon_list", args_schema=CouponListInput)
async def coupon_list(
    category: str | None = None,
    max_pages: int = 20,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """读取抖店优惠券管理列表（只读）：优惠券名称/优惠内容/领取与发放量/核销量/数据效果/推广方式/活动状态等，可按分类 基础优惠券/复购券/人群惊喜券 查询。不创建或修改优惠券。"""
    return await run_action(
        shop_id=shop_id,
        action="coupon.list",
        payload={"category": category, "max_pages": max_pages},
    )


@tool("alliance_status", args_schema=ShopActionInput)
async def alliance_status(shop_id: str = DEFAULT_SHOP_ID) -> dict[str, Any]:
    """查询店铺精选联盟（联盟推广）状态：是否已开通、若未开通则返回页面显示的入驻条件与限制，以及页面文本。只读，不提交入驻。"""
    return await run_action(
        shop_id=shop_id,
        action="alliance.status",
        payload={},
    )


@tool("im_conversations", args_schema=ImConversationsInput)
async def im_conversations(
    scope: str = "当前会话",
    go_online: bool = False,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """查询飞鸽客服工作台会话列表（只读）：返回在线状态、当前会话或最近联系会话数量及每个会话的买家昵称、最近时间、最后一条消息预览。scope 支持 当前会话 / 最近联系；go_online=true 时离线会自动点击立即上线。"""
    return await run_action(
        shop_id=shop_id,
        action="im.conversations",
        payload={"scope": scope, "go_online": go_online},
    )


@tool("im_messages", args_schema=ImMessagesInput)
async def im_messages(
    buyer: str | None = None,
    scope: str = "当前会话",
    limit: int = 50,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """读取飞鸽客服与某个买家的聊天记录（只读）：返回在线状态、买家昵称、消息总数和最近消息列表（sender: buyer/seller/seller_card/system，text、time、read、raw_text 等）。buyer 为买家昵称；省略时读取第一个会话；当前会话找不到买家时会尝试最近联系。"""
    return await run_action(
        shop_id=shop_id,
        action="im.messages",
        payload={"buyer": buyer, "scope": scope, "limit": limit},
    )


@tool("im_send_message", args_schema=ImSendMessageInput)
async def im_send_message(
    buyer: str,
    message: str,
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """向飞鸽客服指定买家会话发送一条回复消息（高风险写操作，必须 confirm=true）：在消息输入框填写内容并点击发 送，等待聊天记录确认。buyer 必须是飞鸽会话列表里的买家昵称，message 最多 800 字；会先触发人工确认弹窗，由用户核对买家昵称和消息内容。返回 status（completed/unverified）、verified、buyer、content、online、before_count、after_count、recent_messages、message。"""
    return await run_action(
        shop_id=shop_id,
        action="im.send_message",
        payload={
            "buyer": buyer,
            "message": message,
            "confirm": confirm,
        },
    )


@tool("im_product_property_add", args_schema=ImProductPropertyAddInput)
async def im_product_property_add(
    product_id: str,
    property_key: str,
    property_value: str,
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """给飞鸽智能客服「商品知识 → 自定义信息 → 通用属性」添加一条自定义属性（高风险写操作，必须 confirm=true，会先触发人工确认弹窗）。例如为商品 3861867836339257408 添加属性名称「长度多长」、属性值「13cm」，之后买家咨询长度相关问题时智能客服知识库即可匹配到该属性回答。入参：product_id 纯数字抖店商品 ID；property_key 属性名称最多 20 字；property_value 属性值最多 500 字。流程：打开飞鸽知识库 → 按商品 ID 保存通用属性 → 回读通用属性列表确认。返回 platform、status（completed 成功确认 / unverified 未确认）、verified、product_id、property_key、property_value、properties（该商品当前全部通用属性 key/value）、url、message。"""
    return await run_action(
        shop_id=shop_id,
        action="im.product_property_add",
        payload={
            "product_id": product_id,
            "property_key": property_key,
            "property_value": property_value,
            "confirm": confirm,
        },
    )


@tool("im_knowledge_doc_upload", args_schema=ImKnowledgeDocUploadInput)
async def im_knowledge_doc_upload(
    file_path: str,
    scope: str = "product",
    product_id: str | None = None,
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """向飞鸽智能客服知识库「文档管理」上传问答/商品知识文档（高风险写操作，必须 confirm=true，会先触发人工确认弹窗）。支持关联范围：scope=all 不限商品；scope=product 指定商品（必须同时传 product_id）。入参 file_path 为 Worker 电脑上的文档绝对路径（支持 .doc/.docx/.xlsx/.pdf/.ppt/.pptx/.txt/.md，最大 10MB）。流程：打开飞鸽文档管理 → 上传文档 → 选择文件 → 选择关联商品（指定商品时按商品 ID 搜索勾选）→ 点击下一步 → 等待页面显示「正在解析中」。返回 platform、status、verified、scope、product_id、file_name、state_text、url、message。注意：解析完成后需人工在「文档管理」查看解析结果并手动采纳才生效；飞鸽不允许同名文档，同名时返回错误提示需先删除旧文档。"""
    return await run_action(
        shop_id=shop_id,
        action="im.knowledge_doc_upload",
        payload={
            "file_path": file_path,
            "scope": scope,
            "product_id": product_id,
            "confirm": confirm,
        },
    )


@tool("order_pending_ship", args_schema=OrderPendingShipInput)
async def order_pending_ship(
    shop_id: str = DEFAULT_SHOP_ID, max_pages: int = 50
) -> dict[str, Any]:
    """读取所有待发货订单及数量，自动翻页：订单编号、下单时间、商品标题/规格/商家编码/商品单ID/单价/数量/售后状态/订单状态/承诺发货时效/商家收入金额/收货信息/可执行操作。"""
    return await run_action(
        shop_id=shop_id,
        action="order.pending_ship",
        payload={"max_pages": max_pages},
    )


@tool("order_ship", args_schema=OrderShipInput)
async def order_ship(
    order_id: str,
    tracking_number: str,
    logistics_company: str,
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """给指定待发货订单发货：发货弹窗选择发货方式「自行寄件发货」，填写物流单号和物流公司后提交。物流单号、物流公司必须由用户提供，仅在 confirm=true 时执行；成功后自动回读订单状态校验，status=completed 且 verified=true 才算发货成功。若平台校验不通过（如物流单号不合规/不存在），status=failed，errors 与 message 会原样返回平台提示文案，需如实转告用户。"""
    return await run_action(
        shop_id=shop_id,
        action="order.ship",
        payload={
            "order_id": order_id,
            "tracking_number": tracking_number,
            "logistics_company": logistics_company,
            "confirm": confirm,
        },
    )
