<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { NButton, NConfigProvider, NInput } from "naive-ui";
import MarkdownIt from "markdown-it";
import {
  AlertCircle,
  ArrowUp,
  Bot,
  Brain,
  Check,
  ChevronRight,
  CircleCheck,
  CircleX,
  Copy,
  Loader2,
  LogOut,
  MessageSquareText,
  Package,
  Pencil,
  Plus,
  RefreshCw,
  Server,
  Shield,
  ShoppingBag,
  Sparkles,
  Square,
  Trash2,
  TriangleAlert,
  Truck,
  Wrench,
  X,
} from "lucide-vue-next";

import AdminPanel from "./components/AdminPanel.vue";
import AuthView from "./components/AuthView.vue";
import InterruptWizard from "./components/InterruptWizard.vue";
import QrLoginCard from "./components/QrLoginCard.vue";
import {
  createThread,
  DEFAULT_BASE_URL,
  deleteThread,
  getThreadState,
  searchAssistants,
  searchThreads,
  streamRun,
  updateThread,
} from "./api.js";
import { extractLoginQrInfo } from "./qr.js";
import { clearSession, setSession, token, user } from "./session.js";
import { fetchMe } from "./portal.js";

const md = new MarkdownIt({ html: false, linkify: true, breaks: true });

const themeOverrides = {
  common: {
    primaryColor: "#4f46e5",
    primaryColorHover: "#6366f1",
    primaryColorPressed: "#4338ca",
    primaryColorSuppl: "#6366f1",
    borderRadius: "10px",
    borderRadiusSmall: "8px",
    fontFamily:
      "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'HarmonyOS Sans SC', 'Microsoft YaHei UI', sans-serif",
  },
  Button: {
    fontWeight: "600",
    borderRadiusMedium: "10px",
    borderRadiusLarge: "12px",
  },
  Input: {
    borderRadius: "10px",
  },
};

const ASSISTANT_META = {
  main_agent: {
    title: "主 Agent",
    desc: "统筹商品、订单与视频任务",
    icon: Bot,
    tint: "indigo",
  },
  douyin_shop_agent: {
    title: "抖店 Agent",
    desc: "商品编辑 · 上下架 · 订单发货",
    icon: ShoppingBag,
    tint: "emerald",
  },
  video_agent: {
    title: "视频 Agent",
    desc: "短剧生产线 · 剧本/定妆照/分镜/成片确认",
    icon: Sparkles,
    tint: "amber",
  },
  video_pipeline: {
    title: "视频流水线",
    desc: "脚本 → 素材 → 合成 → 质检",
    icon: Package,
    tint: "rose",
  },
};

const SUGGESTIONS = [
  {
    icon: ShoppingBag,
    title: "看看售卖中的商品",
    text: "帮我看看现在售卖中的商品有哪些",
  },
  {
    icon: MessageSquareText,
    title: "修改商品价格",
    text: "把「超级无敌好用扳手」的价格改成 2 元",
  },
  {
    icon: Truck,
    title: "查看待发货订单",
    text: "列出所有待发货订单",
  },
  {
    icon: Sparkles,
    title: "做个商品短视频",
    text: "帮我为扳手生成一条 30 秒的带货短视频",
  },
];

const apiBaseUrl = ref(
  localStorage.getItem("ecom.apiBaseUrl") || DEFAULT_BASE_URL,
);
const assistants = ref([]);
const selectedAssistantId = ref(
  localStorage.getItem("ecom.assistantId") || "",
);
const loadingAssistants = ref(false);
const threadId = ref("");
const messages = ref([]);
const draft = ref("");
const running = ref(false);
const statusText = ref("就绪");
const errorText = ref("");
const pendingInterrupt = ref(null);
const runId = ref("");
const copied = ref(false);
const turnSummary = ref([]);
const processOverrides = ref({});
const chatEl = ref(null);
const composerEl = ref(null);
let activeRunController = null;

const threads = ref([]);
const loadingThreads = ref(false);
const showAdmin = ref(false);
const renamingId = ref("");
const renameDraft = ref("");

const selectedAssistant = computed(
  () =>
    assistants.value.find(
      (item) => item.assistant_id === selectedAssistantId.value,
    ) || null,
);

function metaFor(item) {
  if (!item) {
    return {
      title: "未选择助手",
      desc: "请连接 Agent Server 并选择助手",
      icon: Bot,
      tint: "indigo",
    };
  }
  return (
    ASSISTANT_META[item.graph_id] || {
      title: item.graph_id || "助手",
      desc: "自定义 Agent",
      icon: Bot,
      tint: "indigo",
    }
  );
}

const currentMeta = computed(() => metaFor(selectedAssistant.value));

const statusKind = computed(() => {
  if (errorText.value) return "error";
  if (pendingInterrupt.value) return "waiting";
  if (running.value) return "running";
  return "idle";
});

