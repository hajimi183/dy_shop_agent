package com.aishop.trade.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.Kv;
import com.aishop.trade.entity.TradeReportBatch;
import com.aishop.trade.repo.TradeDailyMetricRepository;
import com.aishop.trade.repo.TradeReportBatchRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/reports")
@RequiredArgsConstructor
public class ReportController {
    private final TradeReportBatchRepository batchRepo;
    private final TradeDailyMetricRepository metricRepo;

    @GetMapping("/batches")
    public ApiResponse<List<TradeReportBatch>> batches() {
        return ApiResponse.ok(batchRepo.findAllByOrderByIdDesc());
    }

    @GetMapping("/daily")
    public ApiResponse<Map<String, Object>> daily(@RequestParam(required = false) String date) {
        LocalDate statDate;
        if (date == null || date.isBlank()) {
            TradeReportBatch latest = batchRepo.findTopByOrderByIdDesc().orElse(null);
            statDate = latest != null ? latest.getStatDate() : LocalDate.now().minusDays(1);
        } else {
            statDate = LocalDate.parse(date);
        }
        TradeReportBatch batch = batchRepo.findTopByStatDateOrderByIdDesc(statDate).orElse(null);
        return ApiResponse.ok(Kv.of("statDate", statDate.toString(), "batch", batch,
                "metrics", metricRepo.findByStatDateOrderByShopIdAsc(statDate)));
    }
}
