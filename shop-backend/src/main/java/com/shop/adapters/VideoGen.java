package com.shop.adapters;

import com.shop.core.Db;
import com.shop.core.Json;
import com.shop.core.Rules;
import com.shop.core.U;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.Map;

@Component
public class VideoGen {
    private final Db db;
    private final Rules rules;

    public VideoGen(Db db, Rules rules) {
        this.db = db;
        this.rules = rules;
    }

    public Map<String, Object> generate(String provider, String modelTier, String prompt, List<String> images) {
        Map<String, Object> quotaMap = Json.readMap(db.state("video.quota", "{}"));
        Map<String, Object> limits = rules.getMap("video.provider_quota");
        int limit = limits.containsKey(provider) ? U.intOf(limits.get(provider)) : 99;
        int used = quotaMap.containsKey(provider) ? U.intOf(quotaMap.get(provider)) : 0;
        if (used >= limit) {
            throw new AdapterException(provider + " 积分用完了", true, "quota");
        }
        quotaMap.put(provider, used + 1);
        db.setState("video.quota", quotaMap);
        String seed = provider + prompt + (images == null ? "" : String.join("|", images));
        String url = "https://mock-video.local/" + provider + "/" + modelTier + "/" + U.md5(seed).substring(0, 10) + ".mp4";
        return U.map("url", url, "provider", provider, "model", modelTier, "duration", 10);
    }
}
