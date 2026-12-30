package com.aishop.product.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.PageResult;
import com.aishop.product.entity.ProdImageTask;
import com.aishop.product.repo.ProdImageTaskRepository;
import jakarta.persistence.criteria.Predicate;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.util.StringUtils;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.ArrayList;
import java.util.List;

@RestController
@RequestMapping("/api/image-tasks")
@RequiredArgsConstructor
public class ImageTaskController {
    private final ProdImageTaskRepository imageTaskRepo;

    @GetMapping
    public ApiResponse<PageResult<ProdImageTask>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String mediaType,
            @RequestParam(required = false) Long styleId,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<ProdImageTask> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (StringUtils.hasText(mediaType)) {
                ps.add(cb.equal(root.get("mediaType"), mediaType));
            }
            if (styleId != null) {
                ps.add(cb.equal(root.get("styleId"), styleId));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<ProdImageTask> result = imageTaskRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }
}
