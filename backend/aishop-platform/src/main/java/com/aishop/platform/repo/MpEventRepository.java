package com.aishop.platform.repo;

import com.aishop.platform.entity.MpEvent;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

public interface MpEventRepository extends JpaRepository<MpEvent, Long> {
    Optional<MpEvent> findByIdempotencyKey(String idempotencyKey);
}
