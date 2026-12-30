package com.aishop.platform.repo;

import com.aishop.platform.entity.MpTask;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;

public interface MpTaskRepository extends JpaRepository<MpTask, Long>, JpaSpecificationExecutor<MpTask> {

    @Query("select t from MpTask t where t.status = :status and (t.nextRetryAt is null or t.nextRetryAt <= :now) order by t.id asc")
    List<MpTask> findDispatchable(@Param("status") String status, @Param("now") LocalDateTime now, Pageable pageable);

    @Transactional
    @Modifying
    @Query("update MpTask t set t.status = 'RUNNING', t.startedAt = :now, t.attempt = t.attempt + 1 where t.id = :id and t.status = 'QUEUED'")
    int claim(@Param("id") Long id, @Param("now") LocalDateTime now);

    long countByStatus(String status);

    long countByCreatedAtAfter(LocalDateTime time);

    long countByFinishedAtAfter(LocalDateTime time);

    long countByStatusAndFinishedAtAfter(String status, LocalDateTime time);

    long countByTaskType(String taskType);

    @Query("select t.taskType, count(t) from MpTask t group by t.taskType order by count(t) desc")
    List<Object[]> countByType();

    @Query("select t.shopId, count(t) from MpTask t where t.shopId is not null group by t.shopId order by count(t) desc")
    List<Object[]> countByShop();

    @Query("select t.createdAt, t.status, t.shopId from MpTask t where t.createdAt >= :from")
    List<Object[]> findCreatedSince(@Param("from") LocalDateTime from);
}
