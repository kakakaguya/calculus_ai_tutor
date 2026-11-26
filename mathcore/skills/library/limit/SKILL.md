---
name: limit
description: >
  極限：雙側極限、左右極限、趨近無窮大的極限、不定型（0/0、∞/∞）、判斷極限不存在。
  題目出現「極限、lim、趨近、x→、左極限、右極限、水平漸近線、連續性」時使用。
operations: [limit]
topic: calculus
difficulty: basic_to_advanced
version: "1.0"
---

# Limit：極限

## 目的

求函數在某點或無窮遠處的極限。引擎會判斷極限是否存在：
左右極限不相等或函數振盪時，會回報 limit_does_not_exist，並附上左右極限。
驗證方式是代入越來越接近趨近點的數值，觀察函數值的趨勢。

## 適用題型

- 直接代入即可的極限
- 不定型：0/0、∞/∞、0·∞、∞ − ∞、1^∞
- 左極限、右極限
- x → ±∞ 的極限（水平漸近線）
- 判斷極限不存在（左右不同、振盪如 sin(1/x)）

## 不適用

- 數列極限 lim n→∞ aₙ：可以把 n 當成連續變數計算，但要注意題意
- 需要用極限定義（ε-δ）證明的題目：引擎只算值，不做證明
- 連續性判斷是複合題：要比較極限值與函數值

## 計算流程

1. 找出函數
2. 確認極限變數與趨近值（`x → 0` → `point: "0"`；`x → ∞` → `point: "oo"`）
3. 確認方向：`x → 0⁺`、從右邊 → `"+"`；`x → 0⁻`、從左邊 → `"-"`；沒說就是雙側（不填）
4. 呼叫 limit

## 參數（limit）

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `expression` | string | 是 | 函數，例如 "sin(x)/x"，不含 lim |
| `variable` | string | 否 | 極限變數；只有一個變數時可省略 |
| `point` | string | 否 | 趨近值，例如 "0"、"pi/2"、"oo"、"-oo"，預設 "0" |
| `direction` | string | 否 | "+"（右極限）、"-"（左極限），不填為雙側極限 |
| `functions` | array | 否 | 未知函數的名稱；只放題目中「未知的」函數，不要放變數（例如 x） |

## 輸出解讀

- 成功且結果為 `oo`／`-oo`：函數發散到無窮大，嚴格來說極限不存在，習慣記作 ±∞（warnings 會提醒）
- 失敗且 `error_type` 為 limit_does_not_exist：**這是正確答案「極限不存在」**，不是計算失敗。
  `details.left` 與 `details.right` 是左右極限，可以用來說明原因；振盪時會有 `details.bounds`
- `verification` 最多是 partially_verified：數值趨勢支持答案，但數值檢查不是證明

## 常見錯誤

- 單側極限忘了填 `direction`，結果算成雙側極限（例如 1/x 在 0：雙側不存在，右極限是 ∞）
- 把 `x → ∞` 寫成 `point: "inf"`：可以讀，但建議寫 `"oo"`
- 把「lim」或「x→0」放進 expression

## 範例

### 範例 1：0/0 型

題目：求 lim_{x→0} sin x / x

```json
{"operation": "limit", "expression": "sin(x)/x", "variables": ["x"], "parameters": {"point": "0"}}
```

### 範例 2：趨近無窮大

題目：求 lim_{x→∞} (1 + 1/x)^x

```json
{"operation": "limit", "expression": "(1 + 1/x)^x", "variables": ["x"], "parameters": {"point": "oo"}}
```

### 範例 3：右極限

題目：求 lim_{x→0⁺} ln x

```json
{"operation": "limit", "expression": "ln(x)", "variables": ["x"], "parameters": {"point": "0", "direction": "+"}}
```
