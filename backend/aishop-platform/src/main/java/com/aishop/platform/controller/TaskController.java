package com.aishop.platform.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.Kv;
import com.aishop.common.PageResult;
import com.aishop.platform.entity.MpHumanTask;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.repo.MpHumanTaskRepository;
import com.aishop.platform.repo.MpTaskLogRepository;
import com.aishop.platform.repo.MpTaskRepository;
import com.aishop.platform.service.TaskService;
import jakarta.persistence.criteria.Predicate;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.util.StringUtils;
import org.springframework.web.bind.annotation.*;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/tasks")
@RequiredArgsConstructor
public class TaskController {
    private final MpTaskRepository taskRepo;
    private final MpTaskLogRepository logRepo;
    private final MpHumanTaskRepository humanRepo;
    private final TaskService taskService;

    @GetMapping
    public ApiResponse<PageResult<MpTask>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String taskType,
            @RequestParam(required = false) Long shopId,
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<MpTask> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (StringUtils.hasText(taskType)) {
                ps.add(cb.equal(root.get("taskType"), taskType));
            }
            if (shopId != null) {
                ps.add(cb.equal(root.get("shopId"), shopId));
            }
            if (StringUtils.hasText(keyword)) {
                String like = "%" + keyword.trim() + "%";
                ps.add(cb.or(
                        cb.like(root.get("taskNo"), like),
                        cb.like(root.get("title"), like),
                        cb.like(root.get("taskType"), like),
                        cb.like(root.get("bizId"), like)));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<MpTask> result = taskRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> detail(@PathVariable Long id) {
        MpTask task = taskRepo.findById(id).orElse(null);
        if (task == null) {
            return ApiResponse.fail(404, "任务不存在：" + id);
        }
        List<MpHumanTask> humans = humanRepo.findByTaskIdOrderByIdAsc(id);
        return ApiResponse.ok(Kv.of(
                "task", task,
                "logs", logRepo.findByTaskIdOrderByIdAsc(id),
                "humanTasks", humans));
    }

    @PostMapping("/{id}/retry")
    public ApiResponse<MpTask> retry(@PathVariable Long id) {
        return ApiResponse.ok(taskService.retry(id));
    }
}
