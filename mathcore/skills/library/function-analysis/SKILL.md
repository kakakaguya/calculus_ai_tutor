---
name: function-analysis
description: >
  複合題的解題規劃：極值、最大最小值、切線、反曲點、凹凸性、面積、線性近似等需要多個運算的題目。
  題目要求不只一種運算，或出現「極值、最大值、最小值、切線方程式、反曲點、面積、單調、遞增、遞減、近似」時使用。
operations: []
topic: calculus
difficulty: intermediate
version: "1.0"
---

# FunctionAnalysis：複合題的解題規劃

## 目的

很多題目需要好幾個運算接在一起，例如求極值要先微分、再解 f'(x) = 0、再判斷。
你負責決定「下一步做什麼」，每一步交給計算引擎；**所有數字和式子都由引擎算出**，
你不要自己計算，因為就算算對了，學生和系統也無法確認你的心算是否正確。

## 引用前面的結果

不要自己抄寫前面步驟的結果，用參照代替，系統會代入精確的式子：

- `$1`：第 1 步的結果，例如 `$1 = 0`、`$1^2 + 1`
- `$2[1]`：第 2 步（解方程式）的第 1 個解；`$2[2]` 是第 2 個解
- 代入：`{"operation": "substitute", "expression": "$3", "parameters": {"substitutions": {"x": "$2[1]"}}}`

解方程式的結果是一組解，一定要用 `$k[i]` 指定第幾個。

## 常見題型的步驟

| 題型 | 步驟 |
|---|---|
| 局部極值 | 1. differentiate f → 2. solve `$1 = 0` → 3. differentiate f（order 2）→ 4. 每個臨界點代入二階導數判斷 → 5. 每個極值點代入 f 求極值 |
| 閉區間最大最小值 | 1. differentiate → 2. solve `$1 = 0`（conditions 限制在區間內）→ 3. 把每個臨界點和兩個端點代入 f → 4. 比較大小 |
| 切線方程式（在 x = a） | 1. differentiate → 2. 代入 a 得斜率 → 3. 代入 a 求 f(a) → 4. simplify `$2*(x - a) + $3` 得到切線 |
| 隱函數曲線的切線（在點 (a, b)） | 1. implicit_differentiate（parameters.point 填 {"x": "a", "y": "b"}）得斜率 → 2. simplify `b + $1*(x - a)` 得到切線 y = … |
| 指定斜率的切點 | 1. differentiate → 2. solve `$1 = 斜率` → 3. 每個解代入 f 求 y 座標 |
| 反曲點 | 1. differentiate（order 2）→ 2. solve `$1 = 0` → 3. 確認二階導數在該點兩側變號 |
| 兩曲線圍成的面積 | 1. solve `f = g` 求交點 → 2. integrate（上方函數 − 下方函數，上下限為交點）|
| 線性近似 L(x) | 1. differentiate → 2. 代入 a 得斜率 → 3. 代入 a 求 f(a) → 4. simplify `$3 + $2*(x - a)` → 5. 用 substitute 代入要估計的點 |
| 梯度、方向導數 | 不是複合題：gradient、directional_derivative 一步就能算完（方向導數會同時算出梯度）|
| 最大變化率（方向與大小） | 1. gradient（填 point）→ 2. evaluate `sqrt($1[1]^2 + $1[2]^2)` 得到最大變化率，方向就是梯度 |
| f'(a)、f''(a) 的值 | 1. differentiate（需要時填 order）→ 2. substitute x = a |

切線、法線、線性近似的答案是「y = 式子」：simplify 的 expression 只放等號右邊的式子（不能放等式），
final_values 填這個式子，answer_text 寫成「切線為 y = $k」。

判斷大小、正負時，如果結果不是明顯的數字，可以用 evaluate 算出近似值再比較。

## 完成

所有需要的結果都算出來之後，回覆 finish：

- `answer_text`：用中文寫出結論，說明每個數字是哪一步算出來的
- `final_values`：題目要求的最終數值或式子，每個一項；座標、向量（梯度）請拆成各個分量分別列出；
  每一項都必須是前面某一步算出的結果，不要寫任何引擎沒算過的數字

## 常見錯誤

- 自己心算代入的結果：請用 substitute 或 evaluate
- 求極值只解了 f'(x) = 0 就結束：還要判斷是極大或極小，並代入 f 求值
- 閉區間最大最小值忘了端點
- 面積題沒有先確認哪個函數在上面：可以在區間內代一個點用 evaluate 比較
