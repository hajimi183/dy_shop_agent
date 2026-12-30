package com.aishop.trade.repo;

import com.aishop.trade.entity.TradeReportBatch;
import org.springframework.data.jpa.repository.JpaRepository;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

public interface TradeReportBatchRepository extends JpaRepository<TradeReportBatch, Long> {
    List<TradeReportBatch> findAllByOrderByIdDesc();

    Optional<TradeReportBatch> findTopByStatDateOrderByIdDesc(LocalDate statDate);

    Optional<TradeReportBatch> findTopByOrderByIdDesc();
}
