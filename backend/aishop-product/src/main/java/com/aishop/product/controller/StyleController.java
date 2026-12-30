package com.aishop.product.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.Kv;
import com.aishop.common.PageResult;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.*;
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

@RestController
@RequestMapping("/api/styles")
@RequiredArgsConstructor
public class StyleController {
    private final ProdStyleRepository styleRepo;
    private final ProdSkuRepository skuRepo;
    private final ProdOutfitRepository outfitRepo;
    private final ProdImageTaskRepository imageTaskRepo;
    private final ProdPlatformContentRepository contentRepo;
    private final ProdListingOrderRepository listingRepo;

    @GetMapping
    public ApiResponse<PageResult<ProdStyle>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<ProdStyle> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (StringUtils.hasText(keyword)) {
                String like = "%" + keyword.trim() + "%";
                ps.add(cb.or(cb.like(root.get("name"), like), cb.like(root.get("styleNo"), like), cb.like(root.get("categoryName"), like)));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<ProdStyle> result = styleRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }

    @GetMapping("/{id}")
    public ApiResponse<Object> detail(@PathVariable Long id) {
        ProdStyle style = styleRepo.findById(id).orElse(null);
        if (style == null) {
            return ApiResponse.fail(404, "款式不存在：" + id);
        }
        return ApiResponse.ok(Kv.of(
                "style", style,
                "skus", skuRepo.findByStyleIdOrderBySkuCodeAsc(id),
                "outfits", outfitRepo.findByStyleIdOrderByIdDesc(id),
                "imageTasks", imageTaskRepo.findByStyleIdOrderByIdAsc(id),
                "contents", contentRepo.findByStyleId(id),
                "listings", listingRepo.findByStyleIdOrderByIdDesc(id)));
    }
}
