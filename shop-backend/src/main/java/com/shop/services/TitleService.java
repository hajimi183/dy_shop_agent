package com.shop.services;

import com.shop.adapters.PlatformApi;
import com.shop.core.*;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.temporal.IsoFields;
import java.util.*;

@Service
public class TitleService {
    private final Db db;
    private final Audit audit;
    private final TaskEngine engine;
    private final Rules rules;
    private final PlatformApi platform;

    public TitleService(Db db, Audit audit, TaskEngine engine, Rules rules, PlatformApi platform) {
        this.db = db;
        this.audit = audit;
        this.engine = engine;
        this.rules = rules;
        this.platform = platform;
    }

    public String currentWeek() {
        LocalDate now = LocalDate.now();
        int year = now.get(IsoFields.WEEK_BASED_YEAR);
        int week = now.get(IsoFields.WEEK_OF_WEEK_BASED_YEAR);
        return String.format("%d-W%02d", year, week);
    }

    public Map<String, Object> collectTerms(long taskId) {
        String week = currentWeek();
        List<Map<String, Object>> rows = platform.fetchSearchTerms(week);
        int inserted = 0;
        for (Map<String, Object> r : rows) {
            Map<String, Object> exist = db.one("SELECT id FROM title_terms WHERE term=? AND week=?", r.get("term"), week);
            if (exist != null) continue;
            db.insert("INSERT INTO title_terms(term, popularity, conversion, competition, week, created_at) VALUES(?,?,?,?,?,?)",
                    r.get("term"), r.get("popularity"), r.get("conversion"), r.get("competition"), week, U.now());
            inserted++;
        }
        audit.log(taskId, "terms", "每周采集搜索词：" + week + " 新增 " + inserted + " 个词（人气/转化/竞争度一并入库）",
                U.map("week", week));
        return U.map("week", week, "inserted", inserted);
    }

    private boolean termMatches(String term, String productText, List<String> tagValues) {
        if (productText.contains(term)) return true;
        for (String v : tagValues) {
            if (!v.isEmpty() && (v.contains(term) || term.contains(v))) return true;
        }
        return false;
    }

