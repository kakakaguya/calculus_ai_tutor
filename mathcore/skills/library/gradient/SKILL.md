---
name: gradient
description: >
  多變數函數的梯度與方向導數：∇f、梯度向量、D_u f、沿某方向的變化率。
  題目出現「梯度、gradient、∇f、方向導數、directional derivative、D_u f、沿著向量…方向的變化率」時使用。
  題目同時要梯度和方向導數時，用 directional_derivative 一次算完（梯度會一起算出來）。
  只求單一偏導數（例如 ∂f/∂x、f_y）不是梯度，請用 differentiation。
operations: [gradient, directional_derivative]
topic: calculus
difficulty: intermediate
version: "1.0"
---

# Gradient：梯度與方向導數

## 目的

- 梯度 ∇f = (∂f/∂x, ∂f/∂y, …)：每個變數的偏導數排成的向量
- 方向導數 D_u f = ∇f · u：沿著單位向量 u 方向的變化率

引擎會算出偏導數、梯度、（方向導數的）單位向量與內積，並用「沿著方向數值微分」獨立驗證。

## 適用題型

- 求 ∇f 或 ∇f(a, b)：用 gradient
- 求 D_u f(a, b)，方向給的是向量 v（不一定是單位向量）：用 directional_derivative，引擎會自動除以長度
- 同一題問「梯度」和「方向導數」：用 directional_derivative（結果會同時列出梯度）
- 方向用角度 θ 表示時：vector 填 ["cos(θ)", "sin(θ)"]，例如 θ = π/6 填 ["cos(pi/6)", "sin(pi/6)"]

## 不適用

- 單一變數的導數、偏導數本身：用 differentiation
- 最大變化率的方向與大小（|∇f|）、切平面：屬於複合題

## 計算流程

1. expression 只放函數本身，不含「f(x, y) =」
2. variables 依題目的順序寫，例如 ["x", "y"]；vector、point 的分量都依這個順序
3. 題目有指定點時填 point，例如 P(1, 1) → {"x": "1", "y": "1"}
4. 方向導數填 vector，例如 v = (3, −4) → ["3", "-4"]（不用自己化成單位向量）

## 參數（gradient）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 多變數函數，例如 "ln(x^2 + y^2) + exp(x*y)"，不含 "f(x, y) =" |
| `variables` | array | 否 | 變數順序，例如 ["x", "y"]；不填時依名稱排序 |
| `point` | object | 否 | 要求值的點，例如 {"x": "1", "y": "1"}；每個變數都要有座標 |
| `functions` | array | 否 | 自訂函數名稱，通常不用填 |

## 參數（directional_derivative）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 多變數函數，例如 "x^2*y + y^3" |
| `vector` | array | 是 | 方向向量的分量，例如 ["3", "-4"]；不是單位向量時引擎會自動除以長度 |
| `variables` | array | 否 | 變數順序，和 vector、point 對應，例如 ["x", "y"] |
| `point` | object | 否 | 要求值的點，例如 {"x": "1", "y": "1"} |
| `functions` | array | 否 | 自訂函數名稱，通常不用填 |

## 使用的數學規則

| rule | 規則 |
|---|---|
| partial_derivative | 對一個變數偏微分，其他變數當成常數 |
| gradient | 偏導數排成梯度向量 |
| evaluate_at_point | 代入點的座標 |
| unit_vector | 方向向量除以長度，化成單位向量 |
| dot_product | 方向導數 = 梯度 · 單位向量 |

## 輸出解讀

- gradient：`details.components` 是梯度的各個分量（多步驟計算時用 `$k[1]`、`$k[2]` 引用）
- directional_derivative：`result` 是方向導數；`details.gradient` 是梯度、`details.unit_vector` 是單位向量
- 有 point 時，`details.general` 是以變數表示的式子

## 常見錯誤

- 把方向向量自己化成單位向量時算錯：直接填原本的向量就好
- vector、point 的順序和 variables 不一致
- 只填了 point 的部分座標

## 範例

### 範例 1：梯度

題目：求 f(x, y) = x² y + y³ 在點 (1, 2) 的梯度

```json
{"operation": "gradient", "expression": "x^2*y + y^3", "variables": ["x", "y"], "parameters": {"point": {"x": "1", "y": "2"}}}
```

### 範例 2：方向導數

題目：f(x, y) = x e^y，求在點 (2, 0) 沿著 v = (1, 1) 方向的方向導數

```json
{"operation": "directional_derivative", "expression": "x*exp(y)", "variables": ["x", "y"], "parameters": {"vector": ["1", "1"], "point": {"x": "2", "y": "0"}}}
```

### 範例 3：三個變數

題目：f(x, y, z) = xyz，求在 (1, 2, 3) 沿著 (2, −1, 2) 的方向導數

```json
{"operation": "directional_derivative", "expression": "x*y*z", "variables": ["x", "y", "z"], "parameters": {"vector": ["2", "-1", "2"], "point": {"x": "1", "y": "2", "z": "3"}}}
```
