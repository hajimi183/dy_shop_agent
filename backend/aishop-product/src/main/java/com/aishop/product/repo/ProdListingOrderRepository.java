package com.aishop.product.repo;

import com.aishop.product.entity.ProdListingOrder;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

import java.time.LocalDateTime;
import java.util.List;

public interface ProdListingOrderRepository extends JpaRepository<ProdListingOrder, Long>, JpaSpecificationExecutor<ProdListingOrder> {
    long countByStatus(String status);

    long countByCreatedAtAfter(LocalDateTime time);

    List<ProdListingOrder> findByStyleIdOrderByIdDesc(Long styleId);

    List<ProdListingOrder> findByStatusOrderByIdDesc(String status);
}
