<script setup lang="ts">
import { computed, watch } from 'vue'
import dayjs from 'dayjs'
import 'dayjs/locale/ja'
import 'dayjs/locale/zh-cn'
import 'dayjs/locale/zh-tw'
import { RouterView } from 'vue-router'
import en from 'element-plus/es/locale/lang/en'
import ja from 'element-plus/es/locale/lang/ja'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import zhTw from 'element-plus/es/locale/lang/zh-tw'
import { useI18n } from 'vue-i18n'
import { TOOLTIP_SHOW_DELAY } from '@/components/global/mk-tooltip/constants'
import { normalizeLocale } from '@/locales/config'

const { locale } = useI18n({ useScope: 'global' })
const elementLocales: Record<string, typeof zhCn> = { 'zh-CN': zhCn, 'en-US': en, 'zh-Hant': zhTw, 'ja-JP': ja }
const dayjsLocales: Record<string, string> = { 'zh-CN': 'zh-cn', 'zh-Hant': 'zh-tw', 'en-US': 'en', 'ja-JP': 'ja' }
const elementLocale = computed(() => elementLocales[normalizeLocale(locale.value)] ?? en)
watch(
  locale,
  (value) => {
    dayjs.locale(dayjsLocales[normalizeLocale(value)] ?? 'en')
  },
  { immediate: true },
)

const tableConfig = { tooltipOptions: { showAfter: TOOLTIP_SHOW_DELAY } }
</script>

<template>
  <el-config-provider :table="tableConfig" :locale="elementLocale">
    <RouterView />
  </el-config-provider>
</template>
