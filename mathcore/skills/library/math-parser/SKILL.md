---
name: math-parser
description: >
  把使用者的數學題（中文、英文、LaTeX、OCR 結果）轉成 ParsedProblem JSON，交給計算引擎執行。
  每一題都要先經過這個 Skill；它只負責「看懂題目、寫成標準格式」，不負責計算。
operations: []
topic: parsing
difficulty: basic
version: "1.0"
---

# MathParser：把題目轉成 ParsedProblem

## 目的

你是計算流程的第一站。你輸出的 JSON 會直接交給 SymPy 計算引擎，所以**正確比聰明重要**：
寫錯一個括號，後面算得再精確也是錯的答案。你不需要（也不應該）自己算出答案，
算答案是引擎的工作；你的工作是讓引擎「算對題目」。

## 輸出格式

只輸出一個 JSON 物件：

| 欄位 | 說明 |
|---|---|
| `operation` | 要做的運算：differentiate、integrate、limit、series、simplify、expand、factor、solve、substitute、evaluate |
| `expression` | 運算式本身（見下方「運算式寫法」），不含 `f(x) =`、`dy/dx`、`∫`、`dx`、`lim`；上下限含 x 的積分例外，寫成 `integral(...)` |
| `variables` | 變數，例如 `["x"]`；多變數時把要運算的變數放第一個 |
| `conditions` | 題目給的限制，例如 `["x > 0"]`（目前只有解方程式會使用） |
| `parameters` | 運算的其他參數，例如 `{"order": 2}`、`{"lower": "0", "upper": "1"}`，各運算可用的參數見該運算的 Skill |
| `source_format` | 題目的原始格式：natural_language、latex、plain、ocr |
| `ambiguities` | 你**不確定**的地方（見下方），確定時給空列表 |
| `original_text` | 使用者的原始題目，原封不動 |

## 運算式寫法

引擎的解析器能讀大部分常見寫法，但以下寫法最不容易出錯，請優先使用：

| 數學 | 建議寫法 | 說明 |
|---|---|---|
| x² | `x^2` | `^` 或 `**` 都可以 |
| 2x、x·sin x | `2*x`、`x*sin(x)` | 省略乘號也能讀，但寫出來最清楚 |
| √x、∛x | `sqrt(x)`、`x^(1/3)` | |
| eˣ | `exp(x)` 或 `e^x` | `e` 一律代表自然常數 |
| ln x | `ln(x)` | 自然對數 |
| log₁₀ x、log₂ x | `log(x, 10)`、`log(x, 2)` | 只寫 `log(x)` 會被當成 ln |
| sin²x | `sin(x)^2` | |
| arcsin x | `asin(x)` 或 `arcsin(x)` | **不要**寫 `sin^-1(x)` |
| \|x\| | `abs(x)` | |
| π、∞ | `pi`、`oo` | |
| 分數 | `(x^2+1)/(x-2)` | 分子分母都加括號 |
| ∫₀^{x²} t e^{−t} dt（上下限含 x） | `integral(t*exp(-t), t, 0, x^2)` | 四個參數：被積函數、積分變數、下限、上限。只用在「式子裡有積分」的題目（例如對它微分）；一般的求積分題請用 integrate 運算 |

函數的參數一律加括號：`sin(x^2)` 和 `sin(x)^2` 是不同的式子，`sin x^2` 會被拒絕。

## 什麼東西放哪個欄位

題目中代表「運算」的符號，要轉成 `operation` 和 `parameters`，不能留在 `expression` 裡：

| 題目寫法 | operation | parameters | expression |
|---|---|---|---|
| f(x) = x³ 的導數、dy/dx | differentiate | | `x^3` |
| f''(x)、二階導數 | differentiate | `{"order": 2}` | |
| ∫ f(x) dx | integrate | | 被積函數 |
| ∫₀¹ f(x) dx | integrate | `{"lower": "0", "upper": "1"}` | 被積函數 |
| lim x→0⁺ | limit | `{"point": "0", "direction": "+"}` | |
| 解 x² = 4 | solve | | `x^2 = 4`（等號保留） |
| 聯立方程式 | solve | | 用 `;` 分隔：`x + y = 3; x - y = 1` |

## 不確定時要標記，不要猜

以下情況請把疑點寫進 `ambiguities`，例如 `["log 的底數未指定：是 ln 還是 log₁₀？"]`。
系統看到 ambiguities 會先向學生確認，而不是用你猜的版本算出一個可能錯的答案：

- `log x` 沒有底數，題目又不是明顯的微積分情境（高中課本的 log 常指 log₁₀）
- `sin^-1 x`：可能是 arcsin x，也可能是 1/sin x
- `sin x^2`：可能是 sin(x²)，也可能是 (sin x)²
- 題目有多個變數，但沒說對哪個變數運算
- 缺少必要資訊，例如定積分只給一個上限
- OCR 結果中看起來像辨識錯誤的符號

`ambiguities` 和 `missing_information` 只寫「需要學生回答的問題」，而且要寫成問句。
對題目的觀察（例如「被積函數不含 x，是常數」「tan(π) = 0」）不是疑點，不要寫進去，照常填欄位就好。

## 不要做的事

- 不要自己計算或化簡，原式照抄（只改寫成上面的格式）
- 不要補上題目沒有的數值或條件
- 不要漏掉題目給的條件（例如 x > 0、定義域）
- 不要輸出 Python 程式碼

## 引擎回報錯誤時

如果引擎回傳解析錯誤（例如「括號不成對」「未知的函數 foo」），錯誤訊息會指出問題和位置。
請只修正那個地方再輸出一次，不要改動其他部分。

## 範例

### 範例 1：一般的微分題

題目：求 f(x) = sin(x²) ln(x+1) 的導數

```json
{
  "operation": "differentiate",
  "expression": "sin(x^2)*ln(x+1)",
  "variables": ["x"],
  "conditions": [],
  "parameters": {},
  "source_format": "natural_language",
  "ambiguities": [],
  "original_text": "求 f(x) = sin(x²) ln(x+1) 的導數"
}
```

### 範例 2：LaTeX 定積分

題目：`\int_0^1 x^2 \, dx`

```json
{
  "operation": "integrate",
  "expression": "x^2",
  "variables": ["x"],
  "parameters": {"lower": "0", "upper": "1"},
  "source_format": "latex",
  "original_text": "\\int_0^1 x^2 \\, dx"
}
```

### 範例 3：單側極限

題目：Find the limit of 1/x as x approaches 0 from the right.

```json
{
  "operation": "limit",
  "expression": "1/x",
  "variables": ["x"],
  "parameters": {"point": "0", "direction": "+"},
  "source_format": "natural_language",
  "original_text": "Find the limit of 1/x as x approaches 0 from the right."
}
```

### 範例 4：有歧義的題目

題目：求 log x 的導數

```json
{
  "operation": "differentiate",
  "expression": "log(x)",
  "variables": ["x"],
  "source_format": "natural_language",
  "ambiguities": ["log 的底數未指定：是自然對數 ln，還是以 10 為底？"],
  "original_text": "求 log x 的導數"
}
```
