package com.aishop.app.scheduler;

import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.service.EventService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;

/** 时间类事件源：定时触发任务（也可在演示控制台手动触发） */
@Slf4j
@Component
@RequiredArgsConstructor
public class TimeEventScheduler {
    private final EventService eventService;

    /** 每天早上 7 点扫描重点厂家上新 */
    @Scheduled(cron = "0 0 7 * * *")
    public void factoryScan() {
        String key = "TIME.FACTORY_SCAN:" + LocalDate.now();
        eventService.publish("TIME.FACTORY_SCAN", EventSources.TIME, key, null, "FACTORY_SCAN", key, Kv.of());
        log.info("定时事件：厂家上新扫描 {}", key);
    }

    /** 每 2 小时全量核对库存 */
    @Scheduled(cron = "0 0 */2 * * *")
    public void inventoryFullCheck() {
        String key = "TIME.INVENTORY_FULL_CHECK:" + LocalDateTime.now().truncatedTo(ChronoUnit.HOURS).format(DateTimeFormatter.ofPattern("yyyyMMddHH"));
        eventService.publish("TIME.INVENTORY_FULL_CHECK", EventSources.TIME, key, null, "INVENTORY", key, Kv.of());
        log.info("定时事件：库存全量核对 {}", key);
    }

    /** 每周一 9 点筛选退货批次 */
    @Scheduled(cron = "0 0 9 * * MON")
    public void returnWeekly() {
        String key = "TIME.RETURN_WEEKLY:" + LocalDate.now();
        eventService.publish("TIME.RETURN_WEEKLY", EventSources.TIME, key, null, "RETURN", key, Kv.of());
        log.info("定时事件：每周退货批次 {}", key);
    }

    /** 每天 9 点汇总昨日经营报表 */
    @Scheduled(cron = "0 0 9 * * *")
    public void dailyReport() {
        String date = LocalDate.now().minusDays(1).toString();
        String key = "TIME.DAILY_REPORT:" + date;
        eventService.publish("TIME.DAILY_REPORT", EventSources.TIME, key, null, "REPORT", date, Kv.of("date", date));
        log.info("定时事件：每日经营报表 {}", key);
    }
}
