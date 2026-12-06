import { expect, test, type BrowserContext, type Page } from '@playwright/test'
import details from './fixtures/stocks-detail.json' with { type: 'json' }
import overview from './fixtures/overview.json' with { type: 'json' }
import etfResult from './fixtures/screener-etf.json' with { type: 'json' }
import fields from './fixtures/screener-fields.json' with { type: 'json' }
import newHigh from './fixtures/screener-newhigh.json' with { type: 'json' }
import volume from './fixtures/screener-volume.json' with { type: 'json' }
import stocks from './fixtures/stocks.json' with { type: 'json' }
import batch from './fixtures/watchlist-batch.json' with { type: 'json' }

// SPEC §3.3、§3.4 的驗收條件。API 都用 Playwright mock

interface Body {
  includeEtf: boolean
  conditions: { field: string; op: string; value: number | boolean }[]
  sort: { field: string; dir: string }
}

async function mockApi(context: BrowserContext) {
  const posts: Body[] = []
  const batchRequests: string[] = []
  await context.route('**/api/market/overview*', (r) => r.fulfill({ json: overview }))
  await context.route('**/api/screener/fields', (r) => r.fulfill({ json: fields }))
  await context.route('**/api/screener', (r) => {
    const body = r.request().postDataJSON() as Body
    posts.push(body)
    if (body.conditions.some((c) => c.value === 999)) {
      return r.fulfill({
        status: 422,
        json: { error: { code: 'VALIDATION_ERROR', message: '第 1 個條件：「RSI14」的值必須是數字', requestId: 'x' } },
      })
    }
    if (body.includeEtf) return r.fulfill({ json: etfResult })
    if (body.conditions.some((c) => c.field === 'is_new_high_52w')) return r.fulfill({ json: newHigh })
    return r.fulfill({ json: volume })
  })
  await context.route(/\/api\/stocks(\?.*)?$/, (r) => {
    const url = new URL(r.request().url())
    const symbols = url.searchParams.get('symbols')
    if (!symbols) return r.fulfill({ json: stocks })
    batchRequests.push(symbols)
    const wanted = symbols.split(',')
    const known = [...batch.items, { ...details['2330'], matchedPresets: details['2330'].matchedPresets }]
    return r.fulfill({
      json: {
        ...batch,
        items: known.filter((i) => wanted.includes(i.symbol)),
        notFound: wanted.filter((s) => !known.some((i) => i.symbol === s)),
      },
    })
  })
  await context.route(/\/api\/stocks\/\w+$/, (r) => {
    const symbol = new URL(r.request().url()).pathname.split('/').at(-1)!
    return r.fulfill({ json: (details as Record<string, unknown>)[symbol] ?? details['2330'] })
  })
  return { posts, batchRequests }
}

/** 字串形式的 init script（e2e 的 tsconfig 沒有 DOM 型別） */
function presetWatchlist(symbols: string[]): string {
  const items = symbols.map((symbol) => ({ symbol, addedAt: '2026-11-30T00:00:00.000Z' }))
  return `localStorage.setItem('stock-market-heat:watchlist:v1', ${JSON.stringify(JSON.stringify(items))})`
}

const resultSection = (page: Page) => page.locator('section', { has: page.getByRole('heading', { name: /篩選結果/ }) })

test('沒有條件時預設套用「爆量長紅」，條件寫進網址', async ({ context, page }) => {
  const { posts } = await mockApi(context)
  await page.goto('/screener')
  await expect(page).toHaveURL(/\?q=/)
  await expect(page.getByRole('button', { name: /爆量長紅/ })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('heading', { name: `篩選結果 共 ${volume.total} 筆符合` })).toBeVisible()
  await expect(page.getByRole('list', { name: '已套用條件' })).toContainText('量比（5 日） ≥ 2 倍')
  expect(posts[0]!.conditions).toEqual([
    { field: 'volume_ratio_5d', op: '>=', value: 2 },
    { field: 'change_pct', op: '>=', value: 3 },
  ])
  expect(posts[0]!.includeEtf).toBe(false)
})

