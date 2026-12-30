package com.aishop.platform.service;

import com.aishop.platform.constant.TaskStatuses;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.repo.MpTaskRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.PageRequest;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;

/** 调度器：每秒巡一遍该派发的任务，失败任务到期后自动重派 */
@Slf4j
@Component("platformTaskScheduler")
@RequiredArgsConstructor
public class TaskScheduler {
    private final MpTaskRepository taskRepo;
    private final TaskEngine taskEngine;

    @Scheduled(fixedDelay = 1000)
    public void scan() {
        LocalDateTime now = LocalDateTime.now();
        List<MpTask> tasks = taskRepo.findDispatchable(TaskStatuses.QUEUED, now, PageRequest.of(0, 50));
        for (MpTask task : tasks) {
            try {
                if (taskRepo.claim(task.getId(), now) == 1) {
                    taskEngine.dispatch(task.getId());
                }
            } catch (Exception e) {
                log.warn("调度任务失败 id={}: {}", task.getId(), e.getMessage());
            }
        }
    }
}
