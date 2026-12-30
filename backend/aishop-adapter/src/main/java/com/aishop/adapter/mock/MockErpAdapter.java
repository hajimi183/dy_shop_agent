package com.aishop.adapter.mock;

import com.aishop.adapter.ErpAdapter;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.*;

@Component
@RequiredArgsConstructor
public class MockErpAdapter implements ErpAdapter {
    private final MockControlService control;
    private final MockExtStockRepository extStockRepo;

    private static final List<String> CATEGORIES = List.of("TOP", "ACC", "BOTTOM", "SHOES", "DRESS", "HAT", "OUTER", "SET");
    private static final Map<String, String> CAT_CN = Map.of(
            "TOP", "上装", "ACC", "配饰", "BOTTOM", "下装", "SHOES", "鞋履",
            "DRESS", "连衣裙", "HAT", "帽饰", "OUTER", "外套", "SET", "套装");
    private static final List<String> COLORS = List.of("米白", "黑色", "卡其", "雾霾蓝", "焦糖", "浅灰", "豆绿");
    private static final List<String> STYLE_TAGS = List.of("法式", "通勤", "休闲", "甜酷", "复古", "简约");
    private static final List<String> SEASONS = List.of("春季", "夏季", "秋季", "冬季");
    private static final List<String> RETURN_STYLE_NAMES = List.of("法式碎花连衣裙", "通勤西装外套", "高腰阔腿裤", "软糯针织开衫");
    private static final List<String> RETURN_REASONS = List.of("尺码不合适", "颜色与描述不符", "七天无理由", "线头/做工问题");

    @Override
    public List<Map<String, Object>> fetchFactoryNewStyles(long factoryId, int limit) {
        int seq = control.increment("erp.factoryStyleSeq");
        int base = (seq - 1) * limit;
        List<Map<String, Object>> list = new ArrayList<>();
        for (int i = 0; i < limit; i++) {
            int idx = base + i;
            String category = CATEGORIES.get(idx % CATEGORIES.size());
            String color = COLORS.get((idx * 3) % COLORS.size());
            String styleTag = STYLE_TAGS.get((idx * 2) % STYLE_TAGS.size());
            String season = SEASONS.get(idx % SEASONS.size());
            String catCn = CAT_CN.get(category);
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("name", "2026" + season + styleTag + catCn + "新款" + String.format("%03d", idx + 1));
            m.put("category", category);
            m.put("categoryName", catCn);
            m.put("color", color);
            m.put("styleTag", styleTag);
            m.put("season", season);
            m.put("sizeRange", "S/M/L/XL");
            m.put("factoryId", factoryId);
            list.add(m);
        }
        return list;
    }

    @Override
    public BigDecimal fetchCostPrice(long factoryId, String styleName, String category) {
        int hash = Math.abs((styleName + "|" + factoryId + "|" + category).hashCode());
        return BigDecimal.valueOf(45 + hash % 76);
    }

    @Override
    public String createPurchaseOrder(Map<String, Object> po) {
        int seq = control.increment("erp.poSeq");
        return "PO" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd")) + "-" + String.format("%04d", seq);
    }

    @Override
    public String applyWaybill(Map<String, Object> returnApply) {
        int seq = control.increment("erp.waybillSeq");
        String no = "SF" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd")) + String.format("%06d", 100000 + seq);
        control.set("waybill.calls." + no, "0");
        return no;
    }

    @Override
    public String fetchReturnTracking(String waybillNo) {
        int calls = control.increment("waybill.calls." + waybillNo);
        return calls >= 2 ? "SIGNED" : "IN_TRANSIT";
    }

    @Override
    public List<Map<String, Object>> fetchReturnCandidates() {
        int batch = control.increment("erp.returnBatchSeq");
        List<Map<String, Object>> list = new ArrayList<>();
        for (int i = 0; i < 4; i++) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("returnNo", "RTN" + String.format("%04d", batch * 10 + i));
            m.put("orderNo", "ORD-PREV-" + String.format("%04d", batch * 10 + i));
            m.put("skuCode", "SKU-H" + (100 + (batch + i) % 50) + "-01");
            m.put("styleName", RETURN_STYLE_NAMES.get((batch + i) % RETURN_STYLE_NAMES.size()));
            m.put("qty", 1 + (i % 2));
            m.put("reason", RETURN_REASONS.get((batch + i) % RETURN_REASONS.size()));
            list.add(m);
        }
        return list;
    }

    @Override
    public Map<String, Object> fetchDailyMetrics(long shopId, LocalDate date) {
        if ((shopId * 31 + date.getDayOfYear()) % 7 == 0) {
            return null;
        }
        return metrics(shopId, date, false);
    }

    @Override
    public Map<String, Object> fetchFallbackMetrics(long shopId, LocalDate date) {
        return metrics(shopId, date, true);
    }

    private Map<String, Object> metrics(long shopId, LocalDate date, boolean fallback) {
        int seed = (int) (shopId * 97 + date.getDayOfYear() * 13L + (fallback ? 11 : 0));
        BigDecimal sales = BigDecimal.valueOf(2000 + (Math.abs(seed) * 37 % 15000) + 59.9).setScale(2, RoundingMode.HALF_UP);
        int orderCount = 18 + Math.abs(seed * 7) % 80;
        BigDecimal promotion = BigDecimal.valueOf(180 + Math.abs(seed * 11) % 800 + 0.5).setScale(2, RoundingMode.HALF_UP);
        BigDecimal refund = BigDecimal.valueOf(30 + Math.abs(seed * 5) % 260 + 0.25).setScale(2, RoundingMode.HALF_UP);
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("salesAmount", sales);
        m.put("orderCount", orderCount);
        m.put("promotionCost", promotion);
        m.put("refundAmount", refund);
        return m;
    }

    @Override
    public void simulateStockChange(String skuCode, int newStock) {
        MockExtStock stock = extStockRepo.findById(skuCode).orElseGet(() -> {
            MockExtStock s = new MockExtStock();
            s.setSkuCode(skuCode);
            return s;
        });
        stock.setStock(newStock);
        extStockRepo.save(stock);
    }

    @Override
    public void simulateMissedStockChange(String skuCode, int newStock) {
        simulateStockChange(skuCode, newStock);
    }

    @Override
    public Map<String, Integer> fetchAllStock() {
        Map<String, Integer> map = new LinkedHashMap<>();
        for (MockExtStock s : extStockRepo.findAll()) {
            map.put(s.getSkuCode(), s.getStock());
        }
        return map;
    }

    @Override
    public String nextOrderNo() {
        int seq = control.increment("erp.orderSeq");
        return "ORD" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd")) + String.format("%06d", seq);
    }
}
