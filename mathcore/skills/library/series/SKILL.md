---
name: series
description: >
  級數展開：泰勒級數、麥克勞林級數、泰勒多項式、在某點附近的近似。
  題目出現「泰勒、麥克勞林、Taylor、Maclaurin、冪級數展開、展開到第 n 項、多項式近似」時使用。
operations: [series]
topic: calculus
difficulty: intermediate
version: "1.0"
---

# Series：級數展開

## 目的

把函數在某點附近展開成多項式加上餘項 O(...)。引擎會回傳完整的展開式（含餘項）
和去掉餘項的泰勒多項式，並檢查原函數與多項式的差距是否以正確的階數縮小。

## 適用題型

- 麥克勞林級數（在 0 展開）
- 在其他點的泰勒級數，例如 ln x 在 x = 1
- 泰勒多項式近似（「用二次多項式近似」）

## 不適用

- 收斂區間、收斂半徑：引擎目前不計算，需要另外用比值審斂法說明
- 判斷無窮級數 Σaₙ 是否收斂：目前不支援
- 誤差估計（拉格朗日餘項的上界）：目前不支援

## 計算流程

1. 找出函數與展開中心（麥克勞林 → `point: "0"`）
2. **換算 order**：order 是「餘項的次方」，展開到 xⁿ 項要填 `order: n + 1`
   - 「展開到 x³ 項」「三次泰勒多項式」→ `order: 4`
   - 「前 4 個非零項」：依函數而定，sin x 的前 4 個非零項到 x⁷，要填 `order: 8`
3. 呼叫 series

## 參數（series）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 要展開的函數，例如 "exp(x)" |
| `variable` | string | 否 | 展開變數；只有一個變數時可省略 |
| `point` | string | 否 | 展開中心，預設 "0"（麥克勞林級數） |
| `order` | integer | 否 | 餘項的次方 O((x−a)^order)，1 到 20，預設 6；展開到 xⁿ 項請填 n + 1 |
| `functions` | array | 否 | 未知函數的名稱；只放題目中「未知的」函數，不要放變數（例如 x） |

## 輸出解讀

- `result`：含餘項的展開式，例如 1 + x + x²/2 + x³/6 + O(x⁴)
- `details.polynomial`：去掉餘項的泰勒多項式，近似計算時用這個
- 在非 0 點展開時，結果以 (x − a) 的次方表示

## 常見錯誤

- order 少填 1：題目要到 x³ 項卻填 `order: 3`，結果只到 x²
- 「前 n 項」與「到 xⁿ 項」不同：有些函數的偶數或奇數次項為 0

## 範例

### 範例 1：麥克勞林級數

題目：求 eˣ 的麥克勞林展開到 x³ 項

```json
{"operation": "series", "expression": "exp(x)", "variables": ["x"], "parameters": {"point": "0", "order": 4}}
```

### 範例 2：在其他點展開

題目：求 ln x 在 x = 1 的二次泰勒多項式

```json
{"operation": "series", "expression": "ln(x)", "variables": ["x"], "parameters": {"point": "1", "order": 3}}
```
