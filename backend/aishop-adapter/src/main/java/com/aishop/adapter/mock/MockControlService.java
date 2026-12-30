package com.aishop.adapter.mock;

import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.Map;

/** Mock 外部系统的故障注入与计数器控制 */
@Service
@RequiredArgsConstructor
public class MockControlService {
    private final MockStateRepository repo;

    public String get(String key, String def) {
        return repo.findById(key).map(MockState::getStateValue).orElse(def);
    }

    public boolean getBool(String key) {
        return "true".equalsIgnoreCase(get(key, "false"));
    }

    public void set(String key, String value) {
        MockState state = repo.findById(key).orElseGet(() -> {
            MockState s = new MockState();
            s.setStateKey(key);
            return s;
        });
        state.setStateValue(value);
        repo.save(state);
    }

    public synchronized int increment(String key) {
        int current = 0;
        try {
            current = Integer.parseInt(get(key, "0"));
        } catch (NumberFormatException ignored) {
        }
        int next = current + 1;
        set(key, String.valueOf(next));
        return next;
    }

    public boolean isStorageFull(long shopId) {
        return getBool("fault.storageFull.all") || getBool("fault.storageFull." + shopId);
    }

    public void resetFaults() {
        repo.deleteAll(repo.findByStateKeyStartingWith("fault."));
    }

    public Map<String, Object> faultStatus() {
        Map<String, Object> result = new LinkedHashMap<>();
        for (MockState state : repo.findByStateKeyStartingWith("fault.")) {
            result.put(state.getStateKey(), state.getStateValue());
        }
        return result;
    }
}
