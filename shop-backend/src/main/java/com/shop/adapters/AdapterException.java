package com.shop.adapters;

public class AdapterException extends RuntimeException {
    public final boolean external;
    public final String code;

    public AdapterException(String message, boolean external, String code) {
        super(message);
        this.external = external;
        this.code = code;
    }

    public AdapterException(String message, boolean external) {
        this(message, external, "");
    }
}
