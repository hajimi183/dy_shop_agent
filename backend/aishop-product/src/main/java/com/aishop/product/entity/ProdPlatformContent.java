package com.aishop.product.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;
import java.util.Map;

@Entity
@Table(name = "prod_platform_content", uniqueConstraints = {
        @UniqueConstraint(name = "uk_content_style_platform", columnNames = {"style_id", "platform"})
})
@Getter
@Setter
@NoArgsConstructor
public class ProdPlatformContent {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private Long styleId;
    private String platform;
    private String title;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> attributes;

    private LocalDateTime createdAt;
}
