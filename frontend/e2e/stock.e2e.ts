import { expect, test, type BrowserContext, type Page, type WebSocketRoute } from '@playwright/test'
import candles1m from './fixtures/candles-1m.json' with { type: 'json' }
import overview from './fixtures/overview.json' with { type: 'json' }
import details from './fixtures/stocks-detail.json' with { type: 'json' }
import stocks from './fixtures/stocks.json' with { type: 'json' }

// SPEC §3.5、§9.4：個股頁與多分頁連線治理。API 與 /ws/realtime 都用 Playwright mock

interface Detail {
  name: string
  attentionLevel: string | null
  announcements: { subject: string; path: string }[]
  news: { title: string }[]
}
const DETAILS = details as unknown as Record<string, Detail>

async function mockApi(context: BrowserContext, marketStatus = 'open') {
  await context.route('**/api/market/overview*', (r) => r.fulfill({ json: { ...overview, marketStatus } }))
  await context.route('**/api/market/dates', (r) =>
    r.fulfill({ json: { latest: '2026-11-30', dates: ['2026-11-30'] } }),
  )
  await context.route('**/api/stocks', (r) => r.fulfill({ json: stocks }))
  await context.route(/\/api\/stocks\/\w+$/, (r) => {
    const symbol = new URL(r.request().url()).pathname.split('/').at(-1)!
    const detail = DETAILS[symbol]
    return detail
      ? r.fulfill({ json: detail })
      : r.fulfill({ status: 404, json: { error: { code: 'NOT_FOUND', message: '查無此股票', requestId: 'x' } } })
  })
  await context.route(/\/api\/stocks\/\w+\/candles/, (r) => {
    const tf = new URL(r.request().url()).searchParams.get('tf')
    if (tf && ['D', 'W', 'M'].includes(tf)) {
      // 日／週／月 K：每天一根
      const candles = candles1m.candles.map((c, i) => ({
        ...c,
        time: `2026-${String(1 + Math.floor(i / 28)).padStart(2, '0')}-${String(1 + (i % 28)).padStart(2, '0')}`,
      }))
      return r.fulfill({ json: { ...candles1m, tf, candles } })
    }
    return r.fulfill({ json: candles1m })
  })
}

/** 讓每個 page 的 document.visibilityState 可以控制（headless 下所有 page 都是可見的） */
// 字串形式：e2e 的 tsconfig 沒有 DOM 型別，這段在瀏覽器裡執行
const VISIBILITY_SCRIPT = `
  let state = 'visible'
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state })
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => state !== 'visible' })
  window.__setVisibility = (v) => {
    state = v
    document.dispatchEvent(new Event('visibilitychange'))
  }
`

/** 讓每個 page 的 document.visibilityState 可以控制（headless 下所有 page 都是可見的） */
async function controllableVisibility(context: BrowserContext) {
  await context.addInitScript(VISIBILITY_SCRIPT)
}

const setVisibility = (page: Page, v: 'visible' | 'hidden') => page.evaluate(`window.__setVisibility('${v}')`)

function mockRealtime(context: BrowserContext) {
  const stats = { opened: 0, open: new Set<WebSocketRoute>(), subscriptions: new Map<WebSocketRoute, Set<string>>() }
  context.routeWebSocket(/\/ws\/realtime$/, (ws) => {
    stats.opened++
    stats.open.add(ws)
    const subs = new Set<string>()
    stats.subscriptions.set(ws, subs)
    ws.send(JSON.stringify({ type: 'status', state: 'authenticated' }))
    ws.onMessage((raw) => {
      const m = JSON.parse(String(raw))
      if (m.action === 'subscribe') {
        subs.add(m.symbol)
        ws.send(JSON.stringify({ type: 'snapshot', symbol: m.symbol, candles: candles1m.candles }))
      } else if (m.action === 'unsubscribe') subs.delete(m.symbol)
    })
    ws.onClose(() => stats.open.delete(ws))
  })
  return stats
}

const live = (page: Page) => page.getByRole('status').filter({ hasText: /^\s*即時\s*$/ })
const limited = (page: Page) => page.getByText('本瀏覽器的即時名額已滿（最多 2 檔）')

