package com.aishop.product.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

/** 标题词库 */
@Entity
@Table(name = "prod_title_lexicon")
@Getter
@Setter
@NoArgsConstructor
public class ProdTitleLexicon {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** null 表示通用词 */
    private String category;
    private String keyword;
    private Integer weight = 1;
    /** PREFIX / CORE / SUFFIX */
    private String position;
    private Boolean enabled = true;
}
