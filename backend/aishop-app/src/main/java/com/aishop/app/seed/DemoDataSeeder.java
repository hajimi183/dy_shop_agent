package com.aishop.app.seed;

import com.aishop.common.Kv;
import com.aishop.platform.entity.MpShop;
import com.aishop.platform.repo.MpShopRepository;
import com.aishop.product.entity.*;
import com.aishop.product.repo.*;
import com.aishop.product.service.PricingService;
import com.aishop.product.service.TitleAttributeService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.stream.Collectors;

/** 演示数据初始化：店铺、厂家、定价规则、模特底图、词库、属性映射、7800 编码、历史出图/上架/任务统计 */
@Slf4j
@Component
@RequiredArgsConstructor
public class DemoDataSeeder implements ApplicationRunner {
    private final MpShopRepository shopRepo;
    private final ProdFactoryRepository factoryRepo;
    private final ProdPricingRuleRepository pricingRuleRepo;
    private final ProdModelImageRepository modelImageRepo;
    private final ProdTitleLexiconRepository lexiconRepo;
    private final ProdAttrMappingRepository attrMappingRepo;
    private final ProdStyleRepository styleRepo;
    private final ProdOutfitRepository outfitRepo;
    private final ProdImageTaskRepository imageTaskRepo;
    private final ProdPlatformContentRepository contentRepo;
    private final PricingService pricingService;
    private final TitleAttributeService titleAttributeService;
    private final JdbcTemplate jdbc;
    private final AtomicBoolean running = new AtomicBoolean(false);

    private static final List<String> COLORS = List.of("米白", "黑色", "卡其", "雾霾蓝", "焦糖", "浅灰", "豆绿");
    private static final List<String> TAGS = List.of("法式", "通勤", "休闲", "甜酷", "复古", "简约");
    private static final List<String> SEASONS = List.of("春季", "夏季", "秋季", "冬季");
    private static final List<String> SIZES = List.of("S", "M", "L", "XL", "XXL", "均码");
    private static final List<String> BASE_CATS = List.of("TOP", "BOTTOM", "DRESS", "OUTER", "SET");
    private static final List<String> PLATFORMS = List.of("TAOBAO", "PDD", "DOUYIN", "KUAISHOU");
    private static final Map<String, String> CAT_CN = Map.of(
            "TOP", "上装", "BOTTOM", "下装", "DRESS", "连衣裙", "OUTER", "外套", "SET", "套装",
            "ACC", "配饰", "SHOES", "鞋履", "HAT", "帽饰");
    private static final List<String> TABLES = List.of(
            "mp_task_log", "mp_human_task", "mp_task", "mp_event", "mp_memory", "mp_shop",
            "mock_platform_item", "mock_ext_stock", "mock_state",
            "trade_order_line", "trade_order", "trade_purchase_order", "trade_return_apply",
            "trade_daily_metric", "trade_report_batch",
            "prod_content_order", "prod_listing_order", "prod_platform_content", "prod_image_task",
            "prod_outfit", "prod_sku", "prod_pricing_rule", "prod_model_image", "prod_title_lexicon",
            "prod_attr_mapping", "prod_style", "prod_factory");

    @Override
    public void run(ApplicationArguments args) {
        try {
            if (shopRepo.count() == 0) {
                doSeed();
            } else {
                log.info("检测到已有演示数据（店铺 {} 个），跳过初始化", shopRepo.count());
            }
        } catch (Exception e) {
            log.error("演示数据初始化失败", e);
        }
    }

    public void reseed() {
        if (!running.compareAndSet(false, true)) {
            log.warn("演示数据正在初始化中，忽略本次重置请求");
            return;
        }
        try {
            for (String table : TABLES) {
                jdbc.execute("TRUNCATE TABLE " + table);
            }
            log.info("已清空演示数据，开始重新初始化...");
            seed();
        } finally {
            running.set(false);
        }
    }

    private synchronized void doSeed() {
        if (!running.compareAndSet(false, true)) {
            return;
        }
        try {
            seed();
        } finally {
            running.set(false);
        }
    }

