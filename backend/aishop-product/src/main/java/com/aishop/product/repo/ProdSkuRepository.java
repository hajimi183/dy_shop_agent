package com.aishop.product.repo;

import com.aishop.product.entity.ProdSku;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Query;

import java.util.List;
import java.util.Optional;

public interface ProdSkuRepository extends JpaRepository<ProdSku, Long>, JpaSpecificationExecutor<ProdSku> {
    @Query("select count(s) from ProdSku s where s.stockLocal < s.warningLine")
    long countLowStock();

    Optional<ProdSku> findBySkuCode(String skuCode);

    List<ProdSku> findByStyleIdOrderBySkuCodeAsc(Long styleId);

    List<ProdSku> findByStockLocalLessThan(int threshold);
}
