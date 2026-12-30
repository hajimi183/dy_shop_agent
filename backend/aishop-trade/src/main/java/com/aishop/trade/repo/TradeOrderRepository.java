package com.aishop.trade.repo;

import com.aishop.trade.entity.TradeOrder;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

public interface TradeOrderRepository extends JpaRepository<TradeOrder, Long>, JpaSpecificationExecutor<TradeOrder> {
    Optional<TradeOrder> findByOrderNo(String orderNo);

    List<TradeOrder> findByReceiverPhoneAndCreatedAtAfter(String receiverPhone, LocalDateTime time);

    long countByStatus(String status);

    long countByCreatedAtAfter(LocalDateTime time);
}
