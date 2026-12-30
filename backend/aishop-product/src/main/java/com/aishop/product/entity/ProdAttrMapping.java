package com.aishop.product.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

/** 平台属性映射表：同一个颜色/季节在各平台叫法不同，由这一层负责翻译 */
@Entity
@Table(name = "prod_attr_mapping")
@Getter
@Setter
@NoArgsConstructor
public class ProdAttrMapping {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String platform;
    private String category;
    /** color / season / styleTag */
    private String attrKey;
    private String canonicalValue;
    private String platformAttrName;
    private String platformValue;
}
