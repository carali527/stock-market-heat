# 0022. 頁面進入 bfcache 時暫停即時連線，還原時在同一個實例上接回

- 狀態：已採用
- 來源：SPEC §15.21

## 情境

- 使用者離開頁面後按上一頁，瀏覽器可能用 bfcache 把整個頁面還原，JS 狀態保留。
- 即時行情的單例（`RealtimeCoordinator`，SPEC §9.4）持有 BroadcastChannel、WebSocket 與計時器。原本 `pagehide` 一律呼叫 `dispose()`，會清空訂閱並關閉頻道。
- 還原後，元件仍持有行情的監聽器，但單例已經沒有訂閱、頻道也已關閉，畫面不會再更新。這是從程式碼推論的結果，還沒在真實瀏覽器重現。
- 單元測試沒有抓到這個問題：測試用的 `FakeChannel` 會默默忽略關閉後的 `postMessage`；依規格，真實的 BroadcastChannel 在關閉後呼叫 `postMessage` 會丟出 `InvalidStateError`。

## 決定

- `pagehide` 且 `persisted`：`pause()`，釋放頻道、WebSocket 與計時器，保留訂閱，並讓暫停中的分頁不是 leader。
- `pageshow` 且 `persisted`：`resume(openChannel)`，重新開頻道、回到 leader 選舉，依目前的訂閱重新加入；可見時向 leader 要一次快取。
- 一般卸載（`pagehide` 且非 `persisted`）：`dispose()`，之後不再使用這個實例。
- `dispose()` 改為 `pause()` 加上清空訂閱與監聽器。

## 考慮過的其他方案

- *還原後重建單例，讓元件重新訂閱*：元件要知道單例被換掉，監聽器與生命週期都要重新綁定，改動範圍大。
- *什麼都不做，交給瀏覽器的 bfcache*：開著 WebSocket 或 BroadcastChannel 的頁面能不能進 bfcache，取決於瀏覽器與頁面狀態，不能假設。

## 後果

- 被還原的分頁會自動重新連線，並恢復原本的訂閱，不需要重新載入。
- 如果瀏覽器沒有把頁面放進 bfcache，就是一般的重新載入，和之前一樣。
- 這個行為的測試是事件模擬：單元測試 `index.test.ts` 用假的 BroadcastChannel，E2E 用 `PageTransitionEvent` 帶 `persisted` 觸發事件。真實瀏覽器的 bfcache 行為還沒有實測。
