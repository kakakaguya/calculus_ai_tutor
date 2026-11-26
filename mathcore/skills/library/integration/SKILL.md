---
name: integration
description: >
  積分：不定積分、定積分、瑕積分（上下限含無窮大）。
  題目出現「積分、反導函數、原函數、∫、曲線下面積、累積量」時使用。
operations: [integrate]
topic: calculus
difficulty: basic_to_advanced
version: "1.0"
---

# Integration：積分

## 目的

求不定積分或定積分。引擎會用 SymPy 計算、產生逐步的積分方法（代換、分部積分、部分分式…），
並獨立驗證：不定積分會把結果微分看是否回到原函數，定積分會用數值積分比對。

## 適用題型

- 基本積分公式：冪次、指數、倒數、三角、反三角形式
- 變數代換、分部積分（含循環分部積分，例如 ∫eˣ sin x dx）
- 部分分式（有理函數）、三角恆等式改寫、三角代換
- 定積分（微積分基本定理）、瑕積分（上下限為 ∞）
- 沒有初等函數解的積分：定積分會改用數值近似；不定積分會回報無法求得

## 不適用

- 只說「曲線下面積」但沒給區間：請在 ambiguities 註明缺少區間
- 面積題的函數有正有負時，「面積」與「定積分」不同（需要分段取絕對值），屬於複合題
- 重積分、線積分：目前不支援

## 計算流程

1. 找出被積函數（`∫` 和 `dx` 之間的部分）
2. 確認積分變數（`dx` 的 x）
3. 有上下限時填 `lower` 與 `upper`（兩個都要填），無窮大寫 `"oo"`、`"-oo"`
4. 呼叫 integrate

## 參數（integrate）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 被積函數，例如 "x*exp(x)"，不含 ∫ 和 dx |
| `variable` | string | 否 | 積分變數，例如 "x"；只有一個變數時可省略 |
| `lower` | string | 否 | 定積分下限，例如 "0"、"-pi"、"-oo"；不定積分不填 |
| `upper` | string | 否 | 定積分上限，例如 "1"、"pi/2"、"oo"；必須和 lower 同時提供 |
| `functions` | array | 否 | 未知函數的名稱，例如 ["f"]；只放題目中「未知的」函數，不要放變數（例如 x） |

## 使用的數學規則

steps 的 rule 欄位：

| rule | 方法 |
|---|---|
| power_rule / constant / constant_multiple / sum_rule | 基本公式與線性性質 |
| u_substitution | 變數代換，parts.u 是代換的 u = g(x) |
| integration_by_parts | 分部積分，parts.u 與 parts.dv |
| cyclic_integration_by_parts | 分部積分兩次後移項 |
| partial_fractions | 部分分式分解 |
| rewrite | 用三角恆等式改寫被積函數 |
| trig_substitution | 三角代換 |
| fundamental_theorem / improper_integral | 定積分的 F(b) − F(a)，瑕積分用極限 |

## 輸出解讀

- 不定積分的結果**不含 +C**，說明時要補上（warnings 也會提醒）
- 結果中的 `log(u)` 在實數範圍要寫成 ln|u|（例如 ∫1/x dx = ln|x| + C）
- 含 fresnels、erf、Si 等特殊函數：答案正確，只是不是初等函數，要向學生說明
- 定積分 `details.exact` 為 false：結果是數值近似值
- steps 的寫法可能與 result 相差一個常數（不定積分），兩者都正確

## 常見錯誤

- 把 `dx` 留在 expression 裡：引擎會拒絕
- 只填上限或只填下限：引擎會回報 invalid_argument
- 上下限寫成數字以外的符號時忘了括號，例如 `pi/2` 沒問題，`π/2` 也可以
- 把面積題直接當定積分：函數在區間內變號時，面積要分段

## 範例

### 範例 1：分部積分

題目：求 ∫ x eˣ dx

```json
{"operation": "integrate", "expression": "x*exp(x)", "variables": ["x"]}
```

### 範例 2：定積分

題目：計算 ∫₀^{π/2} sin²x dx

```json
{"operation": "integrate", "expression": "sin(x)^2", "variables": ["x"], "parameters": {"lower": "0", "upper": "pi/2"}}
```

### 範例 3：瑕積分

題目：判斷 ∫₁^∞ 1/x² dx 是否收斂，收斂則求其值

```json
{"operation": "integrate", "expression": "1/x^2", "variables": ["x"], "parameters": {"lower": "1", "upper": "oo"}}
```