test('個股頁概覽：關注度卡、關鍵指標、新聞與公告', async ({ context, page }) => {
  await mockApi(context)
  await page.goto('/stocks/2330')
  const d = DETAILS['2330']!
  await expect(page.getByRole('heading', { level: 1 })).toContainText('台積電')
  await expect(page.getByText('半導體業 · 上市')).toBeVisible()
  await expect(page.getByRole('heading', { name: '關注度' })).toBeVisible()
  await expect(page.getByText(d.attentionLevel!)).toBeVisible()
  await expect(page.getByRole('heading', { name: '關鍵指標' })).toBeVisible()
  await expect(page.getByText('52 週區間')).toBeVisible()
  await expect(page.getByRole('heading', { name: '市場新聞' })).toBeVisible()
  await expect(page.getByRole('link', { name: DETAILS['2330']!.news[0]!.title })).toHaveAttribute('target', '_blank')
  if (d.announcements[0]) {
    await expect(page.getByRole('link', { name: d.announcements[0].subject })).toHaveAttribute(
      'href',
      d.announcements[0].path,
    )
  }
  await page.getByRole('button', { name: '加入自選' }).click()
  await expect(page.getByRole('button', { name: '已加入自選' })).toBeVisible()
})

test('K 線分頁：預設日 K 6 個月，切到分 K 只發一次請求', async ({ context, page }) => {
  await mockApi(context)
  const requests: string[] = []
  page.on('request', (r) => {
    if (r.url().includes('/candles')) requests.push(new URL(r.url()).search)
  })
  await page.goto('/stocks/2330?tab=kline')
  await expect(page.getByRole('img', { name: 'K 線圖與成交量' })).toBeVisible()
  expect(requests[0]).toContain('tf=D')
  await page.getByLabel('K 線區間').selectOption('3y') // 超過 1 年：後端切段，前端只發一次
  await expect.poll(() => requests.length).toBe(2)
  expect(requests[1]).toMatch(/tf=D&from=\d{4}-\d{2}-\d{2}&to=/)
  await page.getByRole('tab', { name: '5分', exact: true }).click()
  await expect.poll(() => requests.at(-1)).toBe('?tf=5')
})

test('收盤後的即時分頁改用 REST 並標示非即時', async ({ context, page }) => {
  await mockApi(context, 'after_close')
  const stats = mockRealtime(context)
  await page.goto('/stocks/2330?tab=realtime')
  await expect(page.getByText('非即時：已收盤')).toBeVisible()
  await expect(page.getByRole('img', { name: '即時走勢圖' })).toBeVisible()
  expect(stats.opened).toBe(0)
})

test('盤中即時分頁：REST 備援更新失敗時保留上一次的圖', async ({ context, page }) => {
  await mockApi(context)
  let failing = false
  await context.route(/\/api\/stocks\/\w+\/candles/, (r) =>
    failing
      ? r.fulfill({
          status: 429,
          json: { error: { code: 'RATE_LIMITED', message: 'K 線查詢太頻繁，請稍後再試', requestId: 'x' } },
        })
      : r.fulfill({ json: candles1m }),
  )
  // 非即時備援每 30 秒輪詢一次：用假時鐘推進，不必真的等 30 秒
  await page.clock.install()
  await page.goto('/stocks/2330?tab=realtime')
  const chart = page.getByRole('img', { name: '即時走勢圖' })
  await expect(chart).toBeVisible()

  failing = true
  await page.clock.runFor(30_000)
  await expect(page.getByText('更新失敗：K 線查詢太頻繁，請稍後再試')).toBeVisible()
  await expect(chart).toBeVisible()

  failing = false
  await page.clock.runFor(30_000)
  await expect(page.getByText('更新失敗')).toHaveCount(0)
})

test('多分頁：只有一條連線，最近看的 2 檔即時，第 3 檔名額已滿；切換時連線跟著移動', async ({ context }) => {
  await controllableVisibility(context)
  await mockApi(context)
  const stats = mockRealtime(context)

  const pages: Page[] = []
  for (const symbol of ['2330', '2317', '2454']) {
    const page = await context.newPage()
    await page.goto(`/stocks/${symbol}?tab=realtime`)
    await expect(live(page)).toBeVisible({ timeout: 10_000 })
    pages.push(page)
  }
  const [p1, p2, p3] = pages as [Page, Page, Page]

  // 三個都可見（例如並排）：最先開的 2330 最久沒活動 → 名額已滿
  await expect(limited(p1)).toBeVisible({ timeout: 10_000 })
  await expect(live(p2)).toBeVisible()
  await expect(live(p3)).toBeVisible()
  await expect.poll(() => stats.open.size).toBe(1)
  const subscribed = () => [...stats.open].flatMap((ws) => [...stats.subscriptions.get(ws)!]).sort()
  await expect.poll(subscribed).toEqual(['2317', '2454'])

  // 使用者切回 2330 的分頁：連線跟著移過去，2317 變成最久沒活動
  await setVisibility(p1, 'hidden')
  await setVisibility(p1, 'visible')
  await expect(live(p1)).toBeVisible({ timeout: 10_000 })
  await expect(limited(p2)).toBeVisible({ timeout: 10_000 })
  await expect.poll(() => stats.open.size).toBe(1)
  await expect.poll(subscribed).toEqual(['2330', '2454'])
  expect(stats.opened).toBeGreaterThan(1) // leader 換過，連線也換過

  // 兩個都是即時：leader 標示自己連線，follower 標示透過其他分頁
  await expect(p1.getByText('由此分頁連線')).toBeVisible()
  await expect(p3.getByText('透過其他分頁連線')).toBeVisible()
  await expect(p3.getByText('由此分頁連線')).toHaveCount(0)
})

