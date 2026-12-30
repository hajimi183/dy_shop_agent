package com.aishop.platform.controller;

import com.aishop.common.ApiResponse;
import com.aishop.platform.entity.MpMemory;
import com.aishop.platform.repo.MpMemoryRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/memories")
@RequiredArgsConstructor
public class MemoryController {
    private final MpMemoryRepository memoryRepo;

    @GetMapping
    public ApiResponse<List<MpMemory>> list() {
        return ApiResponse.ok(memoryRepo.findAllByOrderByIdDesc());
    }
}
