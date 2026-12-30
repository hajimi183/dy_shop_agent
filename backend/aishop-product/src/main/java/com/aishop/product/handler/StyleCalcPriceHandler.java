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
import com.aishop.platform.service.MemoryService;
import com.aishop.product.entity.ProdPricingRule;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdPricingRuleRepository;
import com.aishop.product.repo.ProdStyleRepository;
import com.aishop.product.service.PricingService;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/** 流程1：按品类定价规则计算售价；新品类没有规则时转老板拍板，拍板结果沉淀为共享记忆 */
@Component
@RequiredArgsConstructor
public class StyleCalcPriceHandler implements TaskHandler, EventTaskBinding {
    private final ProdStyleRepository styleRepo;
    private final ProdPricingRuleRepository pricingRuleRepo;
    private final PricingService pricingService;
    private final MemoryService memoryService;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "STYLE_CALC_PRICE";
    }

    @Override
    public String description() {
        return "按品类定价规则计算售价，新品类无规则时转老板确定规则并沉淀记忆";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("STYLE.COST_FILLED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long styleId = TaskDecisions.longVal(event.getPayload(), "styleId", 0L);
        String styleName = TaskDecisions.str(event.getPayload(), "styleName");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("计算售价：" + (styleName == null ? "#" + styleId : styleName))
                .bizType("STYLE")
                .bizId(String.valueOf(styleId))
                .payload(Kv.of("styleId", styleId, "styleName", styleName))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long styleId = TaskDecisions.longVal(task.getPayload(), "styleId", 0L);
        ProdStyle style = styleRepo.findById(styleId).orElseThrow(() -> new BizException("STYLE_NOT_FOUND", "款式不存在：" + styleId));
        Map<String, Object> decision = TaskDecisions.get(task);
        ProdPricingRule rule = pricingRuleRepo.findByCategory(style.getCategory()).orElse(null);

        if (rule == null) {
            if (decision == null) {
                HumanRequest hr = HumanRequest.builder()
                        .title("新品类定价规则待确认：" + style.getCategoryName() + "（" + style.getCategory() + "）")
                        .description("款式「" + style.getName() + "」成本价 ¥" + style.getCostPrice()
                                + "，属于尚未配置定价规则的新品类。请拍板该品类定价规则，拍板结果会写进共享记忆，后续同品类新款自动套用。")
                        .assigneeRole(Roles.BOSS)
                        .cardType("OPTIONS")
                        .context(Kv.of(
                                "styleId", styleId,
                                "styleNo", style.getStyleNo(),
                                "styleName", style.getName(),
                                "category", style.getCategory(),
                                "categoryName", style.getCategoryName(),
                                "costPrice", style.getCostPrice()))
                        .options(List.of(
                                Kv.of("key", "accept_standard",
                                        "label", "按建议规则：成本 × 2.5 + 10，底线价 ¥39",
                                        "desc", "适用于大众日常款",
                                        "params", Kv.of("markupRate", 2.5, "fixedAdd", 10, "minPrice", 39)),
                                Kv.of("key", "accept_premium",
                                        "label", "偏高定价：成本 × 3.0 + 15，底线价 ¥59",
                                        "desc", "适用于设计感/品质款",
                                        "params", Kv.of("markupRate", 3.0, "fixedAdd", 15, "minPrice", 59))))
                        .build();
                return TaskOutcome.waitingHuman(hr);
            }
            BigDecimal rate = TaskDecisions.decimal(decision, "markupRate", BigDecimal.valueOf(2.5));
            BigDecimal add = TaskDecisions.decimal(decision, "fixedAdd", BigDecimal.TEN);
            BigDecimal min = TaskDecisions.decimal(decision, "minPrice", BigDecimal.valueOf(39));
            rule = new ProdPricingRule();
            rule.setCategory(style.getCategory());
            rule.setCategoryName(style.getCategoryName());
            rule.setMarkupRate(rate);
            rule.setFixedAdd(add);
            rule.setMinPrice(min);
            rule.setEnabled(true);
            rule.setCreatedBy("HUMAN");
            rule.setNote("由人工在转人工卡片拍板确定");
            rule.setCreatedAt(LocalDateTime.now());
            pricingRuleRepo.save(rule);

            Long humanTaskId = TaskDecisions.longNullable(task.getPayload(), "_humanTaskId");
            String content = "品类[" + style.getCategoryName() + "/" + style.getCategory() + "]定价规则：售价 = 成本 × "
                    + rate.stripTrailingZeros().toPlainString() + " + " + add.stripTrailingZeros().toPlainString()
                    + "，底线价 ¥" + min.stripTrailingZeros().toPlainString() + "（人工拍板沉淀，后续同品类新款自动复用）";
            memoryService.save("DECISION", "pricing.rule." + style.getCategory(), content, humanTaskId);
            audit.log(task.getId(), "MEMORY_SAVED", "人工拍板已沉淀到共享记忆：" + content,
                    Kv.of("memoryKey", "pricing.rule." + style.getCategory()));
        }

        BigDecimal salePrice = pricingService.computeSalePrice(style.getCostPrice(), rule);
        style.setSalePrice(salePrice);
        style.setStatus("READY");
        style.setPriceCalculatedAt(LocalDateTime.now());
        styleRepo.save(style);
        audit.log(task.getId(), "WRITE",
                "按品类[" + style.getCategoryName() + "]规则计算售价：成本 ¥" + style.getCostPrice() + " -> 售价 ¥" + salePrice + "，款式就绪",
                Kv.of("styleId", styleId, "costPrice", style.getCostPrice(), "salePrice", salePrice, "status", "READY"));
        eventService.publish("STYLE.READY", EventSources.CHAIN, "STYLE.READY:" + styleId,
                null, "STYLE", String.valueOf(styleId), Kv.of("styleId", styleId, "styleName", style.getName()));
        return TaskOutcome.success(Kv.of("styleId", styleId, "salePrice", salePrice, "status", "READY"));
    }
}
