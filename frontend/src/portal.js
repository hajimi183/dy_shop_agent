/** 门户服务（账号/管理员/扫码绑定）客户端，开发环境经 Vite 代理到 8933。 */
import { authHeaders, clearSession } from "./session.js";

export const PORTAL_BASE =
  import.meta.env?.VITE_PORTAL_BASE_URL || "/portal-api";

async function parseResponse(response) {
  let payload = {};
  try {
    const text = await response.text();
    payload = text ? JSON.parse(text) : {};
  } catch {
    payload = {};
  }
  if (!response.ok) {
    if (response.status === 401) {
      clearSession();
    }
    const detail = payload?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : detail
          ? JSON.stringify(detail)
          : `HTTP ${response.status}`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return payload;
}

export async function portalRequest(path, { method = "GET", body } = {}) {
  const response = await fetch(`${PORTAL_BASE}${path}`, {
    method,
    headers: authHeaders(body ? { "Content-Type": "application/json" } : {}),
    body: body ? JSON.stringify(body) : undefined,
  });
  return parseResponse(response);
}

export async function login(username, password) {
  return portalRequest("/auth/login", {
    method: "POST",
    body: { username, password },
  });
}

export async function register(username, password, inviteCode) {
  return portalRequest("/auth/register", {
    method: "POST",
    body: { username, password, invite_code: inviteCode },
  });
}

export async function fetchMe() {
  return portalRequest("/auth/me");
}

export async function fetchBindStatus() {
  return portalRequest("/bind/status");
}

export async function startBind(provider) {
  return portalRequest("/bind/start", {
    method: "POST",
    body: { provider },
  });
}

export async function fetchBindTicket(ticketId) {
  return portalRequest(`/bind/tickets/${ticketId}`);
}

export async function confirmBindTicket(ticketId) {
  return portalRequest(`/bind/tickets/${ticketId}/confirm`, { method: "POST" });
}

export async function fetchBindQrBlob(ticketId) {
  const response = await fetch(`${PORTAL_BASE}/bind/tickets/${ticketId}/qr.png`, {
    headers: authHeaders(),
  });
  if (!response.ok) {
    if (response.status === 401) clearSession();
    const error = new Error(`二维码获取失败：HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return response.blob();
}

export async function adminListUsers() {
  return portalRequest("/admin/users");
}

export async function adminCreateUser(username, password) {
  return portalRequest("/admin/users", {
    method: "POST",
    body: { username, password },
  });
}

export async function adminListInvites() {
  return portalRequest("/admin/invites");
}

export async function adminCreateInvite(expiresHours = 168) {
  return portalRequest("/admin/invites", {
    method: "POST",
    body: { expires_hours: expiresHours },
  });
}
