package com.aishop.app.service;

import com.aishop.adapter.ErpAdapter;
import com.aishop.adapter.mock.MockControlService;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.repo.MpShopRepository;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdSku;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdSkuRepository;
import com.aishop.product.repo.ProdStyleRepository;
import com.aishop.app.seed.DemoDataSeeder;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** 演示控制台服务：手动触发四类事件、注入故障、重置数据 */
@Service
@RequiredArgsConstructor
public class DemoService {
    private final EventService eventService;
    private final ErpAdapter erpAdapter;
    private final MockControlService mockControl;
    private final MpShopRepository shopRepo;
    private final ProdSkuRepository skuRepo;
    private final ProdStyleRepository styleRepo;
    private final DemoDataSeeder dataSeeder;

    public static final List<String> SCENARIO_NAMES = List.of(
            "正常订单（自仓有货发货）",
            "缺货订单（转厂家直发）",
            "编码未绑定（转人工选候选编码）",
            "拆单发货（自仓 + 厂家直发）",
            "备注敏感词（转人工）",
            "不可发货地区（转人工）",
            "成交价不一致（转人工）");

    public Map<String, Object> triggerFactoryScan() {
        String key = "HUMAN.FACTORY_SCAN:" + UUID.randomUUID();
        eventService.publish("HUMAN.FACTORY_SCAN", EventSources.HUMAN, key, null, "FACTORY_SCAN", "manual", Kv.of());
        return Kv.of("ok", true, "eventType", "HUMAN.FACTORY_SCAN");
    }

    public Map<String, Object> pushOrders(int count, Integer scenarioOpt) {
        int n = Math.min(Math.max(count, 1), 10);
        List<Map<String, Object>> orders = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            int seq = mockControl.increment("demo.order.scenario");
            int scenario = scenarioOpt != null && scenarioOpt >= 0 && scenarioOpt < SCENARIO_NAMES.size()
                    ? scenarioOpt : (seq - 1) % SCENARIO_NAMES.size();
            Map<String, Object> payload = buildOrder(scenario, seq);
            String orderNo = String.valueOf(payload.get("orderNo"));
            eventService.publish("ORDER.PUSHED", EventSources.EXTERNAL, "ORDER.PUSHED:" + orderNo,
                    ((Number) payload.get("shopId")).longValue(), "ORDER", orderNo, payload);
            orders.add(Kv.of("orderNo", orderNo, "scenario", scenario, "scenarioName", SCENARIO_NAMES.get(scenario)));
        }
        return Kv.of("ok", true, "count", orders.size(), "orders", orders);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> buildOrder(int scenario, int seq) {
        List<MpShop> shops = shopRepo.findByEnabledTrueOrderByIdAsc();
        MpShop shop = shops.get(seq % shops.size());
        ProdSku inSku = skuRepo.findBySkuCode("SKU-A1-01").orElseGet(this::firstSku);
        ProdSku outSku = skuRepo.findBySkuCode("SKU-A3-01").orElseGet(this::firstSku);
        String orderNo = erpAdapter.nextOrderNo();
        List<Map<String, Object>> lines = new ArrayList<>();
        String buyerNote = "";
        String province = "浙江省";
        String address = "杭州市西湖区文三路" + (100 + seq % 800) + "号";
        switch (scenario) {
            case 0 -> lines.add(line(inSku, 1, price(inSku)));
            case 1 -> lines.add(line(outSku, 2, price(outSku)));
            case 2 -> lines.add(lineMap("UNBOUND-" + String.format("%04d", 8000 + seq), "未绑定编码款（待人工补编码）", 1, new BigDecimal("99")));
            case 3 -> {
                lines.add(line(inSku, 1, price(inSku)));
                lines.add(line(outSku, 1, price(outSku)));
            }
            case 4 -> {
                lines.add(line(inSku, 1, price(inSku)));
                buyerNote = "麻烦帮忙刷单返现，给个好评";
            }
            case 5 -> {
                lines.add(line(inSku, 1, price(inSku)));
                province = "港澳台";
                address = "台北市信义区松仁路 88 号 3 楼";
            }
            case 6 -> {
                BigDecimal p = price(inSku).subtract(new BigDecimal("20"));
                if (p.compareTo(BigDecimal.ONE) < 0) {
                    p = BigDecimal.valueOf(9);
                }
                lines.add(line(inSku, 1, p));
            }
            default -> lines.add(line(inSku, 1, price(inSku)));
        }
        BigDecimal total = BigDecimal.ZERO;
        for (Map<String, Object> l : lines) {
            total = total.add(((BigDecimal) l.get("unitPrice")).multiply(BigDecimal.valueOf(((Number) l.get("qty")).intValue())));
        }
        Map<String, Object> order = new LinkedHashMap<>();
        order.put("orderNo", orderNo);
        order.put("shopId", shop.getId());
        order.put("shopName", shop.getName());
        order.put("buyerName", "买家" + (2000 + seq));
        order.put("receiverName", "收货人" + (1000 + seq));
        order.put("receiverPhone", "138" + String.format("%08d", 10000000 + seq % 8999999));
        order.put("province", province);
        order.put("address", address);
        order.put("buyerNote", buyerNote);
        order.put("rawStatus", "WAIT_SELLER_SHIP");
        order.put("lines", lines);
        order.put("totalAmount", total);
        order.put("discountAmount", BigDecimal.ZERO);
        order.put("payAmount", total);
        return order;
    }

