package com.aishop.product.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.PageResult;
import com.aishop.product.entity.ProdContentOrder;
import com.aishop.product.repo.ProdContentOrderRepository;
import com.aishop.product.service.ContentService;
import jakarta.persistence.criteria.Predicate;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.util.StringUtils;
import org.springframework.web.bind.annotation.*;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/contents")
@RequiredArgsConstructor
public class ContentController {
    private final ProdContentOrderRepository contentRepo;
    private final ContentService contentService;

    @GetMapping
    public ApiResponse<PageResult<ProdContentOrder>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<ProdContentOrder> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (StringUtils.hasText(keyword)) {
                String like = "%" + keyword.trim() + "%";
                ps.add(cb.or(cb.like(root.get("contentNo"), like), cb.like(root.get("title"), like), cb.like(root.get("styleName"), like)));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<ProdContentOrder> result = contentRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }

    @PostMapping
    public ApiResponse<ProdContentOrder> create(@RequestBody Map<String, Object> body) {
        Long shopId = Long.parseLong(String.valueOf(body.get("shopId")));
        Long styleId = Long.parseLong(String.valueOf(body.get("styleId")));
        String contentType = body.get("contentType") == null ? "SEEDING" : String.valueOf(body.get("contentType"));
        String brief = body.get("brief") == null ? null : String.valueOf(body.get("brief"));
        String createdBy = body.get("createdBy") == null ? "HUMAN" : String.valueOf(body.get("createdBy"));
        return ApiResponse.ok(contentService.create(shopId, styleId, contentType, brief, createdBy));
    }
}
