package com.aishop.product.service;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.repo.MpShopRepository;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdContentOrder;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdContentOrderRepository;
import com.aishop.product.repo.ProdStyleRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.concurrent.atomic.AtomicInteger;

@Service
@RequiredArgsConstructor
public class ContentService {
    private final MpShopRepository shopRepo;
    private final ProdStyleRepository styleRepo;
    private final ProdContentOrderRepository contentRepo;
    private final EventService eventService;
    private static final AtomicInteger SEQ = new AtomicInteger(0);
    private static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyyMMddHHmmss");

    public ProdContentOrder create(Long shopId, Long styleId, String contentType, String brief, String createdBy) {
        MpShop shop = shopRepo.findById(shopId).orElseThrow(() -> new BizException("店铺不存在：" + shopId));
        ProdStyle style = styleRepo.findById(styleId).orElseThrow(() -> new BizException("款式不存在：" + styleId));
        ProdContentOrder content = new ProdContentOrder();
        content.setContentNo("C" + LocalDateTime.now().format(TS) + "-" + String.format("%03d", SEQ.incrementAndGet() % 1000));
        content.setShopId(shop.getId());
        content.setShopName(shop.getName());
        content.setStyleId(style.getId());
        content.setStyleName(style.getName());
        content.setContentType(contentType == null ? "SEEDING" : contentType);
        content.setBrief(brief == null || brief.isBlank() ? "结合款式卖点输出种草内容" : brief);
        content.setStatus("DRAFT");
        content.setCreatedBy(createdBy == null ? "HUMAN" : createdBy);
        content.setCreatedAt(LocalDateTime.now());
        contentRepo.save(content);
        eventService.publish("CONTENT.CREATED", EventSources.HUMAN, "CONTENT.PUBLISH:" + content.getId(),
                shop.getId(), "CONTENT", String.valueOf(content.getId()), Kv.of("contentId", content.getId()));
        return content;
    }
}
