package com.aishop.product.repo;

import com.aishop.product.entity.ProdStyle;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

import java.time.LocalDateTime;
import java.util.List;

public interface ProdStyleRepository extends JpaRepository<ProdStyle, Long>, JpaSpecificationExecutor<ProdStyle> {
    List<ProdStyle> findByStatusOrderByIdDesc(String status);

    List<ProdStyle> findByStatus(String status);

    long countByStatus(String status);

    long countByCreatedAtAfter(LocalDateTime time);

    long countBySourceType(String sourceType);

    List<ProdStyle> findTop20ByStatusOrderByIdAsc(String status);
}
