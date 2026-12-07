import { expect, test, type Page, type Route } from '@playwright/test'
import dates from './fixtures/dates.json' with { type: 'json' }
import overview from './fixtures/overview.json' with { type: 'json' }
import history from './fixtures/overview-2026-10-30.json' with { type: 'json' }
import stocks from './fixtures/stocks.json' with { type: 'json' }
import yahoo from './fixtures/yahoo.json' with { type: 'json' }

// SPEC §13：用 page.route mock API，不需要後端
type Overrides = Partial<Record<'overview' | 'yahoo', (route: Route) => Promise<void>>>

async function mockApi(page: Page, overrides: Overrides = {}) {
  const counts = { overview: 0 }
  await page.route('**/api/market/overview*', async (route) => {
    counts.overview++
    if (overrides.overview) return overrides.overview(route)
    const date = new URL(route.request().url()).searchParams.get('date')
    return route.fulfill({ json: date === '2026-10-30' ? history : overview })
  })
  await page.route('**/api/market/dates', (route) => route.fulfill({ json: dates }))
  await page.route('**/api/stocks', (route) => route.fulfill({ json: stocks }))
  await page.route('**/api/rankings/yahoo*', (route) =>
    overrides.yahoo ? overrides.yahoo(route) : route.fulfill({ json: yahoo }),
  )
  return counts
}

test('首頁每個區塊都有資料，只發一個主要請求', async ({ page }) => {
  const counts = await mockApi(page)
  await page.goto('/')

  await expect(page.getByText('資料截至 2026/11/30 收盤').first()).toBeVisible()
  await expect(page.getByText('櫃買指數')).toBeVisible()
  for (const heading of ['市場概況', '市場解讀', '產業熱度', '市場排行', '公司重大訊息', '盤中熱門']) {
    await expect(page.getByRole('heading', { name: heading, exact: false }).first()).toBeVisible()
  }
  await expect(page.getByText('整體：fixture 內容。')).toBeVisible()
  await expect(page.getByText('留意事項：fixture 內容。')).toBeHidden() // 預設只顯示前兩段
  await expect(page.getByRole('tab', { name: '成交量' })).toBeVisible()
  expect(counts.overview).toBe(1)
})

test('關注度第 1 名顯示分數組成（不含新聞）', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const first = overview.attentionTop[0]!
  const ranking = page.locator('section', { has: page.getByRole('heading', { name: '市場排行' }) })
  await expect(ranking.getByRole('tab', { name: '關注度' })).toHaveAttribute('aria-selected', 'true')
  const row = ranking.locator('tbody tr').first()
  await expect(row).toContainText(first.name)
  await expect(row).toContainText(`+${first.attention!.toFixed(1)}`)
  await expect(row).toContainText('近 20 日')
  for (const part of Object.values(first.attentionParts!)) {
    await expect(row).toContainText(part === 0 ? '0.0' : (part > 0 ? '+' : '−') + Math.abs(part).toFixed(1))
  }
  await expect(row.getByRole('link', { name: `${first.name}相關新聞標題` })).toHaveCount(0)
})

test('首頁財經新聞列表顯示 Yahoo股市 標題與來源標示', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const news = page.locator('section', { has: page.getByRole('heading', { name: '財經新聞' }) })
  const first = overview.news[0]!
  await expect(news.getByRole('link', { name: first.title })).toHaveAttribute('rel', 'noopener noreferrer nofollow')
  await expect(news.getByText('資料來源：Yahoo股市')).toBeVisible()
})

test('0050 不在漲幅排行，但在 ETF 分頁', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const rankings = page.locator('section', { has: page.getByRole('heading', { name: '市場排行' }) })
  await rankings.getByRole('tab', { name: '漲幅' }).click()
  await rankings.getByRole('button', { name: /查看全部/ }).click()
  await expect(rankings.locator('tbody tr')).toHaveCount(overview.rankings.gainers.length)
  await expect(rankings.getByRole('link', { name: '元大台灣50', exact: true })).toHaveCount(0)
  await rankings.getByRole('tab', { name: 'ETF' }).click()
  await expect(rankings.getByRole('link', { name: '元大台灣50', exact: true })).toBeVisible()
})

test('新聞列表失效時，關注度照常顯示並標示降級', async ({ page }) => {
  await mockApi(page, {
    overview: (route) =>
      route.fulfill({ json: { ...overview, news: [], degraded: { news: true, staleSources: ['yahoo_rss'] } } }),
  })
  await page.goto('/')
  await expect(page.getByText('新聞列表暫時無法取得')).toBeVisible()
  await expect(page.locator('section', { hasText: '市場排行' }).locator('tbody tr')).not.toHaveCount(0)
})

