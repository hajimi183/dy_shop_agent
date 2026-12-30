package com.aishop.trade.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.PageResult;
import com.aishop.product.entity.ProdSku;
import com.aishop.product.repo.ProdSkuRepository;
import com.aishop.trade.entity.TradePurchaseOrder;
import com.aishop.trade.repo.TradePurchaseOrderRepository;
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
@RequestMapping("/api")
@RequiredArgsConstructor
public class InventoryController {
    private final ProdSkuRepository skuRepo;
    private final TradePurchaseOrderRepository poRepo;

    @GetMapping("/skus")
    public ApiResponse<PageResult<ProdSku>> skus(
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false) Boolean lowStockOnly,
            @RequestParam(required = false) Long styleId,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<ProdSku> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(keyword)) {
                String like = "%" + keyword.trim() + "%";
                ps.add(cb.or(cb.like(root.get("skuCode"), like), cb.like(root.get("styleName"), like)));
            }
            if (Boolean.TRUE.equals(lowStockOnly)) {
                ps.add(cb.lessThan(root.get("stockLocal"), root.get("warningLine")));
            }
            if (styleId != null) {
                ps.add(cb.equal(root.get("styleId"), styleId));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<ProdSku> result = skuRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }

    @GetMapping("/purchase-orders")
    public ApiResponse<PageResult<TradePurchaseOrder>> purchaseOrders(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<TradePurchaseOrder> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (StringUtils.hasText(keyword)) {
                String like = "%" + keyword.trim() + "%";
                ps.add(cb.or(cb.like(root.get("skuCode"), like), cb.like(root.get("styleName"), like),
                        cb.like(root.get("poNo"), like), cb.like(root.get("factoryName"), like)));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<TradePurchaseOrder> result = poRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }
}
