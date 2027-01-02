package com.shop.core;

import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Component
public class Rules {
    private final Db db;

    public Rules(Db db) {
        this.db = db;
    }

    private final Map<String, Object> defaults = buildDefaults();

    private Map<String, Object> buildDefaults() {
        Map<String, Object> d = new LinkedHashMap<>();
        // 货源 / 第 2 期
        d.put("source.capture_mode", "auto");
        d.put("source.clean_rules", U.map(
                "colors", U.map("藏青", "深蓝", "藏青色", "深蓝", "深蓝", "深蓝", "宝蓝", "蓝色", "天蓝", "浅蓝",
                        "军绿", "绿色", "墨绿", "绿色", "奶白", "米白", "杏色", "米白", "卡其色", "卡其",
                        "咖啡", "咖色", "驼色", "卡其"),
                "size_combo", U.map("468", "S,M,L", "369", "S,M,L", "024", "S,M,L"),
                "size_single", U.map("4", "S", "6", "M", "8", "L", "10", "XL"),
                "learned", new LinkedHashMap<>()));
        d.put("source.mapping_locks", new LinkedHashMap<>());
        d.put("source.map_retry", 2);
        d.put("source.collect_time", "07:00");

        // 商品图 / 第 1、3 期
        d.put("product.tag_review_required", false);
        d.put("outfit.season_style", U.list("宽松", "棉麻", "书房", "坐着", "春夏"));
        d.put("outfit.human_review", true);
        d.put("outfit.min_sales_28d", 5);
        d.put("outfit.max_return_rate", 0.25);
        d.put("image.model_by_kind", U.map("上架图", "banana", "种草图", "banana", "主图", "banana"));
        d.put("image.kinds", U.list("上架图", "种草图", "主图"));
        d.put("image.max_attempts", 3);
        d.put("image.prompt_template",
                "{tags_text}；{notes}；模特{model_name}（{pose}，{scene}，{body}）；用途：{kind}；保持人物面部与衣服款式颜色一致，面料质感真实");
        d.put("image.models", U.map(
                "banana", U.map("label", "谷歌香蕉（多参考图换装）", "use", "模特穿上这件衣服，一次最多 14 张参考图"),
                "seedream", U.map("label", "即梦 Seedream（局部重绘）", "use", "只改框选区域，其余光影质感不动"),
                "gpt-image", U.map("label", "GPT Image（图上写字）", "use", "图上放字，中文准确")));

        // 标题 / 第 4 期
        d.put("title.weights", U.map("popularity", 0.5, "competition", 0.3, "conversion", 0.2));
        d.put("title.blocked_terms", U.list("清仓", "外贸尾单", "特价"));
        d.put("title.main_term_count", 2);
        d.put("title.max_length", 30);
        d.put("title.sub_terms", U.map(
                "宽松衬衫", U.list("宽松", "衬衫"), "棉麻衬衫", U.list("棉麻", "衬衫"),
                "无袖上衣", U.list("无袖", "上衣"), "亚麻背心", U.list("亚麻", "背心"),
                "真丝衬衫", U.list("真丝", "衬衫"), "短袖T恤", U.list("短袖", "T恤")));

        // 经营报表 / 第 5 期
        d.put("report.shops", U.list("抖店旗舰店", "淘宝专卖店", "拼多多店"));
        d.put("report.collect_time", "09:00");

        // 上架 / 第 6 期
        d.put("listing.price_floor_ratio", 1.35);
        d.put("listing.default_shops", U.list("抖店旗舰店", "淘宝专卖店"));
        d.put("listing.category", "女装上衣");
        d.put("listing.skill_version", "publish-page-skill@1.0");

        // 审单 / 第 7 期
        d.put("order.auto_mode", true);
        d.put("order.max_split_suppliers", 2);
        d.put("order.wait_days", 2);
        d.put("order.demo_wait_seconds", 6);
        d.put("order.warehouse_ship_days", 1);

        // 补货 / 第 8 期
        d.put("replenish.days_cover", 14);
        d.put("replenish.lookback_days", 14);
        d.put("replenish.stockout_buffer", 3);

        // 退货 / 第 9 期
        d.put("return.stale_days", 45);
        d.put("return.tail_qty", 2);
        d.put("return.auto_confirm", false);

        // 找货 / 第 10 期
        d.put("finder.mode", "aciwork");
        d.put("finder.sort", U.map("min_years", 2, "min_repurchase", 0.15,
                "prefer_source_factory", true, "used_first", true));
        d.put("finder.extra_prompt", "优先找源头工厂");
        d.put("finder.worker_poll_seconds", 15);

        // 主图视频 / 第 11 期
        d.put("video.auto_generate", false);
        d.put("video.max_images", 3);
        d.put("video.providers", U.list("jimeng", "volc"));
        d.put("video.model_by_action", U.map("standing", "cheap", "twist", "premium"));
        d.put("video.prompt_template",
                "固定人物与衣服：款式、颜色、衣长都不许变；禁止清单：手指扭曲、关节反向、衣服变形、多余肢体；动作：{action}；时长 10 秒，自动配乐");
        d.put("video.provider_quota", U.map("jimeng", 2, "volc", 99));

        // AI 员工 / 研发 / 巡检 / 第 12 期
        d.put("ai_employee.spend_limit", 500);
        d.put("ai_employee.whitelist_shops", U.list("抖店旗舰店", "淘宝专卖店"));
        d.put("dev.auto_merge_small_change", true);
        d.put("inspect.interval_seconds", 7200);
        d.put("inspect.same_error_threshold", 2);
        return d;
    }

