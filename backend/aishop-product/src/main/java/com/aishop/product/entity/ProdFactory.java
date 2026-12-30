package com.aishop.product.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;

@Entity
@Table(name = "prod_factory")
@Getter
@Setter
@NoArgsConstructor
public class ProdFactory {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String factoryCode;
    private String name;
    private String sourceUrl;
    private Boolean enabled = true;
    private LocalDateTime lastScanAt;
    private LocalDateTime createdAt;
}
