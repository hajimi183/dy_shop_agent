package com.aishop.platform.repo;

import com.aishop.platform.entity.MpMemory;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface MpMemoryRepository extends JpaRepository<MpMemory, Long> {
    List<MpMemory> findAllByOrderByIdDesc();

    List<MpMemory> findByMemoryKeyOrderByIdDesc(String memoryKey);
}
