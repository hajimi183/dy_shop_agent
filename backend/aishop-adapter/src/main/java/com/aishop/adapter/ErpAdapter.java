package com.aishop.adapter;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/** ERP 适配器接口：第一版由本地 Mock 实现，后续可替换为真实 ERP 对接 */
public interface ErpAdapter {
    List<Map<String, Object>> fetchFactoryNewStyles(long factoryId, int limit);

    BigDecimal fetchCostPrice(long factoryId, String styleName, String category);

    String createPurchaseOrder(Map<String, Object> po);

    String applyWaybill(Map<String, Object> returnApply);

    String fetchReturnTracking(String waybillNo);

    List<Map<String, Object>> fetchReturnCandidates();

    /** 店铺某日经营数据，返回 null 表示该店当日数据缺失 */
    Map<String, Object> fetchDailyMetrics(long shopId, LocalDate date);

    /** 备用数据源：缺失时自动补齐 */
    Map<String, Object> fetchFallbackMetrics(long shopId, LocalDate date);

    void simulateStockChange(String skuCode, int newStock);

    /** 模拟“库存变动事件漏推”：只改 ERP 侧库存，不产生事件，等待全量对账发现 */
    void simulateMissedStockChange(String skuCode, int newStock);

    Map<String, Integer> fetchAllStock();

    String nextOrderNo();
}
