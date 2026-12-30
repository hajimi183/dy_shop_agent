package com.aishop.product.repo;

import com.aishop.product.entity.ProdAttrMapping;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ProdAttrMappingRepository extends JpaRepository<ProdAttrMapping, Long> {
    List<ProdAttrMapping> findByPlatform(String platform);
}
