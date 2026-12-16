import { expect, test } from '@playwright/test'

test('admin login page renders account login form', async ({ page }) => {
  await page.goto('/admin/login')
  await expect(page.locator('.account-login')).toBeVisible()
  await expect(page.locator('.account-login input[type="text"]').first()).toBeVisible()
  await expect(page.locator('.account-login input[type="password"]').first()).toBeVisible()
})
