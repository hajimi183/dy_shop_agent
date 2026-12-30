package com.aishop.product.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

/** 模特底图：与服装一样先打好标签，再按标签和配色规则搭配 */
@Entity
@Table(name = "prod_model_image")
@Getter
@Setter
@NoArgsConstructor
public class ProdModelImage {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String code;
    private String name;
    private String styleTag;
    private String color;
    private String season;
    private String imageUrl;
    private Boolean enabled = true;
}
