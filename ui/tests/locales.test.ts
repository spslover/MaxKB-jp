import { describe, expect, it } from 'vitest'

import {
  getLocaleNamespace,
  getMarkdownLocale,
  LOCALE_OPTIONS,
  normalizeLocale,
  registerLocaleOptions,
  resolveSupportedLocale,
} from '@/locales/config'
import { getRuntimeLocaleMessages, isRuntimeLocaleCode, loadRuntimeLocales } from '@/locales/runtime'

describe('locale config', () => {
  it('maps browser locales to supported UI locales', () => {
    expect(normalizeLocale('en-GB')).toBe('en-US')
    expect(normalizeLocale('zh_Hans_HK')).toBe('zh-CN')
    expect(normalizeLocale('zh-TW')).toBe('zh-Hant')
    expect(normalizeLocale('ja-JP')).toBe('ja-JP')
    expect(normalizeLocale('ja_JP')).toBe('ja-JP')
    expect(normalizeLocale('ja')).toBe('ja-JP')
    expect(normalizeLocale('fr-FR')).toBe('fr-FR')
    expect(normalizeLocale('')).toBe('zh-CN')
    expect(resolveSupportedLocale('fr-FR')).toBe('zh-CN')
    expect(resolveSupportedLocale('zh-Hant')).toBe('zh-Hant')
    expect(resolveSupportedLocale('ja-jp')).toBe('ja-JP')
  })

  it('registers Japanese as a built-in locale option', () => {
    expect(LOCALE_OPTIONS.some(({ value }) => value === 'ja-JP')).toBe(true)
    expect(LOCALE_OPTIONS.find(({ value }) => value === 'ja-JP')?.label).toBe('日本語')
    registerLocaleOptions([{ value: 'ja-jp', label: '日本語' }])
    expect(LOCALE_OPTIONS.filter(({ value }) => value.toLowerCase() === 'ja-jp')).toHaveLength(1)
  })

  it('derives locale namespaces from file paths', () => {
    expect(getLocaleNamespace('knowledge/list.json')).toBe('knowledge')
    expect(getLocaleNamespace('common/system-role.json')).toBe('systemRole')
    expect(getLocaleNamespace('common/index.json')).toBe('common')
    expect(getLocaleNamespace('system/config.json')).toBe('config')
  })

  it('maps markdown editor locales with fallback', () => {
    expect(getMarkdownLocale('zh-CN')).toBe('zh-CN')
    expect(getMarkdownLocale('zh-Hant')).toBe('zh-TW')
    expect(getMarkdownLocale('en-GB')).toBe('en-US')
    expect(getMarkdownLocale('ja-JP')).toBe('ja-JP')
    expect(getMarkdownLocale('unknown')).toBe('zh-CN')
  })

  it('loads valid runtime locale packages and skips builtins, duplicates and failures', async () => {
    expect(isRuntimeLocaleCode('ko-KR')).toBe(true)
    expect(isRuntimeLocaleCode('../evil')).toBe(false)
    const responses: Record<string, unknown> = {
      'http://localhost/static/admin/locales/index.json': {
        locales: ['zh-cn', 'ja-JP', 'ko-KR', 'KO-kr', '../evil', 'de-DE'],
      },
      'http://localhost/static/admin/locales/ko-KR.json': {
        lang: '한국어',
        common: { title: '제목' },
      },
    }
    const fetcher = async (url: string) => {
      if (!(url in responses)) {
        return { ok: false, json: async () => ({}) } as Response
      }
      return { ok: true, json: async () => responses[url] } as Response
    }

    await loadRuntimeLocales('http://localhost/static/admin/locales/', fetcher)

    expect(getRuntimeLocaleMessages('ko-KR')).toEqual({ common: { title: '제목' } })
    expect(getRuntimeLocaleMessages('KO-kr')).toBeUndefined()
    expect(LOCALE_OPTIONS.filter(({ value }) => value.toLowerCase() === 'ko-kr')).toHaveLength(1)
    expect(LOCALE_OPTIONS.find(({ value }) => value === 'ko-KR')?.label).toBe('한국어')
    expect(resolveSupportedLocale('ko')).toBe('ko-KR')
    expect(LOCALE_OPTIONS.some(({ value }) => value.toLowerCase() === 'de-de')).toBe(false)
  })
})
