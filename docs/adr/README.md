# Architecture Decision Records

每個重要的技術決定寫成一份 ADR，檔名 `NNNN-短標題.md`，用 [0000-template.md](0000-template.md) 開始。

已寫的 ADR：

- [0001. 用外部應用程式負載平衡器接自訂網域 cara.tw](0001-custom-domain-load-balancer.md)（已由 0015 取代，保留為備案）
- [0002. 多分頁連線治理：BroadcastChannel leader election + 轉發](0002-multi-tab-leader.md)
- [0003. 每個瀏覽器最多 2 檔即時訂閱](0003-two-symbols-per-browser.md)
- [0004. 富果訂閱預算（伺服器層）](0004-fugle-subscription-budget.md)
- [0005. 不用 DB，改用 GCS 快照加記憶體篩選](0005-no-database-gcs-snapshots.md)
- [0006. 資料來源分層](0006-data-source-layers.md)（新聞部分已由 0016 取代）
- [0007. 只開 1 個 instance、可以縮到 0；限流放在記憶體；快照採延遲檢查](0007-single-instance-in-memory.md)
- [0008. 不使用前端固定 token；改用 Origin 檢查加上限流](0008-origin-check-no-static-token.md)
- [0009. ETF 不列入個股熱度，另設 ETF 分頁](0009-etf-excluded-from-heat.md)
- [0010. AI 串流使用 SSE](0010-ai-streaming-sse.md)
- [0011. 可解釋的關注度分數](0011-explainable-attention-score.md)（新聞部分已由 0016 取代）
- [0012. 每日市場解讀改為預先產生](0012-pregenerated-market-daily.md)
- [0013. 首頁支援查看歷史日期](0013-history-dates.md)
- [0014. 大盤指數來自交易所 OpenAPI](0014-index-from-exchange-openapi.md)
- [0015. 自訂網域 cara.tw 先用 Cloud Run 網域對應](0015-custom-domain-mapping.md)
- [0016. 財經新聞改用 Yahoo股市 RSS 列表，不計入關注度](0016-yahoo-rss-news-list.md)
- [0017. 個股收盤價盤後改用富果日 K](0017-after-close-quote-from-fugle.md)
- [0018. 日 K 快取：區間包含今天時只快取 60 秒](0018-daily-candle-cache-live-window.md)
- [0019. K 線端點：區間上限與每 IP 配額](0019-candle-endpoint-limits.md)
- [0020. WebSocket 即時行情：Origin 檢查與伺服器端的訂閱上限](0020-websocket-origin-and-limits.md)
- [0021. AI 禁止用語：依語境判斷，不再一律子字串比對](0021-ai-forbidden-wording-by-context.md)
- [0022. 頁面進入 bfcache 時暫停即時連線，還原時在同一個實例上接回](0022-bfcache-pause-resume.md)

新的技術決定照 [0000-template.md](0000-template.md) 新增，並同步更新 SPEC §15。
