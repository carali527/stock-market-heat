import { expect, test } from '@playwright/test'

test('home page renders with footer disclaimer', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByText('不構成任何投資建議')).toBeVisible()
})
