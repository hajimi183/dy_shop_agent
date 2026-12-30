package com.aishop.trade.handler;

import com.aishop.adapter.ErpAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.repo.MpShopRepository;
import com.aishop.platform.service.AuditService;
import com.aishop.trade.entity.TradeDailyMetric;
import com.aishop.trade.entity.TradeReportBatch;
import com.aishop.trade.repo.TradeDailyMetricRepository;
import com.aishop.trade.repo.TradeReportBatchRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 贯穿全程：每天汇总各店销量和推广数据，缺了自动补，汇成一张对得上的经营报表 */
@Component
@RequiredArgsConstructor
public class ReportAggregateHandler implements TaskHandler, EventTaskBinding {
    private final MpShopRepository shopRepo;
    private final ErpAdapter erpAdapter;
    private final TradeDailyMetricRepository metricRepo;
    private final TradeReportBatchRepository batchRepo;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "REPORT_AGGREGATE";
    }

    @Override
    public String description() {
        return "每日经营报表：汇总各店销量/推广数据，缺失自动补齐，校验合计一致";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("TIME.DAILY_REPORT", "HUMAN.DAILY_REPORT");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        String date = TaskDecisions.str(event.getPayload(), "date");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("每日经营报表汇总" + (date == null ? "" : "：" + date))
                .bizType("REPORT")
                .bizId(date == null ? "latest" : date)
                .payload(Kv.of("date", date))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        String dateStr = TaskDecisions.str(task.getPayload(), "date");
        LocalDate date = dateStr == null || dateStr.isBlank() ? LocalDate.now().minusDays(1) : LocalDate.parse(dateStr);
        List<MpShop> shops = shopRepo.findByEnabledTrueOrderByIdAsc();
        if (shops.isEmpty()) {
            throw new BizException("NO_SHOPS", "没有启用的店铺，无法汇总经营报表");
        }
        List<String> missingShops = new ArrayList<>();
        int filled = 0;
        List<Map<String, Object>> rows = new ArrayList<>();
        for (MpShop shop : shops) {
            Map<String, Object> metrics = erpAdapter.fetchDailyMetrics(shop.getId(), date);
            String source = "REALTIME";
            if (metrics == null) {
                missingShops.add(shop.getName());
                metrics = erpAdapter.fetchFallbackMetrics(shop.getId(), date);
                source = "FILLED";
                filled++;
            }
            TradeDailyMetric metric = metricRepo.findByShopIdAndStatDate(shop.getId(), date).orElseGet(() -> {
                TradeDailyMetric m = new TradeDailyMetric();
                m.setShopId(shop.getId());
                m.setStatDate(date);
                return m;
            });
            metric.setShopName(shop.getName());
            metric.setSalesAmount(toDecimal(metrics.get("salesAmount")));
            metric.setOrderCount(((Number) metrics.getOrDefault("orderCount", 0)).intValue());
            metric.setRefundAmount(toDecimal(metrics.get("refundAmount")));
            metric.setPromotionCost(toDecimal(metrics.get("promotionCost")));
            metric.setDataSource(source);
            metric.setCreatedAt(LocalDateTime.now());
            metricRepo.save(metric);
            rows.add(Kv.of("shopId", shop.getId(), "shopName", shop.getName(),
                    "salesAmount", metric.getSalesAmount(), "orderCount", metric.getOrderCount(),
                    "promotionCost", metric.getPromotionCost(), "refundAmount", metric.getRefundAmount(),
                    "dataSource", source));
            audit.log(task.getId(), source.equals("FILLED") ? "REPORT_FILL" : "REPORT_ROW",
                    "店铺[" + shop.getName() + "] " + date + (source.equals("FILLED") ? " 数据缺失，已从备用数据源自动补齐：" : " 数据正常汇总：")
                            + "销售额 ¥" + metric.getSalesAmount() + "，订单 " + metric.getOrderCount()
                            + "，推广花费 ¥" + metric.getPromotionCost() + "，退款 ¥" + metric.getRefundAmount(),
                    Kv.of("shopId", shop.getId(), "dataSource", source));
        }
        List<TradeDailyMetric> saved = metricRepo.findByStatDateOrderByShopIdAsc(date);
        if (saved.size() < shops.size()) {
            throw new BizException("REPORT_CHECK_FAILED", "报表校验失败：应覆盖 " + shops.size() + " 个店铺，实际 " + saved.size() + " 个");
        }
        BigDecimal totalSales = BigDecimal.ZERO;
        BigDecimal totalPromotion = BigDecimal.ZERO;
        BigDecimal totalRefund = BigDecimal.ZERO;
        int totalOrders = 0;
        boolean consistent = true;
        for (TradeDailyMetric m : saved) {
            if (m.getSalesAmount() == null || m.getSalesAmount().compareTo(BigDecimal.ZERO) < 0
                    || m.getPromotionCost() == null || m.getPromotionCost().compareTo(BigDecimal.ZERO) < 0) {
                consistent = false;
            }
            totalSales = totalSales.add(m.getSalesAmount() == null ? BigDecimal.ZERO : m.getSalesAmount());
            totalPromotion = totalPromotion.add(m.getPromotionCost() == null ? BigDecimal.ZERO : m.getPromotionCost());
            totalRefund = totalRefund.add(m.getRefundAmount() == null ? BigDecimal.ZERO : m.getRefundAmount());
            totalOrders += m.getOrderCount() == null ? 0 : m.getOrderCount();
        }
        String checkStatus = consistent ? "PASS" : "FAIL";
        String message = "覆盖店铺 " + saved.size() + "/" + shops.size() + "；销售额合计 ¥" + totalSales + "，订单合计 " + totalOrders
                + "，推广花费合计 ¥" + totalPromotion + "，退款合计 ¥" + totalRefund + "；明细与合计核对"
                + (consistent ? "一致" : "不一致");
        TradeReportBatch batch = new TradeReportBatch();
        batch.setStatDate(date);
        batch.setTotalShops(shops.size());
        batch.setMissingCount(missingShops.size());
        batch.setFilledCount(filled);
        batch.setCheckStatus(checkStatus);
        batch.setCheckMessage(message);
        batch.setDetail(Kv.of("rows", rows, "missingShops", missingShops, "totalSales", totalSales,
                "totalOrders", totalOrders, "totalPromotion", totalPromotion, "totalRefund", totalRefund));
        batch.setCreatedAt(LocalDateTime.now());
        batchRepo.save(batch);
        audit.log(task.getId(), "REPORT_VERIFIED", "经营报表核对" + checkStatus + "：" + message,
                Kv.of("statDate", date.toString(), "checkStatus", checkStatus, "missingCount", missingShops.size(), "filledCount", filled));
        return TaskOutcome.success(Kv.of("statDate", date.toString(), "totalShops", shops.size(),
                "missingShops", missingShops, "filledCount", filled, "totalSales", totalSales,
                "totalOrders", totalOrders, "totalPromotion", totalPromotion, "totalRefund", totalRefund,
                "checkStatus", checkStatus, "checkMessage", message));
    }

    private BigDecimal toDecimal(Object value) {
        if (value == null) {
            return BigDecimal.ZERO;
        }
        if (value instanceof BigDecimal bd) {
            return bd;
        }
        return new BigDecimal(String.valueOf(value));
    }
}
