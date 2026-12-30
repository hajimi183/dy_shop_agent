package com.aishop.platform.service;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.TaskStatuses;
import com.aishop.platform.core.HumanRequest;
import com.aishop.platform.entity.MpHumanTask;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.repo.MpHumanTaskRepository;
import com.aishop.platform.repo.MpTaskRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
@RequiredArgsConstructor
public class HumanTaskService {
    private final MpHumanTaskRepository humanRepo;
    private final MpTaskRepository taskRepo;
    private final AuditService audit;

    public MpHumanTask createForTask(MpTask task, HumanRequest req) {
        MpHumanTask ht = new MpHumanTask();
        ht.setTaskId(task.getId());
        ht.setTaskType(task.getTaskType());
        ht.setTitle(req.getTitle());
        ht.setDescription(req.getDescription());
        ht.setAssigneeRole(req.getAssigneeRole());
        ht.setCardType(req.getCardType() == null ? "OPTIONS" : req.getCardType());
        ht.setContext(req.getContext() == null ? new LinkedHashMap<>() : req.getContext());
        ht.setOptions(req.getOptions());
        ht.setStatus("PENDING");
        ht.setCreatedAt(LocalDateTime.now());
        return humanRepo.save(ht);
    }

    /** AI 或外部协调类人工卡片（不挂任务） */
    public MpHumanTask createManual(Map<String, Object> body) {
        MpHumanTask ht = new MpHumanTask();
        ht.setTaskType(String.valueOf(body.getOrDefault("taskType", "MANUAL")));
        ht.setTitle(String.valueOf(body.get("title")));
        ht.setDescription(body.get("description") == null ? null : String.valueOf(body.get("description")));
        ht.setAssigneeRole(String.valueOf(body.getOrDefault("assigneeRole", "OPERATOR")));
        ht.setCardType(String.valueOf(body.getOrDefault("cardType", "NOTICE")));
        Object ctx = body.get("context");
        if (ctx instanceof Map<?, ?> m) {
            Map<String, Object> context = new LinkedHashMap<>();
            m.forEach((k, v) -> context.put(String.valueOf(k), v));
            ht.setContext(context);
        }
        Object opts = body.get("options");
        if (opts instanceof List<?> l) {
            @SuppressWarnings("unchecked")
            List<Map<String, Object>> options = (List<Map<String, Object>>) l;
            ht.setOptions(options);
        }
        ht.setStatus("PENDING");
        ht.setCreatedAt(LocalDateTime.now());
        return humanRepo.save(ht);
    }

    public MpHumanTask resolve(Long id, Map<String, Object> decision, String resolvedBy) {
        MpHumanTask ht = humanRepo.findById(id).orElseThrow(() -> new BizException("人工任务不存在：" + id));
        if (!"PENDING".equals(ht.getStatus())) {
            throw new BizException("该人工任务已处理，当前状态：" + ht.getStatus());
        }
        Map<String, Object> dec = decision == null ? new LinkedHashMap<>() : decision;
        ht.setDecision(dec);
        ht.setResolvedBy(resolvedBy == null || resolvedBy.isBlank() ? "人工" : resolvedBy);
        ht.setStatus("RESOLVED");
        ht.setResolvedAt(LocalDateTime.now());
        humanRepo.save(ht);

        if (ht.getTaskId() != null) {
            MpTask task = taskRepo.findById(ht.getTaskId()).orElse(null);
            if (task != null) {
                if (!TaskStatuses.WAITING_HUMAN.equals(task.getStatus())) {
                    throw new BizException("关联任务当前不是转人工状态：" + task.getStatus());
                }
                Map<String, Object> payload = task.getPayload() == null ? new LinkedHashMap<>() : new LinkedHashMap<>(task.getPayload());
                payload.put("_humanDecision", dec);
                payload.put("_humanResolvedBy", ht.getResolvedBy());
                payload.put("_humanTaskId", ht.getId());
                task.setPayload(payload);
                task.setStatus(TaskStatuses.QUEUED);
                task.setNextRetryAt(LocalDateTime.now());
                task.setErrorCode(null);
                task.setErrorMessage(null);
                taskRepo.save(task);
                audit.log(task.getId(), "HUMAN_DECISION",
                        "人工 [" + ht.getResolvedBy() + "] 已处理转人工：" + ht.getTitle() + "，任务重新入队继续流转",
                        Kv.of("humanTaskId", ht.getId(), "decision", dec));
            }
        }
        return ht;
    }

    public Map<String, Object> pendingCounts() {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("pending", humanRepo.countByStatus("PENDING"));
        Map<String, Object> byRole = new LinkedHashMap<>();
        for (Object[] row : humanRepo.countPendingByRole()) {
            byRole.put(String.valueOf(row[0]), row[1]);
        }
        result.put("byRole", byRole);
        return result;
    }
}
