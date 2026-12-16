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
    expect(normalizeLocale('fr-FR')).toBe('fr-FR')
    expect(normalizeLocale('')).toBe('zh-CN')
    expect(resolveSupportedLocale('fr-FR')).toBe('zh-CN')
    expect(resolveSupportedLocale('zh-Hant')).toBe('zh-Hant')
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
    expect(getMarkdownLocale('unknown')).toBe('zh-CN')
  })

  it('resolves case-insensitive Japanese locale registrations', () => {
    registerLocaleOptions([{ value: 'ja-JP', label: '日本語' }])
    expect(normalizeLocale('ja-JP')).toBe('ja-JP')
    expect(resolveSupportedLocale('ja_jp')).toBe('ja-JP')
    expect(normalizeLocale('ja')).toBe('ja-JP')
  })

  it('loads valid runtime locale packages and skips builtins, duplicates and failures', async () => {
    expect(isRuntimeLocaleCode('ja-JP')).toBe(true)
    expect(isRuntimeLocaleCode('../evil')).toBe(false)
    const responses: Record<string, unknown> = {
      'http://localhost/static/admin/locales/index.json': {
        locales: ['zh-cn', 'ja-JP', 'JA-jp', '../evil', 'ko-KR'],
      },
      'http://localhost/static/admin/locales/ja-JP.json': {
        lang: '日本語',
        common: { title: 'タイトル' },
      },
    }
    const fetcher = async (url: string) => {
      if (!(url in responses)) {
        return { ok: false, json: async () => ({}) } as Response
      }
      return { ok: true, json: async () => responses[url] } as Response
    }

    await loadRuntimeLocales('http://localhost/static/admin/locales/', fetcher)

    expect(getRuntimeLocaleMessages('ja-JP')).toEqual({ common: { title: 'タイトル' } })
    expect(getRuntimeLocaleMessages('JA-jp')).toBeUndefined()
    expect(LOCALE_OPTIONS.filter(({ value }) => value.toLowerCase() === 'ja-jp')).toHaveLength(1)
    expect(LOCALE_OPTIONS.find(({ value }) => value === 'ja-JP')?.label).toBe('日本語')
    expect(resolveSupportedLocale('ja')).toBe('ja-JP')
    expect(LOCALE_OPTIONS.some(({ value }) => value.toLowerCase() === 'ko-kr')).toBe(false)
  })
})
