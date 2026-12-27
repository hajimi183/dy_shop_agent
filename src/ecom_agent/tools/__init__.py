from langchain_core.tools import BaseTool

from ecom_agent.tools.media import video_pipeline_run
from ecom_agent.tools.shop import (
    aftersale_detail,
    aftersale_list,
    alliance_status,
    coupon_list,
    listing_all,
    listing_approved,
    listing_attributes_update,
    listing_banned,
    listing_create,
    listing_off_shelf,
    listing_offline,
    listing_on_shelf,
    listing_pending_review,
    listing_publish,
    listing_rejected,
    listing_selling,
    listing_sold_out,
    listing_status,
    listing_update,
    order_detail,
    order_list,
    order_pending_ship,
    order_ship,
    shop_login,
    shop_logout,
    shop_snapshot,
)

_AVAILABLE_TOOLS: dict[str, BaseTool] = {
    "shop_snapshot": shop_snapshot,
    "shop_login": shop_login,
    "shop_logout": shop_logout,
    "listing_status": listing_status,
    "listing_all": listing_all,
    "listing_pending_review": listing_pending_review,
    "listing_rejected": listing_rejected,
    "listing_banned": listing_banned,
    "listing_selling": listing_selling,
    "listing_sold_out": listing_sold_out,
    "listing_offline": listing_offline,
    "listing_approved": listing_approved,
    "listing_create": listing_create,
    "listing_update": listing_update,
    "listing_attributes_update": listing_attributes_update,
    "listing_publish": listing_publish,
    "listing_off_shelf": listing_off_shelf,
    "listing_on_shelf": listing_on_shelf,
    "order_list": order_list,
    "order_detail": order_detail,
    "order_pending_ship": order_pending_ship,
    "order_ship": order_ship,
    "aftersale_list": aftersale_list,
    "aftersale_detail": aftersale_detail,
    "coupon_list": coupon_list,
    "alliance_status": alliance_status,
    "video_pipeline_run": video_pipeline_run,
}


def get_tools(names: list[str]) -> list[BaseTool]:
    """根据工具名称列表返回对应工具，未知名称会被忽略。"""
    return [_AVAILABLE_TOOLS[name] for name in names if name in _AVAILABLE_TOOLS]
