package com.aishop.product.repo;

import com.aishop.product.entity.ProdContentOrder;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

public interface ProdContentOrderRepository extends JpaRepository<ProdContentOrder, Long>, JpaSpecificationExecutor<ProdContentOrder> {
    long countByStatus(String status);
}
