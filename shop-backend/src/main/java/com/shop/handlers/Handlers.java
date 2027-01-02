package com.shop.handlers;

import com.shop.ai.AiClient;
import com.shop.core.TaskEngine;
import com.shop.core.U;
import jakarta.annotation.PostConstruct;
import org.springframework.stereotype.Component;

/**
 * 业务中台任务类型 → 具体处理逻辑注册。
 */
@Component
public class Handlers {
    private final TaskEngine engine;
    private final AiClient aiClient;
    private final com.shop.services.SourceService sourceService;
    private final com.shop.services.ProductService productService;
    private final com.shop.services.TitleService titleService;
    private final com.shop.services.ReportService reportService;
    private final com.shop.services.ListingService listingService;
    private final com.shop.services.OrderService orderService;
    private final com.shop.services.PurchaseService purchaseService;
    private final com.shop.services.ReturnsService returnsService;
    private final com.shop.services.FinderService finderService;
    private final com.shop.services.VideoService videoService;

    public Handlers(TaskEngine engine, AiClient aiClient, com.shop.services.SourceService sourceService,
                    com.shop.services.ProductService productService, com.shop.services.TitleService titleService,
                    com.shop.services.ReportService reportService, com.shop.services.ListingService listingService,
                    com.shop.services.OrderService orderService, com.shop.services.PurchaseService purchaseService,
                    com.shop.services.ReturnsService returnsService, com.shop.services.FinderService finderService,
                    com.shop.services.VideoService videoService) {
        this.engine = engine;
        this.aiClient = aiClient;
        this.sourceService = sourceService;
        this.productService = productService;
        this.titleService = titleService;
        this.reportService = reportService;
        this.listingService = listingService;
        this.orderService = orderService;
        this.purchaseService = purchaseService;
        this.returnsService = returnsService;
        this.finderService = finderService;
        this.videoService = videoService;
    }

    @PostConstruct
    public void register() {
        engine.register("source.collect", (t, p) -> sourceService.collect(U.lng(t.get("id")), p));
        engine.register("source.clean", (t, p) -> sourceService.cleanItems(U.lng(t.get("id")), U.ids(p.get("item_ids"))));
        engine.register("source.map", (t, p) -> sourceService.mapItems(U.lng(t.get("id")), U.ids(p.get("item_ids"))));
        engine.register("source.erp_create", (t, p) -> sourceService.erpCreate(U.lng(t.get("id")), U.ids(p.get("item_ids"))));
        engine.register("product.archive", (t, p) -> productService.archiveProduct(U.lng(t.get("id")), U.lng(p.get("product_id"))));
        engine.register("product.outfit", (t, p) -> productService.makeOutfits(U.lng(t.get("id")), U.lng(p.get("product_id"))));
        engine.register("product.image_job", (t, p) -> productService.generateImages(U.lng(t.get("id")), U.ids(p.get("outfit_ids"))));
        engine.register("video.generate", (t, p) -> videoService.generate(U.lng(t.get("id")), p));
        engine.register("title.generate", (t, p) -> titleService.generateTitle(U.lng(t.get("id")), U.lng(p.get("product_id"))));
        engine.register("title.collect_terms", (t, p) -> titleService.collectTerms(U.lng(t.get("id"))));
        engine.register("report.daily", (t, p) -> reportService.collectAndMerge(U.lng(t.get("id")),
                p.get("date") == null ? null : U.str(p.get("date"))));
        engine.register("listing.prepare", (t, p) -> listingService.prepareSheet(U.lng(t.get("id")), p));
        engine.register("listing.create", (t, p) -> listingService.createListings(U.lng(t.get("id")), U.lng(p.get("sheet_id"))));
        engine.register("order.review", (t, p) -> orderService.reviewOrder(U.lng(t.get("id")), p));
        engine.register("purchase.replenish", (t, p) -> purchaseService.replenish(U.lng(t.get("id"))));
        engine.register("purchase.create_po", (t, p) -> purchaseService.createPo(U.lng(t.get("id")), U.ids(p.get("suggestion_ids"))));
        engine.register("return.scan", (t, p) -> returnsService.scanReturns(U.lng(t.get("id"))));
        engine.register("return.process", (t, p) -> returnsService.processReturns(U.lng(t.get("id")), U.ids(p.get("item_ids"))));
        engine.register("finder.search", (t, p) -> finderService.search(U.lng(t.get("id")), p));
        engine.register("dev.pipeline", (t, p) -> aiClient.runDevPipeline(U.lng(t.get("id")), U.lng(p.get("ticket_id"))));
        engine.register("ai.shift", (t, p) -> aiClient.runShift(U.lng(t.get("id")), p.get("employee_id")));
        engine.register("ai.inspect", (t, p) -> aiClient.runInspect(U.lng(t.get("id"))));
    }
}
