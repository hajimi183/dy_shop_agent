package com.aishop.product.repo;

import com.aishop.product.entity.ProdOutfit;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ProdOutfitRepository extends JpaRepository<ProdOutfit, Long> {
    List<ProdOutfit> findByStyleIdOrderByIdDesc(Long styleId);
}