test('套用「52 週新高」後每一檔都符合，條件欄位自動顯示', async ({ context, page }) => {
  const { posts } = await mockApi(context)
  await page.goto('/screener')
  await page.getByRole('button', { name: /52 週新高/ }).click()
  await expect(page.getByRole('heading', { name: `篩選結果 共 ${newHigh.total} 筆符合` })).toBeVisible()
  expect(posts.at(-1)!.conditions).toEqual([{ field: 'is_new_high_52w', op: '==', value: true }])
  const rows = resultSection(page).locator('tbody tr')
  await expect(rows).toHaveCount(newHigh.items.length)
  await expect(resultSection(page).getByRole('columnheader', { name: '52 週新高' })).toBeVisible()
  for (let i = 0; i < newHigh.items.length; i++) await expect(rows.nth(i)).toContainText('是')
})

test('把網址貼到另一個瀏覽器，送出的條件相同', async ({ browser, context, page }) => {
  const first = await mockApi(context)
  await page.goto('/screener')
  await page.getByRole('button', { name: /52 週新高/ }).click()
  await resultSection(page).getByRole('button', { name: '漲跌幅' }).click() // 換排序也寫進網址
  await expect.poll(() => first.posts.at(-1)?.sort).toEqual({ field: 'change_pct', dir: 'desc' })
  const url = page.url()

  const other = await browser.newContext()
  const second = await mockApi(other)
  const otherPage = await other.newPage()
  await otherPage.goto(url)
  await expect(otherPage.getByText(`共 ${newHigh.total} 筆符合`)).toBeVisible()
  expect(second.posts[0]).toEqual(first.posts.at(-1))
  await other.close()
})

test('包含 ETF 預設關閉；打開後才會送出 includeEtf', async ({ context, page }) => {
  const { posts } = await mockApi(context)
  await page.goto('/screener')
  await expect(page.getByRole('heading', { name: `篩選結果 共 ${volume.total} 筆符合` })).toBeVisible()
  await expect(resultSection(page).getByText('ETF', { exact: false })).toHaveCount(0)
  await page.getByRole('switch', { name: '包含 ETF' }).check({ force: true })
  await page.getByRole('button', { name: '開始篩選' }).click()
  await expect.poll(() => posts.at(-1)?.includeEtf).toBe(true)
  await expect(page.getByRole('list', { name: '已套用條件' })).toContainText('含 ETF')
})

test('條件不合法時顯示後端的中文錯誤', async ({ context, page }) => {
  await mockApi(context)
  await page.goto('/screener')
  await expect(page.getByRole('heading', { name: `篩選結果 共 ${volume.total} 筆符合` })).toBeVisible()
  await page.getByLabel('第 1 個條件的值').fill('999')
  await page.getByRole('button', { name: '開始篩選' }).click()
  await expect(page.getByRole('alert')).toHaveText(/「RSI14」的值必須是數字/)
})

test('我的策略：命名儲存後可以再次套用', async ({ context, page }) => {
  const { posts } = await mockApi(context)
  await page.goto('/screener')
  await page.getByRole('button', { name: /52 週新高/ }).click()
  await expect(page.getByRole('heading', { name: `篩選結果 共 ${newHigh.total} 筆符合` })).toBeVisible()
  await page.getByRole('button', { name: '儲存這組策略' }).click()
  await page.getByLabel('策略名稱').fill('我的新高')
  await page.getByRole('button', { name: '儲存', exact: true }).click()
  await expect(page.getByText('已儲存策略「我的新高」')).toBeVisible()

  await page.getByRole('button', { name: /爆量長紅/ }).click()
  await page.getByText('我的策略').click()
  await page.getByRole('button', { name: '我的新高', exact: true }).click()
  await expect.poll(() => posts.at(-1)?.conditions).toEqual([{ field: 'is_new_high_52w', op: '==', value: true }])
})

test('自選 20 檔時只發 1 次股票資料請求，並顯示策略標籤', async ({ context, page }) => {
  const { batchRequests } = await mockApi(context)
  const symbols = batch.items.map((i) => i.symbol)
  await context.addInitScript(presetWatchlist(symbols))
  await page.goto('/watchlist')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  expect(batchRequests).toHaveLength(1)
  expect(batchRequests[0]!.split(',')).toHaveLength(20)

  const tagged = batch.items.find((i) => i.matchedPresets.length)!
  const presetName = fields.presets.find((p) => p.id === tagged.matchedPresets[0])!.name
  await expect(page.locator('tr', { hasText: tagged.name })).toContainText(presetName)
  await expect(page.getByText('策略觸發')).toBeVisible()
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', 'noindex')
})

