"""解題步驟產生器：說明每一步用了什麼規則、得到什麼中間結果。

步驟中的每個結果都由 SymPy 計算；LLM 之後只負責把這些步驟寫成學生看得懂的說明，
不需要（也不應該）自己推導中間式子。
"""

from mathcore.steps.derivative import derivative_steps
from mathcore.steps.integral import build_integral_steps, integral_steps

__all__ = ["build_integral_steps", "derivative_steps", "integral_steps"]
