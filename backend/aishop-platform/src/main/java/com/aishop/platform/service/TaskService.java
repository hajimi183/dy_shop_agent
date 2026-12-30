package com.aishop.platform.service;

import com.aishop.common.BizException;
import com.aishop.platform.constant.TaskStatuses;
import com.aishop.platform.core.TaskRequest;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.repo.MpTaskRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.concurrent.atomic.AtomicInteger;

@Service
@RequiredArgsConstructor
public class TaskService {
    private final MpTaskRepository taskRepo;
    private final AuditService audit;
    private static final AtomicInteger SEQ = new AtomicInteger(0);
    private static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyyMMddHHmmss");

    public MpTask createTask(TaskRequest req) {
        return createTask(req, null);
    }

    public MpTask createTask(TaskRequest req, Long sourceEventId) {
        MpTask task = new MpTask();
        task.setTaskNo("T" + LocalDateTime.now().format(TS) + "-" + String.format("%04d", SEQ.incrementAndGet() % 10000));
        task.setTaskType(req.getTaskType());
        task.setTitle(req.getTitle() == null ? req.getTaskType() : req.getTitle());
        task.setShopId(req.getShopId());
        task.setBizType(req.getBizType());
        task.setBizId(req.getBizId());
        task.setPayload(req.getPayload() == null ? new LinkedHashMap<>() : new LinkedHashMap<>(req.getPayload()));
        task.setStatus(TaskStatuses.QUEUED);
        task.setAttempt(0);
        task.setMaxAttempts(req.getMaxAttempts() == null ? 3 : req.getMaxAttempts());
        task.setSourceEventId(sourceEventId);
        task.setCreatedBy(req.getCreatedBy() == null ? "SYSTEM" : req.getCreatedBy());
        task.setCreatedAt(LocalDateTime.now());
        taskRepo.save(task);
        audit.log(task.getId(), "CREATE", "任务创建并进入中台排队：" + task.getTitle(), null);
        return task;
    }

    public MpTask retry(Long taskId) {
        MpTask task = taskRepo.findById(taskId).orElseThrow(() -> new BizException("任务不存在：" + taskId));
        if (!TaskStatuses.FAILED.equals(task.getStatus()) && !TaskStatuses.CANCELLED.equals(task.getStatus())) {
            throw new BizException("只有 FAILED 状态的任务可以人工重试，当前状态：" + task.getStatus());
        }
        task.setStatus(TaskStatuses.QUEUED);
        task.setAttempt(0);
        task.setErrorCode(null);
        task.setErrorMessage(null);
        task.setFinishedAt(null);
        task.setNextRetryAt(LocalDateTime.now());
        taskRepo.save(task);
        audit.log(taskId, "MANUAL_RETRY", "人工触发重试，任务重新入队", null);
        return task;
    }
}
