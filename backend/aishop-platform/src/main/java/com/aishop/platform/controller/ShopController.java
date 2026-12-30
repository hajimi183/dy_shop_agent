package com.aishop.platform.controller;

import com.aishop.common.ApiResponse;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.repo.MpShopRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/shops")
@RequiredArgsConstructor
public class ShopController {
    private final MpShopRepository shopRepo;

    @GetMapping
    public ApiResponse<List<MpShop>> list() {
        return ApiResponse.ok(shopRepo.findAllByOrderByIdAsc());
    }
}
