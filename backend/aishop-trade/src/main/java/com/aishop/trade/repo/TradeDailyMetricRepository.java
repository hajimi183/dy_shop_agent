package com.aishop.trade.repo;

import com.aishop.trade.entity.TradeDailyMetric;
import org.springframework.data.jpa.repository.JpaRepository;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

public interface TradeDailyMetricRepository extends JpaRepository<TradeDailyMetric, Long> {
    List<TradeDailyMetric> findByStatDateOrderByShopIdAsc(LocalDate statDate);

    Optional<TradeDailyMetric> findByShopIdAndStatDate(Long shopId, LocalDate statDate);
}
