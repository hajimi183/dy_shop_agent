package com.aishop.product.handler;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.repo.MpShopRepository;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdImageTask;
import com.aishop.product.entity.ProdListingOrder;
import com.aishop.product.entity.ProdPlatformContent;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdImageTaskRepository;
import com.aishop.product.repo.ProdListingOrderRepository;
import com.aishop.product.repo.ProdPlatformContentRepository;
import com.aishop.product.repo.ProdStyleRepository;
import com.aishop.product.service.TitleAttributeService;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** 流程4：系统把图、标题、属性、价格填进上架单 */
@Component
@RequiredArgsConstructor
public class ListingFillHandler implements TaskHandler, EventTaskBinding {
    private final ProdListingOrderRepository listingRepo;
    private final ProdStyleRepository styleRepo;
    private final ProdImageTaskRepository imageTaskRepo;
    private final ProdPlatformContentRepository contentRepo;
    private final MpShopRepository shopRepo;
    private final TitleAttributeService titleAttributeService;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "LISTING_FILL";
    }

    @Override
    public String description() {
        return "为上架单填充商品图、标题、平台属性与价格";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("LISTING.CREATED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long listingId = TaskDecisions.longVal(event.getPayload(), "listingId", 0L);
        return TaskRequest.builder()
                .taskType(taskType())
                .title("填充上架单：#" + listingId)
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
        MpShop shop = shopRepo.findById(listing.getShopId()).orElseThrow(() -> new BizException("SHOP_NOT_FOUND", "店铺不存在：" + listing.getShopId()));
        ProdStyle style = styleRepo.findById(listing.getStyleId()).orElseThrow(() -> new BizException("STYLE_NOT_FOUND", "款式不存在：" + listing.getStyleId()));

        ProdPlatformContent content = contentRepo.findByStyleIdAndPlatform(style.getId(), shop.getPlatform()).orElse(null);
        if (content == null) {
            TitleAttributeService.GeneratedContent gc = titleAttributeService.generate(style, shop.getPlatform());
            content = new ProdPlatformContent();
            content.setStyleId(style.getId());
            content.setPlatform(shop.getPlatform());
            content.setTitle(gc.title());
            content.setAttributes(gc.attributes());
            content.setCreatedAt(LocalDateTime.now());
            contentRepo.save(content);
        }
        List<String> images = new ArrayList<>();
        List<ProdImageTask> tasks = imageTaskRepo.findByStyleIdAndMediaType(style.getId(), "IMAGE");
        for (ProdImageTask t : tasks) {
            if (!"SUCCESS".equals(t.getStatus())) {
                continue;
            }
            String url = t.getImageUrl();
            if (t.getCroppedUrls() != null && t.getCroppedUrls().get("800x800") != null) {
                url = String.valueOf(t.getCroppedUrls().get("800x800"));
            }
            if (url != null && !images.contains(url)) {
                images.add(url);
            }
            if (images.size() >= 3) {
                break;
            }
        }
        if (images.isEmpty()) {
            throw new BizException("NO_IMAGES", "该款式没有可用商品图，无法填充上架单");
        }
        listing.setTitle(content.getTitle());
        listing.setAttributes(content.getAttributes());
        if (listing.getPrice() == null) {
            listing.setPrice(style.getSalePrice());
        }
        listing.setImages(images);
        listing.setStatus("FILLED");
        listing.setFilledAt(LocalDateTime.now());
        listingRepo.save(listing);
        audit.log(task.getId(), "WRITE", "上架单填充完成：图 " + images.size() + " 张、标题、平台属性、售价 ¥" + listing.getPrice() + " 已就位",
                Kv.of("listingId", listingId, "title", listing.getTitle(), "price", listing.getPrice(), "imageCount", images.size()));
        eventService.publish("LISTING.FILLED", EventSources.CHAIN, "LISTING.FILLED:" + listingId,
                listing.getShopId(), "LISTING", String.valueOf(listingId), Kv.of("listingId", listingId));
        return TaskOutcome.success(Kv.of("listingId", listingId, "title", listing.getTitle(), "price", listing.getPrice(), "imageCount", images.size()));
    }
}
