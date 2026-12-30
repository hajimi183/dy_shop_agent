package com.aishop.platform.repo;

import com.aishop.platform.entity.MpHumanTask;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Query;

import java.util.List;

public interface MpHumanTaskRepository extends JpaRepository<MpHumanTask, Long>, JpaSpecificationExecutor<MpHumanTask> {
    List<MpHumanTask> findByTaskIdOrderByIdAsc(Long taskId);

    long countByStatus(String status);

    @Query("select h.assigneeRole, count(h) from MpHumanTask h where h.status = 'PENDING' group by h.assigneeRole")
    List<Object[]> countPendingByRole();
}
