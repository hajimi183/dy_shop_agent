package com.shop.ai;

import com.shop.core.Json;
import com.shop.core.U;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestTemplate;

import java.util.Map;

/**
 * 调用 Python AI 服务（FastAPI + LangGraph）：AI 员工班次、研发流水线、巡检。
 */
@Component
public class AiClient {
    private final RestTemplate rt = new RestTemplate();
    private final String baseUrl;

    public AiClient(@Value("${shop.ai.base-url:http://127.0.0.1:8001}") String baseUrl,
                    @Value("${shop.ai.timeout-seconds:120}") int timeoutSeconds) {
        this.baseUrl = baseUrl;
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(3000);
        factory.setReadTimeout(timeoutSeconds * 1000);
        rt.setRequestFactory(factory);
    }

    private Map<String, Object> post(String path, Object body) {
        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            HttpEntity<String> entity = new HttpEntity<>(Json.write(body), headers);
            String resp = rt.postForObject(baseUrl + path, entity, String.class);
            return Json.readMap(resp);
        } catch (Exception e) {
            throw new RuntimeException("Python AI 服务调用失败（" + baseUrl + path + "）：" + e.getMessage()
                    + "，请先启动 shop-ai（端口 8001）");
        }
    }

    public Map<String, Object> runShift(long taskId, Object employeeId) {
        return post("/ai/employee/shift", U.map("task_id", taskId, "employee_id", employeeId));
    }

    public Map<String, Object> runDevPipeline(long taskId, long ticketId) {
        return post("/ai/dev/pipeline", U.map("task_id", taskId, "ticket_id", ticketId));
    }

    public Map<String, Object> runInspect(long taskId) {
        return post("/ai/inspect", U.map("task_id", taskId));
    }
}