    private final List<Map<String, Object>> meta = buildMeta();

    private List<Map<String, Object>> buildMeta() {
        List<Map<String, Object>> m = new ArrayList<>();
        m.add(meta("source.capture_mode", "货源采集", "采集方式", "auto=接口优先RPA兜底 / api / rpa"));
        m.add(meta("source.collect_time", "货源采集", "每天自动看新款时间", "重点厂家上新自动采集"));
        m.add(meta("source.clean_rules", "货源清洗", "清洗规则（颜色/尺码/已学新规）", "规则定不了的交给 AI，AI 拿不准的交给人，人定过自动写进 learned"));
        m.add(meta("source.mapping_locks", "货源映射", "人工锁定映射", "人工改过的值锁住，模型不带动"));
        m.add(meta("product.tag_review_required", "商品标签", "标签必须人工校对", "开启后每件衣服 AI 打标后转运营校对"));
        m.add(meta("outfit.season_style", "搭配", "本季要推的风格标签", "AI 按这些标签去挑衣服和模特"));
        m.add(meta("outfit.min_sales_28d", "搭配", "卖不动剔除线（近28天销量）", "低于该值先拿掉"));
        m.add(meta("outfit.max_return_rate", "搭配", "退货率剔除线", "高于该值先拿掉"));
        m.add(meta("outfit.human_review", "搭配", "搭配需运营终审", "AI 挑完运营再看一遍"));
        m.add(meta("image.model_by_kind", "出图", "按用途选模型", "上架图/种草图/主图 → banana / seedream / gpt-image"));
        m.add(meta("image.max_attempts", "出图", "AI审图不合格最多重出次数", ""));
        m.add(meta("image.prompt_template", "出图", "出图提示词模板", "变量 tags_text / notes / model_name / pose / scene / body / kind"));
        m.add(meta("title.weights", "标题", "选词权重", "popularity 搜的人多 / competition 竞争少 / conversion 转化高"));
        m.add(meta("title.blocked_terms", "标题", "屏蔽词", "不让进标题的词"));
        m.add(meta("title.main_term_count", "标题", "主干词数量", "标题打头用几个词当主干"));
        m.add(meta("title.max_length", "标题", "标题最大长度", ""));
        m.add(meta("listing.price_floor_ratio", "上架合价", "售价底线（成本倍数）", "售价低于 成本×该值 开售不了"));
        m.add(meta("listing.default_shops", "上架", "默认上架店铺", ""));
        m.add(meta("order.auto_mode", "审单", "规则自动判单", "关闭后每单都要运营确认"));
        m.add(meta("order.max_split_suppliers", "审单", "一单最多拆给几家厂家", "超过则转人工"));
        m.add(meta("order.wait_days", "审单", "缺货可等待天数", "近几天能到就先挂着"));
        m.add(meta("order.demo_wait_seconds", "审单", "挂起复检间隔(秒，演示用)", "到点重新判单"));
        m.add(meta("replenish.days_cover", "补货", "想备几天", "日均销量 × 天数 - 现有 - 在途"));
        m.add(meta("replenish.lookback_days", "补货", "日均销量回看天数", ""));
        m.add(meta("replenish.stockout_buffer", "补货", "缺货/备货分界", "可售天数低于该值标备货"));
        m.add(meta("return.stale_days", "退货", "滞销多少天可退", ""));
        m.add(meta("return.tail_qty", "退货", "尾货数量上限", "只剩几件且没卖动的可退"));
        m.add(meta("return.auto_confirm", "退货", "退货免运营勾选", "开启后每周扫完直接提交"));
        m.add(meta("finder.mode", "找货", "找货模式", "aciwork / axio / direct（纯接口）"));
        m.add(meta("finder.sort", "找货", "找货排序与过滤规则", "min_years / min_repurchase / prefer_source_factory / used_first"));
        m.add(meta("finder.extra_prompt", "找货", "找货附加要求", "例如 优先找源头工厂"));
        m.add(meta("video.max_images", "主图视频", "最多勾几张图", ""));
        m.add(meta("video.providers", "主图视频", "视频供应商顺序", "积分用完自动换下一家"));
        m.add(meta("video.model_by_action", "主图视频", "按动作选模型", "standing 站着→便宜模型；twist 拧身→好模型"));
        m.add(meta("video.prompt_template", "主图视频", "视频提示词模板", "变量 {action}"));
        m.add(meta("video.auto_generate", "主图视频", "出图后自动生成视频", "默认关，运营勾图后手点"));
        m.add(meta("ai_employee.spend_limit", "AI 员工", "每班花钱熔断线", "AI 员工班次内花费超过即停手"));
        m.add(meta("ai_employee.whitelist_shops", "AI 员工", "AI 员工白名单店铺", "只能操作这些店"));
        m.add(meta("dev.auto_merge_small_change", "研发流水线", "小改动自动合并", "大改动必须等人审批上线"));
        m.add(meta("inspect.same_error_threshold", "巡检 AI", "同类错一天几次开修复单", ""));
        return m;
    }

