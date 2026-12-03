# 0002. 多分頁連線治理：BroadcastChannel leader election + 轉發

- 狀態：已採用
- 來源：SPEC §15.1

## 情境

高頻即時行情。使用者常常同時開好幾個分頁，但後端全站只有 5 個富果訂閱。

## 決定

- 用 BroadcastChannel 選出單一 leader 分頁，由它持有 WebSocket。
- leader 合併各分頁的需求後一起訂閱，再透過 BroadcastChannel 轉發行情。
- 隱藏的分頁不渲染，重新可見時用 snapshot 補齊。
- leader 跟著使用者正在看的分頁移動。

## 考慮過的其他方案

- *每個分頁各自連線*：會重複訂閱，很快就把全站額度用完。
- *只有 leader 收資料，其他分頁不顯示即時*：看不同股票的分頁會完全沒有即時資料。
- *每一檔股票各選一個 leader*：連線數會隨股票數增加，沒有解決問題。
- *SharedWorker*：Safari 支援度不一致，也比較難除錯。
- *只用 localStorage 事件*：語意不清楚，而且每則訊息都要寫入 storage。

## 後果

- 用任期加上 tie-break 避免同時出現兩個 leader（split-brain）。
- 用延遲加隨機時間，降低多個分頁同時爭取的機率。
- 交接時會短暫中斷約 1–2 秒，可以接受。
- 程式複雜度比較高，所以 §9.4 要求完整的單元測試和 E2E 測試。
