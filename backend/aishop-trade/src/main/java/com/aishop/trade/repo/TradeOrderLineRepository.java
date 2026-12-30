package com.aishop.trade.repo;

import com.aishop.trade.entity.TradeOrderLine;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface TradeOrderLineRepository extends JpaRepository<TradeOrderLine, Long> {
    List<TradeOrderLine> findByOrderIdOrderByIdAsc(Long orderId);
}
