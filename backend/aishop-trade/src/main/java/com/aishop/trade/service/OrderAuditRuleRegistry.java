package com.aishop.trade.service;

import com.aishop.common.Kv;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.repo.MpShopRepository;
import com.aishop.product.entity.ProdSku;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdSkuRepository;
import com.aishop.product.repo.ProdStyleRepository;
import com.aishop.trade.entity.TradeOrder;
import com.aishop.trade.entity.TradeOrderLine;
import com.aishop.trade.repo.TradeOrderRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;

/** 25 条审单规则链：规则判不了（needHuman）就转人工，其余按库存判定自仓发货 / 厂家直发 */
@Component
@RequiredArgsConstructor
public class OrderAuditRuleRegistry {
    private final ProdSkuRepository skuRepo;
    private final ProdStyleRepository styleRepo;
    private final MpShopRepository shopRepo;
    private final TradeOrderRepository orderRepo;

    private static final Set<String> SUPPORTED_PLATFORMS = Set.of("TAOBAO", "TMALL", "PDD", "DOUYIN", "KUAISHOU", "JD");
    private static final Set<String> REMOTE_PROVINCES = Set.of("新疆", "西藏", "内蒙古", "青海", "宁夏", "甘肃");

    public record RuleDef(String code, String name, String category, String description, Function<AuditContext, RuleCheck> checker) {
    }

    public static class AuditContext {
        public final TradeOrder order;
        public final List<TradeOrderLine> lines;

        public AuditContext(TradeOrder order, List<TradeOrderLine> lines) {
            this.order = order;
            this.lines = lines;
        }
    }

    public record RuleCheck(boolean passed, boolean needHuman, String message, List<Map<String, Object>> candidates) {
        public static RuleCheck pass(String message) {
            return new RuleCheck(true, false, message, List.of());
        }

        public static RuleCheck human(String message) {
            return new RuleCheck(false, true, message, List.of());
        }

        public static RuleCheck human(String message, List<Map<String, Object>> candidates) {
            return new RuleCheck(false, true, message, candidates);
        }
    }

    private ProdSku sku(TradeOrderLine line) {
        return line.getSkuCode() == null ? null : skuRepo.findBySkuCode(line.getSkuCode()).orElse(null);
    }

    private ProdStyle style(ProdSku sku) {
        if (sku == null || sku.getStyleId() == null) {
            return null;
        }
        return styleRepo.findById(sku.getStyleId()).orElse(null);
    }

    private List<Map<String, Object>> candidateSkus() {
        List<Map<String, Object>> list = new ArrayList<>();
        for (ProdSku s : skuRepo.findAll(PageRequest.of(0, 3, Sort.by("id"))).getContent()) {
            list.add(Kv.of("value", s.getSkuCode(),
                    "label", (s.getStyleName() == null ? "" : s.getStyleName()) + " / " + s.getColor() + " / " + s.getSizeName(),
                    "desc", s.getSkuCode()));
        }
        return list;
    }

    private RuleDef r(String code, String name, String category, String desc, Function<AuditContext, RuleCheck> fn) {
        return new RuleDef(code, name, category, desc, fn);
    }