    private ProdSku firstSku() {
        return skuRepo.findAll(PageRequest.of(0, 1)).getContent().stream().findFirst()
                .orElseThrow(() -> new BizException("NO_SKU", "没有可用商品编码，请等待演示数据初始化完成"));
    }

    private BigDecimal price(ProdSku sku) {
        if (sku.getStyleId() != null) {
            return styleRepo.findById(sku.getStyleId()).map(ProdStyle::getSalePrice)
                    .filter(p -> p != null).orElse(new BigDecimal("99"));
        }
        return new BigDecimal("99");
    }

    private Map<String, Object> line(ProdSku sku, int qty, BigDecimal unitPrice) {
        return lineMap(sku.getSkuCode(), sku.getStyleName(), qty, unitPrice);
    }

    private Map<String, Object> lineMap(String skuCode, String styleName, int qty, BigDecimal unitPrice) {
        return Kv.of("skuCode", skuCode, "styleName", styleName, "qty", qty, "unitPrice", unitPrice);
    }

    public Map<String, Object> triggerInventoryChange(String skuCodeOpt, Integer newStockOpt) {
        String skuCode = skuCodeOpt == null || skuCodeOpt.isBlank() ? "SKU-A2-01" : skuCodeOpt;
        ProdSku sku = skuRepo.findBySkuCode(skuCode).orElseThrow(() -> new BizException("SKU_NOT_FOUND", "商品编码不存在：" + skuCode));
        int warning = sku.getWarningLine() == null ? 5 : sku.getWarningLine();
        int newStock = newStockOpt != null ? newStockOpt : Math.max(warning - 3, 1);
        erpAdapter.simulateStockChange(skuCode, newStock);
        eventService.publish("INVENTORY.CHANGED", EventSources.EXTERNAL, "INVENTORY.CHANGED:" + skuCode + ":" + UUID.randomUUID(),
                null, "SKU", skuCode, Kv.of("skuCode", skuCode, "newStock", newStock));
        return Kv.of("ok", true, "skuCode", skuCode, "newStock", newStock, "warningLine", warning);
    }

    public Map<String, Object> triggerMissedStockChange() {
        ProdSku sku = skuRepo.findBySkuCode("SKU-A4-02").orElseGet(this::firstSku);
        int localStock = sku.getStockLocal() == null ? 0 : sku.getStockLocal();
        int erpStock = localStock + 7;
        erpAdapter.simulateMissedStockChange(sku.getSkuCode(), erpStock);
        return Kv.of("ok", true, "skuCode", sku.getSkuCode(), "localStock", localStock, "erpStock", erpStock,
                "hint", "已模拟一次未推送事件的外部库存变动，等待全量核对发现并修正差异");
    }

    public Map<String, Object> triggerInventoryFullCheck() {
        eventService.publish("HUMAN.INVENTORY_FULL_CHECK", EventSources.HUMAN, "HUMAN.INVENTORY_FULL_CHECK:" + UUID.randomUUID(),
                null, "INVENTORY", "manual", Kv.of());
        return Kv.of("ok", true, "eventType", "HUMAN.INVENTORY_FULL_CHECK");
    }

    public Map<String, Object> triggerReturnBatch() {
        eventService.publish("HUMAN.RETURN_BATCH", EventSources.HUMAN, "HUMAN.RETURN_BATCH:" + UUID.randomUUID(),
                null, "RETURN", "manual", Kv.of());
        return Kv.of("ok", true, "eventType", "HUMAN.RETURN_BATCH");
    }

    public Map<String, Object> triggerDailyReport(String dateOpt) {
        String date = dateOpt == null || dateOpt.isBlank() ? null : dateOpt;
        eventService.publish("HUMAN.DAILY_REPORT", EventSources.HUMAN, "HUMAN.DAILY_REPORT:" + UUID.randomUUID(),
                null, "REPORT", date == null ? "manual" : date, Kv.of("date", date));
        return Kv.of("ok", true, "eventType", "HUMAN.DAILY_REPORT", "date", date == null ? LocalDate.now().minusDays(1).toString() : date);
    }

    public Map<String, Object> setFault(String faultType, Long shopId, boolean enabled) {
        if (faultType == null) {
            throw new BizException("faultType 不能为空");
        }
        String key = switch (faultType) {
            case "MODEL_PRIMARY_FAIL" -> "fault.modelPrimaryFail";
            case "MODEL_BACKUP_FAIL" -> "fault.modelBackupFail";
            case "AI_REVIEW_REJECT" -> "fault.aiReviewReject";
            case "SHOP_STORAGE_FULL" -> shopId == null ? "fault.storageFull.all" : "fault.storageFull." + shopId;
            default -> throw new BizException("未知故障类型：" + faultType);
        };
        mockControl.set(key, String.valueOf(enabled));
        return Kv.of("ok", true, "faultKey", key, "enabled", enabled);
    }

    public void resetFaults() {
        mockControl.resetFaults();
    }

    public Map<String, Object> resetData() {
        dataSeeder.reseed();
        return Kv.of("ok", true, "message", "演示数据已重置并重新初始化");
    }
}
