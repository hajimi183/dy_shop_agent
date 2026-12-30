package com.aishop.product.repo;

import com.aishop.product.entity.ProdPlatformContent;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface ProdPlatformContentRepository extends JpaRepository<ProdPlatformContent, Long> {
    Optional<ProdPlatformContent> findByStyleIdAndPlatform(Long styleId, String platform);

    List<ProdPlatformContent> findByStyleId(Long styleId);
}