test('在 A 分頁的個股頁加入自選後，B 分頁的自選頁不用重新整理就會出現', async ({ context }) => {
  const { batchRequests } = await mockApi(context)
  const b = await context.newPage()
  await b.goto('/watchlist')
  await expect(b.getByText('還沒有自選股')).toBeVisible()

  const a = await context.newPage()
  await a.goto('/stocks/2330')
  await a.getByRole('button', { name: '加入自選' }).click()

  await expect(b.locator('tbody tr')).toHaveCount(1)
  await expect(b.locator('tbody')).toContainText('台積電')
  expect(batchRequests).toEqual(['2330'])
})

test('自選股可以編輯備註與移除', async ({ context, page }) => {
  await mockApi(context)
  await context.addInitScript(presetWatchlist(['2330']))
  await page.goto('/watchlist')
  await page.getByRole('button', { name: '編輯 2330 的備註' }).click()
  await page.getByLabel('2330 的備註').fill('等回檔')
  await page.getByRole('button', { name: '儲存', exact: true }).click()
  await expect(page.getByRole('button', { name: '編輯 2330 的備註' })).toContainText('等回檔')
  const saved = await page.evaluate<{ note?: string }[]>(
    `JSON.parse(localStorage.getItem('stock-market-heat:watchlist:v1'))`,
  )
  expect(saved[0]!.note).toBe('等回檔')
  await page.getByRole('button', { name: /從自選移除/ }).click()
  await expect(page.getByText('還沒有自選股')).toBeVisible()
})

for (const path of ['/screener', '/watchlist']) {
  test(`375px 寬時不跑版：${path}`, async ({ context, page }) => {
    await mockApi(context)
    await context.addInitScript(presetWatchlist(batch.items.slice(0, 5).map((i) => i.symbol)))
    await page.setViewportSize({ width: 375, height: 812 })
    await page.goto(path)
    await expect(page.locator('main h1')).toBeVisible()
    await page.waitForLoadState('networkidle')
    expect(await page.evaluate<number>('document.documentElement.scrollWidth')).toBeLessThanOrEqual(375)
  })
}

test('選股結果的個股連結帶著篩選條件', async ({ context, page }) => {
  await mockApi(context)
  await page.goto('/screener')
  const link = resultSection(page).locator('tbody a').first()
  await expect(link).toHaveAttribute('href', /\/stocks\/\w+\?q=/)
})

test('M7：用一句話描述，AI 轉成合法條件並執行；不合法時顯示中文提示', async ({ context, page }) => {
  const { posts } = await mockApi(context)
  const filter = {
    market: ['TSE', 'OTC'],
    industry: ['24'],
    includeEtf: false,
    conditions: [
      { field: 'volume_ratio_5d', op: '>=', value: 2 },
      { field: 'cross_above_ma60', op: '==', value: true },
    ],
    sort: { field: 'attention', dir: 'desc' },
    limit: 200,
  }
  await context.route('**/api/ai/screener-from-text', (r) => {
    const { text } = r.request().postDataJSON() as { text: string }
    if (text.includes('天氣')) {
      return r.fulfill({
        status: 422,
        json: {
          error: { code: 'VALIDATION_ERROR', message: '沒辦法把這段描述轉成篩選條件，請換個說法', requestId: 'x' },
        },
      })
    }
    return r.fulfill({ json: { filter, explanation: '半導體業中量比 ≥ 2 且突破季線的股票', remainingToday: 9 } })
  })
  await page.goto('/screener')
  const box = page.getByPlaceholder(/用一句話描述想找的股票/)
  await box.fill('最近爆量突破季線的半導體股')
  await page.getByRole('button', { name: 'AI 轉成條件' }).click()

  await expect(page.getByText('AI 的理解：')).toBeVisible()
  await expect(page.getByRole('list', { name: '已套用條件' })).toContainText('突破季線（MA60）')
  await expect.poll(() => posts.at(-1)?.conditions).toEqual(filter.conditions)
  await expect(page.getByText('今日剩餘 9 次')).toBeVisible()

  await box.fill('今天天氣如何')
  await page.getByRole('button', { name: 'AI 轉成條件' }).click()
  await expect(page.getByRole('alert')).toContainText('沒辦法把這段描述轉成篩選條件')
})
