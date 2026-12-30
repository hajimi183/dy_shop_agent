package com.aishop.platform.service;

import com.aishop.platform.constant.TaskStatuses;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.repo.MpShopRepository;
import com.aishop.platform.repo.MpTaskRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.*;

@Service
@RequiredArgsConstructor
public class TaskStatsService {
    private final MpTaskRepository taskRepo;
    private final MpShopRepository shopRepo;

    public Map<String, Object> taskOverview() {
        Map<String, Object> r = new LinkedHashMap<>();
        long total = taskRepo.count();
        long success = taskRepo.countByStatus(TaskStatuses.SUCCESS);
        long failed = taskRepo.countByStatus(TaskStatuses.FAILED);
        long waiting = taskRepo.countByStatus(TaskStatuses.WAITING_HUMAN);
        long queued = taskRepo.countByStatus(TaskStatuses.QUEUED);
        long running = taskRepo.countByStatus(TaskStatuses.RUNNING);
        LocalDateTime dayStart = LocalDate.now().atStartOfDay();

        r.put("totalTasks", total);
        r.put("successTasks", success);
        r.put("failedTasks", failed);
        r.put("waitingHumanTasks", waiting);
        r.put("queuedTasks", queued);
        r.put("runningTasks", running);
        r.put("completionRate", rate(success, total));
        r.put("failRate", rate(failed, total));
        r.put("todayTotal", taskRepo.countByCreatedAtAfter(dayStart));
        r.put("todaySuccess", taskRepo.countByStatusAndFinishedAtAfter(TaskStatuses.SUCCESS, dayStart));
        r.put("todayFailed", taskRepo.countByStatusAndFinishedAtAfter(TaskStatuses.FAILED, dayStart));
        r.put("todayWaitingHuman", taskRepo.countByStatusAndFinishedAtAfter(TaskStatuses.WAITING_HUMAN, dayStart));

        List<Map<String, Object>> typeDist = new ArrayList<>();
        for (Object[] row : taskRepo.countByType()) {
            typeDist.add(new LinkedHashMap<>(Map.of("taskType", String.valueOf(row[0]), "count", row[1])));
        }
        r.put("typeDistribution", typeDist);

        Map<Long, String> shopNames = new HashMap<>();
        for (MpShop shop : shopRepo.findAllByOrderByIdAsc()) {
            shopNames.put(shop.getId(), shop.getName());
        }
        List<Map<String, Object>> shopDist = new ArrayList<>();
        for (Object[] row : taskRepo.countByShop()) {
            Long shopId = ((Number) row[0]).longValue();
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("shopId", shopId);
            m.put("shopName", shopNames.getOrDefault(shopId, "店铺#" + shopId));
            m.put("count", row[1]);
            shopDist.add(m);
        }
        r.put("shopDistribution", shopDist);

        r.put("trend", trend(7));
        return r;
    }

    private List<Map<String, Object>> trend(int days) {
        LocalDate fromDate = LocalDate.now().minusDays(days - 1L);
        LocalDateTime from = fromDate.atStartOfDay();
        List<Object[]> rows = taskRepo.findCreatedSince(from);
        Map<LocalDate, long[]> bucket = new HashMap<>();
        Map<Long, Long> shopToday = new HashMap<>();
        LocalDate today = LocalDate.now();
        for (Object[] row : rows) {
            LocalDateTime created = (LocalDateTime) row[0];
            String status = String.valueOf(row[1]);
            if (created == null) {
                continue;
            }
            LocalDate d = created.toLocalDate();
            long[] arr = bucket.computeIfAbsent(d, k -> new long[3]);
            arr[0]++;
            if (TaskStatuses.SUCCESS.equals(status)) {
                arr[1]++;
            } else if (TaskStatuses.FAILED.equals(status)) {
                arr[2]++;
            }
            if (row[2] != null && today.equals(d)) {
                shopToday.merge(((Number) row[2]).longValue(), 1L, Long::sum);
            }
        }
        List<Map<String, Object>> list = new ArrayList<>();
        for (int i = 0; i < days; i++) {
            LocalDate d = fromDate.plusDays(i);
            long[] arr = bucket.getOrDefault(d, new long[3]);
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("date", d.toString());
            m.put("total", arr[0]);
            m.put("success", arr[1]);
            m.put("failed", arr[2]);
            list.add(m);
        }
        return list;
    }

    private double rate(long part, long total) {
        if (total == 0) {
            return 0;
        }
        return BigDecimal.valueOf(part * 100.0 / total).setScale(2, RoundingMode.HALF_UP).doubleValue();
    }
}
