# stock-market-heat 產品與技術規格（Spec）

## 1. 背景與目標

### 1.1 一句話定位
台股**盤後市場熱度**儀表板，加上**選股器**。

- 每天收盤後，告訴你市場在關注什麼、哪些產業在動、哪些股票的量價同時升溫，並列出最新的財經新聞。
- 可以用條件篩出符合策略的股票，再交給 AI 解讀。

### 1.2 使用情境
- 這是公開網站，訪客點開網址就能使用，不需要登入。
- 首頁一打開就有內容，第一次來的訪客能在幾分鐘內體驗到核心功能。

### 1.3 技術設計重點

1. **多分頁連線治理（高頻即時行情場景）**
   - 用 BroadcastChannel 在同一個瀏覽器的多個分頁之間選出**一個 leader 分頁**，只有它負責 WebSocket 連線。
   - leader 會合併所有分頁想看的股票，一起訂閱，再把行情轉發給其他分頁。
   - 這樣可以減少重複訂閱，也能降低前端的渲染負擔。詳見 §9.4。
2. **在有限配額下設計資料架構**
   - 限制：不用 DB；富果是免費方案（REST 每分鐘 60 次、WebSocket 最多 5 個訂閱）。
   - 做法：資料來源分層、每日快照、在記憶體中篩選，並由後端管理訂閱預算（§7、§11.1）。
3. **可解釋的關注度分數**
   - 成交量、漲跌幅各自和該股的歷史比較（z-score），再加權合計。新聞不計入關注度（ADR 0016）。
   - UI 會顯示每一項的貢獻（§7.4）。
4. **以資料為根據的 AI**
   - AI 只解讀提供給它的資料，不給買賣建議。
   - 串流採用 SSE，並有限流和快取（§10）。
   - 每日市場解讀由批次作業預先產生。

### 1.4 非目標（刻意不做）
- **不提供投資建議**：文案一律用「關注度」「符合條件」，不用「推薦」「買進」。
- **不做盤中全市場熱度**：需要富果付費方案。盤中只用 Yahoo 排行補充。
- **不做帳號系統**：個人資料全部存在瀏覽器的 localStorage。
- **不做回測**：不在 MVP 範圍內，但資料格式要保留之後往前補歷史的空間。
- **不使用資料庫。**

---

## 2. 使用者與情境

### 2.1 首次造訪動線（目標 3 分鐘內）
1. **打開首頁**：立刻看到資料日期、漲跌家數、產業熱度格，以及 AI 寫好的「市場解讀」（已預先產生，不用等）。
2. **點「關注度排行」第 1 名**：看到分數的組成（成交量、漲跌幅各占多少）。首頁另有財經新聞列表。
3. **進入個股頁**：看 K 線。盤中可以看即時折線。
   - 另外開一個分頁看別檔股票時，兩個分頁都能收到即時資料，但整個瀏覽器只有一條 WebSocket 連線。
4. **切到「AI 解讀」分頁**：點一個範本，看到串流回答。
5. **進入選股器**：點預設策略「爆量長紅」，看到結果。複製網址分享給別人，對方看到的條件相同。

### 2.2 每日使用動線
收盤後、資料更新完成時打開首頁：
- 看產業熱度和關注度排行。
- 自選股頁會標出「符合哪些預設策略」。
- 想深入了解的股票，進個股頁看 K 線和 AI 解讀。

---

## 3. 功能需求（每項附驗收條件）

### 3.1 全站
- **導覽列**：市場熱度、選股器、自選股，以及搜尋框（輸入代碼或名稱，跳到個股頁；ETF 也搜尋得到）和深色模式切換。
- **市場行情列**（導覽列下方，每一頁都有）：
  - 市場狀態：盤前、盤中、收盤、休市。以後端回傳的 `marketStatus` 為準，前端不自行判斷。
  - 加權指數、櫃買指數的收盤、漲跌幅（來源見 §5.1，為資料日期的收盤值）。
  - 資料日期：「資料截至 YYYY/MM/DD 收盤」。
- **資料日期**：非當日的資料一律標示資料日期（「資料截至 YYYY/MM/DD 收盤」）。適用於首頁、排行、產業、選股、自選股，以及個股頁的行情、估值、關注度、關鍵指標和 AI 解讀。盤後的個股收盤與漲跌例外，採用當天收盤（§3.5、ADR 0017）。
- **錯誤訊息**：一律用中文，不把技術字串直接顯示在畫面上。
- **深色模式**：支援。預設淺色，不跟隨作業系統；導覽列可以手動切換，選擇存在 localStorage（`stock-market-heat:theme`），並同步到其他分頁。
- **頁尾**（每一頁固定顯示）：
  - 免責聲明：「本網站資訊僅供參考，不構成任何投資建議。投資前請自行判斷並承擔風險。」
  - 資料來源：臺灣證券交易所、證券櫃檯買賣中心、富果 Fugle、Yahoo 股市（財經新聞）。

**驗收條件**
- 在搜尋框輸入「台積」或「2330」會出現台積電，按 Enter 進入 `/stocks/2330`。
- 後端停止時，畫面顯示中文錯誤，不是空白頁。
- 每一頁都有頁尾，而且內容完整。

### 3.2 熱度首頁 `/`
- **市場概況**：資料日期、市場狀態、上漲／下跌／平盤家數（比例條）、總成交值和 5 日均值的比較。
- **查看歷史日期**：可以切換到最近 60 個交易日的任一天，整頁改顯示該日的快照與當日的 AI 解讀。看歷史日期時隱藏「盤中熱門（Yahoo）」區塊（它沒有歷史資料），並在頁首明顯標示「正在檢視 YYYY/MM/DD」。
- **市場解讀（AI）**：每日 Job 預先產生，分段顯示（整體、產業、關注焦點、留意事項），預設只顯示前兩段，可以展開全文。還沒產生時顯示「解讀產生中」。解讀依快照的資料日期，標示「AI 根據 YYYY/MM/DD 收盤的盤後資料預先產生」。
- **產業熱度格**：
  - 每個產業一格。顏色代表平均漲跌幅，大小或排序依成交值占比。
  - 格內顯示「成交值比 5 日均值」和成交值占比。
  - 點選後在側欄顯示該產業的漲跌幅、成交值占比、上漲家數比例，以及漲幅前 3 檔個股；「查看產業全部個股」進入產業頁。
- **市場排行**（關注度排行與各排行合併成一個區塊）：
  - 分頁：**關注度**（預設）、漲幅、跌幅、成交值、爆量（量比），另有 **ETF** 分頁（可依成交值、漲跌幅、量比排序）。
  - 每個分頁最多 30 檔，預設顯示前 6 檔，可以展開全部。
  - 每一列顯示分數、兩項貢獻的小條圖；關注度分頁另外顯示分級文字。分數的呈現方式見下方「關注度的呈現」。
- **公司公告**：資料日期當天的重大訊息（代碼、名稱、主旨）和總則數，區塊標示「資料截至」。和關注度分數分開，不列入計算。
- **財經新聞**：列出 Yahoo股市 RSS「台股動態」的最近新聞（最多 10 則），每則顯示時間、標題，並連到原文。標示「資料來源：Yahoo股市」。新聞沒有個股標記，只顯示、不參與關注度計算（ADR 0016）。新聞列表失效時顯示「新聞列表暫時無法取得」，其他區塊不受影響。
- **盤中熱門（Yahoo）**：上市成交量排行和漲幅排行，每列顯示代碼、名稱、漲跌幅，標示「盤中資料，來源 Yahoo」和抓取時間。
- **自選標記**：已加入自選的股票，在各個列表加上 ★，點 ★ 可以直接加入或移除。
- **排行表格欄位**：所有排行分頁、選股結果、自選股都使用同一種列格式 `StockRow`（§8.0）：排名、名稱、代碼、產業、收盤、漲跌幅、關注度、兩項組成（成交量、漲跌幅）、★。

**關注度的呈現**
- 直接顯示加權後的 z-score，帶正負號、取一位小數，例如「+2.6」。不換算成 0–10 分。
- 兩項組成的小條圖可以有正有負：正值往右、負值往左，旁邊標出數值（例如 量能 +1.0、漲跌 +0.2）。兩項相加等於總分。
- 文字說明依分數分級：

  | 分數 | 說明文字 |
  |---|---|
  | ≥ 2.0 | 顯著高於近 20 日 |
  | 1.0 – 2.0 | 高於近 20 日 |
  | −1.0 – 1.0 | 和近 20 日相近 |
  | < −1.0 | 低於近 20 日 |

- 滑鼠移到分數上時，顯示說明：「成交量、漲跌幅各自和該股近 20 日比較後的加權分數，0 代表和平常一樣。」
- 原因見 §15.10。

**ETF 的處理**
- 漲跌家數、產業熱度、關注度排行，以及漲幅、跌幅、成交值、爆量四個排行，都**不包含 ETF**。
- ETF 只出現在 ETF 分頁。原因見 §15.8。

**驗收條件**
- 使用 fixture 快照時，每個區塊都有資料。
- 財經新聞來源失效時，首頁顯示「新聞列表暫時無法取得」，關注度排行和其他區塊照常顯示（新聞不影響分數）。
- Yahoo 抓取失敗時，只有 Yahoo 區塊顯示錯誤，其他區塊不受影響。
- 0050 不會出現在漲幅排行，但會出現在 ETF 分頁。
- 切換到歷史日期後，所有區塊的資料日期一致，Yahoo 區塊隱藏；切回最新日期後恢復。
- 關注度兩項組成的數值相加等於總分（允許四捨五入誤差 0.1）。

### 3.3 選股器 `/screener`
- **條件編輯器**：可用的欄位由 `GET /api/screener/fields` 提供。每個條件由「欄位、運算子、值」組成。
- **篩選範圍**：
  - 市場（上市／上櫃）和產業都可以多選。
  - 有「包含 ETF」開關，預設關閉。
- **預設策略**：共 6 個（§7.5），每個有分類標籤（熱門、趨勢、動能、反轉、價值、基本面）和一行條件說明，點一下就套用。
- **已套用條件**：結果上方以標籤列出目前的市場和每一個條件。
- **網址保存**：條件會寫進 URL query，重新整理或分享網址後，條件不變。
- **我的策略**：可以命名後存在 localStorage（`stock-market-heat:strategies:v1`），也可以刪除；同名時覆蓋。
- **預設條件**：網址沒有 `q`（或解不開）時，預設套用「爆量長紅」並寫進網址。
- **套用預設策略**：只換條件，保留目前的市場、產業與「包含 ETF」。
- **結果列表**：
  - 可以排序（表頭點擊，由後端重新查詢），也可以選擇要顯示的欄位。可選的欄位是篩選欄位的數值（`metrics`）；條件與排序用到的欄位預設顯示。
  - 點一列進入個股頁，也可以一鍵加入自選。
  - 最多顯示 200 筆，並顯示「共 N 筆符合」。

**驗收條件**
- 套用「52 週新高」後，結果中每一檔都滿足 `close >= high_52w`。
- 條件不合法時（例如欄位不存在），後端回傳 422，畫面顯示中文錯誤。
- 把網址貼到另一個瀏覽器打開，結果相同。
- 「包含 ETF」關閉時，結果中沒有任何 ETF。

### 3.4 自選股 `/watchlist`
- **儲存格式**：localStorage key 為 `stock-market-heat:watchlist:v1`，內容是 `{ symbol: string, addedAt: string(ISO), note?: string }[]`，最新加入的排在最前面。
- **摘要**：自選檔數、上漲檔數、觸發任一預設策略的檔數（都依快照的資料日期，頁面標示「資料截至」）。
- **顯示內容**：列出**自選清單裡的股票**（不是市場排行），使用 `StockRow` 格式，另外加上量比，以及「符合的預設策略」標籤。
- **資料來源**：一次呼叫批次端點 `GET /api/stocks?symbols=…`（§8.1）取得全部自選股，不逐檔呼叫。
- **操作**：可以「加入股票」（開啟搜尋）、編輯備註（最多 100 字）、移除。
- 超過 50 檔時，批次請求每 50 檔一次。
- **跨分頁同步**：監聽 `storage` 事件。

**驗收條件**
- 在 A 分頁的個股頁加入自選後，B 分頁的自選頁不用重新整理就會出現。
- 預設策略標籤和選股器的結果一致。
- 自選 20 檔時，頁面只發出 1 次股票資料請求。

### 3.5 個股頁 `/stocks/:symbol`
- **頁首**：名稱、代碼、產業與市場（ETF 顯示「ETF」）、收盤、漲跌點數與漲跌幅、★ 自選切換、資料日期。
  - 收盤與漲跌：盤後（13:30 以後的交易日）採用當天收盤，也就是富果日 K 當天那一根（見 §8.1 `quote`），資料日期寫當天。盤前、盤中、休市時沿用快照的收盤與快照日期。
  - 盤後是否已經有當天收盤，取決於富果是否已把當天日 K 併入。
- **分頁**：概覽、K 線、即時、AI 解讀（路由參數 `tab=overview|kline|realtime|ai`，預設 `overview`）。
- **側欄卡片**（概覽和 K 線分頁都顯示）：
  - 關注度卡：分數（呈現方式同 §3.2）、排名（例如「#1」）、說明文字、兩項組成（成交量、漲跌幅）。
  - 關鍵指標卡：量比、RSI14、和 MA20／MA60 的距離（例如 MA20 +6.2%）、本益比、殖利率，以及 52 週區間條（最低、最高、目前位置）。
  - ETF 只顯示價量相關的欄位，不顯示關注度卡。
- **資料日期**：行情、關注度、關鍵指標、AI 解讀都依快照的資料日期（頁首的盤後收盤除外，見上），每個區塊標示「資料截至 YYYY/MM/DD 收盤」。
- **概覽分頁**：側欄卡片，加上淨值比、月營收年增、市場新聞、公司公告。
- **市場新聞**：和首頁相同的財經新聞列表（最多 10 則），顯示時間、標題和原文連結，並標示「資料來源：Yahoo股市」。個股頁不做個股新聞，因為來源沒有股票代碼標記（ADR 0016）。
- **公司公告**：日期、主旨。點擊進入站內的公告頁 `/stocks/:symbol/announcements/:id`，顯示完整說明（資料來自重大訊息的「說明」欄位）。連結規則見 §8.0「連結與 SEO」。
- **K 線分頁**：
  - 日／週／月 K，以及 5、60 分 K（分頁只列這五種，v0.9 起；API 仍支援 1、5、15、30、60 分，即時分頁的 REST 備援使用 1 分 K）。
  - **蠟燭圖**（不是折線圖），加上成交量副圖。
  - 圖上方顯示游標所在 K 棒的開、高、低、收、量。成交量以「張」顯示（股數 ÷ 1000）。
  - 日、週、月 K 只能從預設區間選擇（近 1 個月到近 3 年），預設日 K 約 6 個月、週 K 與月 K 約 3 年；不提供自訂日期（§15.18）。分 K 可以選一天，預設為當日。
