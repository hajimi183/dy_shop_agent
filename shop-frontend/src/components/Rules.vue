<template>
  <div>
    <div class="card" style="display: flex; align-items: center; gap: 12px">
      <div>
        <b>规则设置</b>
        <div class="muted">所有规则在这里改完立即生效：下一张图、下一条标题、下一次判单、下一次找货都按新的来。值按 JSON 写（数字、true/false、数组、对象或字符串）。</div>
      </div>
      <div class="spacer" />
      <el-button size="small" @click="load">重新加载</el-button>
    </div>

    <div v-for="group in groups" :key="group.group" class="card">
      <h3>{{ group.group }}</h3>
      <div class="rule-grid">
        <div v-for="item in group.items" :key="item.key" class="rule-item">
          <div class="rule-head">
            <div>
              <div class="rule-label">{{ item.label }}</div>
              <div class="rule-desc">{{ item.desc }}</div>
            </div>
            <el-tag size="small" type="info" class="mono">{{ item.key }}</el-tag>
          </div>
          <el-input v-model="edits[item.key]" type="textarea" :autosize="{ minRows: 2, maxRows: 8 }" class="mono" />
          <div style="display: flex; gap: 8px; margin-top: 8px; align-items: center">
            <el-button size="small" type="primary" @click="save(item)">保存并生效</el-button>
            <el-button size="small" text @click="reset(item)">还原</el-button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const groups = ref([])
const edits = reactive({})

const format = (v) => {
  if (typeof v === 'string') return JSON.stringify(v)
  return JSON.stringify(v, null, 2)
}

const load = async () => {
  const res = await api.rules()
  groups.value = res.groups || []
  for (const g of groups.value) {
    for (const item of g.items) edits[item.key] = format(item.value)
  }
}

const reset = (item) => {
  edits[item.key] = format(item.value)
}

const save = async (item) => {
  const text = (edits[item.key] ?? '').trim()
  let value
  try {
    value = JSON.parse(text)
  } catch (e) {
    value = text
  }
  const res = await api.saveRule(item.key, value)
  item.value = res.value
  edits[item.key] = format(res.value)
  ElMessage.success(`已保存并生效：${item.label}`)
}

onMounted(load)
</script>

<style scoped>
.rule-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(400px, 1fr)); gap: 14px; }
.rule-item { border: 1px solid #eef2f7; border-radius: 8px; padding: 12px; background: #fafbfd; }
.rule-head { display: flex; justify-content: space-between; gap: 10px; margin-bottom: 8px; }
.rule-label { font-size: 13px; font-weight: 600; }
.rule-desc { font-size: 11px; color: #94a3b8; margin-top: 3px; line-height: 1.6; }
</style>
