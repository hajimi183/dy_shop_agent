package com.aishop.trade.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.Kv;
import com.aishop.common.PageResult;
import com.aishop.trade.entity.TradeOrder;
import com.aishop.trade.repo.TradeOrderLineRepository;
import com.aishop.trade.repo.TradeOrderRepository;
import com.aishop.trade.service.OrderAuditRuleRegistry;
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
@RequestMapping("/api")
@RequiredArgsConstructor
public class OrderController {
    private final TradeOrderRepository orderRepo;
    private final TradeOrderLineRepository lineRepo;
    private final OrderAuditRuleRegistry ruleRegistry;

    @GetMapping("/orders")
    public ApiResponse<PageResult<TradeOrder>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<TradeOrder> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (StringUtils.hasText(keyword)) {
                String like = "%" + keyword.trim() + "%";
                ps.add(cb.or(cb.like(root.get("orderNo"), like), cb.like(root.get("buyerName"), like),
                        cb.like(root.get("shopName"), like), cb.like(root.get("receiverPhone"), like)));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<TradeOrder> result = orderRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }

    @GetMapping("/orders/{id}")
    public ApiResponse<Map<String, Object>> detail(@PathVariable Long id) {
        TradeOrder order = orderRepo.findById(id).orElse(null);
        if (order == null) {
            return ApiResponse.fail(404, "订单不存在：" + id);
        }
        return ApiResponse.ok(Kv.of("order", order, "lines", lineRepo.findByOrderIdOrderByIdAsc(id)));
    }

    @GetMapping("/order-rules")
    public ApiResponse<List<Map<String, Object>>> rules() {
        List<Map<String, Object>> list = new ArrayList<>();
        for (OrderAuditRuleRegistry.RuleDef def : ruleRegistry.rules()) {
            list.add(Kv.of("code", def.code(), "name", def.name(), "category", def.category(), "description", def.description()));
        }
        return ApiResponse.ok(list);
    }
}
