import { ref } from "vue";

function loadUser() {
  try {
    return JSON.parse(localStorage.getItem("ecom.user") || "null");
  } catch {
    return null;
  }
}

export const token = ref(localStorage.getItem("ecom.token") || "");
export const user = ref(loadUser());

export function setSession(newToken, newUser) {
  token.value = newToken || "";
  user.value = newUser || null;
  if (newToken) {
    localStorage.setItem("ecom.token", newToken);
  } else {
    localStorage.removeItem("ecom.token");
  }
  if (newUser) {
    localStorage.setItem("ecom.user", JSON.stringify(newUser));
  } else {
    localStorage.removeItem("ecom.user");
  }
}

export function clearSession() {
  setSession("", null);
}

export function authHeaders(extra = {}) {
  const headers = { ...extra };
  if (token.value) headers.Authorization = `Bearer ${token.value}`;
  return headers;
}
