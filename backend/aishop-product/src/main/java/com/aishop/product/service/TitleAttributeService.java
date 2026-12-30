package com.aishop.product.service;

import com.aishop.product.entity.ProdAttrMapping;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.entity.ProdTitleLexicon;
import com.aishop.product.repo.ProdAttrMappingRepository;
import com.aishop.product.repo.ProdTitleLexiconRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 标题从词库 + 标签生成；属性通过平台映射表翻译成各平台类目属性叫法 */
@Service
@RequiredArgsConstructor
public class TitleAttributeService {
    private final ProdTitleLexiconRepository lexiconRepo;
    private final ProdAttrMappingRepository attrMappingRepo;

    public record GeneratedContent(String title, Map<String, Object> attributes) {
    }

    public GeneratedContent generate(ProdStyle style, String platform) {
        return new GeneratedContent(buildTitle(style, platform), buildAttributes(style, platform));
    }

    private String buildTitle(ProdStyle style, String platform) {
        List<ProdTitleLexicon> all = lexiconRepo.findByEnabledTrueOrderByWeightDesc();
        List<String> prefix = pick(all, style.getCategory(), "PREFIX", 1);
        List<String> core = pick(all, style.getCategory(), "CORE", 2);
        List<String> suffix = pick(all, style.getCategory(), "SUFFIX", 2);
        String platformPrefix = switch (platform) {
            case "PDD" -> "【厂家直销】";
            case "DOUYIN" -> "同款热门 ";
            case "KUAISHOU" -> "爆款 ";
            default -> "";
        };
        String season = style.getSeason() == null ? "" : style.getSeason();
        String tag = style.getStyleTag() == null ? "" : style.getStyleTag();
        String color = style.getColor() == null ? "" : style.getColor();
        String cat = style.getCategoryName() == null ? "" : style.getCategoryName();
        StringBuilder sb = new StringBuilder(platformPrefix);
        for (String p : prefix) {
            sb.append(p);
        }
        sb.append("2026").append(season).append(tag).append(color).append(cat);
        for (String c : core) {
            sb.append(c);
        }
        for (String s : suffix) {
            sb.append(s);
        }
        String title = sb.toString();
        return title.length() > 60 ? title.substring(0, 60) : title;
    }

    private List<String> pick(List<ProdTitleLexicon> all, String category, String position, int limit) {
        List<String> result = new ArrayList<>();
        for (ProdTitleLexicon l : all) {
            if (!position.equals(l.getPosition())) {
                continue;
            }
            if (l.getCategory() != null && !l.getCategory().equals(category)) {
                continue;
            }
            if (result.contains(l.getKeyword())) {
                continue;
            }
            result.add(l.getKeyword());
            if (result.size() >= limit) {
                break;
            }
        }
        return result;
    }

    private Map<String, Object> buildAttributes(ProdStyle style, String platform) {
        List<ProdAttrMapping> mappings = attrMappingRepo.findByPlatform(platform);
        Map<String, Object> attrs = new LinkedHashMap<>();
        attrs.put(attrName(mappings, "color", "颜色分类"), attrValue(mappings, "color", style.getColor()));
        attrs.put(attrName(mappings, "season", "适用季节"), attrValue(mappings, "season", style.getSeason()));
        attrs.put(attrName(mappings, "styleTag", "风格"), attrValue(mappings, "styleTag", style.getStyleTag()));
        attrs.put("品类", style.getCategoryName());
        attrs.put("货号", style.getStyleNo());
        return attrs;
    }

    private String attrName(List<ProdAttrMapping> mappings, String attrKey, String def) {
        return mappings.stream().filter(m -> attrKey.equals(m.getAttrKey())).map(ProdAttrMapping::getPlatformAttrName).findFirst().orElse(def);
    }

    private String attrValue(List<ProdAttrMapping> mappings, String attrKey, String canonical) {
        if (canonical == null) {
            return "";
        }
        return mappings.stream()
                .filter(m -> attrKey.equals(m.getAttrKey()) && canonical.equals(m.getCanonicalValue()))
                .map(ProdAttrMapping::getPlatformValue)
                .findFirst()
                .orElse(canonical);
    }
}
