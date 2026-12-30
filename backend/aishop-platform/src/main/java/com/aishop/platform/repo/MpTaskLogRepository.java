package com.aishop.platform.repo;

import com.aishop.platform.entity.MpTaskLog;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface MpTaskLogRepository extends JpaRepository<MpTaskLog, Long> {
    List<MpTaskLog> findByTaskIdOrderByIdAsc(Long taskId);

    long countByTaskId(Long taskId);
}
