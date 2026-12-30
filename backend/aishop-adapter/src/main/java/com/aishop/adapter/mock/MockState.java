package com.aishop.adapter.mock;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

/** 本地 Mock 外部系统的状态键值（故障开关、计数器） */
@Entity
@Table(name = "mock_state")
@Getter
@Setter
@NoArgsConstructor
public class MockState {
    @Id
    @Column(name = "state_key")
    private String stateKey;
    @Column(name = "state_value", length = 4000)
    private String stateValue;
}
