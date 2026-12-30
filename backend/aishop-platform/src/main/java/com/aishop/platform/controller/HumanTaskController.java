package com.aishop.platform.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.PageResult;
import com.aishop.platform.entity.MpHumanTask;
import com.aishop.platform.repo.MpHumanTaskRepository;
import com.aishop.platform.service.HumanTaskService;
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
@RequestMapping("/api/human-tasks")
@RequiredArgsConstructor
public class HumanTaskController {
    private final MpHumanTaskRepository humanRepo;
    private final HumanTaskService humanTaskService;

    @GetMapping
    public ApiResponse<PageResult<MpHumanTask>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String role,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<MpHumanTask> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (StringUtils.hasText(role)) {
                ps.add(cb.equal(root.get("assigneeRole"), role));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<MpHumanTask> result = humanRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }

    @GetMapping("/pending-counts")
    public ApiResponse<Map<String, Object>> pendingCounts() {
        return ApiResponse.ok(humanTaskService.pendingCounts());
    }

    @PostMapping("/{id}/resolve")
    public ApiResponse<MpHumanTask> resolve(@PathVariable Long id, @RequestBody Map<String, Object> body) {
        Map<String, Object> decision = new LinkedHashMap<>();
        Object dec = body.get("decision");
        if (dec instanceof Map<?, ?> m) {
            m.forEach((k, v) -> decision.put(String.valueOf(k), v));
        } else if (dec == null) {
            // 兼容直接传 decision 字段的写法
            body.forEach((k, v) -> {
                if (!"resolvedBy".equals(k)) {
                    decision.put(k, v);
                }
            });
        }
        String resolvedBy = body.get("resolvedBy") == null ? null : String.valueOf(body.get("resolvedBy"));
        return ApiResponse.ok(humanTaskService.resolve(id, decision, resolvedBy));
    }

    @PostMapping("/manual")
    public ApiResponse<MpHumanTask> createManual(@RequestBody Map<String, Object> body) {
        return ApiResponse.ok(humanTaskService.createManual(body));
    }
}
