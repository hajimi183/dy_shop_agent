package com.aishop.trade.repo;

import com.aishop.trade.entity.TradePurchaseOrder;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

import java.util.Collection;
import java.util.List;

public interface TradePurchaseOrderRepository extends JpaRepository<TradePurchaseOrder, Long>, JpaSpecificationExecutor<TradePurchaseOrder> {
    long countByStatus(String status);

    List<TradePurchaseOrder> findBySkuCodeAndStatusIn(String skuCode, Collection<String> statuses);

    List<TradePurchaseOrder> findAllByOrderByIdDesc();
}
