package com.aishop.platform.service;

import com.aishop.platform.entity.MpTaskLog;
import com.aishop.platform.repo.MpTaskLogRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.Map;

@Service
@RequiredArgsConstructor
public class AuditService {
    private final MpTaskLogRepository logRepo;

    public void log(Long taskId, String action, String message) {
        log(taskId, action, message, null);
    }

    public void log(Long taskId, String action, String message, Map<String, Object> detail) {
        save(taskId, action, message, detail, null, null);
    }

    public void logSnapshot(Long taskId, String action, String message,
                            Map<String, Object> before, Map<String, Object> after,
                            Map<String, Object> detail) {
        save(taskId, action, message, detail, before, after);
    }

    private void save(Long taskId, String action, String message, Map<String, Object> detail,
                      Map<String, Object> before, Map<String, Object> after) {
        MpTaskLog log = new MpTaskLog();
        log.setTaskId(taskId);
        log.setSeq((int) logRepo.countByTaskId(taskId) + 1);
        log.setAction(action);
        log.setMessage(trim(message, 1900));
        log.setDetail(detail);
        log.setBeforeSnapshot(before);
        log.setAfterSnapshot(after);
        log.setCreatedAt(LocalDateTime.now());
        logRepo.save(log);
    }

    private String trim(String s, int max) {
        if (s == null) {
            return null;
        }
        return s.length() > max ? s.substring(0, max) : s;
    }
}