// 每一轮对话：用户气泡 + 思考过程步骤（工具调用/返回）+ turn_summary 中的最终回复
const turns = computed(() => {
  const processTurns = buildProcessTurns(messages.value);
  const summaryTurns = buildSummaryTurns(turnSummary.value);
  const count = Math.max(processTurns.length, summaryTurns.length);
  const result = [];
  for (let index = 0; index < count; index += 1) {
    const processTurn = processTurns[index] || {
      user: "",
      steps: [],
      fallbackReplies: [],
    };
    const summaryTurn = summaryTurns[index] || null;
    const replies = (summaryTurn
      ? summaryTurn.replies
      : processTurn.fallbackReplies
    ).filter((reply) => reply.content && reply.content.trim());
    const toolNames = [
      ...new Set(
        processTurn.steps
          .filter((step) => step.kind === "tool")
          .map((step) => step.name),
      ),
    ];
    const stuckCount = processTurn.steps.filter(
      (step) => step.status === "stuck",
    ).length;
    result.push({
      index,
      key: `turn-${index}`,
      user: (summaryTurn?.user || processTurn.user || "").trim(),
      steps: processTurn.steps,
      replies,
      stuckCount,
      processSummary: toolNames.length
        ? `调用 ${toolNames.join("、")}`
        : "思考整理",
    });
  }
  return result;
});

// 仅从最新一轮对话中提取登录二维码地址：主 Agent 可能通过 task 子 Agent 调用 shop_login，
// 工具名不一定是 shop_login，因此从工具返回和最终回复中统一识别二维码链接
const qrUrl = computed(() => {
  const list = turns.value;
  const turn = list[list.length - 1];
  if (!turn) return "";
  let current = "";
  for (const step of turn.steps) {
    if (step.kind !== "tool" || step.result == null) continue;
    const info = extractLoginQrInfo(step.result);
    if (info.qrUrl) current = info.qrUrl;
  }
  for (const reply of turn.replies) {
    const info = extractLoginQrInfo(reply.content);
    if (info.qrUrl) current = info.qrUrl;
  }
  return current;
});

const dismissedQrUrl = ref("");
const visibleQrUrl = computed(() =>
  qrUrl.value && qrUrl.value !== dismissedQrUrl.value ? qrUrl.value : "",
);

function dismissQr() {
  dismissedQrUrl.value = qrUrl.value;
}

function extractText(msg) {
  const content = msg?.content;
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((block) => {
        if (typeof block === "string") return block;
        if (block && typeof block === "object") {
          if (block.type === "text") return block.text || "";
          if (typeof block.text === "string") return block.text;
        }
        return "";
      })
      .filter(Boolean)
      .join("\n");
  }
  if (content == null) return "";
  return String(content);
}

function renderMarkdown(text) {
  return md.render(text || "");
}

function detectStuckPayload(raw) {
  try {
    const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
    if (!parsed || typeof parsed !== "object") return null;
    if (parsed.stuck === true) return parsed;
    if (parsed.result && typeof parsed.result === "object") {
      if (parsed.result.stuck === true) return parsed;
    }
  } catch {
    return null;
  }
  return null;
}

function normalizeSummaryContent(content) {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((block) => {
        if (typeof block === "string") return block;
        if (block && typeof block === "object") {
          if (block.type === "text") return block.text || "";
          if (typeof block.text === "string") return block.text;
        }
        return "";
      })
      .filter(Boolean)
      .join("\n");
  }
  if (content == null) return "";
  return String(content);
}

// 解析后端 turn_summary：按 human 分段，只保留可见消息（去掉工具调用与工具返回）
function buildSummaryTurns(summary) {
  if (!Array.isArray(summary)) return [];
  const list = [];
  let current = null;
  for (const item of summary) {
    if (!item || typeof item !== "object") continue;
    const role = item.role || item.type || "ai";
    const content = normalizeSummaryContent(item.content);
    if (role === "human") {
      current = { user: content, replies: [] };
      list.push(current);
      continue;
    }
    if (!current) {
      current = { user: "", replies: [] };
      list.push(current);
    }
    if (content.trim()) {
      current.replies.push({ role, content });
    }
  }
  return list;
}

