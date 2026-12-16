import { expect, test } from '@playwright/test'

test.use({ locale: 'ja-JP' })

test('admin login renders Japanese UI with Japanese typography', async ({ page }) => {
  await page.goto('/admin/login')

  await expect(page.locator('html')).toHaveAttribute('lang', 'ja-JP')
  await expect(page.locator('.account-login')).toBeVisible()
  await expect(page.locator('.account-login input[type="text"]').first()).toHaveAttribute('placeholder', 'ユーザー名')
  await expect(page.locator('.account-login input[type="password"]').first()).toHaveAttribute('placeholder', 'パスワード')
  await expect(page.locator('.account-login button[type="submit"]')).toContainText('ログイン')
  await expect(page.locator('.login-header')).toContainText('日本語')

  const typography = await page.evaluate(() => {
    const rootStyle = getComputedStyle(document.documentElement)
    const bodyStyle = getComputedStyle(document.body)
    return {
      fontFamily: bodyStyle.fontFamily,
      lineHeight: bodyStyle.lineHeight,
      baseLineHeight: rootStyle.getPropertyValue('--mk-line-height-base').trim(),
      elFontFamily: rootStyle.getPropertyValue('--el-font-family').trim(),
      lineBreak: bodyStyle.lineBreak,
    }
  })
  expect(typography.fontFamily).toContain('Noto Sans JP')
  expect(typography.fontFamily).toContain('Yu Gothic UI')
  expect(typography.lineHeight).toBe('23px')
  expect(typography.baseLineHeight).toBe('23px')
  expect(typography.elFontFamily).toContain('Noto Sans JP')
  expect(typography.lineBreak).toBe('strict')
})