- **即時分頁**：
  - 盤中透過 WebSocket 即時更新折線和最新價。最新價取最後一根 candle。
  - 以下情況改用 REST 分 K，並標示「非即時」和原因：收盤後、即時名額已滿、即時訂閱失敗。
  - 非即時的 REST 分 K 重新整理失敗（例如 429）時，保留上一次成功的圖，並標示「更新失敗」和原因；還沒有任何成功資料時才顯示錯誤訊息。
- **AI 解讀分頁**：
  - 提供範本按鈕（§10.2），回答以串流顯示，可以追問一次。
  - 同一時間只跑一個串流。按「停止」，或切換到其他範本之後，舊的串流不再更新畫面。
  - 一打開分頁就顯示「今日剩餘 N 次」（由 `GET /api/ai/quota` 取得，不必先問一次）。回答以 Markdown 呈現。
  - 回答下方附上免責提示。
- **多分頁連線治理**（§9.4）：同一個瀏覽器開多個分頁時，只有 leader 分頁持有 WebSocket，其他分頁的行情由 leader 轉發。

**驗收條件**
- 盤後打開個股頁：頁首的收盤與資料日期是當天的；行情、關注度、關鍵指標標示快照的資料日期（不是當天）。
- 盤前或盤中打開個股頁：頁首沿用快照的收盤與快照日期，不查富果的當天收盤。
- 依序打開 6 檔不同股票的即時分頁再關閉，第 6 檔仍然拿得到即時資料（後端已經釋放或淘汰舊的訂閱）。
- 全站同時有 5 檔股票有人在看時，第 6 檔顯示「即時訂閱已滿，已改用非即時資料」，並自動改用 REST。
- 開 3 個分頁看 3 檔不同的股票：
  - 瀏覽器只有 1 條 WebSocket 連線。
  - 最近看的 2 檔即時更新。
  - 第 3 檔顯示「本瀏覽器的即時名額已滿（最多 2 檔）」，並改用非即時資料。
- 載入錯誤一律顯示中文，不能只存在變數裡卻沒有呈現在畫面上。
- K 線區間超過 1 年時，由後端切段，前端只發一次請求。

---

## 4. UI 設計（待補設計稿）

版面、配色、字體和元件樣式**以設計稿為準**，本 spec 不規定。

### 4.1 目前的設計稿
- **版本**：設計稿 v0.2（Figma 原型，4 頁：市場熱度、選股器、自選股、個股頁）。
- **用途**：設計稿是**視覺參考**，資料一律來自 §8 的 API。
- 設計稿和 spec 衝突時，**功能與資料以 spec 為準，視覺以設計稿為準**。

### 4.2 設計稿差距（已決定不再補）

手機版已確認沒有跑版。下表是設計稿 v0.2 與 spec 的差距，決定不再補充設計稿。

| 項目 | spec 位置 |
|---|---|
| 首頁排行的 **ETF** 分頁；選股器的「包含 ETF」開關 | §3.2、§3.3 |
| 每一頁的**頁尾**：免責聲明、資料來源 | §3.1 |
| 個股頁「**即時**」分頁的內容，以及「非即時」「本瀏覽器名額已滿」「由此分頁連線」「透過其他分頁連線」等狀態 | §3.5、§9.4 |
| 個股頁「**概覽**」分頁的內容（目前只有分頁標籤） | §3.5 |
| AI 解讀的**追問**輸入框 | §3.5 |
| 自選股頁應列出**自選清單**（設計稿 v0.2 誤放成市場排行），每列加上**備註**和**策略標籤** | §3.4 |
| K 線分頁要畫**蠟燭圖**（設計稿 v0.2 是折線圖）；分頁只列 **5、60 分** 的分 K（v0.9） | §3.5 |
| 關注度改成**帶正負號的 z-score**（設計稿 v0.2 用 0–10 分），組成條可以有負值 | §3.2 |
| 「查看歷史日期」選單，以及檢視歷史日期時的提示 | §3.2 |
| 錯誤與降級狀態：新聞來源失效、Yahoo 抓取失敗、AI 額度用完、後端無法連線 | §3.1、§3.2 |
| 選股器條件下拉選單的顯示錯誤（第 2 個條件顯示「量比」，實際是「漲跌幅」） | — |

### 4.2.1 首頁套用設計稿時的決定

| 設計稿 v0.2 | 決定 |
|---|---|
| 關注度併在「市場排行」的分頁裡 | 採用，並加上 ETF 分頁（§3.2） |
| 產業熱度右上角的「成交值占比」下拉選單 | 不做，只依成交值占比排序 |
| 導覽列的深色模式切換 | 採用（§3.1） |
| 導覽列的說明（問號）、搜尋框的 ⌘K 快捷鍵 | 不做 |
| 下跌、負值用藍色 | 依 §4.3 改用綠色 |
| 公告列的外部連結圖示 | 改成站內連結（§8.0） |
| 市場概況沒有資料日期與市場狀態 | 依 §3.2 補上 |
| 產業熱度只畫 8 格、產業名稱用簡稱 | 每個產業一格，名稱用交易所的產業別名稱 |

圖示使用 `lucide-vue-next`。

選股器與自選股：產業改成可複選（設計稿是單選）；補上「包含 ETF」開關；自選股頁改成列出自選清單，加上備註與策略標籤；條件欄位的單位顯示在數值旁邊。

### 4.3 最低要求（設計稿未涵蓋的部分）
- 主要頁面（首頁、個股頁、自選、選股器）在 375px 寬時不會跑版、可以操作。
- 選股器的條件編輯器在窄螢幕上可以收合。
- 深色模式和淺色模式的文字都清楚可讀。
- 漲跌顏色採台股慣例：紅色代表上漲，綠色代表下跌。

手機版的設計稿完成後，再補上手機版的互動方式和 E2E 的手機尺寸測試。

---

## 5. 資料來源（實測）

### 5.1 交易所 OpenAPI（免費，不需金鑰）

- 一次請求就能拿到**全市場**的資料。
- 只提供**最新交易日**，無法指定日期。
- 日期是民國年格式，例如 `1151125`。

| 資料 | 上市（TWSE）`https://openapi.twse.com.tw/v1` | 上櫃（TPEx）`https://www.tpex.org.tw/openapi/v1` | 實測筆數（上市 / 上櫃） |
|---|---|---|---|
| 日成交 OHLCV | `/exchangeReport/STOCK_DAY_ALL`<br>欄位：Date, Code, Name, TradeVolume, TradeValue, OpeningPrice, HighestPrice, LowestPrice, ClosingPrice, Change, Transaction | `/tpex_mainboard_daily_close_quotes`<br>欄位：Date, SecuritiesCompanyCode, CompanyName, Open, High, Low, Close, Change, TradingShares, TransactionAmount, TransactionNumber… | 1,394 / 13,830（上櫃含權證） |
| 本益比、殖利率、淨值比 | `/exchangeReport/BWIBBU_ALL`<br>欄位：PEratio, DividendYield, PBratio | `/tpex_mainboard_peratio_analysis`<br>欄位：PriceEarningRatio, YieldRatio, PriceBookRatio, DividendPerShare | 1,088 / 894 |
| 公司基本資料（產業別） | `/opendata/t187ap03_L`<br>`產業別` 是 2 碼代碼 | `/mopsfin_t187ap03_O`<br>欄位：SecuritiesIndustryCode | 1,098 / 898 |
| 月營收 | `/opendata/t187ap05_L`<br>欄位：資料年月、當月營收、去年同月增減(%)… | `/mopsfin_t187ap05_O`<br>欄位同上市 | 1,091 / 898 |
| 重大訊息 | `/opendata/t187ap04_L`<br>欄位：發言日期、發言時間、公司代號、主旨、說明 | `/mopsfin_t187ap04_O` | 111 / 50 |
| 休市日 | `/holidaySchedule/holidaySchedule`<br>欄位：Name, Date, Weekday, Description | （和上市共用） | 29（目前是 116 年的資料） |
| 大盤指數 | `/exchangeReport/MI_INDEX`<br>欄位：日期、指數、收盤指數、漲跌、漲跌點數、漲跌百分比<br>以「指數」欄位**完全等於**「發行量加權股價指數」找出那一列（共 266 列、名稱不重複；不要用「包含『加權』」比對，否則會抓到「發行量加權股價報酬指數」等其他指數）。漲跌點數為正數，正負號在「漲跌」欄位 | `/tpex_index`（櫃買指數歷史資料，日期為**西元**格式）<br>欄位：Date, Open, High, Low, Close, Change<br>取最新一筆；漲跌幅用 Change ÷ 前一日 Close 計算 | 266 / 21（當月每日一筆） |

> **注意**
> - `t187ap04_L` 的 `主旨 ` 這個 key 後面多了一個空格，解析時要處理。
> - 休市日清單裡也有「開始交易日」「最後交易日」這類**不是休市**的項目。規則：`Name` 含「開始交易」或「最後交易」的是交易日，其餘都算休市（包含「市場無交易，僅辦理結算交割作業」）。
> - 休市日 API 每次只回傳**一個年度**的清單，年份不固定（2026-12 實測回傳的是 116 年，即 2027 年）。每次抓到後和 `meta/holidays.json` 合併：抓到的年份以新資料為準，其他年份保留。

股票數（2026-11-30 快照實測）：共 2,357 檔，其中普通股 1,989、ETF 368。本文件其他地方的「約 2,350 檔」以此為準。

**股票過濾規則**
- **普通股**：代碼是 4 位數字，而且不是 `00` 開頭。
- **ETF**：`00` 開頭（包含 6 碼和英文字尾，例如 `006201`、`00631L`、`00679B`）。標記為 `is_etf`，可以搜尋，也有個股頁，但**不列入**個股熱度的統計（§3.2）。
- **排除**：不符合上面兩種格式的代碼，例如非 ETF 的英文字尾代碼（如特別股）、位數不同的代碼（如權證）。ETF 的英文字尾不影響納入。
- **TDR**（91xx）：視為普通股納入，產業別為「存託憑證」（代碼 `91`）。

### 5.2 富果（免費方案，不升級）

| 項目 | 限制 |
|---|---|
| 歷史 K 線 REST | 每分鐘 60 次。<br>單次查詢區間必須**小於 1 年**，剛好 1 年會回 400。<br>日 K 可回溯到 2010 年，分 K 可回溯到 2023-05-23。 |
| 盤中 REST | 每分鐘 60 次 |
| WebSocket | **最多 5 個訂閱、1 條連線**（訂閱數以「股票 × channel」計算） |
| 全市場快照 `/snapshot/quotes` | 免費方案**沒有** |

> **實測**
> - 成交量單位：日／週／月 K 是**股**，分 K（REST 與 WebSocket）是**張**。後端一律換算成股數再回傳。
> - 分 K 可以指定 `from`／`to`（2024 年的資料查得到）；不帶區間時回傳約 1 個月。
> - **歷史分 K 不會馬上包含當天**：12/02 14:22（已收盤）查當天回 404，要等富果整理完才併入。當天的分 K 要用 `/intraday/candles/{symbol}?timeframe=`（格式、單位和歷史端點相同）。查無資料（例如休市日）時也是回 404。
> - WebSocket：`subscribe` 會回 `subscribed`（帶訂閱 id）再送當日 1 分 K 的 `snapshot`；`unsubscribe` 用 `{"id"}` 取消並釋放名額；第 6 檔回 `Subscription limit exceeded`；每 30 秒一次 `heartbeat`。
> - **不存在的代碼也會被接受並佔用名額**，所以後端只接受快照裡有的代碼。

**用途**
- 一次性回補 1 年的日 K。
- 個股頁的 K 線與分 K：由後端代理，並加上快取。
- 個股頁的即時 WebSocket。
- 盤後個股頁的當天收盤（§8.1 `quote`）。

### 5.3 財經新聞：Yahoo股市 RSS

- **端點**：`https://tw.stock.yahoo.com/rss?category=tw-market`（台股動態）。RSS 2.0，每次約 50 則。
- **欄位**：`title`、`link`、`pubDate`。`description` 是 Yahoo 合作夥伴的內文摘要，**不保存**。
- **沒有股票代碼標記**：不能對應到個股，所以只用於首頁「財經新聞」和個股頁「市場新聞」，不參與關注度（ADR 0016）。
- **用量**：每個交易日的 daily Job 抓一次。RSS 只提供最近的新聞，不做歷史回補。
- **使用條款**（Yahoo股市 RSS 說明頁）：
  - 只允許個人與非營利組織，在私人、非商業用途內免費使用。
  - 顯示時要標示來源為「Yahoo股市」；標題附的來源不得修改。
  - Yahoo 保留隨時、以任何理由要求停止散布的權利。
  - 因此網站必須能隨時停用這個來源（只需拿掉 daily Job 的抓取，頁面會顯示「新聞列表暫時無法取得」）。
- **空的也算失效**：RSS 解析後沒有任何新聞時，視為來源失效（`newsDegraded`），不顯示成「沒有新聞」。
- **不採用的做法**：鉅亨網官方 API 自 2026/1/1 起不再免費（需付費洽談）；鉅亨非官方端點和 Yahoo 個股 RSS 的理由見 §15.15。

### 5.4 Yahoo 股市（爬蟲，只用於盤中熱門）
- 頁面：`https://tw.stock.yahoo.com/rank/volume?exchange=TAI`、`/rank/change-up?exchange=TAI`
- 每列抓取代碼、名稱、價格、漲跌幅。
- 收到請求時才抓取，後端快取 60 秒。
- 失敗時回傳 502，並附中文訊息；失敗後 60 秒內不再重試，排隊的請求直接回 502，不會一個接一個重爬。

### 5.5 評估後不採用
- **Google News RSS**：robots.txt 禁止抓取 `/rss/`；每天需要查詢 2,350 次；用名稱查詢的誤判也多。
- **Yahoo 個股 RSS**：每檔最多只有 20 則，熱門股很快就滿；每天也需要 2,350 次請求。

---

## 6. 系統架構

### 6.1 總覽

