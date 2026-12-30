package com.aishop.adapter.mock;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

/** Mock ERP 侧的权威库存 */
@Entity
@Table(name = "mock_ext_stock")
@Getter
@Setter
@NoArgsConstructor
public class MockExtStock {
    @Id
    private String skuCode;
    private Integer stock;
}
