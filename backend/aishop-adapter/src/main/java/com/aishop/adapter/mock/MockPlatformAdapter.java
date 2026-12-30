package com.aishop.adapter.mock;

import com.aishop.adapter.PlatformAdapter;
import com.aishop.common.BizException;
import com.aishop.common.json.JsonMapConverter;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;

@Component
@RequiredArgsConstructor
public class MockPlatformAdapter implements PlatformAdapter {
    private final MockControlService control;
    private final MockPlatformItemRepository itemRepo;

    @Override
    public String pushToWarehouse(long shopId, long styleId, Map<String, Object> item) {
        if (control.isStorageFull(shopId)) {
            throw new BizException("PLATFORM_STORAGE_FULL", "店铺[" + shopId + "]图片空间已满，无法上传商品图，请联系运营清理或扩容");
        }
        int seq = control.increment("platform.itemSeq");
        MockPlatformItem entity = new MockPlatformItem();
        entity.setExternalId("EXT" + String.format("%06d", seq));
        entity.setShopId(shopId);
        entity.setStyleId(styleId);
        entity.setTitle(item.get("title") == null ? null : String.valueOf(item.get("title")));
        Object price = item.get("price");
        if (price instanceof BigDecimal bd) {
            entity.setPrice(bd);
        } else if (price instanceof Number n) {
            entity.setPrice(BigDecimal.valueOf(n.doubleValue()));
        } else if (price != null) {
            try {
                entity.setPrice(new BigDecimal(String.valueOf(price)));
            } catch (Exception ignored) {
            }
        }
        try {
            entity.setImagesJson(JsonMapConverter.MAPPER.writeValueAsString(item.get("images")));
        } catch (Exception e) {
            entity.setImagesJson("[]");
        }
        entity.setStatus("IN_WAREHOUSE");
        entity.setCreatedAt(LocalDateTime.now());
        itemRepo.save(entity);
        return entity.getExternalId();
    }

    @Override
    public Map<String, Object> readItem(String externalId) {
        return itemRepo.findByExternalId(externalId).map(item -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("externalId", item.getExternalId());
            m.put("shopId", item.getShopId());
            m.put("styleId", item.getStyleId());
            m.put("title", item.getTitle());
            m.put("price", item.getPrice());
            m.put("images", item.getImagesJson());
            m.put("status", item.getStatus());
            return m;
        }).orElse(null);
    }

    @Override
    public void publishOnSale(long shopId, String externalId) {
        MockPlatformItem item = itemRepo.findByExternalId(externalId)
                .orElseThrow(() -> new BizException("EXTERNAL_ITEM_NOT_FOUND", "平台侧找不到商品：" + externalId));
        item.setStatus("ON_SALE");
        itemRepo.save(item);
    }

    @Override
    public String publishContent(long shopId, long styleId, Map<String, Object> content) {
        int seq = control.increment("platform.contentSeq");
        return "CNT" + String.format("%06d", seq);
    }
}