    public Map<String, Object> generateTitle(long taskId, long productId) {
        Map<String, Object> p = db.one("SELECT * FROM products WHERE id=?", productId);
        if (p == null) throw new IllegalArgumentException("商品不存在: " + productId);
        Map<String, Object> weekRow = db.one("SELECT MAX(week) AS w FROM title_terms");
        String week = weekRow == null ? "" : U.str(weekRow.get("w"));
        List<Map<String, Object>> terms = week.isEmpty() ? new ArrayList<>()
                : db.list("SELECT * FROM title_terms WHERE week=? ORDER BY popularity DESC", week);
        if (terms.isEmpty()) throw new IllegalArgumentException("词库为空，请先采集搜索词");

        List<String> blocked = rules.getList("title.blocked_terms");
        Map<String, Object> weights = rules.getMap("title.weights");
        int mainCount = rules.getInt("title.main_term_count", 2);
        int maxLen = rules.getInt("title.max_length", 30);
        Map<String, Object> subMap = rules.getMap("title.sub_terms");

        Map<String, Object> tags = Json.readMap(p.get("tags"));
        List<String> tagValues = new ArrayList<>();
        for (Object v : tags.values()) if (v != null && !U.str(v).isEmpty()) tagValues.add(U.str(v));
        String productText = U.str(p.get("name")) + " " + U.str(p.get("description")) + " " + String.join(" ", tagValues);

        List<Map<String, Object>> candidates = new ArrayList<>();
        for (Map<String, Object> t : terms) {
            String term = U.str(t.get("term"));
            boolean isBlocked = false;
            for (String b : blocked) if (b.contains(term) || term.contains(b)) { isBlocked = true; break; }
            if (isBlocked) continue;
            if (!termMatches(term, productText, tagValues)) continue;
            candidates.add(t);
        }
        if (candidates.isEmpty()) throw new IllegalArgumentException("没有和这件衣服对得上的搜索词");

        int maxPop = 1;
        double maxConv = 1;
        for (Map<String, Object> c : candidates) {
            maxPop = Math.max(maxPop, U.intOf(c.get("popularity")));
            maxConv = Math.max(maxConv, U.dbl(c.get("conversion")));
        }
        Map<String, Integer> popRank = new HashMap<>();
        for (int i = 0; i < terms.size(); i++) popRank.put(U.str(terms.get(i).get("term")), i + 1);
        for (Map<String, Object> c : candidates) {
            double score = U.dbl(weights.get("popularity")) * (U.intOf(c.get("popularity")) / (double) maxPop)
                    + U.dbl(weights.get("competition")) * (1 - U.dbl(c.get("competition")))
                    + U.dbl(weights.get("conversion")) * (U.dbl(c.get("conversion")) / maxConv);
            c.put("score", Math.round(score * 10000.0) / 10000.0);
        }
        candidates.sort((a, b) -> Double.compare(U.dbl(b.get("score")), U.dbl(a.get("score"))));

        List<Map<String, Object>> existing = db.list("SELECT * FROM titles WHERE active=1 AND product_id!=?", productId);
        Set<String> existingTitles = new HashSet<>();
        Set<String> existingMains = new HashSet<>();
        for (Map<String, Object> e : existing) {
            existingTitles.add(U.str(e.get("title")));
            List<String> mains = U.strList(e.get("main_terms"));
            Collections.sort(mains);
            existingMains.add(String.join("|", mains));
        }

        List<String> mainTerms = new ArrayList<>();
        for (Map<String, Object> c : candidates) {
            String term = U.str(c.get("term"));
            boolean overlap = false;
            for (String m : mainTerms) {
                if (m.contains(term) || term.contains(m)) { overlap = true; break; }
            }
            if (overlap) continue;
            List<String> trial = new ArrayList<>(mainTerms);
            trial.add(term);
            Collections.sort(trial);
            if (mainTerms.size() < mainCount && !existingMains.contains(String.join("|", trial))) {
                mainTerms.add(term);
            }
            if (mainTerms.size() >= mainCount) break;
        }
        if (mainTerms.isEmpty()) {
            for (int i = 0; i < Math.min(mainCount, candidates.size()); i++) mainTerms.add(U.str(candidates.get(i).get("term")));
        }

        List<Map<String, Object>> explain = new ArrayList<>();
        Map<String, Map<String, Object>> termMap = new HashMap<>();
        for (Map<String, Object> c : candidates) termMap.put(U.str(c.get("term")), c);
        for (String term : mainTerms) {
            Map<String, Object> c = termMap.get(term);
            int rank = popRank.getOrDefault(term, terms.size());
            double pct = Math.round(rank * 1000.0 / terms.size()) / 10.0;
            List<String> matchedTags = new ArrayList<>();
            for (Map.Entry<String, Object> e : tags.entrySet()) {
                String v = U.str(e.getValue());
                if (!v.isEmpty() && (term.contains(v) || v.contains(term) || productText.contains(v))) {
                    matchedTags.add(e.getKey() + ":" + v);
                }
            }
            explain.add(U.map("part", "主干", "term", term,
                    "reason", "搜索人气 " + c.get("popularity") + "（类目排名前 " + pct + "%），竞争度 "
                            + c.get("competition") + "，转化率 " + c.get("conversion") + "；命中标签："
                            + (matchedTags.isEmpty() ? "标题/描述" : String.join("、", matchedTags)),
                    "score", c.get("score")));
        }

        List<Object[]> subPool = new ArrayList<>();
        for (Map<String, Object> c : candidates) {
            String term = U.str(c.get("term"));
            Object subs = subMap.get(term);
            if (subs != null) for (String s : U.strList(subs)) subPool.add(new Object[]{s, term});
        }
        for (String v : tagValues) subPool.add(new Object[]{v, "商品标签"});
        subPool.add(new Object[]{"春夏", "季节词"});
        Set<String> seenSub = new HashSet<>();
        List<Object[]> orderedSubs = new ArrayList<>();
        for (Object[] sp : subPool) {
            String sub = (String) sp[0];
            if (seenSub.contains(sub)) continue;
            seenSub.add(sub);
            orderedSubs.add(sp);
        }

        StringBuilder title = new StringBuilder(String.join("", mainTerms));
        for (Object[] sp : orderedSubs) {
            String sub = (String) sp[0];
            if (title.indexOf(sub) >= 0) continue;
            boolean isBlocked = false;
            for (String b : blocked) if (sub.contains(b)) { isBlocked = true; break; }
            if (isBlocked) continue;
            if (title.length() + sub.length() > maxLen) continue;
            title.append(sub);
            explain.add(U.map("part", "补充", "term", sub,
                    "reason", "拆自「" + sp[1] + "」的小词，与衣服对得上，同一个词只出现一次"));
        }
        if (existingTitles.contains(title.toString())) {
            for (Object[] sp : orderedSubs) {
                String sub = (String) sp[0];
                String alt = title + sub;
                if (!existingTitles.contains(alt) && alt.length() <= maxLen) {
                    title = new StringBuilder(alt);
                    explain.add(U.map("part", "避撞", "term", sub, "reason", "同店已有相同标题，自动换词避撞"));
                    break;
                }
            }
        }

        db.update("UPDATE titles SET active=0 WHERE product_id=?", productId);
        long tid = db.insert("INSERT INTO titles(product_id, title, main_terms, explain, active, created_at) VALUES(?,?,?,?,?,?)",
                productId, title.toString(), Json.write(mainTerms), Json.write(explain), 1, U.now());
        Map<String, Object> result = U.map("title_id", tid, "title", title.toString(),
                "main_terms", mainTerms, "explain", explain, "week", week);
        audit.log(taskId, "title", "标题生成：" + title, result);
        return result;
    }
}
