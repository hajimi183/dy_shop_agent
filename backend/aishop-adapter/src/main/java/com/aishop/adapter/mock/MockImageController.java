package com.aishop.adapter.mock;

import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** 本地占位图服务：不访问外网，直接返回 SVG，供 Mock 出图和前端预览 */
@RestController
@RequestMapping("/mock/img")
public class MockImageController {

    @GetMapping(value = "/gen/{id}", produces = "image/svg+xml")
    public ResponseEntity<String> gen(@PathVariable String id) {
        return svg("AI 出图 #" + id, "AISHOP MOCK IMAGE", id);
    }

    @GetMapping(value = "/video/{id}", produces = "image/svg+xml")
    public ResponseEntity<String> video(@PathVariable String id) {
        return svg("AI 主图视频 #" + id, "AISHOP MOCK VIDEO", id);
    }

    @GetMapping(value = "/model/{code}", produces = "image/svg+xml")
    public ResponseEntity<String> model(@PathVariable String code) {
        return svg("模特底图 " + code, "MODEL BASE IMAGE", code);
    }

    @GetMapping(value = "/crop/{id}/{size}", produces = "image/svg+xml")
    public ResponseEntity<String> crop(@PathVariable String id, @PathVariable String size) {
        return svg("裁图 #" + id, "SIZE " + size, id + size);
    }

    private ResponseEntity<String> svg(String title, String subtitle, String seed) {
        int h = Math.abs(seed.hashCode());
        String[] palettes = {
                "#6366f1,#8b5cf6", "#ec4899,#f97316", "#0ea5e9,#22d3ee",
                "#10b981,#84cc16", "#f59e0b,#ef4444", "#8b5cf6,#ec4899"
        };
        String[] colors = palettes[h % palettes.length].split(",");
        String svg = "<svg xmlns='http://www.w3.org/2000/svg' width='600' height='600' viewBox='0 0 600 600'>" +
                "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>" +
                "<stop offset='0%' stop-color='" + colors[0] + "'/><stop offset='100%' stop-color='" + colors[1] + "'/>" +
                "</linearGradient></defs>" +
                "<rect width='600' height='600' fill='url(#g)'/>" +
                "<circle cx='300' cy='240' r='110' fill='rgba(255,255,255,0.18)'/>" +
                "<rect x='190' y='260' width='220' height='180' rx='40' fill='rgba(255,255,255,0.22)'/>" +
                "<text x='300' y='235' font-family='Arial' font-size='34' font-weight='bold' fill='#ffffff' text-anchor='middle'>" + escape(title) + "</text>" +
                "<text x='300' y='500' font-family='Arial' font-size='24' fill='rgba(255,255,255,0.85)' text-anchor='middle'>" + escape(subtitle) + "</text>" +
                "<text x='300' y='545' font-family='Arial' font-size='18' fill='rgba(255,255,255,0.65)' text-anchor='middle'>mock placeholder · no external call</text>" +
                "</svg>";
        return ResponseEntity.ok().contentType(MediaType.valueOf("image/svg+xml")).body(svg);
    }

    private String escape(String s) {
        return s == null ? "" : s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
    }
}
