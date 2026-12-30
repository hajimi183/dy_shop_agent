package com.aishop.product.service;

import com.aishop.product.entity.ProdPricingRule;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;

@Service
public class PricingService {

    public BigDecimal computeSalePrice(BigDecimal cost, ProdPricingRule rule) {
        if (cost == null) {
            return null;
        }
        if (rule == null) {
            return null;
        }
        BigDecimal markup = rule.getMarkupRate() == null ? BigDecimal.valueOf(2.5) : rule.getMarkupRate();
        BigDecimal add = rule.getFixedAdd() == null ? BigDecimal.ZERO : rule.getFixedAdd();
        BigDecimal price = cost.multiply(markup).add(add).setScale(0, RoundingMode.HALF_UP);
        if (rule.getMinPrice() != null && price.compareTo(rule.getMinPrice()) < 0) {
            price = rule.getMinPrice().setScale(0, RoundingMode.HALF_UP);
        }
        return price;
    }
}
