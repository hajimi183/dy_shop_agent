package com.aishop.product.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.BizException;
import com.aishop.product.entity.ProdPricingRule;
import com.aishop.product.repo.ProdPricingRuleRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/pricing-rules")
@RequiredArgsConstructor
public class PricingRuleController {
    private final ProdPricingRuleRepository ruleRepo;

    @GetMapping
    public ApiResponse<List<ProdPricingRule>> list() {
        return ApiResponse.ok(ruleRepo.findAllByOrderByIdAsc());
    }

    @PostMapping
    public ApiResponse<ProdPricingRule> save(@RequestBody Map<String, Object> body) {
        String category = body.get("category") == null ? null : String.valueOf(body.get("category"));
        if (category == null || category.isBlank()) {
            throw new BizException("品类不能为空");
        }
        ProdPricingRule rule = ruleRepo.findByCategory(category).orElseGet(() -> {
            ProdPricingRule r = new ProdPricingRule();
            r.setCategory(category);
            return r;
        });
        rule.setCategoryName(body.get("categoryName") == null ? category : String.valueOf(body.get("categoryName")));
        rule.setMarkupRate(new BigDecimal(String.valueOf(body.getOrDefault("markupRate", "2.5"))));
        rule.setFixedAdd(new BigDecimal(String.valueOf(body.getOrDefault("fixedAdd", "0"))));
        rule.setMinPrice(new BigDecimal(String.valueOf(body.getOrDefault("minPrice", "0"))));
        rule.setEnabled(true);
        rule.setNote(body.get("note") == null ? null : String.valueOf(body.get("note")));
        rule.setCreatedBy(body.get("createdBy") == null ? "HUMAN" : String.valueOf(body.get("createdBy")));
        rule.setCreatedAt(LocalDateTime.now());
        return ApiResponse.ok(ruleRepo.save(rule));
    }
}
