# 0010. AI 串流使用 SSE

- 狀態：已採用
- 來源：SPEC §15.9

## 情境

AI 解讀需要邊產生邊顯示，同時要能傳遞錯誤（逾時、出現禁止用語）、是否命中快取、剩餘次數與結束狀態（SPEC §8.4、§10.1）。

## 決定

`text/event-stream`，事件分成 `meta`、`delta`、`error`、`done`。

## 考慮過的其他方案

純文字串流。缺點是錯誤和結束狀態只能夾在文字裡，前端必須從文字中解析。

## 後果

前端用 fetch 加 ReadableStream 來解析 SSE（因為請求是 POST，不能用 EventSource）。
