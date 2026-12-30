package com.aishop.trade.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.PageResult;
import com.aishop.trade.entity.TradeReturnApply;
import com.aishop.trade.repo.TradeReturnApplyRepository;
import jakarta.persistence.criteria.Predicate;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.util.StringUtils;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.ArrayList;
import java.util.List;

@RestController
@RequestMapping("/api/returns")
@RequiredArgsConstructor
public class ReturnController {
    private final TradeReturnApplyRepository returnRepo;

    @GetMapping
    public ApiResponse<PageResult<TradeReturnApply>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String batchNo,
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size) {
        Specification<TradeReturnApply> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            if (StringUtils.hasText(status)) {
                ps.add(cb.equal(root.get("status"), status));
            }
            if (StringUtils.hasText(batchNo)) {
                ps.add(cb.equal(root.get("batchNo"), batchNo));
            }
            if (StringUtils.hasText(keyword)) {
                String like = "%" + keyword.trim() + "%";
                ps.add(cb.or(cb.like(root.get("returnNo"), like), cb.like(root.get("orderNo"), like),
                        cb.like(root.get("styleName"), like), cb.like(root.get("waybillNo"), like)));
            }
            return ps.isEmpty() ? cb.conjunction() : cb.and(ps.toArray(new Predicate[0]));
        };
        int p = Math.max(page, 1);
        int s = Math.min(Math.max(size, 1), 200);
        Page<TradeReturnApply> result = returnRepo.findAll(spec, PageRequest.of(p - 1, s, Sort.by(Sort.Direction.DESC, "id")));
        return ApiResponse.ok(new PageResult<>(result.getContent(), result.getTotalElements(), p, s));
    }
}