```
                 ┌──────────── Cloud Scheduler（週一至週五 13:00；週二至週六 07:00；18:00 / 21:00 已於 2026/12/16 暫停）
                 ▼
  Cloud Run Job「daily」── 交易所 OpenAPI（含休市日）、Yahoo股市 RSS 新聞列表
                 │          → 正規化 → 指標 → 關注度 → AI 每日解讀
                 ▼
            GCS（快照）
                 │  收到請求時，若距上次檢查超過 10 分鐘，就檢查是否有新版本
                 ▼
  Cloud Run 服務（FastAPI，最多 1 個 instance，timeout 3600 秒）
   ├─ 記憶體快照 → /api/market、/api/screener、/api/stocks
   ├─ 富果 REST 代理（含快取與配額控管）→ /api/stocks/:symbol/candles
   ├─ 富果 WebSocket ×1（管理訂閱預算）→ /ws/realtime
   ├─ Gemini（SSE）→ /api/ai/*
   └─ 靜態前端（Vue SPA）
                 ▲
  瀏覽器：多個分頁 ─BroadcastChannel 選出 leader─▶ 只有 leader 連 /ws/realtime
                    ◀── leader 用 BroadcastChannel 把行情轉發給其他分頁 ──
```

### 6.2 Repo 結構（monorepo）

```
stock-market-heat/
  backend/
    app/
      main.py            # 建立 app、lifespan、註冊 router；SPA fallback 最後註冊
      core/              # 設定、時間（Asia/Taipei）、錯誤格式、request id
      routers/           # market, stocks, screener, realtime, ai, rankings, seo, health, spa
      services/          # 快照載入、篩選、富果 REST/WS 客戶端、Gemini、AI 限流、Yahoo、公告查詢
      market/            # sources/, store.py, normalize.py, indicators.py, builder.py, snapshots.py, industries.py, presets.json, ai_daily.py, jobs/daily.py, jobs/backfill.py
    tests/
    requirements.txt
    requirements-dev.txt
  frontend/              # Vue 3 + Vite
  .github/workflows/ci.yml  # 推送到 main 的 CI（§12.2）
  docs/adr/
  infra/                 # 建立 GCP 資源的 gcloud 指令
  Dockerfile             # 服務和三個 Job 共用同一個 image
  .dockerignore
  cloudbuild.yaml
```

---

## 7. 資料管線

### 7.1 流程

**Cloud Run Job「daily」**：Cloud Scheduler 在週一至週五 13:00，以及週二至週六 07:00（Asia/Taipei）觸發（§7.6）。
1. 抓取 §5.1 的資料（上市、上櫃共 10 次請求，加上休市日 1 次、大盤指數 2 次），以及 Yahoo股市 RSS 的新聞列表。
2. 檢查資料日期。以下情況直接結束：
   - 資料日期不是今天，也不是今天之前最近一個交易日（交易所還沒更新）。
   - 資料日期不是今天，而且那一天已經有快照（休市，或交易所還沒更新今天的資料）。
   - 那一天已經處理過（冪等）。

   **例外（先於以上檢查）**：資料日期的快照已經存在、但它的市場解讀不是 ready（Gemini 失敗，或還沒產生），而且有設定 Gemini 金鑰時，不重建快照（步驟 3–5 不執行），只重新執行步驟 6，結果為 `ai_retried`。每次排程最多呼叫一次 Gemini，直到成功為止。傍晚上櫃已更新、上市還沒時（§7.6），這個例外也會生效，所以那幾次排程能補上解讀。`--force` 仍然整個重建。
3. 把原始回應存到 `raw/`，休市日資料寫入 `meta/holidays.json`。
4. 正規化後寫入 `daily/{date}`。
5. 讀取最近 260 個交易日，計算指標、關注度和關注度排名，寫入 `snapshot/{date}`，再更新 `snapshot/latest.json`，並把日期加進 `snapshot/index.json`（可查詢的日期清單）。
6. 用快照產生「市場解讀」（Gemini），寫入 `ai/market-daily/{date}`。

**API 服務**
- 啟動時載入最新快照。
- 之後**每次收到請求時**，如果距離上次檢查已經超過 10 分鐘，就讀一次 `snapshot/latest.json`。發現新版本時重新載入。
- 不使用背景計時器，原因見 §15.6。
- 歷史日期的快照（§3.2「查看歷史日期」）在被請求時才載入，記憶體中最多保留 5 個歷史日期（LRU），避免把 60 天全部載入。

**Cloud Run Job「backfill」**：上線前手動執行一次。
- 對每一檔股票呼叫一次富果 `historical/candles?timeframe=D`（區間 364 天）。
- 每 1.1 秒最多 1 次請求。checkpoint 存在 GCS，中斷後可以接著跑。
- 約 2,350 檔，大約需要 45 分鐘。結果轉成 `daily/{date}` 格式。
- 不回補新聞：RSS 只有最近的新聞，而且新聞不參與關注度，所以不影響 20 日基準。

### 7.2 GCS 檔案配置（`gs://$SNAPSHOT_BUCKET/`）

```
raw/{source}/{YYYY-MM-DD}.json.gz       # 原始回應。source：twse_day, twse_val, tpex_day, tpex_val,
                                         #   twse_co, tpex_co, twse_rev, tpex_rev, twse_ann, tpex_ann, holidays,
                                         #   twse_index, tpex_index, yahoo_rss
daily/{YYYY-MM-DD}.json.gz               # 正規化後的全市場日資料（每檔一列）
news/{YYYY-MM-DD}.json.gz                # 當日 Yahoo股市 新聞列表（newsId, title, url, publishAt）
meta/holidays.json                       # 已過濾的休市日清單（西元日期）
snapshot/{YYYY-MM-DD}.json.gz            # API 使用的完整快照
snapshot/latest.json                     # {"date": "...", "path": "...", "builtAt": "..."}
snapshot/index.json                      # 可查詢的快照日期清單（新到舊），供「查看歷史日期」使用；每次發布時由 snapshot/ 資料夾重建，不做讀取後加一天再寫回
ai/market-daily/{YYYY-MM-DD}.json        # 市場解讀
backfill/candles/{symbol}.json.gz       # 回補中間結果：每檔的日 K，轉成 daily 前先存這裡
backfill/checkpoint.json
```

- 本機開發使用相同的配置，只是根目錄改成 `SNAPSHOT_LOCAL_DIR`。
- 程式透過 Store 介面切換兩者：`LocalStore` / `GCSStore`。

### 7.3 正規化日資料（每檔一列）

```json
{
  "symbol": "2330", "name": "台積電", "market": "TSE", "industry": "24", "is_etf": false,
  "open": 1000.0, "high": 1010.0, "low": 995.0, "close": 1005.0,
  "change": 5.0, "change_pct": 0.5, "volume": 25000000, "value": 25100000000,
  "pe": 25.1, "dividend_yield": 1.6, "pb": 7.2,
  "revenue_yoy_pct": 30.2, "revenue_month": "2026-10",
  "announcement_count": 0
}
```

- **數字清洗**：去掉千分位逗號；`--` 和空字串轉成 `null`。
- **日期**：民國年轉西元年。
- **漲跌幅**：`change_pct` 用前一日收盤價計算。
- **月營收、產業、估值**：來源成功時，每一天帶入當天來源的資料；來源成功但沒有這檔時留空（`null`），不沿用前一日。來源失敗時才沿用前一日的值（見 §7.1 單一來源失敗）。ETF 的產業固定為 `00`。

### 7.4 指標與關注度（純函式，必須有單元測試）

**技術指標**

| 欄位 | 定義 |
|---|---|
| `ma5` / `ma20` / `ma60` | 收盤價的簡單移動平均。資料不足時為 `null` |
| `volume_ratio_5d` | 今日成交量 ÷ 前 5 日平均成交量（不含今日） |
| `rsi14` | Wilder RSI，14 日 |
| `high_52w` / `low_52w` | 近 250 個交易日（含今日）的最高價／最低價 |
| `cross_above_ma20` / `cross_above_ma60` | 昨日收盤 ≤ 昨日 MA，而且今日收盤 > 今日 MA |
| `is_new_high_52w` | `close >= high_52w` |

**關注度分數**（只計算普通股，不含 ETF）

```
對每一項 x ∈ {volume, |change_pct|}：
  z = (x_today − mean(x_前20日)) / max(std(x_前20日), floor_x)
  z 限制在 [−3, 3] 之間
attention = w_vol·z_vol + w_move·z_move                   # 預設權重 0.67 / 0.33（ATTENTION_WEIGHTS）
```

- **`floor_x`**：避免標準差接近 0 時分數暴衝。初始值：volume 取平均值的 10%（至少 1 股），move 取 0.5 個百分點。之後依實際資料調整。
- **新聞來源失效時**：不影響關注度，因為新聞不計分（ADR 0016）。快照只記錄 `newsDegraded`。
- **歷史不足時**：歷史資料少於 20 日的股票（例如新上市）不計算分數，顯示「資料不足」。
- **保存組成**：快照會保存兩項的 z 值和各自的貢獻（`w × z`），供 UI 顯示。兩項貢獻相加等於 `attention`。
- **排名**：依 `attention` 由高到低排出 `attention_rank`（1 起算），只排普通股。
- **呈現**：UI 直接顯示 `attention`（帶正負號、一位小數），不換算成其他尺度（§3.2、§15.10）。

**和均線的距離**
- `ma20_gap_pct = (close − ma20) ÷ ma20 × 100`，`ma60_gap_pct` 同理；MA 為 `null` 時也是 `null`。

**產業熱度**（不含 ETF）
- 平均漲跌幅：等權平均，另外提供以成交值加權的版本。
- 成交值占全市場的比例。
- 成交值 ÷ 該產業前 5 日的平均成交值。
- 上漲家數的比例。

### 7.5 預設策略

條件只能用 AND 組合，以篩選條件 JSON 描述。

| id | 名稱 | 分類標籤 | 說明文字 | 條件 |
|---|---|---|---|---|
| `volume_surge_red` | 爆量長紅 | 熱門 | 量比 ≥ 2・漲幅 ≥ 3% | `volume_ratio_5d >= 2` 且 `change_pct >= 3` |
| `break_ma60` | 突破季線 | 趨勢 | 收盤突破 MA60 | `cross_above_ma60 == true` |
| `new_high_52w` | 52 週新高 | 動能 | 收盤創近一年新高 | `is_new_high_52w == true` |
| `rsi_oversold` | RSI 超賣 | 反轉 | RSI14 ≤ 30 | `rsi14 <= 30` |
| `high_yield` | 高殖利率 | 價值 | 殖利率 ≥ 5%・PE > 0 | `dividend_yield >= 5` 且 `pe > 0` |
| `revenue_growth` | 營收成長 | 基本面 | 月營收年增 ≥ 20% | `revenue_yoy_pct >= 20` |

- daily Job 在建快照時，順便算出每一檔符合哪些預設策略，存成 `matched_presets[]`（id 陣列），供自選股頁使用，前端不必再算一次。

門檻值放在設定檔，可以調整。

### 7.6 排程、冪等與市場狀態
- **排程時間**：週一至週五 13:00，以及週二至週六 07:00。18:00、21:00 的排程已於 2026/12/16 暫停。依 12/02–12/16 的紀錄，快照只在 07:00 產生；13:00 的排程主要用來重試 AI 解讀，快照已存在時會跳過。
  - 實測：櫃買在當天傍晚已更新（實測 7 個交易日，16:00 至 18:04 的檢查都已是當天；12/07 16:02 已是 12/07）。證交所 `STOCK_DAY_ALL` 在當天 21:00 的檢查仍是前一個交易日（實測 8 個交易日，12/02 至 12/11）；隔天 07:00 排程的第一個請求（約 07:00:10–07:00:20）都已經是前一個交易日的資料（實測 7 個早上：12/04、12/05、12/08 至 12/12）。探測 Job 的 Last-Modified 量到：證交所約在隔天 05:20（台北時間；12/12、12/15、12/16 三次都是 05:20:44），櫃買約在當天 16:00（12/14、12/15、12/16 都是 16:00:06）。以這幾次觀察，07:00 前證交所已經更新；樣本還少，仍要看之後的紀錄是否穩定。07:00 只是第一次能看到前一交易日資料的檢查，不是證交所的更新時間；更新晚於 07:00 時，13:00 之後的排程會補上。
  - 12/03 12:15 的非排程執行第一次看到 12/02 的資料已更新（12/02 21:00 的檢查還沒有）。這只代表更新發生在這段時間內，不是「12:14 才更新」，也不與 07:00 的紀錄衝突。
  - 產生快照要求上市、上櫃的資料日期相同，不同時回傳 `not_ready`（`daily.py`）。因此 07:00 與 13:00 的排程都可能成功；已成功的快照不會被重複產生。快照已存在、市場解讀還沒成功時，會改為重新產生解讀（`ai_retried`，見 §7.1）。
  - 持續量測：`stock-market-heat-probe`（見 infra/README.md）每 30 分鐘記錄一次證交所 `STOCK_DAY_ALL` 與櫃買 `tpex_mainboard_daily_close_quotes` 的資料日期與 Last-Modified（台北時間）。櫃買的 Last-Modified 在 12/12 17:48 查到是 16:00:06，18:17 查到變成 18:00:06，但資料日期都是 12/11；所以判斷更新要看資料日期何時變，不能只看 Last-Modified。
- **接受的資料日期**：今天，或今天之前最近一個交易日（中間只隔休市日也算）。後者讓隔天早上之後能補產生前一個交易日的快照；更舊的資料視為交易所尚未更新。`latest.json` 只會往後移（日期比目前的舊就不更新），補產生不會讓網站倒退。
  - 本機開發可以加 `--allow-past`（`python -m app.market.jobs.daily --allow-past`），接受交易所目前提供的最新一天，即使不是今天。
- **冪等**：`daily/{date}` 已經存在時，跳過正規化。快照已經存在時直接結束（`already_done`），但市場解讀還沒成功時例外，見 §7.1 步驟 2。可以用 `--force` 強制重建。
- **休市日**：資料是前一個交易日、而且已經有快照時，直接結束並記錄 log（`休市` 或 `交易所尚未更新`），不算錯誤；但市場解讀還沒成功時例外，見 §7.1 步驟 2。
- **單一來源失敗**：例如月營收失敗時，沿用前一期的資料，並在快照標記 `stale_sources`。只有日成交失敗才算整個 Job 失敗。
- **公告晚於資料日期**：重大訊息清單裡有發言日期晚於資料日期的公告時（例如補建較早的一天，交易所已經是之後的公告），這一天不寫入 `raw/twse_ann`、`raw/tpex_ann`，公告不放進快照，並在快照標記 `stale_sources`。已經存在的檔案保留，不覆寫。
- **市場狀態 `marketStatus`**：由後端在收到請求時計算，依據是 `meta/holidays.json` 和 Asia/Taipei 的時間。
  - `closed_holiday`：休市日或週末
  - `pre_open`：09:00 以前
  - `open`：09:00–13:30
  - `after_close`：13:30 以後

