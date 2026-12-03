import { expect, test, type BrowserContext } from '@playwright/test'
import candles1m from './fixtures/candles-1m.json' with { type: 'json' }
import dates from './fixtures/dates.json' with { type: 'json' }
import overview from './fixtures/overview.json' with { type: 'json' }
import fields from './fixtures/screener-fields.json' with { type: 'json' }
import volume from './fixtures/screener-volume.json' with { type: 'json' }
import details from './fixtures/stocks-detail.json' with { type: 'json' }
import stocks from './fixtures/stocks.json' with { type: 'json' }
import yahoo from './fixtures/yahoo.json' with { type: 'json' }

// SPEC §2.1 首次造訪動線（目標 3 分鐘內）從頭走到尾；API 都用 page.route mock（§13）

const first = overview.attentionTop[0]!

async function mockAll(context: BrowserContext) {
  const screenerPosts: unknown[] = []
  await context.route('**/api/market/overview*', (r) => r.fulfill({ json: overview }))
  await context.route('**/api/market/dates', (r) => r.fulfill({ json: dates }))
  await context.route('**/api/rankings/yahoo*', (r) => r.fulfill({ json: yahoo }))
  await context.route(/\/api\/stocks(\?.*)?$/, (r) => r.fulfill({ json: stocks }))
  // 關注度第 1 名的個股頁：沿用台積電的詳細資料，只換名稱與代碼
  await context.route(/\/api\/stocks\/\w+$/, (r) =>
    r.fulfill({ json: { ...details['2330'], symbol: first.symbol, name: first.name } }),
  )
  await context.route(/\/api\/stocks\/\w+\/candles/, (r) => {
    const tf = new URL(r.request().url()).searchParams.get('tf')
    const candles =
      tf === 'D'
        ? candles1m.candles.map((c, i) => ({ ...c, time: `2026-10-${String(i + 1).padStart(2, '0')}` }))
        : candles1m.candles
    return r.fulfill({ json: { ...candles1m, tf, candles } })
  })
  await context.route('**/api/ai/quota', (r) =>
    r.fulfill({
      json: { remainingToday: 10, dailyLimit: 10, globalRemaining: 200, resetAt: '2026-12-02T00:00:00+08:00' },
    }),
  )
  await context.route('**/api/ai/stock', (r) =>
    r.fulfill({
      headers: { 'Content-Type': 'text/event-stream' },
      body:
        'event: meta\ndata: {"requestId":"x","cached":false,"remainingToday":9}\n\n' +
        'event: delta\ndata: {"text":"### 近期走勢\\n- 收盤位於月線之上"}\n\n' +
        'event: done\ndata: {}\n\n',
    }),
  )
  await context.route('**/api/screener/fields', (r) => r.fulfill({ json: fields }))
  await context.route('**/api/screener', (r) => {
    screenerPosts.push(r.request().postDataJSON())
    return r.fulfill({ json: volume })
  })
  return { screenerPosts }
}

test('首次造訪動線：首頁 → 關注度第 1 名 → 個股 K 線 → AI 解讀 → 選股器預設策略 → 分享網址', async ({
  browser,
  context,
  page,
}) => {
  const { screenerPosts } = await mockAll(context)

  // 1. 打開首頁：資料日期、漲跌家數、產業熱度、今日市場解讀立刻可見
  await page.goto('/')
  await expect(page.getByText('資料截至 2026/11/30 收盤')).toBeVisible()
  await expect(page.getByRole('img', { name: /上漲 \d+ 家/ })).toBeVisible()
  await expect(page.getByRole('heading', { name: '產業熱度' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '今日市場解讀' })).toBeVisible()

  // 2. 關注度第 1 名：分數組成與新聞標題
  const ranking = page.locator('section', { has: page.getByRole('heading', { name: '市場排行' }) })
  const row = ranking.locator('tbody tr').first()
  await expect(row).toContainText(first.name)
  await expect(row).toContainText(`+${first.attention!.toFixed(1)}`)
  await expect(row.getByRole('link', { name: `${first.name}相關新聞標題` })).toBeVisible()

  // 3. 進入個股頁看 K 線
  await row.getByRole('link', { name: first.name, exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/stocks/${first.symbol}$`))
  await page.getByRole('tab', { name: 'K 線' }).click()
  await expect(page.getByRole('img', { name: 'K 線圖與成交量' })).toBeVisible()

  // 4. 切到 AI 解讀：點範本，看到串流回答
  await page.getByRole('tab', { name: /AI 解讀/ }).click()
  await expect(page.getByText('今日剩餘 10 次')).toBeVisible()
  await page.getByRole('button', { name: /近期走勢/ }).click()
  await expect(page.getByText('收盤位於月線之上')).toBeVisible()

  // 5. 進入選股器：點「爆量長紅」，看到結果；複製網址給別人，對方看到的條件相同
  await page.getByRole('link', { name: '選股器' }).click()
  await page.getByRole('button', { name: /爆量長紅/ }).click()
  await expect(page.getByRole('heading', { name: `篩選結果 共 ${volume.total} 筆符合` })).toBeVisible()
  const shared = page.url()
  expect(shared).toContain('?q=')

  const friend = await browser.newContext()
  const friendMocks = await mockAll(friend)
  const friendPage = await friend.newPage()
  await friendPage.goto(shared)
  await expect(friendPage.getByRole('heading', { name: `篩選結果 共 ${volume.total} 筆符合` })).toBeVisible()
  expect(friendMocks.screenerPosts[0]).toEqual(screenerPosts.at(-1))
  await friend.close()
})
