package com.shop.adapters;

import com.shop.core.Json;
import com.shop.core.U;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.Map;

@Component
public class ErpApi {
    public Map<String, Object> createProduct(Map<String, Object> payload) {
        String code = U.str(payload.get("code"));
        if (code.isEmpty()) code = "ERP-" + U.md5(Json.write(payload)).substring(0, 6).toUpperCase();
        return U.map("erp_code", code, "status", "created");
    }

    public Map<String, Object> getProduct(String code) {
        return U.map("code", code, "exists", true);
    }

    public Map<String, Object> syncInventory(String sku, int qty) {
        return U.map("sku", sku, "qty", qty, "synced", true);
    }

    public Map<String, Object> submitOrderAction(String orderNo, Object detail) {
        return U.map("order_no", orderNo, "accepted", true, "detail", detail);
    }

    public Map<String, Object> createPurchaseOrder(long supplierId, List<Map<String, Object>> items, String poNo) {
        double total = 0;
        for (Map<String, Object> i : items) total += U.intOf(i.get("qty")) * U.dbl(i.get("cost"));
        return U.map("po_no", poNo, "supplier_id", supplierId, "total", total, "status", "created");
    }
}
