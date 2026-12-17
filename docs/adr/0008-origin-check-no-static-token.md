# 0008. 不使用前端固定 token；改用 Origin 檢查加上限流

- 狀態：已採用
- 來源：SPEC §15.7

## 情境

AI 端點會花 Gemini 的費用，需要防止被濫用。網站沒有登入，也沒有 cookie。

## 決定

- 不在前端放固定 token。
- 用 `Origin` 檢查，擋掉其他網站在瀏覽器中呼叫。
- 用每個 IP 的限流、全站每日上限、同題快取來控制成本。
- 這些措施的目的是保護成本，不是身分驗證（SPEC §10.4）。

## 考慮過的其他方案

- *前端放固定 token*：token 會出現在前端 bundle 裡，任何人都看得到，擋不住任何人，反而讓人誤以為有防護。
- *CSRF token*：CSRF token 防的是「借用已登入使用者的 cookie 偽造請求」；本站沒有登入也沒有 cookie，沒有 CSRF 風險。
- *登入、Cloud Armor、reCAPTCHA Enterprise*：能真正驗證身分或擋機器人，但對目前的流量與功能來說成本和複雜度都太高，列為之後的選項。

## 後果

- 用 curl 可以偽造 `Origin`，所以 Origin 檢查只能擋瀏覽器。
- 真正的成本防線，是限流和全站每日上限。
- 如果之後要真正驗證身分，應該導入登入，或使用 Cloud Armor、reCAPTCHA Enterprise 這類服務。

## 補充（ADR 0020）

`/ws/realtime` 握手時也檢查 `Origin`，規則相同：只接受 `PUBLIC_ORIGIN` 內的來源，沒有 `Origin` 也拒絕。這仍然只擋瀏覽器，不是身分驗證。