    private Map<String, Object> meta(String key, String group, String label, String desc) {
        return U.map("key", key, "group", group, "label", label, "desc", desc);
    }

    public Object get(String key) {
        Map<String, Object> row = db.one("SELECT rule_value FROM rules WHERE rule_key=?", key);
        Object val;
        if (row == null) {
            val = defaults.get(key);
        } else {
            val = Json.parse(U.str(row.get("rule_value")));
        }
        if (val == null) return null;
        return Json.parse(Json.write(val));
    }

    public Map<String, Object> getMap(String key) {
        return Json.readMap(get(key));
    }

    public List<String> getList(String key) {
        return U.strList(get(key));
    }

    public double getDouble(String key, double def) {
        Object v = get(key);
        return v == null ? def : U.dbl(v);
    }

    public int getInt(String key, int def) {
        Object v = get(key);
        return v == null ? def : U.intOf(v);
    }

    public boolean getBool(String key, boolean def) {
        Object v = get(key);
        return v == null ? def : U.bool(v);
    }

    public String getString(String key, String def) {
        Object v = get(key);
        return v == null ? def : U.str(v);
    }

    public void set(String key, Object value) {
        set(key, value, "human");
    }

    public void set(String key, Object value, String by) {
        db.update("DELETE FROM rules WHERE rule_key=?", key);
        db.insert("INSERT INTO rules(rule_key, rule_value, updated_at, updated_by) VALUES(?,?,?,?)",
                key, Json.write(value), U.now(), by);
    }

    public void ensureDefaults() {
        for (Map.Entry<String, Object> e : defaults.entrySet()) {
            Map<String, Object> row = db.one("SELECT rule_key FROM rules WHERE rule_key=?", e.getKey());
            if (row == null) set(e.getKey(), e.getValue(), "system");
        }
    }

    public Map<String, Object> payload() {
        Map<String, Object> values = new LinkedHashMap<>();
        for (String k : defaults.keySet()) values.put(k, get(k));
        Map<String, List<Map<String, Object>>> groups = new LinkedHashMap<>();
        for (Map<String, Object> mt : meta) {
            Map<String, Object> item = new LinkedHashMap<>(mt);
            item.put("value", values.get(U.str(mt.get("key"))));
            groups.computeIfAbsent(U.str(mt.get("group")), x -> new ArrayList<>()).add(item);
        }
        List<Object> out = new ArrayList<>();
        for (Map.Entry<String, List<Map<String, Object>>> e : groups.entrySet()) {
            out.add(U.map("group", e.getKey(), "items", e.getValue()));
        }
        return U.map("groups", out);
    }
}
