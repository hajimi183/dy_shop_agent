package com.aishop.platform.service;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.TaskStatuses;
import com.aishop.platform.core.HumanRequest;
import com.aishop.platform.core.TaskHandler;
import com.aishop.platform.core.TaskHandlerRegistry;
import com.aishop.platform.core.TaskOutcome;
import com.aishop.platform.entity.MpHumanTask;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.repo.MpTaskRepository;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;

/** 任务执行引擎：状态流转 + 失败自动重试 + 转人工挂起/恢复 + 全步骤留痕 */
@Slf4j
@Service
public class TaskEngine {
    private final MpTaskRepository taskRepo;
    private final TaskHandlerRegistry registry;
    private final AuditService audit;
    private final HumanTaskService humanTaskService;
    private final ThreadPoolTaskExecutor taskExecutor;

    public TaskEngine(MpTaskRepository taskRepo, TaskHandlerRegistry registry, AuditService audit,
                      HumanTaskService humanTaskService,
                      @Qualifier("taskExecutor") ThreadPoolTaskExecutor taskExecutor) {
        this.taskRepo = taskRepo;
        this.registry = registry;
        this.audit = audit;
        this.humanTaskService = humanTaskService;
        this.taskExecutor = taskExecutor;
    }

    public void dispatch(Long taskId) {
        taskExecutor.execute(() -> execute(taskId));
    }

    public void execute(Long taskId) {
        MpTask task = taskRepo.findById(taskId).orElse(null);
        if (task == null) {
            return;
        }
        TaskHandler handler;
        try {
            handler = registry.get(task.getTaskType());
        } catch (Exception e) {
            handleFailure(task, e);
            return;
        }
        audit.log(taskId, "EXEC_START", "开始执行（第 " + task.getAttempt() + " 次）：" + handler.description());
        try {
            TaskOutcome outcome = handler.execute(task);
            if (outcome.isWaitingHuman()) {
                HumanRequest req = outcome.getHumanRequest();
                MpHumanTask ht = humanTaskService.createForTask(task, req);
                task.setStatus(TaskStatuses.WAITING_HUMAN);
                Map<String, Object> result = new LinkedHashMap<>();
                result.put("waitingHuman", true);
                result.put("humanTaskId", ht.getId());
                task.setResult(result);
                taskRepo.save(task);
                audit.log(taskId, "HUMAN_REQUIRED",
                        "转人工：" + req.getTitle() + "（负责角色：" + req.getAssigneeRole() + "）",
                        Kv.of("humanTaskId", ht.getId(), "assigneeRole", req.getAssigneeRole(), "cardType", req.getCardType()));
            } else {
                task.setStatus(TaskStatuses.SUCCESS);
                task.setResult(outcome.getResult() == null ? new LinkedHashMap<>() : outcome.getResult());
                task.setFinishedAt(LocalDateTime.now());
                task.setErrorCode(null);
                task.setErrorMessage(null);
                taskRepo.save(task);
                audit.log(taskId, "SUCCESS", "任务执行成功", outcome.getResult());
            }
        } catch (Throwable e) {
            handleFailure(task, e);
        }
    }

    private void handleFailure(MpTask task, Throwable e) {
        String code = e instanceof BizException be ? be.getCode() : (e.getCause() instanceof BizException be2 ? be2.getCode() : e.getClass().getSimpleName());
        String msg = e.getMessage() == null ? code : e.getMessage();
        if (msg.length() > 1800) {
            msg = msg.substring(0, 1800);
        }
        int maxAttempts = task.getMaxAttempts() == null ? 3 : task.getMaxAttempts();
        audit.log(task.getId(), "EXEC_FAILED", "第 " + task.getAttempt() + " 次执行失败：" + msg,
                Kv.of("errorCode", code, "errorMessage", msg));
        task.setErrorCode(code);
        task.setErrorMessage(msg);
        if (task.getAttempt() >= maxAttempts) {
            task.setStatus(TaskStatuses.FAILED);
            task.setFinishedAt(LocalDateTime.now());
            taskRepo.save(task);
            audit.log(task.getId(), "FAILED", "已达最大重试次数 " + maxAttempts + "，任务标记为 FAILED，可人工重试或由巡检 AI 处理", null);
            log.warn("任务最终失败 id={} type={} code={} msg={}", task.getId(), task.getTaskType(), code, msg);
        } else {
            task.setStatus(TaskStatuses.QUEUED);
            task.setNextRetryAt(LocalDateTime.now());
            taskRepo.save(task);
            audit.log(task.getId(), "RETRY_SCHEDULED",
                    "失败后进入自动重试队列（已尝试 " + task.getAttempt() + "/" + maxAttempts + "）", null);
        }
    }
}