// 解析完整 state.messages：按 human 分段，提取工具调用 / 返回等思考过程步骤
function buildProcessTurns(msgs) {
  if (!Array.isArray(msgs)) return [];
  const list = [];
  let current = null;
  const ensureTurn = () => {
    if (!current) {
      current = {
        user: "",
        steps: [],
        fallbackReplies: [],
        pendingByCallId: {},
      };
      list.push(current);
    }
    return current;
  };
  for (const msg of msgs) {
    if (!msg || typeof msg !== "object") continue;
    const type = msg.type;
    if (type === "system") continue;
    if (type === "human") {
      current = {
        user: extractText(msg),
        steps: [],
        fallbackReplies: [],
        pendingByCallId: {},
      };
      list.push(current);
      continue;
    }
    const turn = ensureTurn();
    if (type === "ai") {
      const text = extractText(msg);
      const calls = Array.isArray(msg.tool_calls) ? msg.tool_calls : [];
      if (calls.length) {
        if (text.trim()) {
          turn.steps.push({
            kind: "thought",
            key: `${msg.id || "ai"}-thought-${turn.steps.length}`,
            text,
          });
        }
        for (const call of calls) {
          const step = {
            kind: "tool",
            key: call.id || `${msg.id || "ai"}-call-${turn.steps.length}`,
            name: call.name || "tool",
            args: call.args ?? {},
            result: null,
            status: "pending",
          };
          turn.steps.push(step);
          if (call.id) turn.pendingByCallId[call.id] = step;
        }
      } else if (text.trim()) {
        turn.fallbackReplies.push({ role: "ai", content: text });
      }
      continue;
    }
    if (type === "tool") {
      const raw = msg.content;
      const rawText = typeof raw === "string" ? raw : extractText(msg);
      if (rawText.startsWith("Returning structured response:")) {
        turn.fallbackReplies.push({ role: "tool", content: rawText });
        continue;
      }
      const callId = msg.tool_call_id;
      const matched = callId ? turn.pendingByCallId[callId] : null;
      const stuckPayload = detectStuckPayload(raw);
      const status = stuckPayload
        ? "stuck"
        : msg.status === "error"
          ? "error"
          : "success";
      const stuckSummary = stuckPayload
        ? stuckPayload.result?.error ||
          stuckPayload.detail ||
          stuckPayload.error ||
          "工具卡住，需要查看诊断信息"
        : null;
      const screenshotText = stuckPayload?.result?.screenshot_text || "";
      if (matched) {
        matched.result = raw;
        matched.status = status;
        matched.stuckSummary = stuckSummary;
        matched.screenshotText = screenshotText;
        delete turn.pendingByCallId[callId];
      } else {
        turn.steps.push({
          kind: "tool",
          key: callId || `tool-result-${turn.steps.length}`,
          name: msg.name || "tool",
          args: null,
          result: raw,
          status,
          stuckSummary,
          screenshotText,
        });
      }
    }
  }
  for (const turn of list) delete turn.pendingByCallId;
  return list;
}

function isTurnActive(index) {
  return (
    index === turns.value.length - 1 &&
    (running.value || Boolean(pendingInterrupt.value))
  );
}

function isProcessOpen(turn, index) {
  const override = processOverrides.value[turn.key];
  if (override !== undefined) return override;
  return isTurnActive(index);
}

function toggleProcess(turn, index) {
  const currentlyOpen = isProcessOpen(turn, index);
  processOverrides.value = {
    ...processOverrides.value,
    [turn.key]: !currentlyOpen,
  };
}

