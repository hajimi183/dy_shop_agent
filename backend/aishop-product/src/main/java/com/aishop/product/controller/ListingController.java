package com.aishop.product.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.PageResult;
import com.aishop.product.entity.ProdListingOrder;
import com.aishop.product.repo.ProdListingOrderRepository;
import com.aishop.product.service.ListingService;
import jakarta.persistence.criteria.Predicate;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.util.StringUtils;
import org.springframework.web.bind.annotation.*;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/listings")
@RequiredArgsConstructor
public class ListingController {
    private final ProdListingOrderRepository listingRepo;
    private final ListingService listingService;

    @GetMapping
    public ApiResponse<PageResult<ProdListingOrder>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) Long shopId,
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<ProdListingOrder> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (shopId != null) {
                ps.add(cb.equal(root.get("shopId"), shopId));
            }
            if (StringUtils.hasText(keyword)) {
                String like = "%" + keyword.trim() + "%";
                ps.add(cb.or(cb.like(root.get("listingNo"), like), cb.like(root.get("title"), like), cb.like(root.get("styleName"), like)));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<ProdListingOrder> result = listingRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }

    @GetMapping("/{id}")
    public ApiResponse<ProdListingOrder> detail(@PathVariable Long id) {
        return listingRepo.findById(id)
                .map(ApiResponse::ok)
                .orElseGet(() -> ApiResponse.fail(404, "上架单不存在：" + id));
    }

    @PostMapping
    public ApiResponse<ProdListingOrder> create(@RequestBody Map<String, Object> body) {
        Long shopId = Long.parseLong(String.valueOf(body.get("shopId")));
        Long styleId = Long.parseLong(String.valueOf(body.get("styleId")));
        BigDecimal price = body.get("price") == null || String.valueOf(body.get("price")).isBlank()
                ? null : new BigDecimal(String.valueOf(body.get("price")));
        String createdBy = body.get("createdBy") == null ? "HUMAN" : String.valueOf(body.get("createdBy"));
        return ApiResponse.ok(listingService.create(shopId, styleId, price, createdBy));
    }

    @PostMapping("/{id}/on-sale")
    public ApiResponse<ProdListingOrder> onSale(@PathVariable Long id, @RequestBody(required = false) Map<String, Object> body) {
        String operator = body == null || body.get("operator") == null ? "人工" : String.valueOf(body.get("operator"));
        return ApiResponse.ok(listingService.requestOnSale(id, operator));
    }
}