    private void seed() {
        long start = System.currentTimeMillis();
        LocalDateTime now = LocalDateTime.now();

        // 1. 店铺
        List<MpShop> shops = new ArrayList<>();
        Object[][] shopDefs = {
                {"S001", "淘宝旗舰店", "TAOBAO", true},
                {"S002", "天猫品牌店", "TMALL", false},
                {"S003", "拼多多官方店", "PDD", true},
                {"S004", "抖音小店", "DOUYIN", true},
                {"S005", "快手好物店", "KUAISHOU", false},
                {"S006", "京东自营店", "JD", false}};
        for (Object[] d : shopDefs) {
            MpShop s = new MpShop();
            s.setShopCode((String) d[0]);
            s.setName((String) d[1]);
            s.setPlatform((String) d[2]);
            s.setEnabled(true);
            s.setAiWhitelisted((Boolean) d[3]);
            s.setContact("运营-" + d[1]);
            s.setCreatedAt(now.minusDays(120));
            shops.add(shopRepo.save(s));
        }

        // 2. 重点厂家
        List<ProdFactory> factories = new ArrayList<>();
        String[] factoryNames = {"杭州四季青服饰厂", "广州十三行女装厂", "石狮休闲男装厂", "湖州织里时装厂", "义乌配饰工厂"};
        for (int i = 0; i < factoryNames.length; i++) {
            ProdFactory f = new ProdFactory();
            f.setFactoryCode("F00" + (i + 1));
            f.setName(factoryNames[i]);
            f.setSourceUrl("https://mock.factory.local/f00" + (i + 1));
            f.setEnabled(true);
            f.setCreatedAt(now.minusDays(90));
            factories.add(factoryRepo.save(f));
        }

        // 3. 品类定价规则（刻意留 ACC / SHOES / HAT 未配置，用于演示新品类转老板拍板）
        Map<String, ProdPricingRule> ruleMap = new LinkedHashMap<>();
        ruleMap.put("TOP", saveRule("TOP", "上装", "2.5", "10", "39"));
        ruleMap.put("BOTTOM", saveRule("BOTTOM", "下装", "2.4", "12", "49"));
        ruleMap.put("DRESS", saveRule("DRESS", "连衣裙", "2.8", "15", "69"));
        ruleMap.put("OUTER", saveRule("OUTER", "外套", "2.6", "20", "89"));
        ruleMap.put("SET", saveRule("SET", "套装", "2.4", "15", "79"));

        // 4. 模特底图
        List<ProdModelImage> models = new ArrayList<>();
        String[] modelNames = {"小雅", "安娜", "琳琳", "可可", "苏苏", "一一", "米娅", "沐沐"};
        String[] modelTags = {"法式", "通勤", "休闲", "甜酷", "复古", "简约", "法式", "通勤"};
        String[] modelColors = {"米白", "黑色", "卡其", "黑色", "焦糖", "浅灰", "雾霾蓝", "豆绿"};
        String[] modelSeasons = {"春季", "春季", "秋季", "夏季", "秋季", "冬季", "夏季", "春季"};
        for (int i = 0; i < 8; i++) {
            ProdModelImage m = new ProdModelImage();
            m.setCode("M0" + (i + 1));
            m.setName("模特" + modelNames[i]);
            m.setStyleTag(modelTags[i]);
            m.setColor(modelColors[i]);
            m.setSeason(modelSeasons[i]);
            m.setImageUrl("/mock/img/model/M0" + (i + 1));
            m.setEnabled(true);
            models.add(modelImageRepo.save(m));
        }

        // 5. 标题词库
        String[][] lex = {
                {null, "气质百搭", "9", "PREFIX"}, {null, "法式温柔", "8", "PREFIX"}, {null, "时尚新品", "7", "PREFIX"},
                {null, "高级感", "8", "CORE"}, {null, "小个子", "7", "CORE"}, {null, "通勤", "8", "CORE"}, {null, "设计感", "7", "CORE"},
                {"DRESS", "收腰显瘦", "9", "CORE"}, {"OUTER", "挺括有型", "9", "CORE"}, {"BOTTOM", "高腰显腿长", "9", "CORE"},
                {null, "显瘦", "9", "SUFFIX"}, {null, "百搭", "8", "SUFFIX"}, {null, "洋气", "7", "SUFFIX"},
                {null, "减龄", "7", "SUFFIX"}, {null, "舒适透气", "6", "SUFFIX"}};
        for (String[] row : lex) {
            ProdTitleLexicon t = new ProdTitleLexicon();
            t.setCategory(row[0]);
            t.setKeyword(row[1]);
            t.setWeight(Integer.parseInt(row[2]));
            t.setPosition(row[3]);
            t.setEnabled(true);
            lexiconRepo.save(t);
        }

        // 6. 平台属性映射表（颜色叫法、季节、风格翻译）
        Map<String, String> colorAlias = new LinkedHashMap<>();
        colorAlias.put("米白|TAOBAO", "米白色");
        colorAlias.put("米白|PDD", "米白色");
        colorAlias.put("米白|DOUYIN", "奶油白");
        colorAlias.put("米白|KUAISHOU", "米白");
        colorAlias.put("黑色|TAOBAO", "黑色");
        colorAlias.put("黑色|PDD", "黑色");
        colorAlias.put("黑色|DOUYIN", "经典黑");
        colorAlias.put("黑色|KUAISHOU", "黑色");
        colorAlias.put("卡其|TAOBAO", "卡其色");
        colorAlias.put("卡其|PDD", "卡其");
        colorAlias.put("卡其|DOUYIN", "卡其色");
        colorAlias.put("卡其|KUAISHOU", "驼卡其");
        colorAlias.put("雾霾蓝|TAOBAO", "雾霾蓝色");
        colorAlias.put("雾霾蓝|PDD", "蓝灰色");
        colorAlias.put("雾霾蓝|DOUYIN", "灰蓝色");
        colorAlias.put("雾霾蓝|KUAISHOU", "雾霾蓝");
        colorAlias.put("焦糖|TAOBAO", "焦糖色");
        colorAlias.put("焦糖|PDD", "棕色");
        colorAlias.put("焦糖|DOUYIN", "美拉德棕");
        colorAlias.put("焦糖|KUAISHOU", "焦糖");
        colorAlias.put("浅灰|TAOBAO", "浅灰色");
        colorAlias.put("浅灰|PDD", "灰色");
        colorAlias.put("浅灰|DOUYIN", "高级灰");
        colorAlias.put("浅灰|KUAISHOU", "浅灰");
        colorAlias.put("豆绿|TAOBAO", "豆绿色");
        colorAlias.put("豆绿|PDD", "绿色");
        colorAlias.put("豆绿|DOUYIN", "牛油果绿");
        colorAlias.put("豆绿|KUAISHOU", "豆绿");
        for (String platform : PLATFORMS) {
            String colorAttrName = switch (platform) {
                case "TAOBAO" -> "颜色分类";
                case "KUAISHOU" -> "颜色分类";
                default -> "颜色";
            };
            String seasonAttrName = switch (platform) {
                case "PDD", "DOUYIN" -> "季节";
                default -> "适用季节";
            };
            for (String color : COLORS) {
                saveAttr(platform, "color", color, colorAttrName, colorAlias.getOrDefault(color + "|" + platform, color));
            }
            for (String season : SEASONS) {
                saveAttr(platform, "season", season, seasonAttrName, "冬季".equals(season) && !"TAOBAO".equals(platform) ? "冬" : season);
            }
            for (String tag : TAGS) {
                String alias = tag + ("PDD".equals(platform) || "KUAISHOU".equals(platform) ? "" : "风");
                saveAttr(platform, "styleTag", tag, "风格", alias);
            }
        }

        // 7. 活跃款式（2 个待上架 CONTENT_READY，2 个在售 ON_SALE，带 SKU / 出图记录 / 标题属性）
        List<ProdStyle> activeStyles = new ArrayList<>();
        activeStyles.add(createActiveStyle("ACT001", "2026春季法式米白连衣裙", "DRESS", "米白", "法式", "春季",
                new BigDecimal("58"), "CONTENT_READY", factories.get(0).getId(), ruleMap, now));
        activeStyles.add(createActiveStyle("ACT002", "2026春季通勤黑色西装外套", "OUTER", "黑色", "通勤", "春季",
                new BigDecimal("76"), "CONTENT_READY", factories.get(1).getId(), ruleMap, now));
        activeStyles.add(createActiveStyle("ACT003", "2026秋季休闲卡其阔腿裤", "BOTTOM", "卡其", "休闲", "秋季",
                new BigDecimal("42"), "ON_SALE", factories.get(2).getId(), ruleMap, now));
        activeStyles.add(createActiveStyle("ACT004", "2026夏季甜酷黑色短款上衣", "TOP", "黑色", "甜酷", "夏季",
                new BigDecimal("29"), "ON_SALE", factories.get(3).getId(), ruleMap, now));

        for (int i = 0; i < activeStyles.size(); i++) {
            ProdStyle st = activeStyles.get(i);
            // 平台内容
            for (String platform : PLATFORMS) {
                TitleAttributeService.GeneratedContent gc = titleAttributeService.generate(st, platform);
                ProdPlatformContent content = new ProdPlatformContent();
                content.setStyleId(st.getId());
                content.setPlatform(platform);
                content.setTitle(gc.title());
                content.setAttributes(gc.attributes());
                content.setCreatedAt(now.minusHours(3));
                contentRepo.save(content);
            }
            // 搭配方案
            ProdOutfit outfit = new ProdOutfit();
            outfit.setOutfitNo("OF-ACT00" + (i + 1));
            outfit.setStyleId(st.getId());
            outfit.setStyleName(st.getName());
            outfit.setModelImageId(models.get(i).getId());
            outfit.setModelImageUrl(models.get(i).getImageUrl());
            outfit.setMatchScore(82 + i * 2);
            outfit.setMatchDetail("标签+配色规则匹配（演示预置）");
            outfit.setMatchInfo(Kv.of("seasonMatch", true, "tagMatch", true, "colorScore", 25));
            outfit.setStatus("IMAGES_READY");
            outfit.setCreatedAt(now.minusHours(3));
            outfitRepo.save(outfit);
            // 出图记录
            String[] shotTypes = {"MODEL_MAIN", "DETAIL", "SCENE"};
            for (int j = 0; j < 3; j++) {
                long seed = (long) (i + 1) * 10 + j;
                ProdImageTask t = new ProdImageTask();
                t.setStyleId(st.getId());
                t.setStyleName(st.getName());
                t.setOutfitId(outfit.getId());
                t.setShotType(shotTypes[j]);
                t.setMediaType("IMAGE");
                t.setPrompt(st.getSeason() + st.getStyleTag() + st.getColor() + st.getCategoryName() + " 电商棚拍");
                t.setModelPrimary("seedream-3.0");
                t.setModelUsed(j == 1 ? "flux-pro" : "seedream-3.0");
                t.setStatus("SUCCESS");
                t.setImageUrl("/mock/img/gen/" + (8000 + seed));
                t.setCroppedUrls(Kv.of(
                        "800x800", "/mock/img/crop/" + (8000 + seed) + "/800x800",
                        "750x1000", "/mock/img/crop/" + (8000 + seed) + "/750x1000",
                        "1200x1200", "/mock/img/crop/" + (8000 + seed) + "/1200x1200"));
                t.setReviewResult(Kv.of("passed", true, "score", 92, "comment", "AI审图通过：清晰度、主体完整度、合规性检查均通过"));
                t.setCreatedAt(now.minusHours(3));
                t.setFinishedAt(now.minusHours(2).plusMinutes(j * 5L));
                imageTaskRepo.save(t);
            }
            if (i == 0) {
                ProdImageTask video = new ProdImageTask();
                video.setStyleId(st.getId());
                video.setStyleName(st.getName());
                video.setOutfitId(outfit.getId());
                video.setShotType("MAIN_VIDEO");
                video.setMediaType("VIDEO");
                video.setPrompt("模特走秀 5 秒主图视频");
                video.setModelPrimary("kling-v2");
                video.setModelUsed("kling-v2");
                video.setStatus("SUCCESS");
                video.setImageUrl("/mock/img/video/8001");
                video.setCreatedAt(now.minusHours(3));
                video.setFinishedAt(now.minusHours(2));
                imageTaskRepo.save(video);
            }
        }

        // 8. 历史款式 432 个（过去 30 天厂家上新）
        List<ProdStyle> histories = new ArrayList<>();
        for (int i = 0; i < 432; i++) {
            String category = BASE_CATS.get(i % BASE_CATS.size());
            String season = SEASONS.get(i % SEASONS.size());
            String tag = TAGS.get(i % TAGS.size());
            String color = COLORS.get(i % COLORS.size());
            ProdStyle s = new ProdStyle();
            s.setStyleNo(String.format("HST%04d", i + 1));
            s.setFactoryId(factories.get(i % factories.size()).getId());
            s.setName("2026" + season + tag + color + CAT_CN.get(category) + "历史款" + (i + 1));
            s.setCategory(category);
            s.setCategoryName(CAT_CN.get(category));
            s.setColor(color);
            s.setStyleTag(tag);
            s.setSeason(season);
            BigDecimal cost = BigDecimal.valueOf(40 + (i * 7) % 70);
            s.setCostPrice(cost);
            s.setSalePrice(pricingService.computeSalePrice(cost, ruleMap.get(category)));
            s.setStatus("ON_SALE");
            s.setSourceType("HISTORICAL");
            LocalDateTime created = now.minusDays(1 + (i % 29)).minusMinutes((i * 37L) % 600);
            s.setCreatedAt(created);
            s.setCostFilledAt(created.plusMinutes(2));
            s.setPriceCalculatedAt(created.plusMinutes(3));
            s.setContentReadyAt(created.plusMinutes(20));
            histories.add(s);
        }
        styleRepo.saveAll(histories);

        // 9. 7800 个商品编码（24 活跃 + 7776 历史），同步写入 Mock ERP 权威库存
        List<Object[]> skuArgs = new ArrayList<>(7800);
        List<Object[]> stockArgs = new ArrayList<>(7800);
        for (int ai = 0; ai < activeStyles.size(); ai++) {
            ProdStyle st = activeStyles.get(ai);
            for (int j = 0; j < 6; j++) {
                String code = "SKU-A" + (ai + 1) + "-" + String.format("%02d", j + 1);
                String color = j < 4 ? st.getColor() : "黑色";
                String size = SIZES.get(j % 4);
                int stock = switch (ai) {
                    case 0 -> 30 + j;
                    case 1 -> 25 + j;
                    case 2 -> j == 0 ? 0 : 15 + j * 2;
                    default -> j == 0 ? 12 : (j == 1 ? 9 : 20 + j);
                };
                skuArgs.add(new Object[]{code, st.getId(), st.getName(), color, size, stock, 5, Timestamp.valueOf(now)});
                stockArgs.add(new Object[]{code, stock});
            }
        }
        for (int si = 0; si < histories.size(); si++) {
            ProdStyle st = histories.get(si);
            for (int j = 0; j < 18; j++) {
                String code = "SKU-H" + (7000 + si) + "-" + String.format("%02d", j + 1);
                String color = COLORS.get((si + j) % COLORS.size());
                String size = SIZES.get(j % SIZES.size());
                int stock = ((si * 18 + j) % 113 == 0) ? 2 : 8 + ((si * 13 + j * 7) % 50);
                LocalDateTime created = now.minusDays(1 + (si % 29)).minusMinutes(j * 10L);
                skuArgs.add(new Object[]{code, st.getId(), st.getName(), color, size, stock, 5, Timestamp.valueOf(created)});
                stockArgs.add(new Object[]{code, stock});
            }
        }
        jdbc.batchUpdate("insert into prod_sku (sku_code, style_id, style_name, color, size_name, stock_local, warning_line, created_at) values (?,?,?,?,?,?,?,?)", skuArgs);
        jdbc.batchUpdate("insert into mock_ext_stock (sku_code, stock) values (?,?)", stockArgs);
        // 预置 3 条“漏事件”差异，首次全量对账可发现并修正
        jdbc.update("update mock_ext_stock set stock = stock + 3 where sku_code in ('SKU-A1-02','SKU-A2-03','SKU-A4-04')");

        // 10. 历史出图记录：28000 张商品图 + 450 条主图视频
        Long histStyleId = histories.get(0).getId();
        List<Object[]> imageArgs = new ArrayList<>(28450);
        for (int i = 0; i < 28000; i++) {
            LocalDateTime t = now.minusMinutes((i % 43200) + 60);
            imageArgs.add(new Object[]{histStyleId, "历史出图数据", "MODEL_MAIN", "IMAGE", "seedream-3.0", "seedream-3.0", "SUCCESS",
                    "/mock/img/gen/" + (20000 + i), Timestamp.valueOf(t), Timestamp.valueOf(t.plusSeconds(40))});
        }
        for (int i = 0; i < 450; i++) {
            LocalDateTime t = now.minusMinutes((i % 43200) + 60);
            imageArgs.add(new Object[]{histStyleId, "历史出图数据", "MAIN_VIDEO", "VIDEO", "kling-v2", "kling-v2", "SUCCESS",
                    "/mock/img/video/" + (1000 + i), Timestamp.valueOf(t), Timestamp.valueOf(t.plusSeconds(90))});
        }
        jdbc.batchUpdate("insert into prod_image_task (style_id, style_name, shot_type, media_type, model_primary, model_used, status, image_url, created_at, finished_at) values (?,?,?,?,?,?,?,?,?,?)", imageArgs);

        // 11. 历史上架单 530 张
        List<Object[]> listingArgs = new ArrayList<>(530);
        for (int i = 0; i < 530; i++) {
            ProdStyle st = histories.get(i % histories.size());
            MpShop shop = shops.get(i % shops.size());
            LocalDateTime t = now.minusDays(1 + (i % 29)).minusMinutes((i * 53L) % 500);
            String status = i % 20 == 0 ? "READY_ON_SALE" : (i % 17 == 0 ? "IN_WAREHOUSE" : (i % 23 == 0 ? "RETURNED" : "ON_SALE"));
            Timestamp onSaleAt = "ON_SALE".equals(status) ? Timestamp.valueOf(t.plusHours(1)) : null;
            String title = "2026" + st.getSeason() + st.getStyleTag() + st.getColor() + st.getCategoryName() + "款" + (i + 1);
            listingArgs.add(new Object[]{"L-HIST-" + String.format("%04d", i + 1), shop.getId(), shop.getName(),
                    st.getId(), st.getName(), st.getCategory(), title, st.getSalePrice(), status,
                    i % 3 == 0 ? "AI_EMPLOYEE" : "HUMAN", Timestamp.valueOf(t), onSaleAt});
        }
        jdbc.batchUpdate("insert into prod_listing_order (listing_no, shop_id, shop_name, style_id, style_name, category, title, price, status, created_by, created_at, on_sale_at) values (?,?,?,?,?,?,?,?,?,?,?,?)", listingArgs);

        // 12. 历史任务 47000 条（过去 30 天，完成率 94%，失败 1.8%，其余关闭）
        String[] types = {"IMAGE_GEN", "IMAGE_GEN", "IMAGE_GEN", "IMAGE_GEN", "IMAGE_REVIEW", "IMAGE_REVIEW", "IMAGE_REVIEW", "IMAGE_REVIEW",
                "IMAGE_CROP", "IMAGE_CROP", "IMAGE_CROP", "IMAGE_CROP", "VIDEO_GEN", "VIDEO_GEN",
                "ORDER_AUDIT", "ORDER_AUDIT", "ORDER_AUDIT", "INVENTORY_SYNC", "INVENTORY_SYNC", "INVENTORY_SYNC",
                "FACTORY_SCAN", "STYLE_FILL_COST", "STYLE_CALC_PRICE", "OUTFIT_MATCH", "OUTFIT_MATCH",
                "TITLE_ATTR_GENERATE", "LISTING_FILL", "LISTING_PUSH_WAREHOUSE", "LISTING_PRICE_CHECK", "LISTING_ON_SALE",
                "LISTING_ON_SALE", "INVENTORY_WARN", "PURCHASE_CREATE", "RETURN_SCREEN", "RETURN_APPLY", "RETURN_FOLLOW",
                "CONTENT_PUBLISH", "CONTENT_PUBLISH", "INVENTORY_FULL_CHECK", "INVENTORY_FULL_CHECK"};
        List<Object[]> taskArgs = new ArrayList<>(47000);
        LocalDateTime rangeStart = LocalDate.now().minusDays(30).atStartOfDay().plusMinutes(1);
        int[] shopIds = shops.stream().mapToInt(s -> s.getId().intValue()).toArray();
        for (int i = 0; i < 47000; i++) {
            String type = types[i % types.length];
            int r = i % 1000;
            String status = r < 940 ? "SUCCESS" : (r < 958 ? "FAILED" : "CANCELLED");
            LocalDateTime created = rangeStart.plusMinutes((long) i * 43100L / 47000L);
            int attempt = "FAILED".equals(status) ? 3 : 1;
            String code = "FAILED".equals(status) ? "HISTORY_FAILED" : null;
            String msg = "FAILED".equals(status) ? "历史失败任务（演示统计）" : null;
            taskArgs.add(new Object[]{"HT" + String.format("%06d", i + 1), type, "历史任务：" + type,
                    shopIds[i % shopIds.length], status, attempt, 3, code, msg, "HISTORY_SEED",
                    Timestamp.valueOf(created), Timestamp.valueOf(created.plusSeconds(1)), Timestamp.valueOf(created.plusSeconds(3 + i % 20))});
        }
        jdbc.batchUpdate("insert into mp_task (task_no, task_type, title, shop_id, status, attempt, max_attempts, error_code, error_message, created_by, created_at, started_at, finished_at) values (?,?,?,?,?,?,?,?,?,?,?,?,?)", taskArgs);

        log.info("演示数据初始化完成：店铺 {}、厂家 {}、款式 {}（活跃 {} + 历史 {}）、编码 {}、出图记录 {}、上架单 {}、历史任务 {}，耗时 {} ms",
                shops.size(), factories.size(), activeStyles.size() + histories.size(), activeStyles.size(), histories.size(),
                skuArgs.size(), imageArgs.size(), listingArgs.size(), taskArgs.size(), System.currentTimeMillis() - start);
    }