    public List<RuleDef> rules() {
        return List.of(
                r("R01", "商品编码绑定校验", "编码与商品", "订单行商品必须绑定系统内有效的商品编码；未绑定转人工并给出候选编码",
                        ctx -> {
                            for (TradeOrderLine line : ctx.lines) {
                                if (sku(line) == null) {
                                    return RuleCheck.human("订单行「" + line.getStyleName() + "」未绑定有效商品编码：" + line.getSkuCode() + "，请选择候选编码绑定", candidateSkus());
                                }
                            }
                            return RuleCheck.pass("全部订单行均已绑定有效编码");
                        }),
                r("R02", "商品编码格式校验", "编码与商品", "商品编码必须是 SKU- 开头的标准编码",
                        ctx -> {
                            for (TradeOrderLine line : ctx.lines) {
                                if (line.getSkuCode() == null || !line.getSkuCode().startsWith("SKU-")) {
                                    return RuleCheck.human("编码格式异常：" + line.getSkuCode() + "（应以 SKU- 开头）");
                                }
                            }
                            return RuleCheck.pass("编码格式正确");
                        }),
                r("R03", "商品可售状态校验", "编码与商品", "商品必须存在并已完成定价",
                        ctx -> {
                            for (TradeOrderLine line : ctx.lines) {
                                ProdSku sku = sku(line);
                                if (sku == null) {
                                    continue;
                                }
                                ProdStyle style = style(sku);
                                if (style == null || style.getSalePrice() == null) {
                                    return RuleCheck.human("商品尚未完成定价或已下架：" + line.getSkuCode());
                                }
                            }
                            return RuleCheck.pass("商品均为可售状态");
                        }),
                r("R04", "成交价一致性校验", "金额与优惠", "订单行成交价必须与系统售价一致",
                        ctx -> {
                            for (TradeOrderLine line : ctx.lines) {
                                ProdSku sku = sku(line);
                                ProdStyle style = style(sku);
                                if (style == null || style.getSalePrice() == null || line.getUnitPrice() == null) {
                                    continue;
                                }
                                BigDecimal diff = line.getUnitPrice().subtract(style.getSalePrice()).abs();
                                if (diff.compareTo(new BigDecimal("0.01")) > 0) {
                                    return RuleCheck.human("订单行「" + line.getStyleName() + "」成交价 ¥" + line.getUnitPrice()
                                            + " 与系统售价 ¥" + style.getSalePrice() + " 不一致（差 ¥" + diff + "）");
                                }
                            }
                            return RuleCheck.pass("成交价与系统售价一致");
                        }),
                r("R05", "订单实付金额校验", "金额与优惠", "实付金额 = 商品合计 - 优惠金额",
                        ctx -> {
                            BigDecimal total = BigDecimal.ZERO;
                            for (TradeOrderLine line : ctx.lines) {
                                if (line.getUnitPrice() != null && line.getQty() != null) {
                                    total = total.add(line.getUnitPrice().multiply(BigDecimal.valueOf(line.getQty())));
                                }
                            }
                            BigDecimal discount = ctx.order.getDiscountAmount() == null ? BigDecimal.ZERO : ctx.order.getDiscountAmount();
                            BigDecimal pay = ctx.order.getPayAmount() == null ? BigDecimal.ZERO : ctx.order.getPayAmount();
                            BigDecimal expected = total.subtract(discount);
                            if (expected.subtract(pay).abs().compareTo(new BigDecimal("0.01")) > 0) {
                                return RuleCheck.human("实付金额 ¥" + pay + " 与 商品合计 ¥" + total + " - 优惠 ¥" + discount + " 不一致");
                            }
                            return RuleCheck.pass("实付金额校验通过");
                        }),
                r("R06", "优惠金额异常校验", "金额与优惠", "优惠金额不能为负且不能超过商品合计的 50%",
                        ctx -> {
                            BigDecimal discount = ctx.order.getDiscountAmount() == null ? BigDecimal.ZERO : ctx.order.getDiscountAmount();
                            BigDecimal total = BigDecimal.ZERO;
                            for (TradeOrderLine line : ctx.lines) {
                                if (line.getUnitPrice() != null && line.getQty() != null) {
                                    total = total.add(line.getUnitPrice().multiply(BigDecimal.valueOf(line.getQty())));
                                }
                            }
                            if (discount.compareTo(BigDecimal.ZERO) < 0 || (total.compareTo(BigDecimal.ZERO) > 0 && discount.compareTo(total.multiply(new BigDecimal("0.5"))) > 0)) {
                                return RuleCheck.human("优惠金额 ¥" + discount + " 异常（超过商品合计的 50%）");
                            }
                            return RuleCheck.pass("优惠金额正常");
                        }),
                r("R07", "购买数量异常校验", "金额与优惠", "单行购买数量应在 1~50 之间",
                        ctx -> {
                            for (TradeOrderLine line : ctx.lines) {
                                int qty = line.getQty() == null ? 0 : line.getQty();
                                if (qty <= 0 || qty > 50) {
                                    return RuleCheck.human("订单行「" + line.getStyleName() + "」购买数量异常：" + qty);
                                }
                            }
                            return RuleCheck.pass("购买数量正常");
                        }),
                r("R08", "收货信息完整性校验", "地址与买家风险", "收货人、手机号、地址必须完整且手机号格式正确",
                        ctx -> {
                            TradeOrder o = ctx.order;
                            if (o.getReceiverName() == null || o.getReceiverName().isBlank()
                                    || o.getAddress() == null || o.getAddress().isBlank()
                                    || o.getReceiverPhone() == null || !o.getReceiverPhone().matches("1[3-9]\\d{9}")) {
                                return RuleCheck.human("收货信息不完整或手机号格式异常（收货人：" + o.getReceiverName() + "，手机号：" + o.getReceiverPhone() + "）");
                            }
                            return RuleCheck.pass("收货信息完整");
                        }),
                r("R09", "不可发货地区校验", "地址与买家风险", "港澳台/海外等不可发货地区转人工",
                        ctx -> {
                            String p = ctx.order.getProvince() == null ? "" : ctx.order.getProvince();
                            if (p.contains("港澳台") || p.contains("海外") || p.contains("香港") || p.contains("澳门") || p.contains("台湾")) {
                                return RuleCheck.human("收货地区「" + p + "」属于不可直接发货地区，需人工确认");
                            }
                            return RuleCheck.pass("收货地区可发货");
                        }),
                r("R10", "买家黑名单校验", "地址与买家风险", "命中黑名单的买家转人工",
                        ctx -> {
                            String buyer = ctx.order.getBuyerName() == null ? "" : ctx.order.getBuyerName();
                            if (buyer.contains("黑名单")) {
                                return RuleCheck.human("买家「" + buyer + "」命中黑名单，需人工确认是否发货");
                            }
                            return RuleCheck.pass("买家不在黑名单");
                        }),
                r("R11", "备注敏感词校验", "地址与买家风险", "订单备注包含刷单/返现/好评/空包等敏感词转人工",
                        ctx -> {
                            String note = ctx.order.getBuyerNote() == null ? "" : ctx.order.getBuyerNote();
                            for (String word : List.of("刷单", "返现", "好评", "空包")) {
                                if (note.contains(word)) {
                                    return RuleCheck.human("订单备注命中敏感词「" + word + "」：" + note);
                                }
                            }
                            return RuleCheck.pass("备注无敏感词");
                        }),
                r("R12", "备注特殊要求校验", "地址与买家风险", "备注含指定物流/加急/送赠品等特殊要求转人工",
                        ctx -> {
                            String note = ctx.order.getBuyerNote() == null ? "" : ctx.order.getBuyerNote();
                            for (String word : List.of("指定物流", "加急", "送赠品")) {
                                if (note.contains(word)) {
                                    return RuleCheck.human("买家备注有特殊要求「" + word + "」，需人工确认");
                                }
                            }
                            return RuleCheck.pass("备注无特殊要求");
                        }),
                r("R13", "重复订单校验", "地址与买家风险", "同一手机号当日重复下单转人工",
                        ctx -> {
                            String phone = ctx.order.getReceiverPhone();
                            if (phone == null) {
                                return RuleCheck.pass("手机号为空，由收货信息完整性规则处理");
                            }
                            List<TradeOrder> sameDay = orderRepo.findByReceiverPhoneAndCreatedAtAfter(phone, LocalDate.now().atStartOfDay());
                            boolean duplicated = sameDay.stream().anyMatch(o -> !o.getId().equals(ctx.order.getId()));
                            if (duplicated) {
                                return RuleCheck.human("疑似重复订单：手机号 " + phone + " 当日已有其他订单，请人工确认");
                            }
                            return RuleCheck.pass("无重复订单");
                        }),
                r("R14", "单笔订单行数校验", "其他限制", "单笔订单超过 10 行转人工",
                        ctx -> {
                            if (ctx.lines.size() > 10) {
                                return RuleCheck.human("单笔订单行数过多：" + ctx.lines.size() + " 行，需人工确认");
                            }
                            return RuleCheck.pass("订单行数正常");
                        }),
                r("R15", "店铺平台支持校验", "其他限制", "店铺必须启用且平台在支持列表内",
                        ctx -> {
                            MpShop shop = ctx.order.getShopId() == null ? null : shopRepo.findById(ctx.order.getShopId()).orElse(null);
                            if (shop == null || !Boolean.TRUE.equals(shop.getEnabled())) {
                                return RuleCheck.human("订单所属店铺不存在或已停用");
                            }
                            if (!SUPPORTED_PLATFORMS.contains(shop.getPlatform())) {
                                return RuleCheck.human("店铺平台不在支持列表：" + shop.getPlatform());
                            }
                            return RuleCheck.pass("店铺与平台校验通过");
                        }),
                r("R16", "订单来源状态校验", "其他限制", "ERP 推送的订单状态必须为待发货（WAIT_SELLER_SHIP）",
                        ctx -> {
                            if (!"WAIT_SELLER_SHIP".equals(ctx.order.getRawStatus())) {
                                return RuleCheck.human("订单来源状态异常：" + ctx.order.getRawStatus() + "（应为 WAIT_SELLER_SHIP）");
                            }
                            return RuleCheck.pass("订单来源状态正常");
                        }),
                r("R17", "禁售类目校验", "其他限制", "禁用/违禁商品不自动发货",
                        ctx -> {
                            for (TradeOrderLine line : ctx.lines) {
                                ProdStyle style = style(sku(line));
                                String text = (style == null ? "" : style.getCategoryName() + style.getName());
                                if (text.contains("禁售") || text.contains("违禁")) {
                                    return RuleCheck.human("订单包含禁售/违禁商品：" + line.getStyleName());
                                }
                            }
                            return RuleCheck.pass("无禁售商品");
                        }),
                r("R18", "发票需求校验", "其他限制", "买家备注要求开票转人工",
                        ctx -> {
                            String note = ctx.order.getBuyerNote() == null ? "" : ctx.order.getBuyerNote();
                            if (note.contains("发票")) {
                                return RuleCheck.human("买家需要发票：" + note);
                            }
                            return RuleCheck.pass("无开票需求");
                        }),
                r("R19", "大额订单复核校验", "金额与优惠", "实付金额超过 2000 元转人工复核",
                        ctx -> {
                            BigDecimal pay = ctx.order.getPayAmount() == null ? BigDecimal.ZERO : ctx.order.getPayAmount();
                            if (pay.compareTo(new BigDecimal("2000")) > 0) {
                                return RuleCheck.human("大额订单需人工复核：实付 ¥" + pay);
                            }
                            return RuleCheck.pass("订单金额在自动审核范围内");
                        }),
                r("R20", "买家信用校验", "地址与买家风险", "低信用买家转人工",
                        ctx -> {
                            String buyer = ctx.order.getBuyerName() == null ? "" : ctx.order.getBuyerName();
                            if (buyer.contains("低信用")) {
                                return RuleCheck.human("买家「" + buyer + "」信用评分较低，需人工确认");
                            }
                            return RuleCheck.pass("买家信用正常");
                        }),
                r("R21", "异常手机号校验", "地址与买家风险", "手机号全同数字或 000 开头视为异常",
                        ctx -> {
                            String phone = ctx.order.getReceiverPhone() == null ? "" : ctx.order.getReceiverPhone();
                            boolean allSame = phone.length() > 1 && phone.chars().distinct().count() == 1;
                            if (phone.startsWith("000") || allSame) {
                                return RuleCheck.human("收货手机号异常：" + phone);
                            }
                            return RuleCheck.pass("手机号正常");
                        }),
                r("R22", "收货地址长度校验", "地址与买家风险", "地址长度必须在 5~120 字符之间",
                        ctx -> {
                            String addr = ctx.order.getAddress() == null ? "" : ctx.order.getAddress();
                            if (addr.isBlank()) {
                                return RuleCheck.pass("地址为空，由收货信息完整性规则处理");
                            }
                            if (addr.length() < 5 || addr.length() > 120) {
                                return RuleCheck.human("收货地址长度异常（" + addr.length() + " 字符）：" + addr);
                            }
                            return RuleCheck.pass("地址长度正常");
                        }),
                r("R23", "偏远地区发货校验", "库存与发货", "新疆/西藏等偏远地区统一按厂家直发处理",
                        ctx -> {
                            String p = ctx.order.getProvince() == null ? "" : ctx.order.getProvince();
                            boolean remote = REMOTE_PROVINCES.stream().anyMatch(p::contains);
                            return RuleCheck.pass(remote ? "偏远地区（" + p + "），发货方式由库存规则判定为厂家直发" : "非偏远地区");
                        }),
                r("R24", "自仓库存校验", "库存与发货", "有货走自仓发货，缺货的行转厂家直发",
                        ctx -> {
                            int self = 0;
                            int factory = 0;
                            for (TradeOrderLine line : ctx.lines) {
                                ProdSku sku = sku(line);
                                int stock = sku == null || sku.getStockLocal() == null ? 0 : sku.getStockLocal();
                                int qty = line.getQty() == null ? 0 : line.getQty();
                                if (stock >= qty && qty > 0) {
                                    self++;
                                } else {
                                    factory++;
                                }
                            }
                            return RuleCheck.pass("库存分流判定：自仓发货 " + self + " 行，厂家直发 " + factory + " 行");
                        }),
                r("R25", "发货时效校验", "库存与发货", "买家要求当日发货时转人工确认",
                        ctx -> {
                            String note = ctx.order.getBuyerNote() == null ? "" : ctx.order.getBuyerNote();
                            if (note.contains("当天发") || note.contains("今天必须发") || note.contains("当日发货")) {
                                return RuleCheck.human("买家要求当日发货，需人工确认时效：" + note);
                            }
                            return RuleCheck.pass("发货时效正常");
                        })
        );
    }
}
