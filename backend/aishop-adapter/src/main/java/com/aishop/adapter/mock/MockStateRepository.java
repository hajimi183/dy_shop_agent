package com.aishop.adapter.mock;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface MockStateRepository extends JpaRepository<MockState, String> {
    List<MockState> findByStateKeyStartingWith(String prefix);
}
