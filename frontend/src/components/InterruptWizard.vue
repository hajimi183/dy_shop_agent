<script setup>
import { computed, reactive, ref, watch } from "vue";
import { NButton, NInput, NModal } from "naive-ui";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  FileJson,
  LockKeyhole,
  ShieldCheck,
  Sparkles,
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

const value = computed(() => props.interrupt?.value ?? {});
const isHumanInput = computed(
  () =>
    value.value?.type === "human_input_required" &&
    Array.isArray(value.value?.fields) &&
    value.value.fields.length > 0,
);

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
  for (const key of Object.keys(drafts)) delete drafts[key];
  for (const key of Object.keys(parsedValues)) delete parsedValues[key];
  for (const field of askFields.value) {
    drafts[field.name] = initialDraft(field);
  }
  if (!isHumanInput.value) {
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
