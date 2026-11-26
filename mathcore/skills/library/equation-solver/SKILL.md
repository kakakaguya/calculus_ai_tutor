---
name: equation-solver
description: >
  解方程式與不等式：一元方程式、多項式、超越方程式、聯立方程式、不等式、有條件限制的解。
  題目出現「解、求根、零點、交點、使…成立的 x、不等式、聯立、臨界點（f'(x) = 0）」時使用。
operations: [solve]
topic: algebra
difficulty: basic_to_advanced
version: "1.0"
---

# EquationSolver：解方程式

## 目的

在實數範圍內求解。引擎會依題目條件縮小範圍，把每個解代回原式驗證；
SymPy 解不出精確解的方程式（例如 x = cos x）會改用數值方法搜尋。

## 適用題型

- 一元方程式、多項式方程式（含無實數解）
- 超越方程式：三角、指數、對數（三角方程式會回傳所有週期解）
- 不等式：回傳區間
- 聯立方程式
- 題目有條件限制，例如「x > 0」「0 ≤ x ≤ 2π」

## 不適用

- 複數解：引擎只在實數範圍求解
- 聯立不等式：目前不支援
- 微分方程：目前不支援

## 計算流程

1. 寫出方程式或不等式，等號、不等號保留（沒有等號會被視為「式子 = 0」）
2. 確認未知數（多個未知數時全部列在 variables）
3. 題目的限制條件放在 ParsedProblem 的 `conditions`（不是 parameters）
4. 聯立方程式：在 expression 中用 `;` 分隔各方程式
5. 呼叫 solve

## 參數（solve）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string\|array | 是 | 方程式或不等式，例如 "x^2 = 4"、"x^2 - 4 >= 0"；聯立方程式在 ParsedProblem 中用 ";" 分隔 |
| `variables` | string\|array | 否 | 未知數；單一方程式只有一個變數時可省略 |
| `conditions` | array | 否 | 限制條件，例如 ["x > 0"]；在 ParsedProblem 中請放在 conditions 欄位 |
| `functions` | array | 否 | 未知函數的名稱；只放題目中「未知的」函數，不要放變數（例如 x） |

## 輸出解讀

- `details.solutions`：有限個解時，依大小排序的解列表；空列表代表**無實數解**（warnings 會提醒）
- 不等式、週期解：`result` 是解集合（Interval、Union、ImageSet），沒有 solutions 列表
- `details.exact` 為 false：數值解，只在 −10 到 10 附近搜尋，可能不完整，說明時要提到
- 聯立方程式：solutions 是 [{"x": "2", "y": "1"}] 這種每組一個對應表
- `verification`：代入法只能確認給出的解成立，無法確認有沒有漏解；「無解」無法用代入法驗證

## 常見錯誤

- 把條件寫進 expression（例如 "x^2 = 4, x > 0"）：條件要放 conditions
- 題目的區間限制（0 ≤ x < 2π）沒寫進 conditions，結果給了全部週期解
- 聯立方程式寫成兩個 ParsedProblem：要放在同一個 expression，用 `;` 分隔

## 範例

### 範例 1：二次方程式

題目：解 2x² = 3

```json
{"operation": "solve", "expression": "2*x^2 = 3", "variables": ["x"]}
```

### 範例 2：有條件限制

題目：解 x² = 4，其中 x > 0

```json
{"operation": "solve", "expression": "x^2 = 4", "variables": ["x"], "conditions": ["x > 0"]}
```

### 範例 3：不等式

題目：解 x² − 4 ≥ 0

```json
{"operation": "solve", "expression": "x^2 - 4 >= 0", "variables": ["x"]}
```

### 範例 4：聯立方程式

題目：解聯立方程式 x + y = 3、x − y = 1

```json
{"operation": "solve", "expression": "x + y = 3; x - y = 1", "variables": ["x", "y"]}
```

### 範例 5：三角方程式在區間內

題目：解 sin x = 1/2，0 ≤ x < 2π

```json
{"operation": "solve", "expression": "sin(x) = 1/2", "variables": ["x"], "conditions": ["x >= 0", "x < 2*pi"]}
```
