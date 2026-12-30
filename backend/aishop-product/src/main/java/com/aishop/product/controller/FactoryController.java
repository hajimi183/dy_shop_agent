package com.aishop.product.controller;

import com.aishop.common.ApiResponse;
import com.aishop.product.entity.ProdFactory;
import com.aishop.product.repo.ProdFactoryRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/factories")
@RequiredArgsConstructor
public class FactoryController {
    private final ProdFactoryRepository factoryRepo;

    @GetMapping
    public ApiResponse<List<ProdFactory>> list() {
        return ApiResponse.ok(factoryRepo.findAllByOrderByIdAsc());
    }
}
