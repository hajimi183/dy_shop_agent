package com.shop.adapters;

import com.shop.core.U;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.Map;

@Component
public class ImageGen {
    public Map<String, Object> generate(String modelName, String prompt, List<String> refs) {
        String url = "https://mock-cdn.local/" + modelName + "/" + U.md5(modelName + prompt).substring(0, 10) + ".jpg";
        return U.map("url", url, "model", modelName, "refs", refs == null ? 0 : refs.size());
    }
}
