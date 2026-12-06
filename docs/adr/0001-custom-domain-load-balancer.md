# 0001. 用外部應用程式負載平衡器接自訂網域 cara.tw

> 後來改為先用免費的 Cloud Run 網域對應（[ADR 0015](0015-custom-domain-mapping.md)）。本文件記錄的負載平衡器做法保留為備案，網域對應不能用時再改回來。

- 狀態：已取代（由 [0015](0015-custom-domain-mapping.md) 取代；保留為備案）

## 情境

網站要用自己的網域 `cara.tw`（根網域，不是子網域）對外服務。服務跑在 Cloud Run（`asia-east1`），而且：

- 個股頁的即時行情使用 WebSocket（`/ws/realtime`，連線最長 60 分鐘，SPEC §8.3）。
- AI 解讀使用 SSE 串流（`/api/ai/stock`，SPEC §15.9），回應不能被代理層緩衝。
- 前後端同一個網域，AI 端點用 `Origin` 檢查保護成本（SPEC §15.7），所以網域要固定。

## 決定

使用**全球外部應用程式負載平衡器**：

- 固定的全球 IP，DNS 用 A 記錄把 `cara.tw` 指過去。
- Serverless NEG 指向 Cloud Run 服務 `stock-market-heat`。
- Google 代管 SSL 憑證，自動續約。
- 另一組只做 HTTP → HTTPS 301 轉址的轉送規則。
- 確認正常後，把 Cloud Run 的 ingress 設成只接受負載平衡器的流量。
- `PUBLIC_ORIGIN=https://cara.tw`。

步驟見 [infra/README.md](../../infra/README.md)「自訂網域」。

## 考慮過的其他方案

- **Cloud Run 網域對應（domain mapping）**：免費、設定最簡單，WebSocket 也能用；但 Google 標示為預覽功能、不建議用在正式環境，部分區域無法使用，憑證簽發也較慢。不適合當成長期的正式入口。
- **Firebase Hosting 轉發到 Cloud Run**：幾乎免費，但不支援 WebSocket，即時行情會失效；SSE 串流也可能被緩衝。
- **Cloudflare 代理**：要在 Cloudflare 改寫 Host header 才能打到 Cloud Run，多一個服務、多一層設定與憑證管理，問題排查也比較難。

## 後果

- 每月多約 18 美元起的固定費用（轉送規則），加上流量費；在這個網站的流量下仍可接受。
- WebSocket 與 SSE 都能正常通過；連線最長時間仍受 Cloud Run 的 `--timeout=3600` 限制，前端本來就會自動重連（SPEC §9.3）。
- 關閉 `*.run.app` 的直接存取後，同一個網站只有一個網址，搜尋引擎不會收錄重複內容。
- 要加 `www.cara.tw` 時，憑證必須重建（代管憑證不能修改網域）。
- 如果之後改成多區域部署，或需要 Cloud Armor（例如進一步保護 AI 端點，SPEC §15.7），負載平衡器正好是加上去的位置。如果流量長期很小、費用成為主要考量，可以重新評估 domain mapping 是否已經正式推出。
