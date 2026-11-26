---
name: differentiation
description: >
  微分：求導數、高階導數、偏導數、含未知函數 y(x) 的導數。
  題目出現「導數、微分、導函數、f'(x)、dy/dx、d/dx、切線斜率、變化率、偏導數」時使用。
  題目是含 x 和 y 的方程式（隱函數）時改用 implicit-differentiation。
operations: [differentiate]
topic: calculus
difficulty: basic_to_advanced
version: "1.0"
---

# Differentiation：微分

## 目的

求函數的導數。引擎會用 SymPy 算出結果、自動化簡、產生逐步的微分規則（steps），
並用數值微分獨立驗證。你負責把題目轉成正確的參數，以及之後讀懂引擎回傳的結果。

## 適用題型

- 基本微分：多項式、根式、指數、對數、三角、反三角函數
- 乘積法則、商法則、連鎖律（合成函數）、對數微分法（例如 xˣ）
- 高階導數：f''(x)、f'''(x)、n 階導數（最多 10 階）
- 偏導數：多變數函數對其中一個變數微分
- 含未知函數的式子：例如對 y(x)² 微分（y 要在 `functions` 宣告）
- 上下限含 x 的積分（微積分基本定理）：F(x) = ∫₀^{x²} f(t) dt 求 F'(x)，積分寫成 `integral(f(t), t, 0, x^2)`，
  可以和其他項相加，例如 `integral(sin(t), t, 1, x^3) + x^2`；不要自己先把積分算掉或拆掉

## 不適用

- 隱函數方程式「由 x² + y² = 1 求 dy/dx」（題目是含 x 和 y 的方程式）：用 implicit-differentiation
- 切線方程式、極值、單調性：需要多個步驟（先微分，再代入或解方程式），屬於複合題
- 求積分、極限：請用 integration、limit

## 計算流程

1. 找出要微分的函數，只取等號右邊（`f(x) = x³` → `x^3`）
2. 確認微分變數（多變數時一定要指定）
3. 確認階數（「二階導數」、f''(x) → `order: 2`）
4. 有未知函數（y(x)、f(x) 是未知的）時，把名稱放進 `functions`
5. 呼叫 differentiate

## 參數（differentiate）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 要微分的函數，例如 "x^3*sin(x)"，不含 "f(x) =" 和 "d/dx" |
| `variable` | string | 否 | 微分變數，例如 "x"；只有一個變數時可省略，多變數時必填 |
| `order` | integer | 否 | 微分階數，1 到 10，預設 1 |
| `functions` | array | 否 | 未知函數的名稱，例如 ["y"]，讓 y(x) 被當成函數而不是乘法；只放題目中「未知的」函數，不要放變數（例如 x） |

## 使用的數學規則

引擎產生的 steps 會標示用到的規則（rule 欄位）：

| rule | 規則 |
|---|---|
| power_rule | 冪次法則 (xⁿ)' = n·xⁿ⁻¹ |
| constant_multiple / sum_rule | 常數倍、加法法則 |
| product_rule | 乘積法則 (uv)' = u'v + uv' |
| quotient_rule | 商法則 (u/v)' = (u'v − uv')/v² |
| chain_rule | 連鎖律，parts 中有 outer（外層）與 inner（內層） |
| exponential / exponential_base | (eˣ)' = eˣ、(aˣ)' = aˣ·ln a |
| log_rule / trig / inverse_trig | 對數、三角、反三角函數的導數公式 |
| logarithmic_differentiation | 對數微分法（底數和指數都含 x） |
| implicit_function | 未知函數 y(x) 的導數記為 y' |
| fundamental_theorem_part1 | 微積分基本定理：d/dx ∫ₐ^{g(x)} f(t) dt = f(g(x))·g'(x) |
| nth_derivative | 高階導數的每一階 |

## 輸出解讀

- `result`：化簡後的導數；`details.unsimplified` 是化簡前的形式（說明過程時可用）
- `steps`：逐步的規則樹，解題說明請依照它，不要自己另外推導
- `verification.status`：verified 代表符號與數值檢查都通過

## 常見錯誤

- 把 `f(x) =` 或 `dy/dx` 放進 expression：引擎會拒絕，只放函數本身
- 二階導數忘了填 `order`，結果只算了一階
- `sin x^2` 沒加括號：要寫成 `sin(x^2)` 或 `sin(x)^2`
- 多變數函數沒指定 `variable`：引擎會回報 missing_variable
- 未知函數沒宣告：`y(x)` 會被當成 y 乘以 x

## 範例

### 範例 1：乘積加連鎖律

題目：求 f(x) = sin(x²) ln(x+1) 的導數

```json
{"operation": "differentiate", "expression": "sin(x^2)*ln(x+1)", "variables": ["x"]}
```

### 範例 2：二階導數

題目：求 f(x) = e^(x²) sin x 的二階導數

```json
{"operation": "differentiate", "expression": "exp(x^2)*sin(x)", "variables": ["x"], "parameters": {"order": 2}}
```

### 範例 3：偏導數

題目：f(x, y) = x²y + y³，求 ∂f/∂y

`variables` 的第一個就是微分變數，所以 y 放在前面：

```json
{"operation": "differentiate", "expression": "x^2*y + y^3", "variables": ["y", "x"]}
```

### 範例 4：含未知函數

題目：y 是 x 的函數，求 d/dx (x² + y²)

```json
{"operation": "differentiate", "expression": "x^2 + y(x)^2", "variables": ["x"], "parameters": {"functions": ["y"]}}
```

### 範例 5：上下限含 x 的積分（微積分基本定理）

題目：G(x) = ∫₁^{x³} sin(t²) dt + x cos x，求 G'(x)

```json
{"operation": "differentiate", "expression": "integral(sin(t^2), t, 1, x^3) + x*cos(x)", "variables": ["x"]}
```
