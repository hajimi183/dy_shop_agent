package com.aishop.product.handler;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.constant.Roles;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdListingOrder;
import com.aishop.product.entity.ProdPricingRule;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdListingOrderRepository;
import com.aishop.product.repo.ProdPricingRuleRepository;
import com.aishop.product.repo.ProdStyleRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/** 流程4：开售前的合价校验，售价低于底线不能开售；拦截时转人工决定 */
@Component
@RequiredArgsConstructor
public class ListingPriceCheckHandler implements TaskHandler, EventTaskBinding {
    private final ProdListingOrderRepository listingRepo;
    private final ProdStyleRepository styleRepo;
    private final ProdPricingRuleRepository pricingRuleRepo;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "LISTING_PRICE_CHECK";
    }

    @Override
    public String description() {
        return "合价校验：售价低于品类底线价时拦截开售并转人工决定";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("LISTING.IN_WAREHOUSE");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long listingId = TaskDecisions.longVal(event.getPayload(), "listingId", 0L);
        return TaskRequest.builder()
                .taskType(taskType())
                .title("合价校验：#" + listingId)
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
        ProdStyle style = styleRepo.findById(listing.getStyleId()).orElseThrow(() -> new BizException("STYLE_NOT_FOUND", "款式不存在：" + listing.getStyleId()));
        ProdPricingRule rule = pricingRuleRepo.findByCategory(style.getCategory()).orElse(null);
        BigDecimal floor = (rule != null && rule.getMinPrice() != null) ? rule.getMinPrice() : BigDecimal.ZERO;
        BigDecimal price = listing.getPrice() == null ? BigDecimal.ZERO : listing.getPrice();
        Map<String, Object> decision = TaskDecisions.get(task);

        if (price.compareTo(floor) < 0) {
            if (decision == null) {
                HumanRequest hr = HumanRequest.builder()
                        .title("合价未通过，需人工决定：" + listing.getListingNo())
                        .description("上架单「" + listing.getStyleName() + "」售价 ¥" + price + " 低于品类底线价 ¥" + floor + "，开售前已被拦截。请决定按底线价开售或退回草稿。")
                        .assigneeRole(Roles.OPERATOR)
                        .cardType("OPTIONS")
                        .context(Kv.of(
                                "listingId", listingId,
                                "listingNo", listing.getListingNo(),
                                "shopName", listing.getShopName(),
                                "styleName", listing.getStyleName(),
                                "price", price,
                                "floorPrice", floor))
                        .options(List.of(
                                Kv.of("key", "raise_to_floor", "label", "按底线价 ¥" + floor + " 开售", "desc", "系统自动把售价调整为底线价后继续"),
                                Kv.of("key", "return_draft", "label", "退回草稿，重新定价", "desc", "终止本次上架流程")))
                        .build();
                return TaskOutcome.waitingHuman(hr);
            }
            String action = TaskDecisions.str(decision, "action");
            if ("raise_to_floor".equals(action)) {
                BigDecimal original = price;
                listing.setPrice(floor);
                price = floor;
                audit.log(task.getId(), "HUMAN_APPLY", "按人工决定调整售价：¥" + original + " → 底线价 ¥" + floor,
                        Kv.of("listingId", listingId, "floorPrice", floor));
            } else {
                listing.setStatus("RETURNED");
                listing.setPriceCheck(Kv.of("passed", false, "action", "return_draft", "price", price, "floorPrice", floor));
                listing.setPriceCheckedAt(LocalDateTime.now());
                listingRepo.save(listing);
                audit.log(task.getId(), "PRICE_BLOCKED", "合价未通过，按人工决定退回草稿，不开售",
                        Kv.of("listingId", listingId, "price", price, "floorPrice", floor));
                return TaskOutcome.success(Kv.of("listingId", listingId, "passed", false, "action", "return_draft"));
            }
        }

        listing.setPrice(price);
        listing.setStatus("READY_ON_SALE");
        listing.setPriceCheck(Kv.of("passed", true, "price", price, "floorPrice", floor));
        listing.setPriceCheckedAt(LocalDateTime.now());
        listingRepo.save(listing);
        audit.log(task.getId(), "PRICE_CHECK", "合价通过：售价 ¥" + price + " ≥ 底线价 ¥" + floor + "，允许开售",
                Kv.of("listingId", listingId, "price", price, "floorPrice", floor));
        eventService.publish("LISTING.PRICE_PASSED", EventSources.CHAIN, "LISTING.PRICE_PASSED:" + listingId,
                listing.getShopId(), "LISTING", String.valueOf(listingId), Kv.of("listingId", listingId));
        return TaskOutcome.success(Kv.of("listingId", listingId, "passed", true, "price", price, "floorPrice", floor));
    }
}
