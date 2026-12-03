# 0015. 自訂網域 cara.tw 先用 Cloud Run 網域對應

- 狀態：已採用（取代 [0001](0001-custom-domain-load-balancer.md)）

## 情境

網站要用根網域 `cara.tw` 對外服務。[ADR 0001](0001-custom-domain-load-balancer.md) 原本選了外部應用程式負載平衡器，但它不論流量多少，轉送規則每月約 18 美元起，網域是買斷的也一樣要付。這是個人專案、流量小，固定費用佔比高。

需求不變：即時行情用 WebSocket、AI 用 SSE 串流，代理層要支援長連線且不能緩衝；前後端同一個網域，AI 端點用 `Origin` 檢查（SPEC §15.7）。

## 決定

- 先用 **Cloud Run 網域對應**（domain mapping）：免費，Google 自動申請與續約憑證，HTTP 自動轉到 HTTPS，WebSocket 與 SSE 都能通過。
- DNS 在網域商設定網域對應提供的 A 與 AAAA 記錄。
- `PUBLIC_ORIGIN=https://cara.tw`。
- 負載平衡器保留為備案，步驟仍寫在 [infra/README.md](../../infra/README.md)。

## 考慮過的其他方案

- *外部應用程式負載平衡器*（ADR 0001）：正式支援、有固定 IP、之後可以加 Cloud Armor；但每月約 18 美元起的固定費用，以目前的流量用不到這些好處。
- *Cloudflare 免費方案代理*：免費，但多一個服務要設定與維護，轉到 Cloud Run 時還要處理 Host 設定。
- *Firebase Hosting*：不支援 WebSocket。
- *不用自訂網域*（`*.run.app`）：免費，但網址不好記。

## 後果

- 沒有固定費用。
- 網域對應是 Google 的**預覽功能**：不保證穩定性，憑證簽發比負載平衡器慢，而且不是每個區域都支援（`asia-east1` 支援）。
- 不能把 Cloud Run 的 ingress 限制成只接受網域流量，`*.run.app` 網址仍然可以打開。
- 以下任一情況發生時，改用負載平衡器（ADR 0001），程式碼不用改，只換 GCP 設定與 DNS 記錄：
  - 建立時區域不支援，或憑證一直簽不下來。
  - 預覽功能出現穩定性問題，或 Google 停止提供。
  - 需要固定 IP、Cloud Armor（例如進一步保護 AI 端點）或多區域部署。
