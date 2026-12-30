package com.aishop.adapter;

import java.util.Map;

/** 电商平台适配器接口：第一版由本地 Mock 实现 */
public interface PlatformAdapter {
    /** 商品放入店铺仓库（不开售），返回平台商品 ID */
    String pushToWarehouse(long shopId, long styleId, Map<String, Object> item);

    /** 读取平台侧商品现状（写后核对用） */
    Map<String, Object> readItem(String externalId);

    void publishOnSale(long shopId, String externalId);

    String publishContent(long shopId, long styleId, Map<String, Object> content);
}