    private ProdPricingRule saveRule(String category, String categoryName, String markupRate, String fixedAdd, String minPrice) {
        ProdPricingRule r = new ProdPricingRule();
        r.setCategory(category);
        r.setCategoryName(categoryName);
        r.setMarkupRate(new BigDecimal(markupRate));
        r.setFixedAdd(new BigDecimal(fixedAdd));
        r.setMinPrice(new BigDecimal(minPrice));
        r.setEnabled(true);
        r.setNote("系统初始化品类定价规则");
        r.setCreatedBy("SEED");
        r.setCreatedAt(LocalDateTime.now().minusDays(60));
        return pricingRuleRepo.save(r);
    }

    private void saveAttr(String platform, String attrKey, String canonicalValue, String platformAttrName, String platformValue) {
        ProdAttrMapping m = new ProdAttrMapping();
        m.setPlatform(platform);
        m.setAttrKey(attrKey);
        m.setCanonicalValue(canonicalValue);
        m.setPlatformAttrName(platformAttrName);
        m.setPlatformValue(platformValue);
        attrMappingRepo.save(m);
    }

    private ProdStyle createActiveStyle(String styleNo, String name, String category, String color, String tag, String season,
                                        BigDecimal cost, String status, Long factoryId,
                                        Map<String, ProdPricingRule> ruleMap, LocalDateTime now) {
        ProdStyle st = new ProdStyle();
        st.setStyleNo(styleNo);
        st.setName(name);
        st.setCategory(category);
        st.setCategoryName(CAT_CN.get(category));
        st.setColor(color);
        st.setStyleTag(tag);
        st.setSeason(season);
        st.setFactoryId(factoryId);
        st.setCostPrice(cost);
        st.setSalePrice(pricingService.computeSalePrice(cost, ruleMap.get(category)));
        st.setStatus(status);
        st.setSourceType("SEED");
        st.setCreatedAt(now.minusDays(2));
        st.setCostFilledAt(now.minusDays(2).plusMinutes(5));
        st.setPriceCalculatedAt(now.minusDays(2).plusMinutes(6));
        st.setContentReadyAt(now.minusHours(3));
        return styleRepo.save(st);
    }
}
