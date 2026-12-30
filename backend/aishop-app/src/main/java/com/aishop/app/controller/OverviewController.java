package com.aishop.app.controller;

import com.aishop.common.ApiResponse;
import com.aishop.platform.repo.MpMemoryRepository;
import com.aishop.platform.service.HumanTaskService;
import com.aishop.platform.service.TaskStatsService;
import com.aishop.product.repo.*;
import com.aishop.trade.repo.*;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;

/** 总览看板：任务统计 + 各业务线关键指标 */
@RestController
@RequestMapping("/api/dashboard")
@RequiredArgsConstructor
public class OverviewController {
    private final TaskStatsService taskStatsService;
    private final HumanTaskService humanTaskService;
    private final MpMemoryRepository memoryRepo;
    private final ProdStyleRepository styleRepo;
    private final ProdImageTaskRepository imageTaskRepo;
    private final ProdListingOrderRepository listingRepo;
    private final ProdContentOrderRepository contentRepo;
    private final ProdSkuRepository skuRepo;
    private final TradeOrderRepository orderRepo;
    private final TradePurchaseOrderRepository poRepo;
    private final TradeReturnApplyRepository returnRepo;

    @GetMapping("/overview")
    public ApiResponse<Map<String, Object>> overview() {
        Map<String, Object> r = new LinkedHashMap<>(taskStatsService.taskOverview());
        r.put("pendingHumanCards", humanTaskService.pendingCounts());
        r.put("memoryCount", memoryRepo.count());

        r.put("stylesTotal", styleRepo.count());
        r.put("stylesReady", styleRepo.countByStatus("READY"));
        r.put("stylesContentReady", styleRepo.countByStatus("CONTENT_READY"));
        r.put("stylesOnSale", styleRepo.countByStatus("ON_SALE"));
        r.put("newStyles30d", styleRepo.countByCreatedAtAfter(LocalDateTime.now().minusDays(30)));
        r.put("imageCount", imageTaskRepo.countByMediaType("IMAGE"));
        r.put("videoCount", imageTaskRepo.countByMediaType("VIDEO"));

        r.put("listingsTotal", listingRepo.count());
        r.put("listingsOnSale", listingRepo.countByStatus("ON_SALE"));
        r.put("listingsReady", listingRepo.countByStatus("READY_ON_SALE"));
        r.put("listingsInWarehouse", listingRepo.countByStatus("IN_WAREHOUSE"));
        r.put("listingsReturned", listingRepo.countByStatus("RETURNED"));
        r.put("listingsToday", listingRepo.countByCreatedAtAfter(LocalDate.now().atStartOfDay()));
        r.put("contentsPublished", contentRepo.countByStatus("PUBLISHED"));

        r.put("ordersTotal", orderRepo.count());
        r.put("ordersToday", orderRepo.countByCreatedAtAfter(LocalDate.now().atStartOfDay()));
        r.put("ordersWaitHuman", orderRepo.countByStatus("WAIT_HUMAN"));
        r.put("ordersWaitSelf", orderRepo.countByStatus("WAIT_SELF_SHIP"));
        r.put("ordersWaitFactory", orderRepo.countByStatus("WAIT_FACTORY_SHIP"));
        r.put("ordersSplit", orderRepo.countByStatus("SPLIT_SHIP"));
        r.put("ordersRejected", orderRepo.countByStatus("REJECTED"));

        r.put("skusTotal", skuRepo.count());
        r.put("lowStockSkus", skuRepo.countLowStock());
        r.put("purchaseOrdered", poRepo.countByStatus("ORDERED"));
        r.put("returnsCompleted", returnRepo.countByStatus("COMPLETED"));
        r.put("returnsInTransit", returnRepo.countByStatus("IN_TRANSIT"));
        return ApiResponse.ok(r);
    }
}
