package com.aishop.product.repo;

import com.aishop.product.entity.ProdFactory;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ProdFactoryRepository extends JpaRepository<ProdFactory, Long> {
    List<ProdFactory> findByEnabledTrueOrderByIdAsc();

    List<ProdFactory> findAllByOrderByIdAsc();
}
