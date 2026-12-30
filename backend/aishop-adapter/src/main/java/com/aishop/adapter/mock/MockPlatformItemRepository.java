package com.aishop.adapter.mock;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

public interface MockPlatformItemRepository extends JpaRepository<MockPlatformItem, Long> {
    Optional<MockPlatformItem> findByExternalId(String externalId);
}
