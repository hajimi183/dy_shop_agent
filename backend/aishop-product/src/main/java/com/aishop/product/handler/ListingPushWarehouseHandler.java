package com.aishop.product.handler;

import com.aishop.adapter.PlatformAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdListingOrder;
import com.aishop.product.repo.ProdListingOrderRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Objects;

/** 流程4：写入店铺仓库（只进仓库不开售），写前读现状、写后回读核对 */
@Component
@RequiredArgsConstructor
public class ListingPushWarehouseHandler implements TaskHandler, EventTaskBinding {
    private final ProdListingOrderRepository listingRepo;
    private final PlatformAdapter platformAdapter;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "LISTING_PUSH_WAREHOUSE";
    }

    @Override
    public String description() {
        return "上架单推送店铺仓库（不进仓库不开售），写后回读核对";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("LISTING.FILLED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long listingId = TaskDecisions.longVal(event.getPayload(), "listingId", 0L);
        return TaskRequest.builder()
                .taskType(taskType())
                .title("进店铺仓库：#" + listingId)
                .shopId(event.getShopId())
                .bizType("LISTING")
                .bizId(String.valueOf(listingId))
                .payload(Kv.of("listingId", listingId))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long listingId = TaskDecisions.longVal(task.getPayload(), "listingId", 0L);
        ProdListingOrder listing = listingRepo.findById(listingId).orElseThrow(() -> new BizException("LISTING_NOT_FOUND", "上架单不存在：" + listingId));
        audit.log(task.getId(), "READ_BEFORE", "读取平台侧现状：该上架单尚未推送（不存在）",
                Kv.of("externalItemId", listing.getExternalItemId(), "platformStatus", "NOT_EXIST"));
        Map<String, Object> item = Kv.of("title", listing.getTitle(), "price", listing.getPrice(), "images", listing.getImages());
        String externalId = platformAdapter.pushToWarehouse(listing.getShopId(), listing.getStyleId(), item);
        audit.logSnapshot(task.getId(), "WRITE", "写入平台仓库（仅进入仓库，不直接开售）",
                null,
                Kv.of("externalId", externalId, "status", "IN_WAREHOUSE", "title", listing.getTitle(), "price", listing.getPrice()),
                Kv.of("externalId", externalId));
        Map<String, Object> read = platformAdapter.readItem(externalId);
        boolean ok = read != null
                && "IN_WAREHOUSE".equals(read.get("status"))
                && Objects.equals(String.valueOf(read.get("title")), listing.getTitle())
                && priceEquals(read.get("price"), listing.getPrice());
        if (!ok) {
            throw new BizException("VERIFY_FAILED", "写后核对失败：平台侧数据与写入内容不一致：" + read);
        }
        audit.logSnapshot(task.getId(), "VERIFY", "写后核对通过：平台侧标题、价格、仓库状态与写入一致",
                Kv.of("platformStatus", "IN_WAREHOUSE", "title", listing.getTitle(), "price", listing.getPrice()), read, null);
        listing.setExternalItemId(externalId);
        listing.setStatus("IN_WAREHOUSE");
        listing.setWarehouseAt(LocalDateTime.now());
        listingRepo.save(listing);
        eventService.publish("LISTING.IN_WAREHOUSE", EventSources.CHAIN, "LISTING.IN_WAREHOUSE:" + listingId,
                listing.getShopId(), "LISTING", String.valueOf(listingId), Kv.of("listingId", listingId));
        return TaskOutcome.success(Kv.of("listingId", listingId, "externalItemId", externalId, "status", "IN_WAREHOUSE"));
    }

    private boolean priceEquals(Object readPrice, BigDecimal expected) {
        if (readPrice == null || expected == null) {
            return false;
        }
        try {
            return new BigDecimal(String.valueOf(readPrice)).compareTo(expected) == 0;
        } catch (Exception e) {
            return false;
        }
    }
}