test('Yahoo 失敗時只有 Yahoo 區塊顯示錯誤', async ({ page }) => {
  await mockApi(page, {
    yahoo: (route) =>
      route.fulfill({
        status: 502,
        json: { error: { code: 'UPSTREAM_ERROR', message: '盤中熱門暫時無法取得，請稍後再試', requestId: 'x' } },
      }),
  })
  await page.goto('/')
  await expect(page.getByText('盤中熱門暫時無法取得，請稍後再試').first()).toBeVisible()
  await expect(page.getByRole('heading', { name: '市場排行' })).toBeVisible()
  await expect(page.getByRole('alert').filter({ hasText: '無法連線' })).toHaveCount(0)
})

test('切換歷史日期：所有區塊同一天、隱藏 Yahoo；切回最新後恢復', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  await page.getByLabel('選擇資料日期').selectOption('2026-10-30')

  await expect(page).toHaveURL(/\?date=2026-10-30/)
  await expect(page.getByText('正在檢視 2026/10/30 的資料')).toBeVisible()
  await expect(page.getByRole('heading', { name: '盤中熱門' })).toHaveCount(0)
  await expect(page.locator('main section').first()).toContainText('2026/10/30')
  await expect(page.getByText('這一天沒有市場解讀')).toBeVisible()

  await page.getByRole('link', { name: '回到最新' }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('heading', { name: '盤中熱門' })).toBeVisible()
})

test('後端停止時顯示中文錯誤，不是空白頁', async ({ page }) => {
  await mockApi(page, { overview: (route) => route.abort('connectionrefused') })
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('無法連線到伺服器，請稍後再試')
  await expect(page.getByRole('button', { name: '重新載入' })).toBeVisible()
  await expect(page.getByText('不構成任何投資建議')).toBeVisible()
})

test('搜尋「台積」按 Enter 進入 /stocks/2330', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const search = page.getByRole('searchbox', { name: '搜尋股票' })
  await search.fill('台積')
  await expect(page.getByRole('option', { name: /台積電/ })).toBeVisible()
  await search.press('Enter')
  await expect(page).toHaveURL(/\/stocks\/2330$/)
  await expect(page.getByText('不構成任何投資建議')).toBeVisible()
})

test('點 ★ 加入自選並寫入 localStorage', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const first = overview.attentionTop[0]!
  await page
    .getByRole('button', { name: `加入自選 ${first.name}` })
    .first()
    .click()
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('stock-market-heat:watchlist:v1') ?? '[]'))
  expect(saved[0].symbol).toBe(first.symbol)
  await expect(page.getByRole('button', { name: `移除自選 ${first.name}` }).first()).toBeVisible()
})

test('375px 寬時不跑版', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await mockApi(page)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '市場排行' })).toBeVisible()
  const width = await page.evaluate<number>('document.documentElement.scrollWidth')
  expect(width).toBeLessThanOrEqual(375)
})

test('深色模式可以手動切換並記住', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' })
  await mockApi(page)
  await page.goto('/')
  await page.getByRole('button', { name: '切換為深色模式' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.reload()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.getByRole('button', { name: '切換為淺色模式' }).click()
  await expect(page.locator('html')).not.toHaveClass(/dark/)
})

test('預設淺色，不跟隨系統深色模式', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' })
  await mockApi(page)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '市場排行' })).toBeVisible()
  await expect(page.locator('html')).not.toHaveClass(/dark/)
})

for (const path of ['/', '/industries/24', '/screener', '/watchlist', '/stocks/2330']) {
  test(`每一頁都有頁尾：${path}`, async ({ page }) => {
    await mockApi(page)
    await page.route('**/api/market/industries/**', (route) =>
      route.fulfill({
        json: {
          asOf: '2026-11-30',
          industry: { code: '24', name: '半導體業', changePct: 5, valueShare: 37, upRatio: 0.9 },
          items: [],
        },
      }),
    )
    await page.goto(path)
    await expect(page.getByText('本網站資訊僅供參考，不構成任何投資建議。投資前請自行判斷並承擔風險。')).toBeVisible()
    await expect(page.getByText(/資料來源：臺灣證券交易所、證券櫃檯買賣中心、富果 Fugle、Yahoo 股市/)).toBeVisible()
  })
}