test('bfcache：頁面進入 bfcache 再還原後，即時行情自動接回', async ({ context }) => {
  await mockApi(context)
  const stats = mockRealtime(context)
  const page = await context.newPage()
  await page.goto('/stocks/2330?tab=realtime')
  await expect(live(page)).toBeVisible({ timeout: 10_000 })
  await expect.poll(() => stats.open.size).toBe(1)
  const opened = stats.opened

  // 模擬進入 bfcache：連線要先關閉（字串形式，理由同 VISIBILITY_SCRIPT）
  await page.evaluate(`window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }))`)
  await expect.poll(() => stats.open.size).toBe(0)

  // 模擬從 bfcache 還原：自動重新連線，並恢復原本的訂閱
  await page.evaluate(`window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))`)
  await expect.poll(() => stats.opened).toBeGreaterThan(opened)
  await expect.poll(() => [...stats.open].flatMap((ws) => [...stats.subscriptions.get(ws)!])).toEqual(['2330'])
  await expect(live(page)).toBeVisible({ timeout: 10_000 })
})

test('公告頁：站內頁面、SEO 標題、資料來源連結', async ({ context, page }) => {
  await mockApi(context)
  await context.route(/\/api\/stocks\/\w+\/announcements\//, (r) =>
    r.fulfill({
      json: {
        id: '2330-20261130-163015',
        symbol: '2330',
        name: '台積電',
        date: '2026-11-30',
        time: '16:30:15',
        subject: '公告本公司董事會決議',
        path: '/stocks/2330/announcements/2330-20261130-163015',
        description: '1.董事會決議日期：115/11/30\n2.其他應敘明事項：無',
        clause: '第11款',
        occurredDate: '2026-11-30',
      },
    }),
  )
  await page.goto('/stocks/2330/announcements/2330-20261130-163015')
  await expect(page).toHaveTitle('台積電 2330 重大訊息：公告本公司董事會決議｜stock-market-heat')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('公告本公司董事會決議')
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
    'href',
    /\/stocks\/2330\/announcements\/2330-20261130-163015$/,
  )
  await expect(page.getByRole('link', { name: '公開資訊觀測站' })).toHaveAttribute('href', 'https://mops.twse.com.tw/')
})

test('查無此股票時顯示中文錯誤', async ({ context, page }) => {
  await mockApi(context)
  await page.goto('/stocks/9999')
  await expect(page.getByRole('alert')).toContainText('查無此股票')
  await expect(page.getByText('不構成任何投資建議')).toBeVisible()
})

// ---------- M6：AI 解讀分頁 ----------

function sseBody(text: string, meta: Record<string, unknown> = { cached: false, remainingToday: 9 }) {
  const chunks = text.match(/.{1,8}/gs) ?? []
  return [
    `event: meta\ndata: ${JSON.stringify({ requestId: 'x', ...meta })}\n\n`,
    ...chunks.map((c) => `event: delta\ndata: ${JSON.stringify({ text: c })}\n\n`),
    'event: done\ndata: {}\n\n',
  ].join('')
}

async function mockAi(context: BrowserContext, opts: { limited?: boolean } = {}) {
  const asks: Record<string, unknown>[] = []
  let quota = 10
  await context.route('**/api/ai/quota', (r) =>
    r.fulfill({
      json: { remainingToday: quota, dailyLimit: 10, globalRemaining: 190, resetAt: '2026-12-02T00:00:00+08:00' },
    }),
  )
  await context.route('**/api/ai/stock', (r) => {
    const body = r.request().postDataJSON() as Record<string, unknown>
    asks.push(body)
    if (opts.limited) {
      return r.fulfill({
        status: 429,
        headers: { 'Retry-After': '3600' },
        json: { error: { code: 'RATE_LIMITED', message: '今日 AI 使用次數已達上限，請明天再試', requestId: 'x' } },
      })
    }
    quota -= 1
    const text = body.followUp ? '### 追問\n- 資料不足' : '### 近期走勢\n- 收盤 **2,280** 元\n- RSI14 為 52'
    return r.fulfill({
      headers: { 'Content-Type': 'text/event-stream' },
      body: sseBody(text, { cached: false, remainingToday: quota }),
    })
  })
  return asks
}

