function parseJsonSafe(value) {
  if (typeof value !== "string") return value;
  const text = value.trim();
  if (!text || (text[0] !== "{" && text[0] !== "[")) return value;
  try {
    return JSON.parse(text);
  } catch {
    return value;
  }
}

// 从 shop_login 工具返回中提取登录二维码信息（兼容字符串/对象/嵌套结构）
export function extractLoginQrInfo(raw) {
  const info = { qrUrl: "", authenticated: false };
  const seen = new Set();
  const walk = (value, depth) => {
    if (depth > 8 || value == null) return;
    const parsed = parseJsonSafe(value);
    if (parsed !== value) {
      walk(parsed, depth + 1);
      return;
    }
    if (typeof value === "string") {
      if (!info.qrUrl) {
        const match = value.match(
          /https?:\/\/[^\s"'<>`]+(?:login-qr|Signature=)[^\s"'<>`]*/i,
        );
        if (match) info.qrUrl = match[0].replace(/[),.;\]`]+$/, "");
      }
      return;
    }
    if (typeof value !== "object" || seen.has(value)) return;
    seen.add(value);
    if (Array.isArray(value)) {
      for (const item of value) walk(item, depth + 1);
      return;
    }
    if (
      typeof value.qr_url === "string" &&
      /^https?:\/\//i.test(value.qr_url.trim())
    ) {
      info.qrUrl = value.qr_url.trim();
    }
    if (value.authenticated === true) info.authenticated = true;
    for (const [key, child] of Object.entries(value)) {
      if (key === "qr_url") continue;
      walk(child, depth + 1);
    }
  };
  walk(raw, 0);
  return info;
}
