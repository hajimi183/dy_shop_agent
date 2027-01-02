package com.shop.adapters;

import com.shop.core.Json;
import com.shop.core.U;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 大模型适配器：默认本地确定性 mock，后续替换为真实 OpenAI 调用只需改这一个类。
 */
@Component
public class Llm {
    private static final List<String> COLOR_PALETTE = List.of(
            "深蓝", "浅蓝", "米白", "黑色", "白色", "灰色", "红色", "粉色", "绿色", "黄色", "紫色", "咖色", "卡其");
    private static final List<String> MATERIAL_KNOWN = List.of(
            "棉麻", "亚麻", "桑蚕丝", "聚酯纤维", "醋酸", "真丝", "冰丝", "棉", "麻");

    private static final Map<String, List<String>> SYNONYMS = buildSynonyms();

    private static Map<String, List<String>> buildSynonyms() {
        Map<String, List<String>> m = new LinkedHashMap<>();
        m.put("title", List.of("标题", "商品标题", "商品名称", "name"));
        m.put("category", List.of("类目", "分类", "category"));
        m.put("color", List.of("颜色", "色系", "color"));
        m.put("size", List.of("尺码", "码数", "size"));
        m.put("material", List.of("面料", "材质", "material", "fabric"));
        m.put("sleeve", List.of("袖长", "袖型", "sleeve"));
        m.put("length", List.of("衣长", "长度", "length"));
        m.put("main_image", List.of("主图", "图片", "main_image", "image"));
        return m;
    }

    /** 货源清洗：AI 拿不准返回 confident=false，交给人 */
    public Map<String, Object> cleanValue(String field, String rawValue) {
        String raw = rawValue == null ? "" : rawValue.trim();
        if ("size".equals(field)) {
            if (raw.matches("[SMLX]+")) {
                return U.map("value", raw.toUpperCase(), "confident", true, "reason", "标准码");
            }
            return U.map("value", raw, "confident", false, "reason", "尺码写法特殊，需人工确认");
        }
        if ("material".equals(field)) {
            for (String m : MATERIAL_KNOWN) {
                if (raw.contains(m)) return U.map("value", m, "confident", true, "reason", "识别为" + m);
            }
            return U.map("value", raw, "confident", false, "reason", "面料叫法拿不准");
        }
        if ("color".equals(field)) {
            if (COLOR_PALETTE.contains(raw)) return U.map("value", raw, "confident", true, "reason", "标准色");
            for (String c : COLOR_PALETTE) {
                if (raw.contains(c)) return U.map("value", c, "confident", true, "reason", "识别为" + c);
            }
            return U.map("value", raw, "confident", false, "reason", "颜色描述不标准，需人工确认");
        }
        return U.map("value", raw, "confident", true, "reason", "原样保留");
    }

    /** 字段映射：把厂家给的字段对到平台标准字段 */
    public Map<String, Object> mapFields(String platform, String category, Map<String, Object> src, List<Map<String, Object>> fields) {
        Map<String, Object> result = new LinkedHashMap<>();
        for (Map<String, Object> f : fields) {
            String name = U.str(f.get("name"));
            List<String> names = SYNONYMS.getOrDefault(name, List.of(name));
            for (Map.Entry<String, Object> e : src.entrySet()) {
                String key = e.getKey();
                if (names.contains(key) || key.contains(name)) {
                    result.put(name, e.getValue());
                    break;
                }
            }
        }
        return result;
    }

    /** 商品打标 */
    public Map<String, Object> tagProduct(String name, String description) {
        String text = (name == null ? "" : name) + " " + (description == null ? "" : description);
        Map<String, List<String>> dims = new LinkedHashMap<>();
        dims.put("面料", List.of("棉麻", "桑蚕丝", "聚酯纤维", "醋酸", "亚麻", "真丝", "棉", "麻", "冰丝"));
        dims.put("版型", List.of("宽松", "修身", "紧身"));
        dims.put("衣长", List.of("中长款", "长款", "短款", "及腰", "常规"));
        dims.put("领型", List.of("圆领", "V领", "翻领", "立领", "方领"));
        dims.put("袖长", List.of("无袖", "短袖", "长袖"));
        Map<String, Object> tags = new LinkedHashMap<>();
        for (Map.Entry<String, List<String>> e : dims.entrySet()) {
            String hit = "";
            for (String w : e.getValue()) {
                if (text.contains(w)) {
                    hit = w;
                    break;
                }
            }
            tags.put(e.getKey(), hit);
        }
        return tags;
    }

    /** 出图提示词 */
    public String imagePrompt(String template, Map<String, Object> product, Map<String, Object> model, String kind) {
        Map<String, Object> tags = Json.readMap(product.get("tags"));
        List<String> parts = new ArrayList<>();
        for (Map.Entry<String, Object> e : tags.entrySet()) {
            if (e.getValue() != null && !U.str(e.getValue()).isEmpty()) {
                parts.add(e.getKey() + U.str(e.getValue()));
            }
        }
        String tagsText = String.join("，", parts);
        String notes = U.str(product.get("prompt_notes"));
        String prompt = template
                .replace("{tags_text}", tagsText)
                .replace("{notes}", notes.isEmpty() ? "" : "细节要求：" + notes)
                .replace("{model_name}", U.str(model.get("name")))
                .replace("{pose}", U.str(model.get("pose")))
                .replace("{scene}", U.str(model.get("scene")))
                .replace("{body}", U.str(model.get("body")))
                .replace("{kind}", kind == null ? "" : kind);
        return prompt.replace("；；", "；");
    }

    /** AI 审图：不合格则重出 */
    public Map<String, Object> reviewImage(String prompt, String notes, String url, int attempt, String modelName) {
        if (notes != null && !notes.isEmpty() && !prompt.contains(notes)) {
            return U.map("pass", false, "reason", "细节要求未进提示词（" + notes.substring(0, Math.min(12, notes.length())) + "）");
        }
        String h = U.md5(prompt + "|" + url + "|" + attempt + "|" + modelName);
        int v = Integer.parseInt(h.substring(0, 4), 16);
        if (v % 9 == 0 && attempt < 3) {
            List<String> reasons = List.of("扣子数量和间距不符", "衣长比例不对", "面料纹理偏硬", "手部细节异常");
            int idx = Integer.parseInt(h.substring(4, 6), 16) % reasons.size();
            return U.map("pass", false, "reason", reasons.get(idx));
        }
        return U.map("pass", true, "reason", "通过");
    }

    /** 视频提示词 */
    public String videoPrompt(String template, String action) {
        return template.replace("{action}", action == null ? "" : action);
    }

    /** 搭配理由 */
    public String outfitReason(Map<String, Object> product, Map<String, Object> model, List<String> style) {
        String tagsJson = Json.write(Json.readMap(product.get("tags")));
        List<String> matched = new ArrayList<>();
        for (String s : style) if (tagsJson.contains(s)) matched.add(s);
        return "衣服标签命中本季风格：" + (matched.isEmpty() ? "基础风格" : String.join("、", matched))
                + "；模特标签（" + model.get("pose") + "/" + model.get("scene") + "/" + model.get("body") + "）匹配";
    }
}
