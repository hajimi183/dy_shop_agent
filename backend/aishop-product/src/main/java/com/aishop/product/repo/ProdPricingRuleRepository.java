package com.aishop.product.repo;

import com.aishop.product.entity.ProdPricingRule;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface ProdPricingRuleRepository extends JpaRepository<ProdPricingRule, Long> {
    Optional<ProdPricingRule> findByCategory(String category);

    List<ProdPricingRule> findAllByOrderByIdAsc();
}