function prettyText(value) {
  if (value == null) return "";
  if (typeof value === "string") {
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

async function loadAssistants() {
  loadingAssistants.value = true;
  errorText.value = "";
  try {
    const list = await searchAssistants(apiBaseUrl.value);
    assistants.value = Array.isArray(list) ? list : [];
    if (
      !assistants.value.some(
        (item) => item.assistant_id === selectedAssistantId.value,
      )
    ) {
      const preferred =
        assistants.value.find((item) => item.graph_id === "main_agent") ||
        assistants.value[0];
      selectedAssistantId.value = preferred?.assistant_id || "";
    }
    statusText.value = "就绪";
  } catch (err) {
    assistants.value = [];
    errorText.value = `连接 Agent Server 失败：${err.message}`;
    statusText.value = "未连接";
  } finally {
    loadingAssistants.value = false;
  }
}

function onBaseUrlChange() {
  localStorage.setItem("ecom.apiBaseUrl", apiBaseUrl.value);
  loadAssistants();
}

function selectAssistant(item) {
  if (running.value) return;
  selectedAssistantId.value = item.assistant_id;
  localStorage.setItem("ecom.assistantId", item.assistant_id);
}

function newThread() {
  if (running.value) return;
  threadId.value = "";
  messages.value = [];
  turnSummary.value = [];
  processOverrides.value = {};
  pendingInterrupt.value = null;
  runId.value = "";
  errorText.value = "";
  dismissedQrUrl.value = "";
  statusText.value = "已新建会话";
}

function threadTitle(thread) {
  const title = thread?.metadata?.title;
  return typeof title === "string" && title.trim() ? title.trim() : "新会话";
}

function threadTime(thread) {
  const raw = thread?.updated_at || thread?.created_at;
  if (!raw) return "";
  try {
    return new Date(raw).toLocaleString("zh-CN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  } catch {
    return "";
  }
}

async function loadThreads() {
  if (!token.value) return;
  loadingThreads.value = true;
  try {
    const list = await searchThreads(apiBaseUrl.value, { limit: 100 });
    threads.value = Array.isArray(list) ? list : [];
  } catch (err) {
    if (token.value) {
      errorText.value = `加载会话列表失败：${err.message || err}`;
    }
  } finally {
    loadingThreads.value = false;
  }
}

async function selectThread(thread) {
  if (running.value || !thread?.thread_id) return;
  if (thread.thread_id === threadId.value) return;
  errorText.value = "";
  statusText.value = "加载会话…";
  try {
    const state = await getThreadState(apiBaseUrl.value, thread.thread_id);
    threadId.value = thread.thread_id;
    messages.value = state?.values?.messages || [];
    turnSummary.value = state?.values?.turn_summary || [];
    processOverrides.value = {};
    pendingInterrupt.value =
      Array.isArray(state?.interrupts) && state.interrupts.length
        ? state.interrupts[0]
        : null;
    dismissedQrUrl.value = "";
    const assistantFromMeta = thread?.metadata?.assistant_id;
    if (
      assistantFromMeta &&
      assistants.value.some((item) => item.assistant_id === assistantFromMeta)
    ) {
      selectedAssistantId.value = assistantFromMeta;
    }
    statusText.value = pendingInterrupt.value ? "等待人工确认" : "就绪";
  } catch (err) {
    errorText.value = `加载会话失败：${err.message || err}`;
    statusText.value = "请求失败";
  }
}

function startRename(thread) {
  if (running.value) return;
  renamingId.value = thread.thread_id;
  renameDraft.value = threadTitle(thread);
  nextTick(() => {
    const input = document.querySelector(".thread-rename-input");
    input?.focus();
    input?.select();
  });
}

function cancelRename() {
  renamingId.value = "";
  renameDraft.value = "";
}

async function commitRename(thread) {
  if (renamingId.value !== thread.thread_id) return;
  const next = renameDraft.value.trim().slice(0, 50);
  cancelRename();
  if (!next || next === threadTitle(thread)) return;
  try {
    await updateThread(apiBaseUrl.value, thread.thread_id, {
      metadata: { title: next },
    });
    await loadThreads();
  } catch (err) {
    errorText.value = `重命名失败：${err.message || err}`;
  }
}

async function removeThread(thread) {
  if (running.value || !thread?.thread_id) return;
  if (!window.confirm(`确定删除会话「${threadTitle(thread)}」吗？`)) return;
  try {
    await deleteThread(apiBaseUrl.value, thread.thread_id);
    if (threadId.value === thread.thread_id) {
      newThread();
    }
    await loadThreads();
  } catch (err) {
    errorText.value = `删除会话失败：${err.message || err}`;
  }
}

function logout() {
  activeRunController?.abort();
  clearSession();
  assistants.value = [];
  threads.value = [];
  messages.value = [];
  turnSummary.value = [];
  threadId.value = "";
  pendingInterrupt.value = null;
  errorText.value = "";
  showAdmin.value = false;
}

async function bootstrap() {
  if (!token.value) return;
  try {
    const me = await fetchMe();
    setSession(token.value, me);
  } catch {
    if (!token.value) return;
  }
  loadAssistants();
  loadThreads();
}

async function onAuthed() {
  await bootstrap();
}

function useSuggestion(text) {
  draft.value = text;
  nextTick(() => {
    composerEl.value?.focus();
  });
}

function findInterrupt(data) {
  if (!data || typeof data !== "object") return null;
  const raw = data.__interrupt__;
  if (Array.isArray(raw) && raw.length) {
    const first = raw[0];
    if (first && typeof first === "object" && "value" in first) {
      return { id: first.id ?? null, value: first.value };
    }
    return { id: null, value: first };
  }
  if (data.type === "human_input_required") {
    return { id: null, value: data };
  }
  return null;
}

function describeUpdate(data) {
  if (!data || typeof data !== "object") return "";
  const keys = Object.keys(data);
  if (keys.includes("tools")) return "执行工具中…";
  if (keys.includes("model")) return "模型回复中…";
  if (keys.includes("agent")) return "整理结果中…";
  return "";
}

async function runStream(extraBody) {
  const body = {
    assistant_id: selectedAssistantId.value,
    stream_mode: ["updates", "values"],
    stream_subgraphs: false,
    ...extraBody,
  };
  if (!body.assistant_id) {
    throw new Error("未选择助手，请先连接 Agent Server 并选择 Agent");
  }
  pendingInterrupt.value = null;
  let seenInterrupt = null;
  const controller = new AbortController();
  activeRunController?.abort();
  activeRunController = controller;

  try {
    await streamRun(apiBaseUrl.value, threadId.value, body, {
      signal: controller.signal,
      onEvent: ({ event, data }) => {
        if (event === "metadata" && data && typeof data === "object") {
          if (data.run_id) runId.value = data.run_id;
          statusText.value = "运行中…";
          return;
        }
        if (event === "error") {
          const detail =
            data?.message || (typeof data === "string" ? data : prettyText(data));
          errorText.value = `运行出错：${detail}`;
          return;
        }
        const interrupt = findInterrupt(data);
        if (interrupt && !seenInterrupt) seenInterrupt = interrupt;

        if (
          event === "values" &&
          data &&
          typeof data === "object" &&
          Array.isArray(data.messages)
        ) {
          messages.value = data.messages;
          if (Array.isArray(data.turn_summary)) {
            turnSummary.value = data.turn_summary;
          }
          return;
        }
        if (event === "updates") {
          const hint = describeUpdate(data);
          if (hint) statusText.value = hint;
        }
      },
    });

    try {
      const state = await getThreadState(apiBaseUrl.value, threadId.value);
      if (state?.values?.messages) {
        messages.value = state.values.messages;
      }
      if (Array.isArray(state?.values?.turn_summary)) {
        turnSummary.value = state.values.turn_summary;
      }
      const interrupts = Array.isArray(state?.interrupts)
        ? state.interrupts
        : [];
      if (interrupts.length) {
        pendingInterrupt.value = interrupts[0];
        statusText.value = "等待人工确认";
      } else if (seenInterrupt) {
        pendingInterrupt.value = seenInterrupt;
        statusText.value = "等待人工确认";
      } else {
        statusText.value = "已完成";
      }
    } catch {
      if (seenInterrupt) {
        pendingInterrupt.value = seenInterrupt;
        statusText.value = "等待人工确认";
      } else {
        statusText.value = "已完成";
      }
    }
  } finally {
    if (activeRunController === controller) activeRunController = null;
  }
}

function stopRun() {
  if (!running.value) return;
  activeRunController?.abort();
  statusText.value = "正在停止…";
}

async function sendMessage(text) {
  const content = String(text ?? "").trim();
  if (!content || running.value) return;
  errorText.value = "";
  running.value = true;
  draft.value = "";
  resetComposerHeight();
  statusText.value = "创建会话…";
  try {
    if (!threadId.value) {
      const thread = await createThread(apiBaseUrl.value, {
        metadata: {
          title: content.slice(0, 30),
          assistant_id: selectedAssistantId.value,
        },
      });
      threadId.value = thread.thread_id;
      loadThreads();
    }
    messages.value = [
      ...messages.value,
      { type: "human", content, _local: true },
    ];
    statusText.value = "思考中…";
    await runStream({
      input: { messages: [{ role: "human", content }] },
    });
  } catch (err) {
    if (err?.name === "AbortError") {
      statusText.value = "已停止";
    } else {
      errorText.value = err.message || String(err);
      statusText.value = "请求失败";
    }
  } finally {
    running.value = false;
    if (token.value) loadThreads();
  }
}

async function handleInterruptResolve(resumeValue) {
  const previousInterrupt = pendingInterrupt.value;
  pendingInterrupt.value = null;
  if (running.value) return;
  running.value = true;
  errorText.value = "";
  statusText.value = "提交人工确认…";
  try {
    await runStream({ command: { resume: resumeValue } });
  } catch (err) {
    if (err?.name === "AbortError") {
      pendingInterrupt.value = previousInterrupt;
      statusText.value = "已停止";
    } else {
      errorText.value = err.message || String(err);
      statusText.value = "恢复失败";
    }
  } finally {
    running.value = false;
  }
}

function resetComposerHeight() {
  nextTick(() => {
    if (composerEl.value) composerEl.value.style.height = "auto";
  });
}

function autoGrow(event) {
  const el = event.target;
  el.style.height = "auto";
  el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
}

function onComposerKeydown(event) {
  if (event.key !== "Enter") return;
  if (event.shiftKey || event.isComposing) return;
  event.preventDefault();
  sendMessage(draft.value);
}

function scrollToBottom() {
  nextTick(() => {
    if (chatEl.value) {
      chatEl.value.scrollTop = chatEl.value.scrollHeight;
    }
  });
}

watch([messages, running, pendingInterrupt], scrollToBottom, { deep: true });

onMounted(() => {
  bootstrap();
});

onBeforeUnmount(() => {
  activeRunController?.abort();
});
</script>

<template>
  <n-config-provider :theme-overrides="themeOverrides" abstract>
    <AuthView v-if="!token" @authed="onAuthed" />
    <div v-else class="app">
      <!-- 左侧栏 -->
      <aside class="sidebar">
        <div class="brand">
          <div class="brand-logo">
            <Sparkles :size="20" />
          </div>
          <div class="brand-text">
            <div class="brand-name">抖店 Agent</div>
            <div class="brand-sub">Douyin Shop Console</div>
          </div>
        </div>

        <div class="account-box">
          <div class="account-row">
            <span class="account-avatar">{{ (user?.username || "U").slice(0, 1).toUpperCase() }}</span>
            <span class="account-name">{{ user?.username || "未登录" }}</span>
            <span v-if="user?.role === 'admin'" class="account-role">管理员</span>
            <button
              v-if="user?.role === 'admin'"
              type="button"
              class="icon-ghost account-action"
              title="用户与邀请码管理"
              @click="showAdmin = true"
            >
              <Shield :size="15" />
            </button>
            <button
              type="button"
              class="icon-ghost account-action"
              title="退出登录"
              @click="logout"
            >
              <LogOut :size="15" />
            </button>
          </div>
          <div class="account-tip">
            登录态在对话中按需获取二维码，扫码后自动绑定当前账号。
          </div>
        </div>

        <n-button
          type="primary"
          block
          size="large"
          class="new-chat-btn"
          :disabled="running"
          @click="newThread"
        >
          <template #icon>
            <Plus :size="18" />
          </template>
          新建会话
        </n-button>

        <div class="side-section">
          <div class="side-label side-label-row">
            <span>会话记录</span>
            <button
              type="button"
              class="link-btn"
              :disabled="loadingThreads || running"
              @click="loadThreads"
            >
              <RefreshCw :size="12" :class="{ spin: loadingThreads }" />
              刷新
            </button>
          </div>
          <div class="thread-list">
            <div
              v-for="item in threads"
              :key="item.thread_id"
              class="thread-item"
              :class="{ active: item.thread_id === threadId, disabled: running }"
              @click="selectThread(item)"
            >
              <template v-if="renamingId === item.thread_id">
                <input
                  v-model="renameDraft"
                  class="thread-rename-input"
                  maxlength="50"
                  @click.stop
                  @keydown.enter.prevent="commitRename(item)"
                  @keydown.esc.prevent="cancelRename"
                  @blur="commitRename(item)"
                />
              </template>
              <template v-else>
                <div class="thread-item-main">
                  <span class="thread-item-title">{{ threadTitle(item) }}</span>
                  <span class="thread-item-time">{{ threadTime(item) }}</span>
                </div>
                <div class="thread-item-actions" @click.stop>
                  <button
                    type="button"
                    class="icon-ghost"
                    title="重命名"
                    :disabled="running"
                    @click="startRename(item)"
                  >
                    <Pencil :size="13" />
                  </button>
                  <button
                    type="button"
                    class="icon-ghost danger"
                    title="删除会话"
                    :disabled="running"
                    @click="removeThread(item)"
                  >
                    <Trash2 :size="13" />
                  </button>
                </div>
              </template>
            </div>
            <div v-if="!threads.length" class="assistant-empty">
              {{ loadingThreads ? "加载中…" : "暂无历史会话" }}
            </div>
          </div>
        </div>

        <div class="side-section">
          <div class="side-label">选择助手</div>
          <div class="assistant-list">
            <button
              v-for="item in assistants"
              :key="item.assistant_id"
              type="button"
              class="assistant-card"
              :class="[
                `tint-${metaFor(item).tint}`,
                { active: item.assistant_id === selectedAssistantId },
              ]"
              :disabled="running"
              @click="selectAssistant(item)"
            >
              <span class="assistant-icon">
                <component :is="metaFor(item).icon" :size="18" />
              </span>
              <span class="assistant-info">
                <span class="assistant-name">{{ metaFor(item).title }}</span>
                <span class="assistant-desc">{{ metaFor(item).desc }}</span>
              </span>
              <Check
                v-if="item.assistant_id === selectedAssistantId"
                :size="15"
                class="assistant-check"
              />
            </button>
            <div v-if="!assistants.length" class="assistant-empty">
              {{ loadingAssistants ? "连接中…" : "暂无可用助手" }}
            </div>
          </div>
        </div>

        <div class="side-section">
          <div class="side-label">连接设置</div>
          <div class="server-box">
            <div class="server-row">
              <Server :size="14" />
              <span>Agent Server</span>
            </div>
            <n-input
              v-model:value="apiBaseUrl"
              size="small"
              placeholder="http://127.0.0.1:2024"
              @change="onBaseUrlChange"
            />
            <div class="server-status">
              <span
                class="dot"
                :class="assistants.length ? 'ok' : 'bad'"
              ></span>
              <span class="server-status-text">
                {{
                  assistants.length
                    ? `已连接 · ${assistants.length} 个助手`
                    : "未连接"
                }}
              </span>
              <button
                type="button"
                class="link-btn"
                :disabled="loadingAssistants"
                @click="loadAssistants"
              >
                <RefreshCw
                  :size="12"
                  :class="{ spin: loadingAssistants }"
                />
                刷新
              </button>
            </div>
          </div>
        </div>

        <div class="sidebar-spacer"></div>
      </aside>

      <!-- 主区域 -->
      <main class="main">
        <header class="chat-header">
          <div class="chat-title">
            <div class="chat-title-row">
              <h1>{{ currentMeta.title }}</h1>
              <span v-if="selectedAssistant" class="graph-chip">
                {{ selectedAssistant.graph_id }}
              </span>
            </div>
            <p>{{ currentMeta.desc }}</p>
          </div>
          <div class="chat-header-right">
            <span class="status-pill" :class="statusKind">
              <span class="dot"></span>
              {{ statusText }}
            </span>
          </div>
        </header>

        <div v-if="errorText" class="error-toast">
          <AlertCircle :size="16" />
          <span>{{ errorText }}</span>
          <button
            type="button"
            class="icon-ghost"
            @click="errorText = ''"
          >
            <X :size="14" />
          </button>
        </div>

        <QrLoginCard
          v-if="visibleQrUrl"
          :url="visibleQrUrl"
          @close="dismissQr"
        />

        <div ref="chatEl" class="messages">
          <div class="messages-inner">
            <div v-if="!turns.length" class="welcome">
              <div class="welcome-glow"></div>
              <div class="welcome-badge">
                <Sparkles :size="26" />
              </div>
              <h2>开始和你的抖店 Agent 对话</h2>
              <p class="welcome-sub">
                商品查询、改价改库存、上下架、订单发货，一句话就能操作。
                涉及关键信息时会先让你逐个确认，避免误操作。
              </p>
              <div class="suggestions">
                <button
                  v-for="item in SUGGESTIONS"
                  :key="item.title"
                  type="button"
                  class="suggestion"
                  @click="useSuggestion(item.text)"
                >
                  <span class="suggestion-icon">
                    <component :is="item.icon" :size="18" />
                  </span>
                  <span class="suggestion-info">
                    <strong>{{ item.title }}</strong>
                    <span>{{ item.text }}</span>
                  </span>
                  <ChevronRight :size="16" class="suggestion-arrow" />
                </button>
              </div>
            </div>

            <div v-for="turn in turns" :key="turn.key" class="turn">
              <!-- 用户消息 -->
              <div v-if="turn.user" class="msg-row user">
                <div class="bubble user-bubble">{{ turn.user }}</div>
              </div>

              <!-- 思考过程（工具调用 / 返回），执行中展开，完成后收起，可通过开关查看 -->
              <div v-if="turn.steps.length" class="msg-row assistant process-row">
                <div
                  class="avatar ai-avatar"
                  :class="{ thinking: isTurnActive(turn.index) }"
                >
                  <Sparkles :size="17" />
                </div>
                <div class="assistant-content">
                  <div
                    class="process-card"
                    :class="{ open: isProcessOpen(turn, turn.index) }"
                  >
                    <button
                      type="button"
                      class="process-head"
                      @click="toggleProcess(turn, turn.index)"
                    >
                      <span class="process-leading">
                        <Loader2
                          v-if="isTurnActive(turn.index)"
                          :size="15"
                          class="spin"
                        />
                        <Brain v-else :size="15" />
                      </span>
                      <span class="process-title">
                        <span class="process-name">
                          {{
                            isTurnActive(turn.index)
                              ? "正在思考中…"
                              : "思考过程"
                          }}
                        </span>
                        <span class="process-sub">
                          {{ turn.steps.length }} 步 ·
                          {{ turn.processSummary }}
                        </span>
                        <span
                          v-if="turn.stuckCount"
                          class="process-stuck-badge"
                        >
                          <TriangleAlert :size="11" />
                          {{ turn.stuckCount }} 个卡住诊断
                        </span>
                      </span>
                      <span
                        class="process-switch"
                        :class="{ on: isProcessOpen(turn, turn.index) }"
                        role="switch"
                        :aria-checked="isProcessOpen(turn, turn.index)"
                        :title="
                          isProcessOpen(turn, turn.index)
                            ? '收起思考过程'
                            : '显示思考过程'
                        "
                      >
                        <span class="switch-knob"></span>
                      </span>
                    </button>

                    <div
                      v-if="isProcessOpen(turn, turn.index)"
                      class="process-body"
                    >
                      <div
                        v-for="(step, stepIndex) in turn.steps"
                        :key="step.key || stepIndex"
                        class="process-step"
                        :class="[step.kind, step.kind === 'tool' ? step.status : '']"
                      >
                        <template v-if="step.kind === 'thought'">
                          <span class="step-dot thought"></span>
                          <div class="step-main">
                            <p class="step-thought">{{ step.text }}</p>
                          </div>
                        </template>
                        <template v-else>
                          <span class="step-dot" :class="step.status"></span>
                          <div class="step-main">
                            <div class="step-head">
                              <span class="tool-chip">
                                <Wrench :size="12" />
                                {{ step.name }}
                              </span>
                              <span class="step-status" :class="step.status">
                                <Loader2
                                  v-if="
                                    step.status === 'pending' &&
                                    isTurnActive(turn.index)
                                  "
                                  :size="12"
                                  class="spin"
                                />
                                <TriangleAlert
                                  v-else-if="step.status === 'stuck'"
                                  :size="13"
                                />
                                <CircleCheck
                                  v-else-if="step.status === 'success'"
                                  :size="13"
                                />
                                <CircleX
                                  v-else-if="step.status === 'error'"
                                  :size="13"
                                />
                                {{
                                  step.status === "pending"
                                    ? isTurnActive(turn.index)
                                      ? "执行中"
                                      : "未返回"
                                    : step.status === "error"
                                      ? "失败"
                                      : step.status === "stuck"
                                        ? "卡住"
                                        : "完成"
                                }}
                              </span>
                            </div>
                            <div
                              v-if="
                                step.status === 'stuck' && step.stuckSummary
                              "
                              class="step-stuck-note"
                            >
                              <TriangleAlert :size="13" />
                              <span>{{ step.stuckSummary }}</span>
                            </div>
                            <details
                              v-if="step.screenshotText"
                              class="step-details stuck"
                            >
                              <summary>截图文字说明</summary>
                              <pre class="step-code">{{ step.screenshotText }}</pre>
                            </details>
                            <details
                              v-if="
                                step.args !== null && step.args !== undefined
                              "
                              class="step-details"
                            >
                              <summary>调用参数</summary>
                              <pre class="step-code">{{ prettyText(step.args) }}</pre>
                            </details>
                            <details
                              v-if="
                                step.result !== null &&
                                step.result !== undefined
                              "
                              class="step-details"
                            >
                              <summary>返回结果</summary>
                              <pre class="step-code">{{
                                prettyText(step.result)
                              }}</pre>
                            </details>
                          </div>
                        </template>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <!-- 最终回复：只显示后端 turn_summary 里的可见消息 -->
              <div
                v-for="(reply, replyIndex) in turn.replies"
                :key="`${turn.key}-reply-${replyIndex}`"
                class="msg-row assistant"
              >
                <div class="avatar ai-avatar">
                  <Sparkles :size="17" />
                </div>
                <div class="assistant-content">
                  <div
                    class="bubble ai-bubble md-body"
                    v-html="renderMarkdown(reply.content)"
                  ></div>
                </div>
              </div>

              <!-- 正在思考且尚未产生步骤和回复时的占位气泡 -->
              <div
                v-if="
                  isTurnActive(turn.index) &&
                  !turn.replies.length &&
                  !turn.steps.length
                "
                class="msg-row assistant"
              >
                <div class="avatar ai-avatar">
                  <Sparkles :size="17" />
                </div>
                <div class="bubble ai-bubble typing-bubble">
                  <span class="typing-dots">
                    <i></i><i></i><i></i>
                  </span>
                  <span class="typing-text">{{ statusText }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        <footer class="composer-wrap">
          <div class="composer-box" :class="{ disabled: running }">
            <textarea
              ref="composerEl"
              v-model="draft"
              rows="1"
              class="composer-input"
              placeholder="输入你要做的事，例如：把「超级无敌好用扳手」价格改成 2 元"
              :disabled="running"
              @input="autoGrow"
              @keydown="onComposerKeydown"
            ></textarea>
            <div class="composer-bar">
              <span class="composer-hint">
                <kbd>Enter</kbd> 发送 · <kbd>Shift</kbd> + <kbd>Enter</kbd> 换行
              </span>
              <div class="composer-right">
                <span v-if="selectedAssistant" class="agent-pill">
                  <component
                    :is="currentMeta.icon"
                    :size="14"
                    :class="{ spin: running }"
                  />
                  {{ currentMeta.title }}
                </span>
                <button
                  type="button"
                  class="send-btn"
                  :class="{ stopping: running }"
                  :title="running ? '停止运行' : '发送'"
                  :aria-label="running ? '停止运行' : '发送'"
                  :disabled="!running && !draft.trim()"
                  @click="running ? stopRun() : sendMessage(draft)"
                >
                  <Square v-if="running" :size="16" fill="currentColor" />
                  <ArrowUp v-else :size="18" />
                </button>
              </div>
            </div>
          </div>
          <p class="composer-note">
            价格、库存、商品 ID、物流单号等关键信息会先弹窗让你逐个确认，确认后才真正执行。
          </p>
        </footer>
      </main>

      <InterruptWizard
        v-if="pendingInterrupt"
        :interrupt="pendingInterrupt"
        :submitting="running"
        @resolve="handleInterruptResolve"
      />
    </div>

    <AdminPanel v-if="showAdmin" @close="showAdmin = false" />
  </n-config-provider>
</template>

<style scoped>
.account-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(79, 70, 229, 0.06);
  border: 1px solid rgba(99, 102, 241, 0.14);
  margin-bottom: 4px;
}
.account-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.account-avatar {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: linear-gradient(135deg, #6366f1, #4f46e5);
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.account-name {
  flex: 1;
  font-size: 13px;
  font-weight: 600;
  color: #1e293b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.account-role {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  background: #e0e7ff;
  color: #3730a3;
}
.account-action {
  color: #64748b;
}
.account-tip {
  font-size: 11px;
  color: #64748b;
  line-height: 1.5;
}
.side-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.thread-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 200px;
  overflow-y: auto;
}
.thread-item {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 7px 8px;
  border-radius: 9px;
  cursor: pointer;
  border: 1px solid transparent;
}
.thread-item:hover {
  background: #f1f5f9;
}
.thread-item.active {
  background: #eef2ff;
  border-color: rgba(99, 102, 241, 0.25);
}
.thread-item.disabled {
  cursor: not-allowed;
  opacity: 0.6;
}
.thread-item-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.thread-item-title {
  font-size: 12.5px;
  color: #334155;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.thread-item-time {
  font-size: 10.5px;
  color: #94a3b8;
}
.thread-item-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
}
.thread-item:hover .thread-item-actions,
.thread-item.active .thread-item-actions {
  opacity: 1;
}
.thread-item-actions .icon-ghost {
  border: none;
  background: transparent;
  color: #64748b;
  cursor: pointer;
  padding: 2px;
  border-radius: 4px;
}
.thread-item-actions .icon-ghost.danger:hover {
  color: #dc2626;
}
.thread-rename-input {
  width: 100%;
  height: 26px;
  border: 1px solid #6366f1;
  border-radius: 6px;
  padding: 0 6px;
  font-size: 12.5px;
  outline: none;
}
</style>
