/**
 * Agent Server（LangGraph API）客户端。
 * 接口与参数严格对应 http://127.0.0.1:2024/openapi.json：
 *   POST /assistants/search                 body: AssistantSearchRequest
 *   POST /threads                           body: ThreadCreate
 *   GET  /threads/{thread_id}/state
 *   POST /threads/{thread_id}/runs/stream   body: RunCreateStreamingStateful（SSE）
 */

export const DEFAULT_BASE_URL = "http://127.0.0.1:2024";

export function normalizeBaseUrl(baseUrl) {
  return String(baseUrl || DEFAULT_BASE_URL).trim().replace(/\/+$/, "");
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
  const response = await fetch(`${normalizeBaseUrl(baseUrl)}/assistants/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await errorFromResponse(response);
  return response.json();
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
  const response = await fetch(`${normalizeBaseUrl(baseUrl)}/threads`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await errorFromResponse(response);
  return response.json();
}

/**
 * GET /threads/{thread_id}/state
 * 返回 { values, next, tasks, interrupts, checkpoint, ... }
 */
export async function getThreadState(baseUrl, threadId) {
  const url = `${normalizeBaseUrl(baseUrl)}/threads/${encodeURIComponent(threadId)}/state`;
  const response = await fetch(url, { method: "GET" });
  if (!response.ok) throw await errorFromResponse(response);
  return response.json();
}

/**
 * POST /threads/{thread_id}/runs/stream
 * body 采用 RunCreateStreamingStateful 的 snake_case 字段：
 *   assistant_id, input, command, stream_mode, stream_subgraphs ...
 * 解析 SSE：每个事件调用 onEvent({ event, data })，data 尽量 JSON.parse。
 */
export async function streamRun(baseUrl, threadId, payload, { onEvent, signal } = {}) {
  const url = `${normalizeBaseUrl(baseUrl)}/threads/${encodeURIComponent(threadId)}/runs/stream`;
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(payload),
    signal,
  });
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
    onEvent?.({ event, data });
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
