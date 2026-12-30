package com.aishop.common;

import lombok.Getter;

@Getter
public class BizException extends RuntimeException {
    private final String code;

    public BizException(String message) {
        super(codeOrDefault(null, message));
        this.code = "BIZ_ERROR";
    }

    public BizException(String code, String message) {
        super(codeOrDefault(code, message));
        this.code = code == null ? "BIZ_ERROR" : code;
    }

    private static String codeOrDefault(String code, String message) {
        return message == null ? (code == null ? "业务异常" : code) : message;
    }
}
