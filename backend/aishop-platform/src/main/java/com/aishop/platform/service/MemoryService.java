package com.aishop.platform.service;

import com.aishop.platform.entity.MpMemory;
import com.aishop.platform.repo.MpMemoryRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;

@Service
@RequiredArgsConstructor
public class MemoryService {
    private final MpMemoryRepository memoryRepo;

    public MpMemory save(String memoryType, String memoryKey, String content, Long sourceHumanTaskId) {
        MpMemory memory = new MpMemory();
        memory.setMemoryType(memoryType);
        memory.setMemoryKey(memoryKey);
        memory.setContent(content);
        memory.setSourceHumanTaskId(sourceHumanTaskId);
        memory.setCreatedAt(LocalDateTime.now());
        return memoryRepo.save(memory);
    }
}
