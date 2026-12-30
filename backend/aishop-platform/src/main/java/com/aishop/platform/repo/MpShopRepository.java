package com.aishop.platform.repo;

import com.aishop.platform.entity.MpShop;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface MpShopRepository extends JpaRepository<MpShop, Long> {
    List<MpShop> findByEnabledTrueOrderByIdAsc();

    List<MpShop> findAllByOrderByIdAsc();

    List<MpShop> findByAiWhitelistedTrueAndEnabledTrueOrderByIdAsc();
}