---

## 8. API 規格

所有 API 路徑都以 `/api` 開頭。錯誤格式統一如下：

```json
{ "error": { "code": "RATE_LIMITED", "message": "今日 AI 使用次數已達上限，請明天再試", "requestId": "..." } }
```

- 每個回應都帶 `X-Request-ID` header。
- 快照類的回應都帶 `asOf`（資料日期）。

### 8.0 共用資料格式

**`StockRow`**：所有列表（排行、產業個股、選股結果、自選股）都回傳這個格式，前端用同一個表格元件呈現。

```json
{
  "symbol": "2330", "name": "台積電", "market": "TSE",
  "industry": "24", "industryName": "半導體業", "isEtf": false,
  "close": 1045.0, "change": 25.0, "changePct": 2.45,
  "volume": 41285000, "value": 43142825000, "volumeRatio5d": 2.8,
  "attention": 2.6, "attentionRank": 1,
  "attentionParts": { "volume": 1.0, "move": 0.2 }
}
```

- `volume` 一律是**股數**；前端顯示「張」時自行除以 1000。
- ETF、歷史不足 20 日的股票：`attention`、`attentionRank`、`attentionParts` 為 `null`。

**`StockDetail`**：個股頁使用，等於 `StockRow` 再加上：
`open, high, low, ma5, ma20, ma60, ma20GapPct, ma60GapPct, rsi14, high52w, low52w, pe, dividendYield, pb, revenueYoyPct, revenueMonth, matchedPresets[], attentionLevel`

- `attentionLevel` 是 §3.2 分級表的說明文字，由後端決定，前端直接顯示。
- `quote`：盤後的當天收盤 `{date, close, change, changePct}`，見 §8.1；其他時間為 `null`。

**`Announcement`**：`{id, symbol, name, date, time, subject, path}`
- `id`：由「公司代號 + 發言日期 + 發言時間」組成，例如 `2330-20261125-163015`，可讀、穩定、不會重複。
- `path`：站內公告頁的路徑，例如 `/stocks/2330/announcements/2330-20261125-163015`。
- 公告詳細內容由 `GET /api/stocks/{symbol}/announcements/{id}` 提供：`Announcement` 再加上 `description`（重大訊息的「說明」全文）、`clause`（符合條款）、`occurredDate`（事實發生日）。

**連結與 SEO**
- **公告連到站內頁，不深層連結到公開資訊觀測站。** 觀測站的頁面用表單查詢或網址 `#` 路由，沒有穩定、可被搜尋引擎索引的單篇網址；而說明全文 OpenAPI 已經提供，站內頁就能完整呈現。
- 站內公告頁的要求：
  - 網址是固定的路徑（不用 query string、不用 `#`），重新整理或直接分享都能打開。
  - 有自己的 `<title>`（「台積電 2330 重大訊息：{主旨}｜stock-market-heat」）、`description`（說明前 120 字）、canonical。
  - 頁面底部註明「資料來源：公開資訊觀測站」，並以文字連結到觀測站首頁 `https://mops.twse.com.tw/`。
  - 列入 `sitemap.xml`（只列最近 90 天的公告）。
- **所有外部連結**（財經新聞、觀測站、Yahoo）一律加上 `target="_blank"` 和 `rel="noopener noreferrer nofollow"`：不把網站權重傳給外站，也避免新分頁存取原頁面。
- 站內連結（個股、產業、公告）一律用一般的 `<a href>`，讓搜尋引擎可以爬到，不只用 JavaScript 跳頁。

**`NewsItem`**：`{newsId, title, url, publishedAt, source}`
- `url` 是 Yahoo股市 RSS 的原文連結；`source` 固定為 `Yahoo股市`。`newsId` 是原文網址的雜湊（字串）。

### 8.1 市場與股票

**`GET /api/market/dates`**
- 回傳可以查詢的快照日期，新到舊，最多 60 個交易日：`{latest, dates[]}`。

**`GET /api/market/overview?date=YYYY-MM-DD`**（`date` 省略時為最新一天）
- 回應：

```
{
  asOf, isLatest, marketStatus,
  indices: [{code: "TAIEX"|"TPEX", name, close, change, changePct}],
  breadth: {up, down, flat},
  totalValue, totalValueVs5dPct,
  industries: [{code, name, changePct, changePctValueWeighted, valueShare, valueVs5d, upRatio,
                topStocks: StockRow[3]}],          // 依漲跌幅取前 3 檔
  attentionTop: StockRow[30],
  rankings: {gainers, losers, value, volumeSurge, etf},   // 各 StockRow[30]
  announcements: {total, items: Announcement[]},
  aiSummary: {status: "ready"|"pending"|"failed", sections?: [{title, text}]},
  news: NewsItem[10],                         // 財經新聞列表（Yahoo股市）
  degraded: {news: boolean, staleSources[]}
}
```

- `date` 不在 `/api/market/dates` 的清單內時，回傳 404 和中文訊息「查無該日資料」。
- `marketStatus` 永遠是**現在**的市場狀態，跟 `date` 無關。

**`GET /api/market/industries/{code}?date=`**
- 回傳 `{asOf, industry: {code, name, changePct, valueShare, upRatio}, items: StockRow[]}`。

**`GET /api/stocks`**
- 回應：`[{symbol, name, market, industry, industryName, isEtf}]`，包含 ETF。
- 給搜尋使用，可以長時間快取。

**`GET /api/stocks?symbols=2330,2317,…`**（批次查詢）
- 回應：`{asOf, items: (StockRow & {matchedPresets[]})[]}`。
- 給自選股頁使用，最多 50 檔。查不到的代碼列在 `notFound[]`，不讓整個請求失敗。

**`GET /api/stocks/{symbol}`**
- 回應：`StockDetail`，加上 `news: NewsItem[10]`（市場新聞，和首頁相同，不分個股）、`announcements: Announcement[5]`（最近 5 則），以及 `quote`。
- `quote`：只在盤後（`marketStatus` 為 `after_close`）查富果日 K 的當天那一根，格式 `{date, close, change, changePct}`。`change` 是當天收盤減前一個有收盤價的交易日收盤。盤前、盤中、休市，或富果還沒併入當天的日 K 時為 `null`，頁首沿用快照。見 ADR 0017。

**`GET /api/stocks/{symbol}/announcements/{id}`**
- 回應：公告詳細內容（見 §8.0 `Announcement`）。找不到時回傳 404 和中文訊息「查無此公告」。
- 資料來自 GCS 中保存的每日重大訊息（`raw/twse_ann`、`raw/tpex_ann`）；保存範圍和 `raw/` 的 lifecycle 一致（§12.1）。
- 限流：每個 IP 每分鐘最多 20 次（`ANNOUNCEMENT_CALLS_PER_MINUTE = 20`）。超過時回 429 和統一格式的 `RATE_LIMITED`，並帶 `Retry-After`。查無的 ID 也會讀 GCS，所以要限制（§15.22）。

- `GET /api/stocks/{symbol}/candles?tf=D|W|M|1|5|15|30|60&from=YYYY-MM-DD&to=YYYY-MM-DD`
  - 回應：`{symbol, tf, from, to, candles: [{time, open, high, low, close, volume}]}`。`time` 在日／週／月 K 是日期，分 K 是帶 `+08:00` 的時間；`volume` 一律是股數。
  - 省略 `from`／`to` 時：日 K 近 6 個月、週 K 近 2 年、月 K 近 3 年；分 K 為「當日」（今天有交易就是今天，否則是最新快照的日期）。
  - 分 K 的區間最多 31 天，超過回傳 422。日、週、月 K 的區間最多 6 年，超過回傳 422（中文訊息「日、週、月 K 查詢區間最多 6 年」）。
  - 分 K 區間包含今天（Asia/Taipei）時，今天的部分由後端改呼叫富果的 intraday 端點，之前的日期走歷史端點，再合併；只保留區間內的資料。富果回 404 時當作沒有資料，回傳空陣列。
  - 由後端呼叫富果。區間超過 1 年時，後端分段查詢再合併。
  - 快取：日、週、月 K 的 key 含快照日期，快照更新後失效。區間包含今天時只快取 60 秒，讓盤後併入的當天那一根很快出現；區間全在過去時最多快取 24 小時（ADR 0018）。分 K 盤中快取 30 秒，其他時間 10 分鐘。
  - 超過配額時回傳 429，附中文訊息和 `Retry-After`。
  - 每個 IP 每分鐘最多 10 次真的打到富果的呼叫（快取命中不算，見 §11.1）。超過時回傳 429「K 線查詢太頻繁，請稍後再試」和 `Retry-After`，而且不扣全站額度。
**`GET /api/rankings/yahoo?type=volume|change-up`**
- 回應：`{items: [{symbol, name, price, changePct}], sourceUrl, fetchedAt}`，快取 60 秒。
- 爬蟲要多抓價格和漲跌幅欄位（§5.4）。

**安全限制**：不提供可以轉發任意富果路徑的萬用代理。富果只能透過上面明確定義的端點存取。

### 8.2 選股器
- `GET /api/screener/fields`：回傳
  - `fields: [{field, label, type: number|boolean, ops[], unit?}]`
  - `presets: [{id, name, tag, description, filter}]`（內容見 §7.5，`filter` 是可以直接送給 `POST /api/screener` 的條件）
- `POST /api/screener`，請求範例：

```json
{
  "market": ["TSE", "OTC"],
  "industry": ["24"],
  "includeEtf": false,
  "conditions": [
    { "field": "volume_ratio_5d", "op": ">=", "value": 2 },
    { "field": "cross_above_ma60", "op": "==", "value": true }
  ],
  "sort": { "field": "attention", "dir": "desc" },
  "limit": 100
}
```

- **運算子 `op`**：`>`、`>=`、`<`、`<=`、`==`、`!=`。
- **限制**：
  - 欄位必須在白名單內。
  - `limit` 最多 200。
  - 條件最多 10 個。
  - `includeEtf` 預設為 `false`。
- **驗證**：後端手動檢查（`backend/app/services/screener.py` 的 `validate`），不使用 Pydantic 模型。驗證失敗時回傳 422 和中文訊息。
- **回應**：`{asOf, total, items: (StockRow & {matchedPresets[], metrics})[]}`。`metrics` 是所有篩選欄位的數值，讓畫面可以顯示「為什麼符合」。選股器只查最新一天的快照，不支援歷史日期。
- **欄位白名單**：收盤價、漲跌幅、成交量（**張**）、成交值（**億元**）、量比、關注度、RSI14、距 MA20／MA60、本益比、殖利率、淨值比、月營收年增、突破月線、突破季線、52 週新高。成交量與成交值換成使用者直覺的單位再比較。
- **排序**：只能用白名單內的欄位；沒有數值的股票一律排在最後。
- **錯誤訊息**：指出是第幾個條件、哪個欄位錯了，例如「第 1 個條件：「RSI14」的值必須是數字」。
- 預設策略的 `filter`：上市＋上櫃、全部產業、不含 ETF、依關注度由高到低、`limit` 200。
- **URL 序列化**：把上面的 JSON 壓成精簡格式，再用 base64url 編碼，放進 `?q=`。

### 8.3 即時
`WS /ws/realtime`

**連線條件**（ADR 0020、§15.19）
- `Origin` 必須在 `PUBLIC_ORIGIN` 內；不在或沒有 `Origin` 時，先送出 `{"error": {"code": "FORBIDDEN_ORIGIN", "message", "requestId"}}`，再以 1008 關閉。
- 同一個 IP（取法同 §10.4）最多 20 條連線。超過時送出 `{"error": {"code": "RATE_LIMITED", "message", "requestId"}}`，再以 1013 關閉。
- 單一連線每秒最多 10 則訊息（訂閱與取消都算）。超過時送出同樣格式的 `RATE_LIMITED` error，再以 1008 關閉（ADR 0020、§15.19）。正常的前端遠低於這個值。

**Client → Server**
- `{"action":"subscribe","symbol":"2330"}`
- `{"action":"unsubscribe","symbol":"2330"}`

**Server → Client**
- `{"type":"status","state":"authenticated|reconnecting|error","message?"}`
- `{"type":"snapshot","symbol","candles":[]}`
- `{"type":"candle","symbol","candle":{}}`
- `{"type":"subscription_full","symbol","message"}`：`message` 依原因不同：
  - 全站的富果名額用完：「即時訂閱已滿，已改用非即時資料」
  - 同一條連線超過 2 檔：「同一條連線的即時訂閱已滿，已改用非即時資料」
  - 同一個 IP 的所有連線合計超過 2 檔（同一檔只算一次）：「同一個網路的即時訂閱已滿，已改用非即時資料」
- `{"type":"heartbeat"}`：每 15 秒一次，讓前端「35 秒沒收到訊息就重連」不會在沒有成交時誤判。
- 代碼不在快照裡時回 `{"type":"status","state":"error","symbol","message":"查無此股票"}`，不送給富果。
- `candle` 的 `volume` 是股數（和 candles API 一致）。

**說明**
- 後端只維持一條富果 WebSocket 連線，訂閱管理見 §11.1。
- Cloud Run 的單一請求最長 60 分鐘（服務設定 `--timeout=3600`）。所以瀏覽器的 WebSocket **最多 60 分鐘會被切斷一次**，這是預期中的行為。前端的重連機制（§9.3）會自動接回，並重新送出訂閱。
- 連線條件與上限（每條連線、每個 IP 的檔數）見 §15.19。前端的 2 檔（§9.4）是第一層，伺服器的上限是第二層。

### 8.4 AI
- `GET /api/ai/market-daily?date=`：回傳預先產生的解讀 `{date, status, sections: [{title, text}]}`。四段的 `title` 固定為「整體」「產業」「關注焦點」「留意事項」。
- `GET /api/ai/quota`：回傳 `{remainingToday, dailyLimit, globalRemaining, resetAt}`，讓 AI 分頁一打開就能顯示剩餘次數。不扣次數，也不受 AI 限流限制。
- `POST /api/ai/stock`
  - 請求：`{symbol, template, filter?, followUp?}`
    - `filter`：`explain_screen` 範本必填，格式同 §8.2，後端會驗證。從選股器的結果點進個股頁時，網址帶 `?q=`，AI 分頁才會出現這個範本。
    - `followUp`：`{question, previousAnswer}`。問題最多 200 字，含常見的提示詞注入寫法時回 422。追問也扣 1 次，而且不快取。
  - 存取控制：只接受 `Origin` 是本站網域的請求，另外受 §10.4 的限流限制。
  - 回應：`text/event-stream`，事件如下：

