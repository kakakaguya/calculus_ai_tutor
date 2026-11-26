"""解析題目用的提示詞。內容主要來自 Skill 文件，這裡只負責組合。"""

import mathcore.engine as engine
from mathcore.schema import Operation
from mathcore.skills import get_skill, skill_for_operation

# 分流的判斷規則全部在 router Skill；這裡只附上可用的運算清單
_ROUTER = """{router}

---

## 可用的運算

{operations}"""

_FILL = """{parser}

---

{skill}

---

本題的運算已經決定為 {operation}。請依照上面的說明，把題目轉成以下欄位：
expression、variables、parameters（只填 {operation} 的參數）、ambiguities、missing_information。
不要計算答案；不確定的地方寫進 ambiguities；缺少必要資訊（例如定積分只有一個上下限）寫進 missing_information。"""

_RETRY = """計算引擎無法使用你剛才的輸出，錯誤訊息：
{error}

請只修正錯誤指出的地方，其他部分保持不變，重新輸出 JSON。"""


def _operation_line(operation: Operation) -> str:
    summary = (getattr(engine, operation.value).__doc__ or "").strip().splitlines()[0]
    return f"- {operation.value}：{summary}"


def operation_messages(question: str) -> list[dict[str, str]]:
    """第一階段（分流）的對話：router Skill ＋ 可用的運算。"""
    operations = "\n".join(_operation_line(op) for op in Operation)
    system = _ROUTER.format(router=get_skill("router").body.strip(), operations=operations)
    return [{"role": "system", "content": system}, {"role": "user", "content": question}]


def fill_messages(question: str, operation: Operation) -> list[dict[str, str]]:
    """第二階段（填欄位）的對話：math-parser Skill + 該運算的 Skill。"""
    system = _FILL.format(
        parser=get_skill("math-parser").body.strip(),
        skill=skill_for_operation(operation).body.strip(),
        operation=operation.value,
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": question}]


def retry_message(error: str) -> dict[str, str]:
    """把引擎的錯誤訊息回傳給模型，請它修正。"""
    return {"role": "user", "content": _RETRY.format(error=error)}
