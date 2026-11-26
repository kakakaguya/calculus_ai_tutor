---
name: algebra
description: >
  代數運算：化簡、展開、因式分解、代入、數值計算。
  題目出現「化簡、展開、因式分解、約分、通分、有理化、代入、求值、計算數值、近似值」時使用，
  也常作為微積分題的中間步驟。
operations: [simplify, expand, factor, substitute, evaluate]
topic: algebra
difficulty: basic
version: "1.0"
---

# Algebra：代數運算

## 目的

處理代數式的變形與求值。五種運算的用途不同，請依題目要求的「結果形式」選擇：

| 運算 | 用途 | 例子 |
|---|---|---|
| simplify | 化簡成較簡潔的形式 | sin²x + cos²x → 1 |
| expand | 展開乘積與次方 | (x+1)² → x² + 2x + 1 |
| factor | 在有理數範圍因式分解 | x² − 4 → (x − 2)(x + 2) |
| substitute | 把變數換成數值或式子，結果仍是精確的符號式 | x² + y，x = 2 → y + 4 |
| evaluate | 代入數值後算出小數近似值 | √2 → 1.41421356237310 |

## 適用題型

- 化簡分式、根式、三角式、指數與對數式
- 展開多項式、因式分解
- 求函數值 f(a)：要精確值用 substitute，要小數用 evaluate

## 不適用

- 解方程式或不等式：請用 equation-solver
- 「化簡」的目標形式很特定時（例如題目要求分子有理化）：simplify 會挑它認為最簡的形式，
  不一定是課本要的形式，說明時要注意

## 計算流程

1. 判斷題目要的結果形式，選擇運算（見上表）
2. substitute／evaluate：把要代入的值寫成 `{"變數": "值"}`，值用字串
3. evaluate 需要特定位數時填 `precision`

## 參數（simplify）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 要化簡的式子 |
| `functions` | array | 否 | 未知函數的名稱 |

## 參數（expand）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 要展開的式子 |
| `functions` | array | 否 | 未知函數的名稱 |

## 參數（factor）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 要因式分解的式子 |
| `functions` | array | 否 | 未知函數的名稱 |

## 參數（substitute）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 原式 |
| `substitutions` | object | 是 | 代換表，例如 {"x": "2", "y": "pi/3"}，所有代換同時進行 |
| `functions` | array | 否 | 未知函數的名稱 |

## 參數（evaluate）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 要計算的式子 |
| `substitutions` | object | 否 | 各變數的值，例如 {"x": "3"}；式子沒有變數時不填 |
| `precision` | integer | 否 | 有效位數，1 到 100，預設 15 |
| `functions` | array | 否 | 未知函數的名稱 |

## 輸出解讀

- 結果都是精確值（分數、根號、π），只有 evaluate 會給小數；evaluate 的 `details.exact` 是精確值
- evaluate 失敗：missing_variable（有變數沒給值）、division_by_zero（代入後分母為 0）、
  domain_error（不在定義域內，例如 ln 代入負數）

## 常見錯誤

- **化簡可能讓定義域變大**：(x² − 1)/(x − 1) 化簡成 x + 1，但原式在 x = 1 無定義；
  e^(2 ln x) 化簡成 x² 只在 x > 0 成立。目前引擎**不會**自動提醒，說明時請補上限制條件
- 想要小數卻用了 substitute（結果會是 √2 這類精確值）
- 代入值寫成數字而不是字串：建議一律用字串，例如 "1/3" 才能保持精確

## 範例

### 範例 1：化簡

題目：化簡 sin²x + cos²x

```json
{"operation": "simplify", "expression": "sin(x)^2 + cos(x)^2", "variables": ["x"]}
```

### 範例 2：因式分解

題目：因式分解 x⁴ − 1

```json
{"operation": "factor", "expression": "x^4 - 1", "variables": ["x"]}
```

### 範例 3：展開

題目：展開 (2x − 3)³

```json
{"operation": "expand", "expression": "(2*x - 3)^3", "variables": ["x"]}
```

### 範例 4：求函數值（精確）

題目：f(x) = x³ − 2x，求 f(√2)

```json
{"operation": "substitute", "expression": "x^3 - 2*x", "variables": ["x"], "parameters": {"substitutions": {"x": "sqrt(2)"}}}
```

### 範例 5：數值近似

題目：求 e^π 到小數點後 6 位

```json
{"operation": "evaluate", "expression": "exp(pi)", "parameters": {"precision": 8}}
```
