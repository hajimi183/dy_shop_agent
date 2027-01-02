package com.shop.adapters;

import com.shop.core.Db;
import com.shop.core.Rules;
import com.shop.core.U;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Component
public class SourceApi {
    private final List<Map<String, Object>> pool = buildPool();

    private List<Map<String, Object>> buildPool() {
        List<Map<String, Object>> list = new ArrayList<>();
        list.add(U.map("supplier_id", 1, "source_url", "https://supplier.local/style/2027-0101",
                "raw", U.map("标题", "2027春季新款棉麻宽松衬衫女长袖上衣", "颜色", "藏青工装风", "尺码", "468",
                        "面料", "棉麻", "袖长", "长袖", "衣长", "常规", "进价", "72", "建议售价", "139",
                        "主图", "https://supplier.local/img/0101.jpg",
                        "描述", "上衣棉麻哑光，衣长及腰，宽松版型，单排扣5颗，细节注意扣子数量和间距")));
        list.add(U.map("supplier_id", 4, "source_url", "https://supplier.local/style/2027-0102",
                "raw", U.map("标题", "真丝翻领衬衫女宽松通勤上衣", "颜色", "奶白", "尺码", "SML",
                        "面料", "桑蚕丝", "袖长", "长袖", "衣长", "常规", "进价", "136", "建议售价", "269",
                        "主图", "https://supplier.local/img/0102.jpg",
                        "描述", "真丝面料，翻领设计，常规衣长，宽松版型")));
        list.add(U.map("supplier_id", 2, "source_url", "https://supplier.local/style/2027-0103",
                "raw", U.map("标题", "无袖亚麻背心女春夏新款", "颜色", "雾霾蓝灰", "尺码", "S/M/L",
                        "面料", "亚麻", "袖长", "无袖", "衣长", "常规", "进价", "42", "建议售价", "89",
                        "主图", "https://supplier.local/img/0103.jpg",
                        "描述", "无袖亚麻背心，宽松版型，V领，常规衣长")));
        list.add(U.map("supplier_id", 3, "source_url", "https://supplier.local/style/2027-0104",
                "raw", U.map("标题", "棉质短袖T恤女夏季百搭上衣", "颜色", "黑色", "尺码", "4/6/8",
                        "面料", "棉", "袖长", "短袖", "衣长", "短款", "进价", "27", "建议售价", "59",
                        "主图", "https://supplier.local/img/0104.jpg",
                        "描述", "纯棉短袖T恤，宽松版型，圆领，短款")));
        return list;
    }

    public List<Map<String, Object>> fetchNewStyles(Db db, Rules rules) {
        Set<String> existing = new HashSet<>();
        for (Map<String, Object> r : db.list("SELECT source_url FROM source_items")) {
            existing.add(U.str(r.get("source_url")));
        }
        String mode = rules.getString("source.capture_mode", "auto");
        List<Map<String, Object>> out = new ArrayList<>();
        for (int i = 0; i < pool.size(); i++) {
            Map<String, Object> item = pool.get(i);
            if (existing.contains(U.str(item.get("source_url")))) continue;
            if ("api".equals(mode) && i >= 2) continue;
            out.add(item);
        }
        return out;
    }
}
