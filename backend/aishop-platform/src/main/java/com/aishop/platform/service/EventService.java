package com.aishop.platform.service;

import com.aishop.platform.constant.EventSources;
import com.aishop.platform.core.EventTaskBinding;
import com.aishop.platform.core.TaskRequest;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.repo.MpEventRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.ApplicationContext;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.*;

/** 事件入口：四类事件统一落库、幂等去重，再按绑定关系生成任务 */
@Slf4j
@Service
@RequiredArgsConstructor
public class EventService {
    private final MpEventRepository eventRepo;
    private final TaskService taskService;
    private final ApplicationContext applicationContext;
    private volatile Map<String, List<EventTaskBinding>> bindings;

    private Map<String, List<EventTaskBinding>> bindings() {
        if (bindings == null) {
            synchronized (this) {
                if (bindings == null) {
                    Map<String, List<EventTaskBinding>> map = new HashMap<>();
                    for (EventTaskBinding b : applicationContext.getBeansOfType(EventTaskBinding.class).values()) {
                        for (String type : b.eventTypes()) {
                            map.computeIfAbsent(type, k -> new ArrayList<>()).add(b);
                        }
                    }
                    bindings = map;
                }
            }
        }
        return bindings;
    }

    public MpEvent publish(String eventType, String source, String idempotencyKey, Long shopId,
                           String bizType, String bizId, Map<String, Object> payload) {
        if (idempotencyKey != null) {
            Optional<MpEvent> existing = eventRepo.findByIdempotencyKey(idempotencyKey);
            if (existing.isPresent()) {
                log.info("事件幂等命中，跳过：{} {}", eventType, idempotencyKey);
                return existing.get();
            }
        }
        MpEvent event = new MpEvent();
        event.setEventType(eventType);
        event.setSource(source == null ? EventSources.CHAIN : source);
        event.setIdempotencyKey(idempotencyKey == null ? UUID.randomUUID().toString() : idempotencyKey);
        event.setShopId(shopId);
        event.setBizType(bizType);
        event.setBizId(bizId);
        event.setPayload(payload == null ? new LinkedHashMap<>() : new LinkedHashMap<>(payload));
        event.setStatus("ROUTED");
        event.setCreatedAt(LocalDateTime.now());
        eventRepo.save(event);

        int created = 0;
        for (EventTaskBinding binding : bindings().getOrDefault(eventType, List.of())) {
            TaskRequest req = binding.toTaskRequest(event);
            if (req != null) {
                taskService.createTask(req, event.getId());
                created++;
            }
        }
        event.setStatus("DONE");
        event.setProcessedAt(LocalDateTime.now());
        eventRepo.save(event);
        log.info("事件已路由：{} [{}] -> 生成 {} 个任务", eventType, event.getSource(), created);
        return event;
    }

    public MpEvent publish(String eventType, String source, String idempotencyKey, Long shopId,
                           String bizType, String bizId) {
        return publish(eventType, source, idempotencyKey, shopId, bizType, bizId, new LinkedHashMap<>());
    }
}