```
event: meta   data: {"requestId":"...","cached":false,"remainingToday":9}
event: delta  data: {"text":"..."}
event: error  data: {"error":{"code":"UPSTREAM_TIMEOUT","message":"AI 回應逾時，請稍後再試","requestId":"..."}}
event: done   data: {}
```

  - 超過限流時，在開始串流之前就回傳 429，附中文訊息和 `Retry-After`。
  - `Origin` 不在 `PUBLIC_ORIGIN` 內時回 403（`FORBIDDEN_ORIGIN`）；沒有設定 Gemini 時回 503。
  - `error` 事件的 data 和其他錯誤一樣是統一格式 `{"error": {"code", "message", "requestId"}}`。`code`：`UPSTREAM_TIMEOUT`、`UPSTREAM_ERROR`、`UNSAFE_OUTPUT`（出現禁止用語）、`EMPTY_ANSWER`。還沒產生任何內容就失敗時，退回這一次的次數。
  - 先扣次數再準備資料，被限流擋下的請求不會花富果配額抓 K 線。
  - 命中同題快取時，`cached: true`，不扣次數。
- `POST /api/ai/screener-from-text`（M7）
  - 請求：`{text}`（最多 200 字，過濾提示詞注入）；回應：`{filter, explanation, remainingToday}`。
  - 提示詞只列出欄位白名單、運算子、單位與產業代碼，模型輸出 JSON；描述和選股無關時回 422「沒辦法把這段描述轉成篩選條件，請換個說法，例如「爆量突破季線的半導體股」」。
  - 每次轉換扣 1 次 AI 額度；上游失敗或逾時（20 秒）退回次數，模型有回應但條件不合法則照算。
  - 選股器上方提供輸入框，轉出的條件直接套用到編輯器與網址，並在結果上方顯示「AI 的理解」；使用者之後改了條件，這段說明就隱藏。
  - `filter` 必須通過 §8.2 的 schema 驗證。驗證失敗時回傳 422 和中文提示。
  - 存取控制和限流同 `/api/ai/stock`。

### 8.5 其他
- `GET /health`：回傳 `{status, snapshotDate, fugle}`。`fugle` 是富果連線狀態：`disabled`（沒有設定 `FUGLE_API_KEY`）、`idle`、`connecting`、`authenticated`、`reconnecting`、`error`。
- `GET /robots.txt`、`GET /sitemap.xml`。sitemap 包含首頁、選股器、所有個股頁，以及最近 90 天的公告頁。
  - robots 排除 `/api/` 與 `/watchlist`；網域取 `PUBLIC_ORIGIN` 的第一個值。
  - sitemap 每份快照只建一次並快取在記憶體。
- SPA fallback 最後註冊，而且不能攔截 `api/`、`ws/`、`assets/` 開頭的路徑，也不能攔截 `health`。

---

## 9. 前端架構

### 9.1 技術
Vue 3、Vite、TypeScript、Pinia、Tailwind v4、lightweight-charts、Vitest（jsdom）、Playwright，套件管理用 npm。

### 9.2 路由

| 路徑 | 頁面 |
|---|---|
| `/?date=YYYY-MM-DD` | 熱度首頁（`date` 省略時為最新一天） |
| `/screener?q=` | 選股器 |
| `/watchlist` | 自選股（`noindex`） |
| `/stocks/:symbol?tab=overview\|kline\|realtime\|ai` | 個股頁（預設 `overview`） |
| `/stocks/:symbol/announcements/:id` | 公告頁（§8.0「連結與 SEO」） |
| `/industries/:code` | 產業內個股（也可以做成首頁上的展開區塊） |

### 9.3 狀態與模組

**Pinia store**
- `market`：overview（含 `marketStatus`）和股票清單，啟動時載入。
- `watchlist`：同步到 localStorage，並用 `storage` 事件做跨分頁同步。
- `strategies`：使用者自訂的策略，存在 localStorage。

**API 層**
- 一個 fetch 包裝層，負責：
  - 帶上 request id
  - 把錯誤轉成中文訊息
  - 支援 AbortSignal

**Composables**
- `useKlineRange`：區間、解析度和預設值。
- `useCandles`：呼叫 `/api/stocks/:symbol/candles`。
- `useTabLeader`：多分頁的 leader 選舉（§9.4）。
- `RealtimeCoordinator`（`realtime/coordinator.ts`，用 `getCoordinator()` 取得）：
  - 在 leader 分頁持有 WebSocket，負責合併各分頁的訂閱，並轉發行情。
  - 在 follower 分頁送出需求、接收轉發的行情。
- `useRealtime(symbol)`：給頁面使用的介面。不論目前是 leader 或 follower，都回傳同樣的 `candles`、`lastCandle`、`state`。
- `useSseStream.ts`（匯出 `postSse`）：AI 串流。

**WebSocket 連線的行為要求**（leader 分頁）
- 指數退避重連，間隔從 500ms 逐步拉長到 30s。
- 35 秒沒收到任何訊息，就視為斷線並重新連線。
- 網路恢復（online 事件）時立即重連。
- 重連成功後，重新送出所有訂閱。

**元件**
- `CandleChart`：K 線加成交量副圖，時區固定為 Asia/Taipei。
- `LineChart`：即時折線。
- 熱度和排行列表使用虛擬捲動或分批渲染。選股結果最多 200 筆。

### 9.4 多分頁連線治理

**問題**

使用者在同一個瀏覽器開好幾個分頁看即時行情時，如果每個分頁各自建立 WebSocket，會造成：
- 重複訂閱，吃掉後端的富果訂閱預算（全站最多 5 個）。
- 重複的頻寬和連線。
- 背景分頁持續渲染高頻更新，浪費 CPU 和電量。

**目標**
- 同一個瀏覽器內，**任何時刻最多只有一個分頁（leader）持有即時 WebSocket**。
- 其他分頁（follower）不建立連線，改由 leader 轉發行情。
- 即時分頁的標示：leader 顯示「由此分頁連線」，收到轉發的 follower 顯示「透過其他分頁連線」。兩者都是即時行情。
- 隱藏中的分頁不渲染高頻更新。
- 每個瀏覽器最多同時即時訂閱 **2 檔**（`MAX_SYMBOLS_PER_BROWSER = 2`），保護全站的訂閱預算。伺服器端也有每條連線與每 IP 的同樣上限（§15.19）。

**A. leader 選舉**

- **通訊**：`BroadcastChannel('stock-market-heat:realtime')`，在同源的所有分頁之間廣播。
- **任期（term）**：格式為 `{counter, ownerId}`。
  - `counter` 是存在 localStorage 的遞增計數，每次有分頁成為 leader 就加 1。
  - 新的 counter = `max(localStorage 中的值, 自己看過的最大 counter) + 1`。
  - 比較任期時，counter 大的勝出；counter 相同時，用 `ownerId` 決定，確保結果唯一。
  - localStorage 無法使用時，counter 改用 `Date.now()`。
- **選舉訊息**：

  | 訊息 | 何時送出 | 收到時的處理 |
  |---|---|---|
  | `request-leader` | 分頁變成可見時，或使用者開啟即時功能時 | 目前的 leader 讓出（送出 `leader-release`，並用 `to` 指定發出請求的分頁），轉為 follower；如果讓出的 leader 本身是可見的，標記為 suspended |
  | `leader-announcement` | 分頁剛成為 leader 時 | 記錄這個任期，轉為 follower |
  | `leader-heartbeat` | leader 每 **1 秒**送一次 | 更新「最後一次看到心跳的時間」，重設失效計時器；如果自己是任期較舊的 leader，就退位 |
  | `leader-release` | leader 主動讓出，或分頁關閉、元件卸載時 | 只有任期和目前已知的 leader **完全相同**時才處理，延遲送達的舊訊息直接忽略。處理方式：清除 leader。若帶有 `to`（因 `request-leader` 而讓出），只有 `to` 指定的分頁爭取 leader，其他分頁維持 follower、等它的 `leader-announcement`；沒有 `to`（分頁關閉、停用）時，可見的分頁準備爭取 leader |

- **爭取 leader**：
  - 先等 200ms，再加上 0–200ms 的隨機延遲，降低多個分頁同時爭取的機率。
  - 延遲結束後，如果最近 3 秒內有其他 leader 的心跳，就放棄並維持 follower；否則成為 leader。
- **失效偵測**：follower 超過 **3 秒**沒收到心跳，就判定 leader 已經失效（例如 leader 分頁當掉，或被系統凍結）。這時，可見的分頁會爭取成為 leader。
- **可見的分頁優先**：
  - 只有**可見**的分頁可以爭取 leader。
  - 使用者切換到某個分頁時，該分頁送出 `request-leader`，連線就跟著使用者移動。
  - 分頁變成隱藏時，取消還沒完成的爭取。
  - 兩個視窗並排、都可見時，leader 不會變動，另一個視窗由 leader 轉發。
- **降級**：瀏覽器不支援 BroadcastChannel 時，每個分頁各自連線，功能仍然正常。不轉發，也不做瀏覽器層的 2 檔限制；伺服器的每 IP 2 檔上限仍然適用（§15.19）。
- **隱藏的分頁開啟即時功能時**不送 `request-leader`，先當 follower，避免搶走可見分頁的 leader。

**B. 訂閱合併與轉發**

| 訊息 | 方向 | 內容與處理 |
|---|---|---|
| `want` | 可見的 follower → leader，每 1 秒一次 | `{tabId, symbol, lastActiveAt}`。leader 用它維護「目前誰想看哪一檔」。超過 3 秒沒收到，就視為不再需要。`lastActiveAt` 是使用者最後一次切到這個分頁（變成可見或視窗取得焦點）的時間，不是每秒更新 |
| `relay-snapshot` | leader → 所有分頁 | `{symbol, candles}`。在新訂閱完成時送出，或回應 `request-snapshot` 時送出 |
| `relay-candle` | leader → 所有分頁 | `{symbol, candle}`。可見而且正在看這檔的分頁才更新畫面；其他分頁直接忽略 |
| `relay-status` | leader → 所有分頁 | `{symbol, state: live\|limited\|full\|reconnecting}`<br>`limited`：超過每個瀏覽器 2 檔的上限<br>`full`：後端回傳 `subscription_full`<br>收到 `limited` 或 `full` 的分頁改用 REST，並顯示原因 |
| `request-snapshot` | 分頁 → leader | `{symbol}`。分頁從隱藏變成可見時送出，用來補上隱藏期間錯過的資料。要在 `request-leader` **之前**送出，舊 leader 才能在讓出前回覆快取 |

- **合併訂閱**：leader 把自己和所有 follower 的需求合併，依 `lastActiveAt` 排序，取前 2 檔訂閱。多出的代碼回覆 `limited`。不再被需要的代碼，送出 `unsubscribe`。
- **快取**：leader 記住每檔已訂閱股票的最新 candles，用來回應 `request-snapshot`。
- **交接**：新的 leader 上任時沒有任何需求資料。它會在 1 秒內收到各分頁的 `want`，再建立 WebSocket 並訂閱。舊的 leader 讓出時，關閉自己的 WebSocket。
- **降低渲染負擔**：隱藏的分頁不處理 `relay-candle`。重新變成可見時，送一次 `request-snapshot`，一次補齊。

**對外介面**

```ts
useTabLeader(enabled: MaybeRefOrGetter<boolean>): {
  canStream: Ref<boolean>      // enabled && isOwner
  isOwner: Ref<boolean>
  hasOtherOwner: Ref<boolean>
  isSuspended: Ref<boolean>
}

useRealtime(symbol: MaybeRefOrGetter<string>): {
  candles: Ref<Candle[]>
  lastCandle: Ref<Candle | null>
  state: Ref<'live' | 'limited' | 'full' | 'reconnecting' | 'offline'>
  isOwner: Ref<boolean>
  hasOtherOwner: Ref<boolean>
}
```

**C. 頁面生命週期（bfcache）**
- 分頁進入 bfcache（`pagehide` 且 `persisted`）時呼叫 `pause()`：關閉 BroadcastChannel、WebSocket 與計時器，保留目前的訂閱。暫停中的分頁不是 leader，也不送出 `want`。
- 還原（`pageshow` 且 `persisted`）時呼叫 `resume()`：重新開 BroadcastChannel，依目前仍在看的股票重新加入；可見時向 leader 要一次快取。JS 狀態沒有遺失，仍是同一個實例。
- 一般卸載（`pagehide` 且非 `persisted`）呼叫 `dispose()`，之後不再使用這個實例。
- 進入 bfcache 時若直接 `dispose()`，還原後的頁面會留著已關閉的頻道和已清空的訂閱，即時行情不再更新。

**驗收與測試**
- **單元測試**（Vitest，使用 fake timers，並模擬 BroadcastChannel 和 visibilityState）：
  - 單一分頁啟用後，成為 leader。
  - 第二個分頁變成可見時，leader 轉移過去，原本的 leader 讓出。
  - 多個分頁都可見時，切換到其中一個，只有它爭取 leader（其他可見的 follower 不搶）。
  - leader 停止心跳 3 秒後，可見的 follower 接手。
  - 舊任期延遲送達的 `leader-release` 不會打斷目前的 leader。
  - 兩個分頁幾乎同時爭取時，最後只剩一個 leader。
  - 隱藏的分頁不會爭取 leader。
  - 停用時會送出 release，並清除所有計時器。
  - 3 個分頁要看 3 檔股票時，只訂閱最近活動的 2 檔，第 3 檔收到 `limited`。
  - follower 超過 3 秒沒送 `want` 時，leader 取消該檔的訂閱。
  - 隱藏的分頁不更新畫面；變成可見後，透過 `request-snapshot` 補齊資料。
  - 交接後，新的 leader 會重新訂閱各分頁需要的股票。
  - 暫停（bfcache）後釋放頻道與連線；還原後同一個實例重新加入，恢復原本的訂閱。
  - 沒有 BroadcastChannel 時，暫停與還原同樣會釋放與重新建立連線（不經過 leader）。
  - 一般卸載（`pagehide` 且非 `persisted`）釋放頻道，之後的 `pageshow` 不會重新開啟。
