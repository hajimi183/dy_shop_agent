package com.aishop.product.service;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.repo.MpShopRepository;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdListingOrder;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdListingOrderRepository;
import com.aishop.product.repo.ProdStyleRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;

@Service
@RequiredArgsConstructor
public class ListingService {
    private final MpShopRepository shopRepo;
    private final ProdStyleRepository styleRepo;
    private final ProdListingOrderRepository listingRepo;
    private final EventService eventService;
    private static final AtomicInteger SEQ = new AtomicInteger(0);
    private static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyyMMddHHmmss");

    public ProdListingOrder create(Long shopId, Long styleId, BigDecimal price, String createdBy) {
        MpShop shop = shopRepo.findById(shopId).orElseThrow(() -> new BizException("店铺不存在：" + shopId));
        ProdStyle style = styleRepo.findById(styleId).orElseThrow(() -> new BizException("款式不存在：" + styleId));
        if (!Boolean.TRUE.equals(shop.getEnabled())) {
            throw new BizException("店铺已停用：" + shop.getName());
        }
        if (!"CONTENT_READY".equals(style.getStatus()) && !"ON_SALE".equals(style.getStatus())) {
            throw new BizException("该款式尚未完成出图与标题属性，暂不能建上架单（当前状态：" + style.getStatus() + "）");
        }
        ProdListingOrder listing = new ProdListingOrder();
        listing.setListingNo("L" + LocalDateTime.now().format(TS) + "-" + String.format("%03d", SEQ.incrementAndGet() % 1000));
        listing.setShopId(shop.getId());
        listing.setShopName(shop.getName());
        listing.setStyleId(style.getId());
        listing.setStyleName(style.getName());
        listing.setCategory(style.getCategory());
        listing.setPrice(price == null ? style.getSalePrice() : price);
        listing.setStatus("DRAFT");
        listing.setCreatedBy(createdBy == null ? "HUMAN" : createdBy);
        listing.setCreatedAt(LocalDateTime.now());
        listingRepo.save(listing);
        eventService.publish("LISTING.CREATED", EventSources.HUMAN, "LISTING.FILL:" + listing.getId(),
                shop.getId(), "LISTING", String.valueOf(listing.getId()), Kv.of("listingId", listing.getId()));
        return listing;
    }

    public ProdListingOrder requestOnSale(Long listingId, String operator) {
        ProdListingOrder listing = listingRepo.findById(listingId).orElseThrow(() -> new BizException("上架单不存在：" + listingId));
        if (!"READY_ON_SALE".equals(listing.getStatus())) {
            throw new BizException("只有合价通过（READY_ON_SALE）的商品可以开售，当前状态：" + listing.getStatus());
        }
        eventService.publish("LISTING.ON_SALE_REQUESTED", EventSources.HUMAN,
                "LISTING.ON_SALE:" + listingId + ":" + UUID.randomUUID(),
                listing.getShopId(), "LISTING", String.valueOf(listingId),
                Kv.of("listingId", listingId, "operator", operator == null ? "人工" : operator));
        return listing;
    }
}