test('AI 分頁：打開就顯示剩餘次數，串流回答以 Markdown 呈現，可以追問一次', async ({ context, page }) => {
  await mockApi(context)
  const asks = await mockAi(context)
  await page.goto('/stocks/2330?tab=ai')
  await expect(page.getByText('今日剩餘 10 次')).toBeVisible()
  await expect(page.getByRole('button', { name: /為何符合篩選條件/ })).toHaveCount(0) // 沒從選股器進入

  await page.getByRole('button', { name: /近期走勢/ }).click()
  await expect(page.getByRole('heading', { name: '近期走勢', level: 5 })).toBeVisible()
  await expect(page.locator('strong', { hasText: '2,280' })).toBeVisible()
  await expect(page.getByText('今日剩餘 9 次')).toBeVisible()
  await expect(page.getByText('不構成任何投資建議').first()).toBeVisible()
  expect(asks[0]).toEqual({ symbol: '2330', template: 'trend' })

  await page.getByPlaceholder('還想知道什麼？可以追問一次').fill('RSI 52 代表什麼？')
  await page.getByRole('button', { name: '追問', exact: true }).click()
  await expect(page.getByText('追問：RSI 52 代表什麼？')).toBeVisible()
  await expect(page.getByText('資料不足')).toBeVisible()
  expect(asks[1]).toMatchObject({ template: 'trend', followUp: { question: 'RSI 52 代表什麼？' } })
  expect(String((asks[1]!.followUp as { previousAnswer: string }).previousAnswer)).toContain('收盤 **2,280** 元')
  await expect(page.getByPlaceholder('還想知道什麼？可以追問一次')).toHaveCount(0) // 只能追問一次
})

test('AI 超過次數時顯示中文訊息', async ({ context, page }) => {
  await mockApi(context)
  await mockAi(context, { limited: true })
  await page.goto('/stocks/2330?tab=ai')
  await page.getByRole('button', { name: /估值與營收/ }).click()
  await expect(page.getByRole('alert')).toContainText('今日 AI 使用次數已達上限，請明天再試')
})

test('AI 分頁：串流中按停止，再切換範本時只顯示新的回答', async ({ context, page }) => {
  await mockApi(context)
  await context.route('**/api/ai/quota', (r) =>
    r.fulfill({
      json: { remainingToday: 10, dailyLimit: 10, globalRemaining: 190, resetAt: '2026-12-02T00:00:00+08:00' },
    }),
  )
  await context.route('**/api/ai/stock', (r) => {
    const body = r.request().postDataJSON() as { template: string }
    // 近期走勢：一直停在串流中，直到使用者按停止
    if (body.template === 'trend') return
    return r.fulfill({
      headers: { 'Content-Type': 'text/event-stream' },
      body: sseBody('### 支撐與壓力\n- 新的回答', { cached: false, remainingToday: 9 }),
    })
  })
  await page.goto('/stocks/2330?tab=ai')
  await page.getByRole('button', { name: /近期走勢/ }).click()
  await expect(page.getByRole('button', { name: '停止' })).toBeVisible()
  await page.getByRole('button', { name: '停止' }).click()
  await expect(page.getByRole('button', { name: '停止' })).toHaveCount(0)

  await page.getByRole('button', { name: /支撐與壓力/ }).click()
  await expect(page.getByText('新的回答')).toBeVisible()
  await expect(page.getByRole('button', { name: '停止' })).toHaveCount(0)
})

test('從選股器進入個股頁：AI 提供「為何符合篩選條件」並帶上條件', async ({ context, page }) => {
  await mockApi(context)
  const asks = await mockAi(context)
  const q = Buffer.from(JSON.stringify({ c: [['change_pct', '>=', 3]] })).toString('base64url')
  await page.goto(`/stocks/2330?tab=ai&q=${q}`)
  await page.getByRole('button', { name: /為何符合篩選條件/ }).click()
  await expect(page.getByText('今日剩餘 9 次')).toBeVisible()
  expect(asks[0]).toMatchObject({
    template: 'explain_screen',
    filter: { conditions: [{ field: 'change_pct', op: '>=', value: 3 }], includeEtf: false },
  })
})