- **E2E**（Playwright，同一個 context 開 3 個 page，各自看不同股票）：
  - 只有 1 條 `/ws/realtime` 連線。
  - 有 2 個 page 會即時更新，第 3 個顯示名額已滿。
  - 切換到另一個 page 時，連線跟著移過去。
  - 頁面進入 bfcache 再還原（模擬 `pagehide`、`pageshow` 且 `persisted`）：連線先關閉，還原後自動重新連線，並恢復原本的訂閱。

設計取捨見 §15.1。

---

## 10. AI 設計

### 10.1 原則
- **以資料為根據**：
  - 提示詞只放結構化資料（用表格，不塞大段 JSON），並要求模型只能根據這些資料敘述。
  - 資料中沒有的內容，要回答「資料不足」。
- **不給建議**：
  - 系統提示詞禁止買賣建議、目標價和報酬預測。
  - 後端也會檢查輸出內容（判斷方式見 §15.20）：
    - 「推薦」「目標價」「停損」「停利」「逢低」只要出現就視為建議。
    - 「買進」「賣出」「加碼」「減碼」「進場」「出場」「布局」只有緊接在建議語氣之後才算違規，例如「建議布局」「可以進場」「適合分批買進」。「資金進場」「產業布局」照常顯示。
    - 個股解讀（串流）出現違規就中止，送出 `error`（`UNSAFE_OUTPUT`）。自然語言轉篩選只捨棄說明文字，條件照常回傳。每日市場解讀整份作廢，首頁顯示「解讀暫時無法產生」。
  - 每則回答下方都附上免責提示。
- **模型與 SDK**：模型由 `GEMINI_MODEL` 指定，使用 `google-genai` SDK 的串流 API，安全設定沿用 SDK 預設值。
- **呈現**：回答以 Markdown 的子集呈現（小標題、段落、條列、粗體），前端直接產生元素、不使用 `v-html`，模型輸出不會被當成 HTML。
- **逾時**：
  - 第一個 chunk 超過 15 秒沒回來，就中止。
  - 開始輸出後，連續 8 秒沒有新內容，也中止。
  - 兩種情況都會送出 `error` 事件。

### 10.2 個股範本

輸入資料全部來自快照和 K 線。

| 範本 id | 名稱 | 輸入資料 |
|---|---|---|
| `trend` | 近期走勢 | 近 60 日的日 K、MA、RSI |
| `levels` | 支撐與壓力 | 近 120 日的高低點、均線，以及由日 K 估算的成交量分布 |
| `why_attention` | 為何上關注榜 | 關注度組成、市場新聞標題、公告、量價 |
| `fundamentals` | 估值與營收 | 本益比、殖利率、淨值比、月營收年增 |
| `explain_screen` | 為何符合篩選條件 | 篩選條件，以及該股對應的數值（從選股器進入時使用） |

**追問**
- 可以追問一次。追問時會附上前一次的回答和使用者的問題。
- 問題最多 200 字，並過濾常見的提示詞注入寫法。

### 10.3 市場解讀（預先產生）
- 由 daily Job 在快照完成後產生。
- 輸入：overview（市場概況、產業熱度前 5、關注度前 10、漲跌排行）。
- 長度 300–500 字，固定分成「整體」「產業」「關注焦點」「留意事項」四段。
- 產生失敗時不影響快照，首頁顯示「解讀暫時無法產生」。之後每次排程都會重新產生，直到成功（§7.1）。

### 10.4 存取控制、限流與成本

以下措施的目的都是**保護成本**，不是身分驗證。原因見 §15.7。

- **Origin 檢查**：只接受 `Origin` 是本站網域的請求，用來擋掉其他網站在瀏覽器中呼叫本站 API。
- **每個 IP 的限流**：每天 10 次（以 Asia/Taipei 日期計算），每分鐘 5 次。IP 只取 `X-Forwarded-For` 最右邊的位址（信任一層代理，`TRUSTED_PROXY_HOPS = 1`），左邊的值是客戶端自己帶的，不採用（§15.7）。
- **全站每日上限**：200 次，作為費用的最後一道保險。超過時顯示「今日 AI 額度已用完」。
- **同題快取**：
  - key 是 `(symbol, template, asOf)`（`explain_screen` 再加上篩選條件），存在記憶體中，當天結束後失效。
  - 追問不快取。
- **限流存在記憶體**：服務最多只有 1 個 instance（§12），所以把限流計數放在記憶體就夠了。代價是冷啟動時計數會歸零，這個取捨見 §15.6。閒置 IP 的每分鐘紀錄每分鐘清理一次；查詢 `/api/ai/quota` 不會為新 IP 建立紀錄。

---

## 11. 非功能需求

### 11.1 富果配額預算（後端連線治理）

**歷史 REST（每分鐘 60 次）**
- 回補時，每 1.1 秒最多 1 次請求。
- 一般請求先由 K 線快取吸收。
- **區間包含今天的日、週、月 K**：快取 60 秒，快取過期後的下一次請求才會再查富果（ADR 0018）。同樣經過共用的 token bucket。
- 全站共用一個 token bucket，每分鐘 55 次，保留一點緩衝。超過時回傳 429 和中文訊息。
- **每個 IP**（K 線端點）：每分鐘最多 10 次真的打到富果的呼叫，各 IP 各自計算；快取命中不算。先檢查 IP 額度，再檢查全站 token bucket，所以被 IP 擋下的請求不會用掉全站額度（§15.18）。AI 解讀和盤後收盤價的內部呼叫沒有 IP，只受全站額度限制。
- **單一請求的成本上限**：日、週、月 K 區間最多 6 年，所以一個請求最多 7 次呼叫，不會一次扣掉整桶額度。
- **盤後收盤價**（§8.1 `quote`）：每檔每天最多成功查詢 1 次；富果還沒併入當天的日 K 或查詢失敗時，每檔每 60 秒最多 1 次。仍然走同一個 token bucket；桶內剩餘 10 次以下時不查，頁面沿用快照。

**WebSocket（最多 5 個訂閱）**
- **參考計數**：記錄每個股票代碼目前有幾個 client 在看。
- **延遲取消**：計數歸零後，等 60 秒才 unsubscribe，避免使用者快速切換時反覆訂閱。
- **LRU 淘汰**：新的訂閱會超過 `FUGLE_MAX_SUBSCRIPTIONS` 時，先淘汰計數為 0、而且最久沒被使用的代碼。
- **額滿通知**：所有訂閱都有人在看時，回傳 `subscription_full`。
- **預先訂閱**：`FUGLE_STREAM_SYMBOLS` 的預先訂閱也計入上限。
- **連線失敗**：
  - 暫時性錯誤：指數退避重連，間隔 2–60 秒，再加最多 1 秒的隨機延遲。連線維持超過 120 秒後，退避時間重設。
  - 上游 75 秒沒有收到任何訊息就視為斷線（富果約每 30 秒送一次心跳），走同一套重連流程。
  - 認證或方案錯誤：停止重試，並在 `/health` 顯示狀態。

**兩層連線治理**

前端的多分頁治理（§9.4）加上後端的訂閱預算，形成兩層保護：
- **瀏覽器層**：每個瀏覽器只有一條連線，最多即時訂閱 2 檔（前端強制；伺服器也檢查，見 §15.19）。
- **伺服器層**：全站只有一條連到富果的連線，訂閱數不超過方案上限（5）。同一條連線最多 2 檔，同一個 IP 的所有連線合計最多 2 檔，同一個 IP 最多 20 條連線（§15.19）。

### 11.2 效能
- 快照載入記憶體後，`/api/screener` 的 p95 小於 100ms（約 2,350 列，全部在記憶體中篩選）。
- 首頁第一次載入只發一個主要請求（`/api/market/overview`）。Yahoo 區塊之後再非同步載入。
- 冷啟動時（最少 0 個 instance），目標是快照在 3 秒內載入完成。實測（2026/12/12–12/16，96 次冷啟動）：應用程式啟動（含快照載入）0.3–0.6 秒；從開新 instance 到應用程式就緒，中位數 6.7 秒（最快 2.8 秒，最慢 10.0 秒）。大部分時間花在平台啟動，所以用「開新 instance 到就緒」計算時，目標沒有達成。

### 11.3 可觀測性
- 每個請求都有 `X-Request-ID`：前端有帶就沿用，沒帶就由後端產生。
- 結構化 JSON log（`app/core/logging_json.py`）：每行一個 JSON 物件，欄位為 `time`（台北時間）、`level`、`logger`、`message`，在請求內另有 `requestId`；有額外欄位時一併輸出（例如 `stage`、`latencyMs`）。每個 HTTP 請求結束時，`access` logger 寫一行：`stage` 為 `http`，並含 `requestId`、`method`、`path`、`status`、`latencyMs`。上游（富果、Yahoo 等）失敗目前是純文字的 warning 行，不含 `upstream` 欄位。這是刻意縮減的範圍；日後要做，需要在各上游 client 統一標記來源。Dockerfile 啟動 uvicorn 時加了 `--no-access-log`，請求 log 只由上面的 access 行輸出，不會出現兩種格式。daily Job 與 backfill Job 維持原本的 JSON 摘要（見下一條），requestId 也出現在 `X-Request-ID` 標頭、錯誤回應與 AI 串流的 `meta` 事件。
- daily Job 結束時輸出一行摘要 log，內容包含：資料日期、各來源筆數、失敗的來源、耗時。

### 11.4 安全
- 富果和 Gemini 的金鑰只存在後端，前端 bundle 不能出現任何金鑰。CI 會檢查 `dist/`。
- 不提供萬用代理（§8.1）。
- 不提供任何沒有防護的 debug 端點。
- CORS 只允許本機開發的來源。正式環境的前後端在同一個網域。
- `.dockerignore` 排除 `.env*`、venv、`node_modules`、`.data/`。
- 依賴套件鎖定版本，測試工具放在 `requirements-dev.txt`。
- 前端程式碼中不放任何「看起來像密鑰」的固定 token（§15.7）。

### 11.5 環境變數

| 變數 | 說明 |
|---|---|
| `FUGLE_API_KEY` | 只有後端使用，由 Secret Manager 注入 |
| `GEMINI_API_KEY` | 由 Secret Manager 注入 |
| `GEMINI_MODEL` | 必填。部署時指定當時的 Flash 系列模型 |
| `PUBLIC_ORIGIN` | 本站網域，用於 AI 端點的 Origin 檢查，以及 robots 和 sitemap。可以用逗號列出多個；沒設定時只接受本機開發的 `http://localhost:5173` 和 `http://127.0.0.1:5173` |
| `AI_DAILY_IP_LIMIT` / `AI_PER_MINUTE_LIMIT` / `AI_GLOBAL_DAILY_LIMIT` | 預設 10 / 5 / 200 |
| `FUGLE_MAX_SUBSCRIPTIONS` | 預設 5 |
| `FUGLE_STREAM_SYMBOLS` | 選填。啟動時預先訂閱的代碼 |
| `SNAPSHOT_BUCKET` | 正式環境使用 |
| `SNAPSHOT_LOCAL_DIR` | 本機開發使用，預設 `backend/.data` |
| `ATTENTION_WEIGHTS` | 預設 `0.67,0.33`（成交量、漲跌幅） |

---

## 12. 部署與基礎設施（新的 GCP 專案）

### 12.1 資源

| 資源 | 設定 |
|---|---|
| GCP 專案 | 新建，區域 `asia-east1` |
| Artifact Registry | Docker repo `stock-market-heat` |
| Cloud Run 服務 | `stock-market-heat`<br>最少 0、最多 1 個 instance，`--timeout=3600`，允許未驗證的請求 |
| Cloud Run Job | `stock-market-heat-daily`、`stock-market-heat-backfill`、`stock-market-heat-probe`（只記錄交易所更新時間，§7.6）<br>和服務使用同一個 image，以不同的 command 執行<br>記憶體：daily 1 GiB、backfill 2 GiB（預設 512 MiB 不夠，backfill 產生快照時會 OOM）、probe 512 MiB |
| Cloud Scheduler | `stock-market-heat-daily-afternoon`：週一至週五 13:00<br>`stock-market-heat-daily`：週一至週五 18:00、21:00（已暫停）<br>`stock-market-heat-daily-morning`：週二至週六 07:00<br>`stock-market-heat-probe`：每 30 分鐘（全天）<br>皆為 Asia/Taipei；前三個觸發 daily Job，probe 觸發 probe Job |
| GCS bucket | `$SNAPSHOT_BUCKET`，lifecycle：`raw/` 保留 180 天（不可少於 90 天：sitemap 收錄近 90 天的公告，公告內容從 `raw/` 讀出，§8.1、§8.5） |
| Secret Manager | `FUGLE_API_KEY`、`GEMINI_API_KEY` |
| Service account | 服務（`stock-market-heat-run`）：GCS 讀取、Secret 存取<br>Job（`stock-market-heat-job`）：GCS 讀寫、Secret 存取<br>Scheduler（`stock-market-heat-scheduler`）：觸發 daily 和 probe Job<br>Cloud Build（`stock-market-heat-build`）：推 image、部署服務、更新 Job |
| Cloud Build trigger | 連接 GitHub repo `stock-market-heat`，只在 `^main$` 分支觸發 |
| 自訂網域 | `cara.tw`：Cloud Run 網域對應（免費、Google 代管憑證、HTTP 轉 HTTPS）；`PUBLIC_ORIGIN=https://cara.tw`。網域對應不能用時改用外部應用程式負載平衡器。見 §15.14、ADR 0015 |

### 12.2 CI 與部署（`ci.yml`、`cloudbuild.yaml`）

**GitHub Actions（`.github/workflows/ci.yml`）**：只在推送到 `main` 時執行，目前沒有 PR 檢查。
- 後端：`pip install -r requirements-dev.txt && pytest`
- 前端：`npm ci && npm run lint && npm run format:check && npm run test && npm run build`，並檢查 bundle 中沒有金鑰。
- E2E：`npm run test:e2e`（Playwright，用 `page.route` mock API）。

**Cloud Build（`cloudbuild.yaml`）**：trigger 只在 `^main$` 觸發，部署前再跑一次測試。
1. 後端：`pip install -r requirements-dev.txt && pytest`
2. 前端：`npm ci && npm run lint && npm run test && npm run build`，並檢查 bundle 中沒有金鑰。
3. Docker build，推送到 Artifact Registry。
4. `gcloud run deploy`，參數包括：
   - `--service-account`（服務專屬帳號，不用專案預設帳號）
   - `--set-secrets`
   - `--min-instances=0`、`--max-instances=1`、`--timeout=3600`
   - `--set-env-vars SNAPSHOT_BUCKET=...,GEMINI_MODEL=...,PUBLIC_ORIGIN=...`
