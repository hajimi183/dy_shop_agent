package com.aishop.product.repo;

import com.aishop.product.entity.ProdImageTask;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

import java.util.List;

public interface ProdImageTaskRepository extends JpaRepository<ProdImageTask, Long>, JpaSpecificationExecutor<ProdImageTask> {
    List<ProdImageTask> findByStyleIdOrderByIdAsc(Long styleId);

    List<ProdImageTask> findByStyleIdAndMediaType(Long styleId, String mediaType);

    long countByMediaType(String mediaType);
}
