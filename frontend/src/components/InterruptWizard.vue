<script setup>
import { computed, reactive, ref, watch } from "vue";
import { NButton, NInput, NModal } from "naive-ui";
import MarkdownIt from "markdown-it";
import {
  AlertCircle,
  Check,
  ChevronLeft,
  ChevronRight,
  Clapperboard,
  FileJson,
  FileText,
  Film,
  Image as ImageIcon,
  LockKeyhole,
  Pencil,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  ThumbsDown,
} from "lucide-vue-next";

const props = defineProps({
  interrupt: {
    type: Object,
    required: true,
  },
  submitting: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits(["resolve"]);

const md = new MarkdownIt({ html: false, linkify: true, breaks: true });

const value = computed(() => props.interrupt?.value ?? {});
const isHumanInput = computed(
  () =>
    value.value?.type === "human_input_required" &&
    Array.isArray(value.value?.fields) &&
    value.value.fields.length > 0,
);

// 短剧生产线（drama_pipeline）四类中断：剧本、定妆照、分镜首帧、成片审核
const DRAMA_KINDS = new Set([
  "drama_script_confirmation",
  "portrait_confirmation",
  "storyboard_confirmation",
  "drama_final_review",
]);
const DRAMA_META = {
  drama_script_confirmation: {
    label: "剧本确认",
    title: "请确认短剧剧本",
    icon: FileText,
  },
  portrait_confirmation: {
    label: "定妆照确认",
    title: "请确认角色定妆照",
    icon: ImageIcon,
  },
  storyboard_confirmation: {
    label: "分镜首帧确认",
    title: "请确认分镜与首帧图",
    icon: Clapperboard,
  },
  drama_final_review: {
    label: "成片审核",
    title: "请审核短剧成片",
    icon: Film,
  },
};

const dramaKind = computed(() =>
  DRAMA_KINDS.has(value.value?.kind) ? value.value.kind : "",
);
const isDrama = computed(() => Boolean(dramaKind.value));
const dramaMeta = computed(
  () => DRAMA_META[dramaKind.value] || DRAMA_META.drama_script_confirmation,
);
const dramaIcon = computed(() => dramaMeta.value.icon);
const dramaLabel = computed(() => dramaMeta.value.label);
const isFinalReview = computed(() => dramaKind.value === "drama_final_review");

const editedMarkdown = ref("");
const editingMarkdown = ref(false);
const dramaFeedback = ref("");

const scriptHtml = computed(() =>
  md.render(String(value.value?.script_markdown || "")),
);
const storyboardHtml = computed(() =>
  md.render(String(value.value?.storyboard_markdown || "")),
);

const portraitItems = computed(() => {
  const urls = value.value?.portrait_urls || {};
  const paths = value.value?.portrait_paths || {};
  const names = Array.from(
    new Set([...Object.keys(urls), ...Object.keys(paths)]),
  );
  return names.map((name) => ({
    name,
    url: urls[name] || "",
    path: paths[name] || "",
  }));
});

const keyframeItems = computed(() => {
  const urls = value.value?.keyframe_urls || {};
  const paths = Array.isArray(value.value?.keyframe_paths)
    ? value.value.keyframe_paths
    : [];
  const ids = new Set(Object.keys(urls));
  for (const item of paths) {
    const base = String(item).split(/[\\/]/).pop() || "";
    const id = base.replace(/\.png$/i, "");
    if (id) ids.add(id);
  }
  return [...ids].sort().map((shotId) => ({
    shotId,
    url: urls[shotId] || "",
  }));
});

function formatDuration(seconds) {
  const total = Number(seconds);
  if (!Number.isFinite(total) || total <= 0) return "未知";
  return `${total.toFixed(1)} 秒`;
}

// 只逐个询问「模型给了建议值」或「必填」的字段，避免无关字段打扰
const askFields = computed(() => {
  if (!isHumanInput.value) return [];
  const fields = value.value.fields.filter(
    (field) => field.required || field.proposed !== undefined,
  );
  return fields.length ? fields : value.value.fields;
});

const stepIndex = ref(0);
const drafts = reactive({});
const parsedValues = reactive({});
const errorText = ref("");
const genericJson = ref("{}");

const currentField = computed(() => askFields.value[stepIndex.value] || null);
const totalSteps = computed(() => askFields.value.length);
const isLastStep = computed(() => stepIndex.value >= totalSteps.value - 1);
const progressPercent = computed(() =>
  totalSteps.value ? ((stepIndex.value + 1) / totalSteps.value) * 100 : 0,
);

function initialDraft(field) {
  const proposed = field.proposed;
  if (proposed === undefined || proposed === null) return "";
  if (field.type === "array" || typeof proposed === "object") {
    return JSON.stringify(proposed, null, 2);
  }
  return String(proposed);
}

function reset() {
  stepIndex.value = 0;
  errorText.value = "";
  genericJson.value = "{}";
  editingMarkdown.value = false;
  dramaFeedback.value = "";
  editedMarkdown.value = String(value.value?.script_markdown || "");
  for (const key of Object.keys(drafts)) delete drafts[key];
  for (const key of Object.keys(parsedValues)) delete parsedValues[key];
  for (const field of askFields.value) {
    drafts[field.name] = initialDraft(field);
  }
  if (!isHumanInput.value && !isDrama.value) {
    genericJson.value = JSON.stringify(value.value ?? {}, null, 2);
  }
}

watch(() => props.interrupt, reset, { immediate: true, deep: true });

function parseField(field, rawInput) {
  const raw = rawInput ?? "";
  const text = String(raw).trim();
  if (field.type === "integer" || field.type === "number") {
    if (text === "") return { empty: true, value: null };
    const num = Number(text);
    if (!Number.isFinite(num)) throw new Error("请输入有效数字");
    if (field.type === "integer" && !Number.isInteger(num)) {
      throw new Error("请输入整数");
    }
    return { empty: false, value: num };
  }
  if (field.type === "array") {
    if (text === "") return { empty: true, value: [] };
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch {
      // 兼容直接粘贴：platform_item_ids 可按空格/逗号分隔；图片路径/URL 可按换行或逗号分隔（每行一个）
      const separator =
        field.name === "platform_item_ids" ? /[\s,，]+/ : /\r?\n|[,，]/;
      parsed = text
        .split(separator)
        .map((item) => item.trim().replace(/^["']|["']$/g, ""))
        .filter(Boolean);
    }
    if (!Array.isArray(parsed)) throw new Error("请输入 JSON 数组或每行一个值");
    return { empty: parsed.length === 0, value: parsed };
  }
  if (field.type === "object") {
    if (text === "") return { empty: true, value: {} };
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch {
      throw new Error('请输入 JSON 对象，例如 {"型号": "LY-001"}');
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error('请输入 JSON 对象，例如 {"型号": "LY-001"}');
    }
    return { empty: Object.keys(parsed).length === 0, value: parsed };
  }
  if (text === "") return { empty: true, value: "" };
  return { empty: false, value: text };
}

function formatProposed(proposed) {
  if (proposed === "") return "（空字符串，表示清空）";
  if (typeof proposed === "object") return JSON.stringify(proposed, null, 2);
  return String(proposed);
}

function inputType(field) {
  if (
    field.type === "array" ||
    field.type === "object" ||
    field.name === "skus"
  ) {
    return "textarea";
  }
  return "text";
}

function goPrev() {
  if (stepIndex.value <= 0) return;
  errorText.value = "";
  stepIndex.value -= 1;
}

function goNext() {
  errorText.value = "";
  const field = currentField.value;
  if (!field) return;
  try {
    const parsed = parseField(field, drafts[field.name]);
    if (field.required && parsed.empty) {
      throw new Error(`「${field.label}」为必填项`);
    }
    parsedValues[field.name] = parsed;
  } catch (err) {
    errorText.value = err.message || String(err);
    return;
  }
  if (!isLastStep.value) {
    stepIndex.value += 1;
    return;
  }
  submitAnswers();
}

function submitAnswers() {
  const fieldsObj = {};
  for (const field of askFields.value) {
    const parsed = parsedValues[field.name];
    if (!parsed) continue;
    if (!parsed.empty) fieldsObj[field.name] = parsed.value;
    else if (field.proposed === "") fieldsObj[field.name] = "";
  }
  if (!Object.keys(fieldsObj).length) {
    emit("resolve", { action: "confirm" });
  } else {
    emit("resolve", { fields: fieldsObj });
  }
}

function cancel() {
  emit("resolve", { action: "cancel" });
}

function submitGeneric() {
  errorText.value = "";
  try {
    const parsed = JSON.parse(genericJson.value);
    emit("resolve", parsed);
  } catch (err) {
    errorText.value = `请输入合法的 JSON：${err.message}`;
  }
}

// ===== 短剧生产线中断的恢复动作（对应后端 ConfirmationResponse / FinalReviewResponse）=====
function approveDrama() {
  errorText.value = "";
  if (dramaKind.value === "drama_script_confirmation") {
    const edited = editedMarkdown.value.trim();
    const original = String(value.value?.script_markdown || "").trim();
    if (edited && edited !== original) {
      emit("resolve", { decision: "approve", edited_markdown: edited });
    } else {
      emit("resolve", { decision: "approve" });
    }
    return;
  }
  emit("resolve", { decision: "approve" });
}

function reviseDrama() {
  errorText.value = "";
  const feedback = dramaFeedback.value.trim();
  if (!feedback) {
    errorText.value = isFinalReview.value
      ? "请填写拒绝原因（可留空直接拒绝则点「拒绝成片」）"
      : "请填写具体修改意见后再提交";
    return;
  }
  if (isFinalReview.value) {
    emit("resolve", { decision: "reject", feedback });
    return;
  }
  emit("resolve", { decision: "revise", feedback });
}

function rejectDrama() {
  errorText.value = "";
  const feedback = dramaFeedback.value.trim();
  emit("resolve", { decision: "reject", feedback: feedback || null });
}
</script>

<template>
  <n-modal
    :show="true"
    :mask-closable="false"
    :close-on-esc="false"
    transform-origin="center"
  >
    <div class="wizard-card" role="dialog" aria-modal="true">
      <template v-if="isHumanInput">
        <div class="wizard-hero">
          <div class="wizard-badge">
            <ShieldCheck :size="22" />
          </div>
          <div class="wizard-heading">
            <div class="wizard-kicker">
              需要你的确认
              <span v-if="value.tool" class="tool-chip">
                {{ value.tool }}
              </span>
            </div>
            <h2>{{ value.title || "请确认关键信息" }}</h2>
            <p v-if="value.summary" class="wizard-summary">
              {{ value.summary }}
            </p>
            <div v-if="value.hint" class="wizard-hint-banner">
              <AlertCircle :size="15" />
              <div>
                <strong>最新要求</strong>
                <span>{{ value.hint }}</span>
              </div>
            </div>
          </div>
        </div>

        <div v-if="totalSteps" class="wizard-progress">
          <div class="progress-track">
            <div
              class="progress-fill"
              :style="{ width: `${progressPercent}%` }"
            ></div>
          </div>
          <div class="progress-meta">
            <span>第 {{ stepIndex + 1 }} / {{ totalSteps }} 步</span>
            <span>{{ currentField?.label }}</span>
          </div>
        </div>

        <div v-if="currentField" class="wizard-body">
          <div class="field-label-row">
            <div class="field-label">
              {{ currentField.label || currentField.name }}
              <span v-if="currentField.required" class="required-pill">
                必填
              </span>
            </div>
            <code class="field-key">{{ currentField.name }}</code>
          </div>
          <p
            v-if="currentField.description"
            class="field-desc"
            :class="{ dynamic: currentField.dynamic_description }"
          >
            {{ currentField.description }}
          </p>

          <div
            v-if="currentField.proposed !== undefined"
            class="proposed-box"
          >
            <div class="proposed-title">
              <Sparkles :size="14" />
              模型建议值
              <span>可直接下一步确认，或改成你确认的准确值</span>
            </div>
            <pre class="proposed-value">{{
              formatProposed(currentField.proposed)
            }}</pre>
          </div>

          <n-input
            v-if="inputType(currentField) === 'textarea'"
            v-model:value="drafts[currentField.name]"
            type="textarea"
            size="large"
            :autosize="{ minRows: 5, maxRows: 10 }"
            placeholder='JSON 格式，例如 ["12345"]'
            class="wizard-naive-input wizard-mono"
            @keydown.ctrl.enter.prevent="goNext"
          />
          <n-input
            v-else
            v-model:value="drafts[currentField.name]"
            size="large"
            :placeholder="
              currentField.required
                ? `请输入${currentField.label || currentField.name}`
                : '留空表示不修改该字段'
            "
            class="wizard-naive-input"
            @keydown.enter.prevent="goNext"
          />

          <div v-if="errorText" class="wizard-error">
            <AlertCircle :size="15" />
            <span>{{ errorText }}</span>
          </div>
        </div>

        <div class="wizard-footer">
          <n-button quaternary :disabled="submitting" @click="cancel">
            取消操作
          </n-button>
          <div class="wizard-nav">
            <n-button
              secondary
              :disabled="stepIndex === 0 || submitting"
              @click="goPrev"
            >
              <template #icon>
                <ChevronLeft :size="16" />
              </template>
              上一步
            </n-button>
            <n-button
              type="primary"
              size="large"
              :loading="submitting"
              @click="goNext"
            >
              {{ isLastStep ? "确认提交" : "下一步" }}
              <template v-if="!isLastStep" #icon>
                <ChevronRight :size="16" />
              </template>
            </n-button>
          </div>
        </div>
        <div class="wizard-footnote">
          <LockKeyhole :size="13" />
          <span>
            提交后以你填写 / 确认的字段为准执行，未在表单中确认的修改字段不会生效，并自动携带
            confirm=true。
          </span>
        </div>
      </template>

      <template v-else-if="isDrama">
        <div class="wizard-hero">
          <div class="wizard-badge">
            <component :is="dramaIcon" :size="22" />
          </div>
          <div class="wizard-heading">
            <div class="wizard-kicker">
              短剧生产线需要你的确认
              <span class="tool-chip">{{ dramaLabel }}</span>
            </div>
            <h2>{{ value.question || dramaMeta.title }}</h2>
            <p v-if="value.instruction" class="wizard-summary">
              {{ value.instruction }}
            </p>
          </div>
        </div>

        <div class="wizard-body drama-body">
          <!-- 剧本确认 -->
          <template v-if="dramaKind === 'drama_script_confirmation'">
            <div class="drama-toolbar">
              <span v-if="value.revision_count" class="drama-revision">
                已修改 {{ value.revision_count }} 次
              </span>
              <n-button
                size="small"
                secondary
                :disabled="submitting"
                @click="editingMarkdown = !editingMarkdown"
              >
                <template #icon>
                  <Pencil :size="14" />
                </template>
                {{ editingMarkdown ? "返回预览" : "手动编辑剧本" }}
              </n-button>
            </div>
            <div
              v-if="!editingMarkdown"
              class="drama-markdown md-body"
              v-html="scriptHtml"
            ></div>
            <template v-else>
              <p class="field-desc">
                直接修改 Markdown，确认后将以你编辑的版本进入定妆照生成。
              </p>
              <n-input
                v-model:value="editedMarkdown"
                type="textarea"
                size="large"
                :autosize="{ minRows: 12, maxRows: 20 }"
                class="wizard-naive-input wizard-mono"
              />
            </template>
          </template>

          <!-- 定妆照确认 -->
          <template v-else-if="dramaKind === 'portrait_confirmation'">
            <div class="drama-image-grid">
              <figure
                v-for="item in portraitItems"
                :key="item.name"
                class="drama-image-card"
              >
                <img v-if="item.url" :src="item.url" :alt="item.name" />
                <div v-else class="drama-image-missing">暂无预览地址</div>
                <figcaption>
                  <span>{{ item.name }}</span>
                </figcaption>
              </figure>
            </div>
            <p v-if="!portraitItems.length" class="field-desc">
              定妆照已生成，但没有返回可展示的角色图片。
            </p>
          </template>

          <!-- 分镜首帧确认 -->
          <template v-else-if="dramaKind === 'storyboard_confirmation'">
            <div class="drama-markdown md-body" v-html="storyboardHtml"></div>
            <div class="drama-image-grid">
              <figure
                v-for="item in keyframeItems"
                :key="item.shotId"
                class="drama-image-card"
              >
                <img v-if="item.url" :src="item.url" :alt="item.shotId" />
                <div v-else class="drama-image-missing">暂无预览地址</div>
                <figcaption>{{ item.shotId }}</figcaption>
              </figure>
            </div>
            <p v-if="value.revision_count" class="drama-revision">
              已修改 {{ value.revision_count }} 次
            </p>
          </template>

          <!-- 成片审核 -->
          <template v-else-if="dramaKind === 'drama_final_review'">
            <div class="drama-final-box">
              <div class="drama-final-row">
                <span>成片路径</span>
                <code>{{ value.final_video_path }}</code>
              </div>
              <div class="drama-final-row">
                <span>预计时长</span>
                <strong>{{ formatDuration(value.duration_seconds) }}</strong>
              </div>
            </div>
            <p class="field-desc">
              成片保存在 Agent Server 所在电脑的本地目录，通过后继续生成多平台分发素材并导出素材包；拒绝则终止本次运行。
            </p>
          </template>

          <!-- 修改意见 / 拒绝原因 -->
          <div class="drama-feedback">
            <div class="field-label">
              {{
                isFinalReview
                  ? "拒绝原因（可选）"
                  : "修改意见（选择修改时必填）"
              }}
            </div>
            <n-input
              v-model:value="dramaFeedback"
              type="textarea"
              size="large"
              :autosize="{ minRows: 3, maxRows: 6 }"
              :placeholder="
                isFinalReview
                  ? '例如：剧情不够紧凑，不想继续分发'
                  : '例如：林野太老了，想要更年轻；第三场冲突再强一点'
              "
              class="wizard-naive-input"
            />
          </div>

          <div v-if="errorText" class="wizard-error">
            <AlertCircle :size="15" />
            <span>{{ errorText }}</span>
          </div>
        </div>

        <div class="wizard-footer drama-footer">
          <template v-if="isFinalReview">
            <div class="wizard-nav">
              <n-button secondary :disabled="submitting" @click="rejectDrama">
                <template #icon>
                  <ThumbsDown :size="15" />
                </template>
                拒绝成片
              </n-button>
              <n-button
                type="primary"
                size="large"
                :loading="submitting"
                @click="approveDrama"
              >
                <template #icon>
                  <Check :size="16" />
                </template>
                通过并继续分发
              </n-button>
            </div>
          </template>
          <template v-else>
            <div class="wizard-nav">
              <n-button secondary :disabled="submitting" @click="reviseDrama">
                <template #icon>
                  <RefreshCw :size="15" />
                </template>
                {{
                  dramaKind === "portrait_confirmation"
                    ? "重新生成定妆照"
                    : dramaKind === "storyboard_confirmation"
                      ? "重新规划分镜"
                      : "按意见修改剧本"
                }}
              </n-button>
              <n-button
                type="primary"
                size="large"
                :loading="submitting"
                @click="approveDrama"
              >
                <template #icon>
                  <Check :size="16" />
                </template>
                确认通过
              </n-button>
            </div>
          </template>
        </div>
      </template>

      <template v-else>
        <div class="wizard-hero">
          <div class="wizard-badge alt">
            <FileJson :size="22" />
          </div>
          <div class="wizard-heading">
            <div class="wizard-kicker">需要你的确认</div>
            <h2>该操作正在等待人工确认</h2>
            <p class="wizard-summary">
              当前中断不是表单格式，需要填写 JSON 恢复值。
            </p>
          </div>
        </div>
        <div class="wizard-body">
          <pre class="wizard-pre">{{ JSON.stringify(value, null, 2) }}</pre>
          <n-input
            v-model:value="genericJson"
            type="textarea"
            size="large"
            :autosize="{ minRows: 4, maxRows: 10 }"
            class="wizard-naive-input wizard-mono"
          />
          <div v-if="errorText" class="wizard-error">
            <AlertCircle :size="15" />
            <span>{{ errorText }}</span>
          </div>
        </div>
        <div class="wizard-footer">
          <n-button quaternary :disabled="submitting" @click="cancel">
            取消操作
          </n-button>
          <n-button
            type="primary"
            size="large"
            :loading="submitting"
            @click="submitGeneric"
          >
            提交确认
          </n-button>
        </div>
      </template>
    </div>
  </n-modal>
</template>