5. `gcloud run jobs update`：把 daily 和 backfill 更新到同一個 image tag；Job 還沒建立時（第一次部署）跳過。

整個 build 的逾時設為 30 分鐘。

### 12.3 建立步驟
- 完整的 `gcloud` 指令清單放在 `infra/`，在 M1 時提供。
- 指令在自己的 GCP 帳號執行；帳務與金鑰不寫進 repo。

---

## 13. 測試策略

| 層級 | 範圍 |
|---|---|
| 後端單元測試 | - 指標與關注度的純函式<br>- 民國年轉換與數字清洗<br>- 股票過濾（普通股、ETF、排除項目）<br>- 休市日過濾與 `marketStatus`<br>- 篩選條件的驗證與執行（含 `includeEtf`）<br>- 富果訂閱管理：參考計數、延遲取消、LRU、額滿<br>- Origin 檢查、限流與快取<br>- WebSocket 的 Origin 檢查，以及每條連線與每 IP 的訂閱上限（§15.19）<br>- AI 禁止用語的判斷，只擋建議語氣（§10.1、§15.20）<br>- 閒置 IP 的限流紀錄清理，以及 quota 查詢不建立紀錄（§10.4） |
| 後端 API 測試 | - 用 FastAPI TestClient 搭配 fixture 快照（LocalStore），涵蓋所有端點<br>- SSE 的事件順序<br>- 錯誤格式<br>- 快照的延遲檢查（超過 10 分鐘才重新讀取）<br>- 歷史日期：`/api/market/dates`、`overview?date=` 的正常與 404 情況、歷史快照 LRU<br>- 批次查詢 `/api/stocks?symbols=` 的 `notFound[]` 與 50 檔上限<br>- `StockRow` 在各端點格式一致；`attentionParts` 兩項相加等於 `attention`<br>- `/api/ai/quota` 不扣次數 |
| 管線測試 | - 用錄製下來的 OpenAPI 和 Yahoo股市 RSS 回應（`tests/fixtures/`）跑一次 daily，比對產生的快照<br>- 冪等<br>- 休市日<br>- 單一來源失敗 |
| 前端單元測試 | - `useTabLeader`、`RealtimeCoordinator`（§9.4 列出的所有情境）<br>- bfcache 暫停與還原（§9.4 C）<br>- AI 面板：停止或切換範本後，舊串流不寫入畫面（§3.5）<br>- 區間計算<br>- SSE 解析<br>- WebSocket 重連與心跳<br>- watchlist 跨分頁同步<br>- URL 序列化 |
| E2E（Playwright） | - 用 `page.route` mock API，走完 §2.1 首次造訪動線的每一步<br>- 財經新聞來源失效時的降級顯示<br>- 多個 page 只有一條即時連線，名額上限正確<br>- 頁面進入 bfcache 再還原後，即時行情自動接回<br>- AI 串流中按停止、再切換範本，只顯示新的回答<br>- 每一頁都有頁尾 |
| 手動測試 | - 部署後手動觸發一次 daily Job<br>- 盤中實際打開 6 檔股票的即時頁面<br>- 讓 WebSocket 連線超過 60 分鐘，確認被切斷後能自動接回 |

---

## 14. 里程碑與完成定義

每個里程碑完成時，都必須能部署並實際操作。

| 里程碑 | 範圍 | 完成定義 |
|---|---|---|
| **M1 骨架與部署** | repo 結構（§6.2）、前後端骨架、Dockerfile、`.dockerignore`、cloudbuild、GCP 資源、Secret Manager、`/health`、錯誤格式、request id、Store 介面、頁尾 | push 到 main 後自動部署；線上 `/health` 正常；CI 會跑測試 |
| **M2 資料管線** | §7 全部：資料來源、正規化、指標、關注度、休市日、daily 與 backfill Job、排程 | 回補完成；交易日的 daily Job 會產出快照；fixture 測試通過；`/api/market/overview` 和 `/api/stocks` 可以使用 |
| **M3 熱度首頁** | §3.2（AI 解讀區塊先留位置）、搜尋、Yahoo 區塊、ETF 分頁 | 首次造訪動線的第 1–2 步可以完成；降級顯示正確 |
| **M4 個股頁** | §3.5 的 K 線與即時分頁、candles API、`/ws/realtime`、後端訂閱預算、**多分頁連線治理（§9.4）** | §3.5 和 §9.4 的驗收條件全部通過 |
| **M5 選股器與自選股** | §3.3、§3.4、§8.2 | 驗收條件通過；網址可以分享 |
| **M6 AI** | §10：個股 AI 解讀分頁（SSE）、預先產生的市場解讀、Origin 檢查、限流與快取 | 首次造訪動線全部可以完成；限流和快取的測試通過 |
| **M7 進階功能** | 自然語言轉篩選條件（§8.4） | 輸入「最近爆量突破季線的半導體股」，能產生合法的篩選條件並執行；不合法時顯示中文提示 |
| **設計稿套用** | 設計稿完成後套用（§4） | 依設計稿驗收；加入手機尺寸的 E2E |

---

## 15. 技術選擇

每一項都寫明：情境、決定、考慮過的其他方案、後果。完整內容見 `docs/adr/`。

### 15.1 多分頁連線治理：BroadcastChannel leader election + 轉發
- **情境**：高頻即時行情。使用者常常同時開好幾個分頁，但後端全站只有 5 個富果訂閱。
- **決定**：
  - 用 BroadcastChannel 選出單一 leader 分頁，由它持有 WebSocket。
  - leader 合併各分頁的需求後一起訂閱，再透過 BroadcastChannel 轉發行情。
  - 隱藏的分頁不渲染，重新可見時用 snapshot 補齊。
  - leader 跟著使用者正在看的分頁移動。
- **其他方案**：
  - *每個分頁各自連線*：會重複訂閱，很快就把全站額度用完。
  - *只有 leader 收資料，其他分頁不顯示即時*：看不同股票的分頁會完全沒有即時資料。
  - *每一檔股票各選一個 leader*：連線數會隨股票數增加，沒有解決問題。
  - *SharedWorker*：Safari 支援度不一致，也比較難除錯。
  - *只用 localStorage 事件*：語意不清楚，而且每則訊息都要寫入 storage。
- **後果**：
  - 用任期加上 tie-break 避免同時出現兩個 leader（split-brain）。
  - 用延遲加隨機時間，降低多個分頁同時爭取的機率。
  - 交接時會短暫中斷約 1–2 秒，可以接受。
  - 程式複雜度比較高，所以 §9.4 要求完整的單元測試和 E2E 測試。

### 15.2 每個瀏覽器最多 2 檔即時訂閱
- **情境**：全站只有 5 個富果訂閱。如果一個使用者開 5 個分頁看 5 檔股票，就會把全站額度用完。
- **決定**：
  - 每個瀏覽器最多同時即時訂閱 2 檔，依 `lastActiveAt` 優先給最近活動的分頁。
  - 超過上限的分頁收到 `limited`，改用 REST 非即時資料，並顯示原因。
  - follower 每秒送一次 `want`，超過 3 秒沒送，leader 就取消該檔的訂閱。
- **其他方案**：
  - *不設上限*：一個使用者就能耗盡全站額度。
  - *上限 1 檔*：同時看兩檔股票是常見的需求，上限 1 檔太嚴格。
- **後果**：全站最少可以同時服務 2–3 個使用者看即時行情，對這個網站的流量來說足夠。如果之後升級富果方案，要調整 `MAX_SYMBOLS_PER_BROWSER`、`FUGLE_MAX_SUBSCRIPTIONS`，以及伺服器端的 `MAX_SYMBOLS_PER_CONNECTION`、`MAX_SYMBOLS_PER_IP`（§15.19）。

### 15.3 富果訂閱預算（伺服器層）
- **決定**：參考計數、60 秒延遲取消、LRU 淘汰、額滿時通知前端。和 §15.1、§15.2 一起組成兩層連線治理。
- **其他方案**：只訂閱、不取消。這樣在免費方案下，有人看過 5 檔股票之後，後面的人就再也拿不到即時資料。

### 15.4 不用 DB，改用 GCS 快照加記憶體篩選
- **情境**：資料量小（約 2,350 列）、唯讀、一天只更新一次。
- **決定**：每天產出一份快照存到 GCS。API 把快照載入記憶體後再篩選。
- **其他方案**：Postgres 或 Firestore。需要多維護一個服務、多一筆費用，而且查詢量也用不到。
- **後果**：以下任一情況發生時，應該改用 DB：
  - 需要盤中即時篩選。
  - 需要儲存使用者帳號或雲端策略。
  - 需要多年的歷史資料來做回測。

### 15.5 資料來源分層
- **決定**：
  - 交易所 OpenAPI 負責全市場的每日資料。
  - 富果只負責回補和個股的即時資料。
  - Yahoo股市 RSS 負責財經新聞列表（只顯示，不計分，見 §15.15）。
  - Yahoo 只用在盤中熱門和財經新聞列表。
- **理由**：
  - 免費富果的配額，不夠每天抓全市場的資料。
  - 交易所資料是官方的，一次請求就能拿到全市場。
- **後果**：RSS 沒有個股標記，新聞不能算進關注度。Yahoo 可隨時要求停止散布，所以新聞以介面隔離，隨時可以停用或替換。

### 15.6 只開 1 個 instance、可以縮到 0；限流放在記憶體；快照採延遲檢查
- **情境**：
  - 流量小，希望成本越低越好。
  - Cloud Run 在沒有請求時幾乎不分配 CPU，所以背景計時器不可靠。
  - WebSocket 最長只能連 60 分鐘。
- **決定**：
  - 最多 1 個 instance、最少 0 個。
  - 限流計數和同題快取都放在記憶體。
  - 收到請求時才檢查快照有沒有新版本。
  - `--timeout=3600`，WebSocket 被切斷後由前端自動重連。
- **其他方案**：
  - *最少 1 個 instance*：沒有冷啟動，但每個月固定要付費。
  - *用 Redis 存限流*：多一個服務，在只有單一 instance 時沒有必要。
- **後果**：
  - 冷啟動時限流計數會歸零，所以全站每日上限要設得保守一點。
  - 冷啟動需要等幾秒。
  - 一旦要開多個 instance，限流和富果連線都必須改成共用的設計。

### 15.7 不使用前端固定 token；改用 Origin 檢查加上限流
- **情境**：AI 端點會花 Gemini 的費用，需要防止被濫用。網站沒有登入，也沒有 cookie。
- **決定**：
  - 不在前端放固定 token。
  - 用 `Origin` 檢查，擋掉其他網站在瀏覽器中呼叫。
  - 用每個 IP 的限流、全站每日上限、同題快取來控制成本。
- **為什麼不用固定 token**：
  - 固定 token 會出現在前端 bundle 裡，任何人都看得到，所以擋不住任何人，反而讓人誤以為有防護。
  - 它跟 CSRF token 不一樣：
    - CSRF token 是伺服器依照使用者的 session 發的，每個人的值都不同，攻擊者的網站讀不到。它防的是「借用已登入使用者的 cookie 偽造請求」。
    - 本站沒有登入，也沒有 cookie，所以沒有 CSRF 風險，也不需要 CSRF token。
- **後果**：
  - 用 curl 可以偽造 `Origin`，所以 Origin 檢查只能擋瀏覽器。同樣，`X-Forwarded-For` 最左邊的值也能偽造，所以限流只取最右邊一層代理附加的位址（改用外部負載平衡器時要重新確認這一層的數量）。
  - 真正的成本防線，是限流和全站每日上限。
  - 如果之後要真正驗證身分，應該導入登入，或使用 Cloud Armor、reCAPTCHA Enterprise 這類服務。

### 15.8 ETF 不列入個股熱度，另設 ETF 分頁
- **情境**：ETF 是一籃子股票，台股散戶的交易量又很大。
- **決定**：
  - 漲跌家數、產業熱度、關注度和個股排行都不包含 ETF。
  - 首頁另外設一個 ETF 排行分頁。
  - ETF 可以搜尋，也有個股頁。
  - 選股器預設排除 ETF，但提供開關。
- **理由**：
  - **重複計算**：例如 0050 約一半是台積電，台積電的漲跌會被算兩次。
  - **排擠個股**：高股息 ETF 的成交量很大，會擠掉成交值和爆量排行上的個股。
  - **沒有產業可以歸類**：ETF 的產業代碼是 `00`，放不進產業熱度格。

### 15.9 AI 串流使用 SSE
- **決定**：`text/event-stream`，事件分成 `meta`、`delta`、`error`、`done`。
- **其他方案**：純文字串流。缺點是錯誤和結束狀態只能夾在文字裡，前端必須從文字中解析。
- **後果**：前端用 fetch 加 ReadableStream 來解析 SSE（因為請求是 POST，不能用 EventSource）。

### 15.10 可解釋的關注度分數
- **決定**：成交量、漲跌幅各自和該股近 20 日比較（z-score），以 0.67 / 0.33 加權，並在畫面上顯示每一項的貢獻。新聞不計入（見 §15.15）。
- **其他方案**：
  - *用絕對數量排序*：大型股永遠排在最前面。
  - *新聞和量價分開排行*：看不出哪些股票是兩者同時升溫。
- **只計算有標記代碼的新聞**（已由 §15.15 取代）：用名稱比對會有誤判，例如名稱很短或是常用字的公司。寧可漏算，也不要算錯。
- **呈現方式：直接顯示帶正負號的 z-score（例如 +2.6），不換算成 0–10 分**
  - *考慮過的方案*：換算成全市場百分位（0–10 分）。數字比較好看，但兩項組成就無法相加等於總分，也看不出「和平常比」的意義。
  - *理由*：0 代表和平常一樣、正數代表升溫、負數代表降溫，意義直接；兩項組成相加等於總分，可以完整解釋。
  - *後果*：設計稿 v0.2 的 0–10 分和全正數組成條要改（§4.2）；分數旁邊要有分級文字和說明，避免使用者不懂 z-score。

### 15.11 每日市場解讀改為預先產生
- **決定**：由 daily Job 產生並存起來，首頁直接讀取；失敗時由之後的排程重新產生（§7.1）。
- **理由**：首頁不用等待；不消耗每個 IP 的次數；正常情況下 Gemini 每個交易日只呼叫一次。失敗時每次排程最多多一次呼叫，直到成功為止。

