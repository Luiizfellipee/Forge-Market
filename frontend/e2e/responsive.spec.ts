import { expect, test } from '@playwright/test'

test('mobile layout: menu drawer and no horizontal page scroll', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
  await page.getByLabel('Abrir menu').click()
  await page.getByRole('link', { name: 'Crafting Calculator' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Crafting Calculator' })).toBeVisible()
  await page.screenshot({ path: 'e2e/screenshots/mobile-crafting.png' })
})
