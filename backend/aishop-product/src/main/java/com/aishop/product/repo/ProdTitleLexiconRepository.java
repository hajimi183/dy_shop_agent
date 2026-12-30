package com.aishop.product.repo;

import com.aishop.product.entity.ProdTitleLexicon;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ProdTitleLexiconRepository extends JpaRepository<ProdTitleLexicon, Long> {
    List<ProdTitleLexicon> findByEnabledTrueOrderByWeightDesc();
}