### 15.12 首頁支援查看歷史日期
- **決定**：提供最近 60 個交易日的快照查詢（`/api/market/dates`、`/api/market/overview?date=`）。
- **理由**：每天的快照本來就存在 GCS，幾乎沒有額外成本；可以回頭比較「前幾天市場在關注什麼」。
- **限制**：Yahoo 盤中熱門沒有歷史資料，檢視歷史日期時隱藏；選股器只查最新一天；記憶體最多保留 5 個歷史日期的快照（LRU）。

### 15.13 大盤指數來自交易所 OpenAPI
- **決定**：加權指數用證交所 `MI_INDEX`，櫃買指數用櫃買 `tpex_index`，由 daily Job 一起抓。
- **其他方案**：用富果抓指數。會消耗富果配額，而且只是要每日收盤值，沒有必要。
- **後果**：行情列顯示的是資料日期的**收盤**指數，盤中不會即時跳動。

---

### 15.14 自訂網域先用 Cloud Run 網域對應
- **情境**：網站要用根網域 `cara.tw`；即時行情用 WebSocket、AI 用 SSE 串流，代理層必須支援長連線且不能緩衝。個人專案、流量小，固定費用佔比高。
- **決定**：先用 Cloud Run 網域對應，免費、Google 代管憑證、HTTP 轉 HTTPS。
- **其他方案**：
  - *外部應用程式負載平衡器*：正式支援、有固定 IP、可以加 Cloud Armor，但每月約 18 美元起（網域買斷也要付）。保留為備案（ADR 0001）。
  - *Firebase Hosting*：不支援 WebSocket。
  - *Cloudflare 代理*：多一個服務要維護，還要處理轉到 Cloud Run 的 Host 設定。
- **後果**：沒有固定費用；但網域對應是預覽功能、憑證簽發較慢、部分區域不支援，`*.run.app` 網址也仍可打開。區域不支援、穩定性有問題，或需要固定 IP／Cloud Armor 時改用負載平衡器，程式碼不用改。詳見 [ADR 0015](adr/0015-custom-domain-mapping.md)。

### 15.15 財經新聞改用 Yahoo股市 RSS 列表，不計入關注度（ADR 0016）
- **情境**：鉅亨網官方 API 自 2026/1/1 起不再免費；鉅亨非官方端點沒有使用授權，內容受著作權聲明保護；Yahoo 個股 RSS 每檔只有約 20 則、每天要約 2,350 次請求。
- **決定**：
  - 財經新聞改用 Yahoo股市 RSS「台股動態」，只保存標題和原文連結，顯示在首頁和個股頁（市場新聞）。
  - 新聞不計入關注度。關注度只依成交量、漲跌幅計算，權重 0.67 / 0.33。
  - 移除個股新聞數、「新聞升溫」策略、個股新聞分頁 API、排行表格的「最新新聞」欄。
- **理由**：RSS 沒有股票代碼，無法可靠地算個股新聞數；只顯示標題與連結，比保存內文更符合 Yahoo 條款。
- **後果**：關注度少了一個訊號；個股頁不再有個股專屬新聞；Yahoo 可隨時停止，所以來源以介面隔離。

### 15.16 個股收盤價盤後改用富果日 K（ADR 0017）
- **決定**：個股頁的收盤與漲跌在盤後（13:30 以後的交易日）改用富果日 K 當天那一根。其他資料仍是快照，並各自標示資料日期。
- **理由**：證交所 OpenAPI 在當天 21:00 還沒有當天資料，隔天 07:00 的檢查已經有（實測，§7.6），盤後頁首會一直是前一天的收盤；富果日 K 盤後很快就有當天資料，而且 K 線本來就用富果，不需要新的資料來源。
- **其他方案**：
  - *證交所與櫃買的官網（www）當天資料*：一次取得全市場，不佔配額，也能更新列表；但不是官方 OpenAPI，格式沒有保證，還沒在 Cloud Run 上實測。
  - *整份快照改成當天建立*：要依賴同樣的官網來源，估值還是前一天，影響範圍太大。
  - *全市場用富果補*：約 2,350 次呼叫，要 43 分鐘，會擠掉 K 線與 AI 的配額。
- **後果**：同一頁的日期可能不同（頁首是當天，其他區塊是快照日期），所以每個區塊都要標示資料日期；列表的收盤仍是快照；盤後每檔每天多一次富果呼叫（§11.1）。

### 15.17 日 K 快取：區間包含今天時只快取 60 秒（ADR 0018）
- **決定**：日、週、月 K 的區間包含今天時快取 60 秒；區間全在過去時快取到快照更新，上限 24 小時。分 K 不變。
- **理由**：快取 key 含結束日，原本固定快取 24 小時，收盤後富果併入當天的日 K，同一天再查仍會拿到沒有當天那一根的舊結果。SPEC 原文「快取到下一次快照更新」也會讓盤後的日 K 要等隔天的快照。
- **其他方案**：
  - *依收盤時間切換 TTL*：要判斷收盤時點，而且富果併入有延遲，時間點不好抓。
  - *日 K 跟快照走（SPEC 原文）*：收盤後要等隔天的快照才有當天那一根。
- **後果**：區間包含今天的日 K 查詢，同一檔同一區間快取過期後才會再查富果，受共用 token bucket 控管（§11.1）。AI 解讀的日 K 以快照日為結束日，不受影響；盤後報價（§15.16）的快取也不受影響。

### 15.18 K 線端點：區間上限與每 IP 配額（ADR 0019）
- **決定**：日、週、月 K 的區間最多 6 年，前端移除自訂日期區間，只能選預設區間（最長 3 年）。每個 IP 每分鐘最多 10 次真的打到富果的呼叫，快取命中不算；先檢查 IP 額度，再檢查全站 token bucket。
- **理由**：K 線端點沒有 IP 限制，快取 key 含起訖日，換一個日期就會打富果。原本沒有區間上限，一個約 55 年的請求就能一次扣掉幾乎整桶 55 次額度；自訂日期又讓前端可以送出任意長的區間。之後每分鐘再送一個請求，全站的 K 線、盤後收盤價與 AI 解讀都會回 429。
- **其他方案**：
  - *每個請求只允許一段（約 1 年）*：UI 的 3 年預設區間會被擋，而且一個 IP 仍能每分鐘送 55 次。
  - *只做每 IP 的請求次數限流*：一個請求最多能扣 7 次額度，只限次數擋不住單一請求的放大。
  - *保留自訂日期，只靠上限擋*：自訂日期可以送出任意長的區間，還是要靠上限擋；目前的 UI 只需要預設區間，直接移除比較簡單。
  - *快取 key 對齊到月初*：攻擊者只要換成其他月份，就能繼續打富果，只能降低成本，不能防止耗盡。
  - *Cloud Armor 或 reCAPTCHA*：要改負載平衡器架構（§15.7、ADR 0015），先保留為之後的選項。
- **後果**：一個 IP 最多吃掉每分鐘 10 次額度，其他人的額度不受影響。同一個 NAT 後面的使用者會共用這 10 次（我的判斷：一般操作應該碰不到，要看實際流量）。分散到 6 個以上 IP 仍能耗盡全站額度（見 ADR 0019）。超過 6 年的請求會收到 422（前端不會送出，只有直接呼叫 API 才會遇到）。冷啟動時計數歸零（§15.6）。IP 計數表最多保留 5,000 個 IP。

### 15.19 WebSocket 即時行情：Origin 檢查與伺服器端的訂閱上限（ADR 0020）
- **決定**：
  - `/ws/realtime` 握手時檢查 `Origin`，只接受 `PUBLIC_ORIGIN` 內的來源；沒有 `Origin` 也拒絕。
  - 每條連線最多 2 檔（`MAX_SYMBOLS_PER_CONNECTION = 2`）。
  - 同一個 IP 的所有連線合計最多 2 檔（`MAX_SYMBOLS_PER_IP = 2`），同一檔只算一次。
  - 同一個 IP 最多 20 條連線（`MAX_CONNECTIONS_PER_IP = 20`）。被拒絕時先送統一格式的 error，再關閉。
  - 單一連線每秒最多 10 則訊息（`MAX_MESSAGES_PER_SECOND = 10`）。超過時送 `RATE_LIMITED` error，再以 1008 關閉。
- **理由**：瀏覽器不會對 WebSocket 套用 CORS，任何網站的程式都能連上。「每個瀏覽器最多 2 檔」（§15.2）只在前端強制。全站只有富果 5 個名額，而且有人在看的代碼不會被淘汰，所以幾條連線就能佔滿全站，其他使用者退回非即時。
- **其他方案**：
  - *只限每 IP 的連線數*：每條連線 2 檔時，3 條連線就能佔滿 5 檔；而且共用 IP 的人會被整條擋掉。
  - *只做 Origin 檢查*：Origin 只擋瀏覽器，腳本可以偽造（§15.7）。
  - *握手前直接以 HTTP 403 拒絕*：拿不到統一格式的錯誤內容，所以先接受握手，送出錯誤後再關閉。
  - *登入或固定 token*：理由同 §15.7。
- **後果**：
  - 前端的正常流程不會碰到這些上限：leader 只有一條連線，最多 2 檔。
  - 同一個網路（例如家用 Wi-Fi）的多個裝置合計只能即時看 2 檔，其餘收到非即時資料。
  - 本機開發時所有連線都來自 `127.0.0.1`，同一台機器的瀏覽器合計 2 檔。
  - 需要 `PUBLIC_ORIGIN` 設定正確。用其他網址（例如 LAN IP 或 `*.run.app`）開啟時，即時功能連不上，AI 也一樣。
  - 上限在連線關閉後釋放。uvicorn 預設每 20 秒送一次 WebSocket ping，20 秒內沒有 pong 就關閉（Dockerfile 沒有覆寫這個設定），所以斷線最長約 40 秒才會被伺服器察覺。期間同一網路的新訂閱可能暫時收到 `subscription_full`，之後會自動改善。
  - 分散在很多 IP 的攻擊仍然有效，見 §15.18。
  - 數字是我的判斷，要看實際流量再調整（程式常數）。

### 15.20 AI 禁止用語：「推薦」等直接擋，「買進」等只擋建議語氣（ADR 0021）
- **決定**：
  - 「推薦」「目標價」「停損」「停利」「逢低」只要出現就視為建議。
  - 「買進」「賣出」「加碼」「減碼」「進場」「出場」「布局」只有在建議語氣（「建議」「可以」「可再」「適合」「值得」「應該」「不妨」「考慮」）之後、同一個分句內、中間最多隔 2 個字時才算違規。
  - 串流時每次都檢查目前累積的全文，詞被切在兩個 chunk 也會抓到。
- **理由**：原本只要出現字串就擋，「資金進場」「產業布局」「外資加碼」這類中性描述也會被擋，個股回答被中止、每日解讀整份作廢。這些詞在財經文章裡很常見，誤擋的代價比漏擋高。
- **其他方案**：
  - *維持子字串比對*：安全，但誤擋太多，解讀幾乎無法產生。
  - *交給模型自己判斷*：不可靠，正是要防的事。
  - *只擋完整的建議句型（規則白名單）*：更準，但規則很多，之後難以維護。
- **後果**：
  - 沒有建議語氣的說法會漏掉，例如只寫「可以買」（沒有「買進」）或「進場價」。系統提示詞仍禁止這些說法，這是剩下的風險。
  - 規則是程式常數（`FORBIDDEN_TERMS`、`ADVISORY_CUES`、`ADVISORY_TERMS`），改動時要同步更新 `test_neutral_market_wording_is_allowed` 與 `test_advisory_wording_is_rejected`。

### 15.21 頁面進入 bfcache 時暫停即時連線，還原時在同一個實例上接回（ADR 0022）
- **決定**：
  - `pagehide` 且 `persisted` 時呼叫 `pause()`：關閉頻道、WebSocket 與計時器，保留目前的訂閱。
  - `pageshow` 且 `persisted` 時呼叫 `resume()`：重新開頻道，回到 leader 選舉，依目前的訂閱重新加入。
  - 一般卸載（`pagehide` 且非 `persisted`）才呼叫 `dispose()`。
- **理由**：頁面還原後 JS 狀態還在，元件仍持有行情的監聽器。原本 `dispose()` 會清空訂閱並關閉頻道，還原後畫面不會再更新。這是從程式碼推論的結果，還沒在真實瀏覽器重現。
- **其他方案**：
  - *還原後重建單例，讓元件重新訂閱*：元件要知道單例被換掉，監聽器與生命週期都要重新綁定，改動範圍大。
  - *什麼都不做，交給瀏覽器的 bfcache*：開著 WebSocket 或 BroadcastChannel 的頁面能不能進 bfcache，取決於瀏覽器與頁面狀態，不能假設。
- **後果**：
  - 如果頁面被還原，連線和訂閱會自動接回，不需要重新載入。
  - 如果瀏覽器沒有把頁面放進 bfcache，就是一般的重新載入，建立新的單例，和之前一樣。
  - E2E 以 `PageTransitionEvent` 模擬事件，不是真的凍結頁面；2026/12/16 在使用者的 Chrome（159）實測：對照頁（選股器）與股票頁（即時分頁）返回時都從 bfcache 還原，`pageshow` 與 `pagehide` 的 `persisted` 都是 true，JS 狀態保留。但股票頁收盤後沒有建立 WebSocket（顯示「非即時：已收盤」），所以「暫停後接回連線」這段還沒有測到，要在盤中（週一至週五 09:00–13:30）測。另外，內建瀏覽器（內嵌的 Chrome 156）返回時不會還原頁面，當時的結果不能用來判斷。
### 15.22 公告詳細頁每 IP 限流 20 次／分鐘
- **決定**：`GET /api/stocks/{symbol}/announcements/{id}` 每個 IP 每分鐘最多 20 次（沿用 `IpBudget`），超過回 429 `RATE_LIMITED`。
- **理由**：查無的 ID 也會讀 GCS（最多 11 天 × 2 個來源，共 22 個檔案），且查無不會快取太久（§8.1 之外的實作：查無只快取 60 秒）。沒有限制時，大量不同的 ID 會直接放大 GCS 讀取。正常使用者很少打到查無，找到的公告會被快取，所以 20 次對正常瀏覽足夠。
- **其他方案**：
  - *只快取*：查無的快取只能擋重複的 ID，擋不住大量不同的 ID。
  - *10 次／分鐘*：可行，但共用 IP 的人較容易誤擋。

