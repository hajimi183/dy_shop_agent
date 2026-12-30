package com.aishop.platform.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;

@Entity
@Table(name = "mp_shop")
@Getter
@Setter
@NoArgsConstructor
public class MpShop {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String shopCode;
    private String name;
    private String platform;
    private Boolean enabled = true;
    /** AI 员工是否有权限操作该店铺（白名单） */
    private Boolean aiWhitelisted = false;
    private String contact;
    private LocalDateTime createdAt;
}
