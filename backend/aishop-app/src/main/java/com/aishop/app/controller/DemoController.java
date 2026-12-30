package com.aishop.app.controller;

import com.aishop.adapter.mock.MockControlService;
import com.aishop.app.service.DemoService;
import com.aishop.common.ApiResponse;
import com.aishop.common.Kv;
import com.aishop.platform.repo.MpShopRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/api/demo")
@RequiredArgsConstructor
public class DemoController {
    private final DemoService demoService;
    private final MockControlService mockControl;
    private final MpShopRepository shopRepo;

    @GetMapping("/status")
    public ApiResponse<Map<String, Object>> status() {
        return ApiResponse.ok(Kv.of(
                "faults", mockControl.faultStatus(),
                "shops", shopRepo.findAllByOrderByIdAsc(),
                "scenarios", DemoService.SCENARIO_NAMES));
    }

    @PostMapping("/actions/factory-scan")
    public ApiResponse<Map<String, Object>> factoryScan() {
        return ApiResponse.ok(demoService.triggerFactoryScan());
    }

    @PostMapping("/actions/erp-push-orders")
    public ApiResponse<Map<String, Object>> pushOrders(@RequestBody(required = false) Map<String, Object> body) {
        int count = 1;
        Integer scenario = null;
        if (body != null) {
            if (body.get("count") != null) {
                count = ((Number) body.get("count")).intValue();
            }
            if (body.get("scenario") != null && !"".equals(String.valueOf(body.get("scenario")))) {
                scenario = ((Number) body.get("scenario")).intValue();
            }
        }
        return ApiResponse.ok(demoService.pushOrders(count, scenario));
    }

    @PostMapping("/actions/inventory-change")
    public ApiResponse<Map<String, Object>> inventoryChange(@RequestBody(required = false) Map<String, Object> body) {
        String skuCode = body == null || body.get("skuCode") == null ? null : String.valueOf(body.get("skuCode"));
        Integer newStock = body == null || body.get("newStock") == null ? null : ((Number) body.get("newStock")).intValue();
        return ApiResponse.ok(demoService.triggerInventoryChange(skuCode, newStock));
    }

    @PostMapping("/actions/inventory-missed-change")
    public ApiResponse<Map<String, Object>> inventoryMissedChange() {
        return ApiResponse.ok(demoService.triggerMissedStockChange());
    }

    @PostMapping("/actions/inventory-full-check")
    public ApiResponse<Map<String, Object>> inventoryFullCheck() {
        return ApiResponse.ok(demoService.triggerInventoryFullCheck());
    }

    @PostMapping("/actions/return-batch")
    public ApiResponse<Map<String, Object>> returnBatch() {
        return ApiResponse.ok(demoService.triggerReturnBatch());
    }

    @PostMapping("/actions/daily-report")
    public ApiResponse<Map<String, Object>> dailyReport(@RequestBody(required = false) Map<String, Object> body) {
        String date = body == null || body.get("date") == null ? null : String.valueOf(body.get("date"));
        return ApiResponse.ok(demoService.triggerDailyReport(date));
    }

    @PostMapping("/faults")
    public ApiResponse<Map<String, Object>> faults(@RequestBody Map<String, Object> body) {
        String faultType = body.get("faultType") == null ? null : String.valueOf(body.get("faultType"));
        Long shopId = body.get("shopId") == null || String.valueOf(body.get("shopId")).isBlank()
                ? null : Long.parseLong(String.valueOf(body.get("shopId")));
        boolean enabled = Boolean.parseBoolean(String.valueOf(body.getOrDefault("enabled", true)));
        return ApiResponse.ok(demoService.setFault(faultType, shopId, enabled));
    }

    @PostMapping("/reset-faults")
    public ApiResponse<Map<String, Object>> resetFaults() {
        demoService.resetFaults();
        return ApiResponse.ok(Kv.of("ok", true));
    }

    @PostMapping("/reset-data")
    public ApiResponse<Map<String, Object>> resetData() {
        return ApiResponse.ok(demoService.resetData());
    }
}
