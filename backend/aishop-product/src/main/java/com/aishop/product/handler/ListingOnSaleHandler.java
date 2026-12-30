package com.aishop.product.handler;

import com.aishop.adapter.PlatformAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.product.entity.ProdListingOrder;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdListingOrderRepository;
import com.aishop.product.repo.ProdStyleRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/** 流程4：开售（必须经过合价），写前读平台现状、写后核对状态 */
@Component
@RequiredArgsConstructor
public class ListingOnSaleHandler implements TaskHandler, EventTaskBinding {
    private final ProdListingOrderRepository listingRepo;
    private final ProdStyleRepository styleRepo;
    private final PlatformAdapter platformAdapter;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "LISTING_ON_SALE";
    }

    @Override
    public String description() {
        return "上架单开售：校验合价状态，写前读、写后核对平台状态";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("LISTING.ON_SALE_REQUESTED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long listingId = TaskDecisions.longVal(event.getPayload(), "listingId", 0L);
        String operator = TaskDecisions.str(event.getPayload(), "operator");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("开售上架单：#" + listingId + (operator == null ? "" : "（" + operator + "）"))
                .shopId(event.getShopId())
                .bizType("LISTING")
                .bizId(String.valueOf(listingId))
                .payload(Kv.of("listingId", listingId, "operator", operator))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long listingId = TaskDecisions.longVal(task.getPayload(), "listingId", 0L);
        ProdListingOrder listing = listingRepo.findById(listingId).orElseThrow(() -> new BizException("LISTING_NOT_FOUND", "上架单不存在：" + listingId));
        if (!"READY_ON_SALE".equals(listing.getStatus())) {
            throw new BizException("LISTING_NOT_READY", "上架单当前状态不可开售：" + listing.getStatus() + "（必须先通过合价）");
        }
        String externalId = listing.getExternalItemId();
        if (externalId == null) {
            throw new BizException("EXTERNAL_ITEM_NOT_FOUND", "上架单尚未进入店铺仓库，无法开售");
        }
        Map<String, Object> before = platformAdapter.readItem(externalId);
        audit.log(task.getId(), "READ_BEFORE", "开售前读取平台侧商品现状", before);
        if (before == null) {
            throw new BizException("EXTERNAL_ITEM_NOT_FOUND", "平台侧找不到商品：" + externalId);
        }
        platformAdapter.publishOnSale(listing.getShopId(), externalId);
        audit.log(task.getId(), "WRITE", "调用平台开售接口：" + externalId, Kv.of("externalId", externalId, "action", "publishOnSale"));
        Map<String, Object> after = platformAdapter.readItem(externalId);
        if (after == null || !"ON_SALE".equals(after.get("status"))) {
            throw new BizException("VERIFY_FAILED", "开售写后核对失败：平台侧状态未变为 ON_SALE");
        }
        audit.logSnapshot(task.getId(), "VERIFY", "写后核对通过：平台侧状态 ON_SALE", before, after, null);
        listing.setStatus("ON_SALE");
        listing.setOnSaleAt(LocalDateTime.now());
        listingRepo.save(listing);
        ProdStyle style = styleRepo.findById(listing.getStyleId()).orElse(null);
        if (style != null) {
            style.setStatus("ON_SALE");
            styleRepo.save(style);
        }
        return TaskOutcome.success(Kv.of("listingId", listingId, "status", "ON_SALE", "externalItemId", externalId));
    }
}
