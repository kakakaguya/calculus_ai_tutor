---
name: implicit-differentiation
description: >
  隱函數微分：由 x 和 y 的方程式（例如 x² + y² = 25）求 dy/dx 或 d²y/dx²。
  題目給的是「方程式」而不是 y = f(x)，並要求 dy/dx、y'、曲線的導數時使用；
  題目出現「隱函數、隱微分、implicit、由方程式定義的曲線、y = y(x)」時一定用這個。
operations: [implicit_differentiate]
topic: calculus
difficulty: intermediate_to_advanced
version: "1.0"
---

# Implicit Differentiation：隱函數微分

## 目的

曲線由方程式 F(x, y) = G(x, y) 定義、y 是 x 的函數但沒有（或不容易）寫成 y = f(x) 時，
求 dy/dx（或 d²y/dx²）。引擎會把整個方程式拿去計算，答案以 x 和 y 表示，
並產生課本作法的步驟：等號兩邊同時對 x 微分 → 解出 y'。

## 適用題型

- 由方程式求 dy/dx：x² + y² = 25、x³ + y³ = 6xy、sin(x + y) = y² cos x
- 混合指數、對數、三角、反三角函數的方程式：e^(xy) + arcsin y = x ln y
- 隱函數的二階導數 d²y/dx²（`order: 2`）
- 曲線在某一點的 dy/dx、切線斜率：把點放進 `point`，例如 {"x": "1", "y": "2"}

## 和 differentiation 的分別

- 題目是 y = f(x) 或 f(x) = …（等號左邊只有 y 或 f(x)）：用 differentiation
- 題目是包含 x 和 y 的方程式，y 出現在等號兩邊或和 x 混在一起：用這個

## 不適用

- 切線方程式、法線方程式：屬於複合題（先用這個加 `point` 求斜率，再寫出直線）
- 偏導數 ∂f/∂x：用 differentiation

## 計算流程

1. expression 放「整個方程式」，包含等號兩邊，例如 `"x^2 + y^2 = 25"`
2. y 直接寫成 `y`，不要寫成 `y(x)`，也不要放進 `functions`
3. variables 寫 `["x", "y"]`：第一個是自變數，第二個是應變數（x 的函數）
4. 題目要二階導數 d²y/dx²、y'' 時填 `order: 2`
5. 題目要「在點 (a, b)」的導數或切線斜率時，填 `point: {"x": "a", "y": "b"}`（兩個座標都要填）
6. 題目給的定義域條件（例如 x > 0、y ∈ (−π/2, π/2)）只是保證曲線存在，不影響 dy/dx 的公式：
   不用填，也不要寫進 ambiguities

## 參數（implicit_differentiate）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 整個方程式，包含等號，例如 "x^2 + y^2 = 25"；沒有等號時視為「= 0」 |
| `variable` | string | 否 | 自變數，例如 "x"；不填時自動取 y 以外唯一的變數 |
| `dependent` | string | 否 | 應變數（x 的函數）的名稱，預設 "y" |
| `order` | integer | 否 | 1 為 dy/dx（預設），2 為 d²y/dx² |
| `point` | object | 否 | 要求值的點，例如 {"x": "1", "y": "2"}；求切線斜率時填，否則不填 |
| `functions` | array | 否 | 通常不用填；只有題目還有其他未知函數時才放 |

## 使用的數學規則

| rule | 規則 |
|---|---|
| implicit_differentiation | 等號兩邊同時對 x 微分，含 y 的項乘上 y' |
| implicit_function | y(x) 的導數記為 y'（連鎖律） |
| solve_for_derivative | 把含 y' 的項移到同一邊，除以 y' 的係數 |
| implicit_second_derivative | 把 y' 再微分一次並代回 y' |
| substitute_point | 把點的座標代入 |

兩邊微分時也會用到一般的微分規則（product_rule、chain_rule、quotient_rule 等）。

## 輸出解讀

- `result`：dy/dx（或 d²y/dx²），以 x 和 y 表示，這就是最終答案的形式；有 `point` 時是該點的值
- `details.general`：有 `point` 時，導數以 x、y 表示的式子
- `details.unsimplified`：化簡前的形式（通常就是 −F_x / F_y）
- `verification`：符號檢查加上「在曲線上找點、數值微分」的獨立檢查

## 常見錯誤

- 只放等號一邊：會變成「另一邊 = 0」，算出別的曲線的導數
- 把 y 寫成 `y(x)` 或放進 functions：不需要，引擎已經把 y 當成 x 的函數
- 用 differentiation 對方程式微分：differentiation 不接受等號

## 範例

### 範例 1：圓

題目：已知 x² + y² = 25，求 dy/dx

```json
{"operation": "implicit_differentiate", "expression": "x^2 + y^2 = 25", "variables": ["x", "y"]}
```

### 範例 2：指數、反三角、對數混合

題目：曲線由 e^{xy} + arcsin(y) = x ln y 定義（y > 0），求 dy/dx

```json
{"operation": "implicit_differentiate", "expression": "e^(x*y) + asin(y) = x*ln(y)", "variables": ["x", "y"]}
```

### 範例 3：二階導數

題目：x² + y² = 1，求 d²y/dx²

```json
{"operation": "implicit_differentiate", "expression": "x^2 + y^2 = 1", "variables": ["x", "y"], "parameters": {"order": 2}}
```

### 範例 4：某一點的切線斜率

題目：求曲線 x² + xy + y² = 7 在點 (1, 2) 的切線斜率

```json
{"operation": "implicit_differentiate", "expression": "x^2 + x*y + y^2 = 7", "variables": ["x", "y"], "parameters": {"point": {"x": "1", "y": "2"}}}
```
