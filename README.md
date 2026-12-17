# stock-market-heat

台股**盤後市場熱度**儀表板，加上**選股器**。每天收盤後，告訴你市場在關注什麼、哪些產業在動、哪些股票的量價同時升溫，並列出最新的財經新聞。

> 本網站資訊僅供參考，不構成任何投資建議。

![市場熱度首頁、產業熱度、市場排行、選股器與個股頁](docs/demo.gif)

- 產品與技術規格：[docs/SPEC.md](docs/SPEC.md)
- 技術決定：[docs/adr/](docs/adr/)

## 技術

| | |
|---|---|
| 前端 | Vue 3、Vite、TypeScript、Pinia、Tailwind CSS v4、Vitest、Playwright |
| 後端 | FastAPI（Python 3.12） |
| 資料 | 交易所 OpenAPI、富果、Yahoo股市（財經新聞 RSS）；每日快照存在 GCS，不使用資料庫 |
| 部署 | Cloud Run（服務 + Cloud Run Job）、Cloud Build、Secret Manager |

## 本機開發

需要 Node（版本見 [.nvmrc](.nvmrc)）和 Python 3.12（見 [.python-version](.python-version)）。

### 後端

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env        # 填入金鑰
uvicorn app.main:app --reload --port 8000 --no-access-log
```

產生本機快照（抓交易所與 Yahoo股市 RSS 的最新一天，寫到 `backend/.data`；步驟見 [infra/README.md](infra/README.md)）：

```bash
cd backend && .venv/bin/python -m app.market.jobs.daily --allow-past
```

測試：

```bash
cd backend && pytest
```

### 前端

```bash
cd frontend
nvm use
npm install
npm run dev                 # http://localhost:5173，/api 會代理到 127.0.0.1:8000
```

檢查：

```bash
cd frontend && npm run lint && npm run format:check && npm run test && npm run build
```

## 功能

| 頁面 | 內容 |
|---|---|
| `/` 市場熱度 | 市場概況、市場解讀（AI 預先產生）、產業熱度、市場排行（關注度／漲跌幅／成交值／爆量／ETF）、公司重大訊息、財經新聞（Yahoo股市 RSS）、盤中熱門（Yahoo）、查看歷史日期 |
| `/screener` 選股器 | 預設策略、條件編輯器、用一句話描述（AI 轉成條件）、我的策略、分享網址 |
| `/watchlist` 自選股 | 自選清單、符合的策略、備註、跨分頁同步 |
| `/stocks/:symbol` 個股頁 | 概覽、K 線（日／週／月與分 K）、即時（WebSocket，多分頁只用一條連線）、AI 解讀（SSE 串流） |

`backend/.env` 需要的值見 [.env.example](backend/.env.example)；`GEMINI_MODEL` 要填這把金鑰可用的模型名稱（例如 `gemini-3.1-flash-lite`）。

E2E：

```bash
cd frontend && npx playwright install chromium && npm run test:e2e
```

## 開發流程

1. Commit 訊息使用 [Conventional Commits](https://www.conventionalcommits.org/)：`feat: …`、`fix: …`、`test: …`、`docs: …`、`ci: …`、`chore: …`、`refactor: …`。
2. 推送到 `main` 後，GitHub Actions（[ci.yml](.github/workflows/ci.yml)）會跑後端測試與前端 lint、format:check、測試、build、E2E；Cloud Build trigger（只監看 `main`）同時自動部署到 Cloud Run。

## 目錄

```
backend/        FastAPI（app/core、app/routers、app/services、app/market）
frontend/       Vue 3 + Vite
docs/           SPEC 與 ADR
infra/          建立 GCP 資源的 gcloud 指令
Dockerfile      服務與 Job 共用的 image
cloudbuild.yaml 部署流程
```
