"""Deterministic fake provider that runs inside the application when `LLM_PROVIDER=fake` (used for e2e, Task 4).

This is application code, unlike `FakeLLMProvider` in `tests/fakes.py` (which is only used for unit tests).
No network calls, no quota used. Behaviour:
- `generate` (rewrites the question): returns the last user message unchanged.
- `stream` (drafts the answer): takes the first citation code matching `N\\d+[a-z]?` in the context, then emits the sentence
  `Theo quy định [<mã>], đây là câu trả lời thử nghiệm.` ("According to the regulation [<code>], this is a test answer.") token by token.
- If the context contains `TRICH_DAN_BIA`, it also emits `Xem [N99] và Điều 999.` ("See [N99] and Article 999."), split into the tokens
  `[N` and `99]` to test the citation filter during streaming (section 6b).
- If the context contains `GIAN_DOAN`, every odd call for the same context emits "Phần trả lời dở dang " ("Partial answer ")
  and then raises a mid-stream error; even calls answer normally. Used to test rewriting with another model.
"""
from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator

from app.agent.prompts import FACTS_SYSTEM, ISSUES_SYSTEM
from app.llm.types import LLMResult, LLMTransientError, Message

# Marker string for testing fabricated citations
TRICH_DAN_BIA = "TRICH_DAN_BIA"

_MA_TRICH_DAN = re.compile(r"\bN\d+[a-z]?\b")
_TRA_LOI_MAU = "Theo quy định [{ma}], đây là câu trả lời thử nghiệm."
_TRA_LOI_KHONG_CAN_CU = "Không tìm thấy căn cứ trong ngữ cảnh."
# Tokens split between "[N" and "99]" to test the filter
_TOKENS_BIA = [" Xem ", "[N", "99]", " và Điều 999."]
# Marker string for testing a model cut off midway, then rewritten by another model
GIAN_DOAN = "GIAN_DOAN"
_TOKENS_DO_DANG = ["Phần ", "trả ", "lời ", "dở ", "dang "]


def _tach_token(text: str) -> list[str]:
    """Split the string into word tokens, keeping whitespace so the original string can be rebuilt exactly."""
    return re.findall(r"\S+\s*", text)


def _tin_nhan_user_cuoi(messages: list[Message]) -> str:
    for msg in reversed(messages):
        if msg.role == "user":
            return msg.text
    return ""


class DemoFakeProvider:
    """Deterministic fake provider satisfying `LLMProvider`."""

    name = "fake"

    def __init__(self) -> None:
        # Number of streams per context containing GIAN_DOAN (the instance is shared across the whole process)
        self._dem_gian_doan: dict[str, int] = {}

    async def generate(
        self,
        model: str,
        messages: list[Message],
        *,
        system: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> LLMResult:
        """Rewrite the question: return it unchanged. Analysis steps get a fixed facts / issues reply."""
        if system == FACTS_SYSTEM:
            return LLMResult(text="KHONG_CO", model=model)
        if system == ISSUES_SYSTEM:
            first = (_tin_nhan_user_cuoi(messages).splitlines() or [""])[0][:200]
            reply = {"van_de": [first], "thieu_du_kien": [], "truy_van_bo_sung": None}
            return LLMResult(text=json.dumps(reply, ensure_ascii=False), model=model)
        return LLMResult(text=_tin_nhan_user_cuoi(messages), model=model)

    async def stream(
        self,
        model: str,
        messages: list[Message],
        *,
        system: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        """Draft the answer: emit token by token, based on the first citation code in the context."""
        context = "\n".join([system or "", *(m.text for m in messages)])
        match = _MA_TRICH_DAN.search(context)
        if match is None:
            answer = _TRA_LOI_KHONG_CAN_CU
        else:
            answer = _TRA_LOI_MAU.format(ma=match.group(0))
        tokens = _tach_token(answer)
        if GIAN_DOAN in context:
            # Odd call with the same context: emit a few words, then cut off; even call: write normally
            lan = self._dem_gian_doan.get(context, 0) + 1
            self._dem_gian_doan[context] = lan
            if lan % 2 == 1:
                for token in _TOKENS_DO_DANG:
                    yield token
                raise LLMTransientError("gia_lap_gian_doan")
        for token in tokens:
            yield token
        if TRICH_DAN_BIA in context:
            for token in _TOKENS_BIA:
                yield token
