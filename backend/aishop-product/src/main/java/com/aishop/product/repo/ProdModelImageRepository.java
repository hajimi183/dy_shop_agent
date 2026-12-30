package com.aishop.product.repo;

import com.aishop.product.entity.ProdModelImage;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ProdModelImageRepository extends JpaRepository<ProdModelImage, Long> {
    List<ProdModelImage> findByEnabledTrueOrderByIdAsc();
}
