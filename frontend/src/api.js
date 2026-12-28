/**
 * Agent Server（LangGraph API）客户端。
 * 接口与参数严格对应 http://127.0.0.1:2024/openapi.json：
 *   POST /assistants/search                 body: AssistantSearchRequest
 *   POST /threads                           body: ThreadCreate
 *   GET  /threads/{thread_id}/state
 *   POST /threads/{thread_id}/runs/stream   body: RunCreateStreamingStateful（SSE）
 */

export const DEFAULT_BASE_URL = "http://127.0.0.1:2024";
const DEFAULT_REQUEST_TIMEOUT_MS = 15000;

export function normalizeBaseUrl(baseUrl) {
  return String(baseUrl || DEFAULT_BASE_URL).trim().replace(/\/+$/, "");
}

async function fetchWithTimeout(url, options = {}, timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } catch (err) {
    if (err?.name === "AbortError") {
      throw new Error(`请求超时（${Math.round(timeoutMs / 1000)} 秒）`);
    }
    throw new Error(`无法连接 Agent Server：${err?.message || err}`);
  } finally {
    clearTimeout(timer);
  }
}

async function parseJsonResponse(response) {
  const text = await response.text();
  if (!text) return {};
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(`Agent Server 返回了无法解析的响应：${text.slice(0, 200)}`);
  }
}

async function errorFromResponse(response) {
  let detail = "";
  try {
    const text = await response.text();
    try {
      const payload = JSON.parse(text);
      const value = payload.detail ?? payload;
      detail = typeof value === "string" ? value : JSON.stringify(value);
    } catch {
      detail = text;
    }
  } catch {
    detail = "";
  }
  const error = new Error(`HTTP ${response.status}${detail ? `：${detail}` : ""}`);
  error.status = response.status;
  return error;
}

/**
 * POST /assistants/search
 * @param {string} baseUrl
 * @param {{ graph_id?: string, limit?: number }} [options]
 */
export async function searchAssistants(baseUrl, options = {}) {
  const body = {};
  if (options.graph_id) body.graph_id = options.graph_id;
  if (options.limit) body.limit = options.limit;
  const response = await fetchWithTimeout(`${normalizeBaseUrl(baseUrl)}/assistants/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await errorFromResponse(response);
  return parseJsonResponse(response);
}

/**
 * POST /threads
 * @param {string} baseUrl
 * @param {{ metadata?: Record<string, unknown>, thread_id?: string }} [options]
 */
export async function createThread(baseUrl, options = {}) {
  const body = {};
  if (options.metadata) body.metadata = options.metadata;
  if (options.thread_id) body.thread_id = options.thread_id;
  const response = await fetchWithTimeout(`${normalizeBaseUrl(baseUrl)}/threads`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await errorFromResponse(response);
  return parseJsonResponse(response);
}

/**
 * GET /threads/{thread_id}/state
 * 返回 { values, next, tasks, interrupts, checkpoint, ... }
 */
export async function getThreadState(baseUrl, threadId) {
  const url = `${normalizeBaseUrl(baseUrl)}/threads/${encodeURIComponent(threadId)}/state`;
  const response = await fetchWithTimeout(url, { method: "GET" });
  if (!response.ok) throw await errorFromResponse(response);
  return parseJsonResponse(response);
}

/**
 * POST /threads/{thread_id}/runs/stream
 * body 采用 RunCreateStreamingStateful 的 snake_case 字段：
 *   assistant_id, input, command, stream_mode, stream_subgraphs ...
 * 解析 SSE：每个事件调用 onEvent({ event, data })，data 尽量 JSON.parse。
 */
export async function streamRun(baseUrl, threadId, payload, { onEvent, signal } = {}) {
  const url = `${normalizeBaseUrl(baseUrl)}/threads/${encodeURIComponent(threadId)}/runs/stream`;
  let response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(payload),
      signal,
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new Error(`无法连接 Agent Server：${err?.message || err}`);
  }
  if (!response.ok) throw await errorFromResponse(response);
  if (!response.body) throw new Error("当前浏览器不支持流式响应（ReadableStream）");

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const dispatch = (block) => {
    let event = "message";
    const dataLines = [];
    for (const rawLine of block.split(/\r?\n/)) {
      if (!rawLine || rawLine.startsWith(":")) continue;
      if (rawLine.startsWith("event:")) {
        event = rawLine.slice(6).trim();
      } else if (rawLine.startsWith("data:")) {
        let value = rawLine.slice(5);
        if (value.startsWith(" ")) value = value.slice(1);
        dataLines.push(value);
      }
    }
    if (!dataLines.length) return;
    const rawData = dataLines.join("\n");
    let data = rawData;
    try {
      data = JSON.parse(rawData);
    } catch {
      // 保留原始字符串
    }
    try {
      onEvent?.({ event, data });
    } catch (err) {
      console.error("处理流事件失败：", err);
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.search(/\r?\n\r?\n/);
      while (boundary !== -1) {
        const block = buffer.slice(0, boundary);
        const match = buffer.slice(boundary).match(/^\r?\n\r?\n/);
        buffer = buffer.slice(boundary + (match ? match[0].length : 2));
        if (block.trim()) dispatch(block);
        boundary = buffer.search(/\r?\n\r?\n/);
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) dispatch(buffer);
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // ignore
    }
  }
}
