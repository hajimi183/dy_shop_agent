package com.aishop.trade.repo;

import com.aishop.trade.entity.TradeReturnApply;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

import java.util.List;
import java.util.Optional;

public interface TradeReturnApplyRepository extends JpaRepository<TradeReturnApply, Long>, JpaSpecificationExecutor<TradeReturnApply> {
    long countByStatus(String status);

    Optional<TradeReturnApply> findByReturnNo(String returnNo);

    List<TradeReturnApply> findByBatchNoOrderByIdAsc(String batchNo);

    List<TradeReturnApply> findAllByOrderByIdDesc();
}
