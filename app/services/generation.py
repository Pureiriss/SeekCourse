from __future__ import annotations

import json
import re
from collections.abc import Sequence

import httpx
from openai import APIConnectionError, APIError, APITimeoutError, OpenAI

from ..core.config import get_settings
from ..core.errors import AppError
from .types import GeneratedAnswer, RetrievedChunk

MAX_ANSWER_CHARS = 4000
_CITATION_PATTERN = re.compile(r"\[(\d+)\]")


def _format_context(sources: Sequence[RetrievedChunk]) -> str:
    blocks: list[str] = []
    for index, source in enumerate(sources, start=1):
        source_kind = "公共课件" if source.visibility == "public" else "个人笔记"
        page_label = (
            f"第 {source.page_number} 页" if source.page_number is not None else "全文"
        )
        blocks.append(
            f"[{index}] 《{source.title}》（{source_kind}，{page_label}）\n{source.text}"
        )
    return "\n\n".join(blocks)


def _parse_model_payload(raw_text: str, source_count: int) -> tuple[str, list[int]]:
    try:
        payload = json.loads(raw_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise AppError(502, "LLM_BAD_RESPONSE", "模型返回内容不是有效 JSON。") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("answer"), str):
        raise AppError(502, "LLM_BAD_RESPONSE", "模型返回缺少有效的 answer 字段。")

    answer = payload["answer"].strip()
    if not 1 <= len(answer) <= MAX_ANSWER_CHARS:
        raise AppError(502, "LLM_BAD_RESPONSE", "模型回答长度超出允许范围。")

    numbers = [int(match) for match in _CITATION_PATTERN.findall(answer)]
    if not numbers:
        raise AppError(502, "LLM_BAD_RESPONSE", "模型回答缺少有效资料引用。")
    if any(num < 1 or num > source_count for num in numbers):
        raise AppError(502, "LLM_BAD_RESPONSE", "模型回答包含越界引用编号。")

    return answer, sorted(set(numbers))


def generate_answer(
    question: str, sources: Sequence[RetrievedChunk]
) -> GeneratedAnswer:
    if not sources:
        raise ValueError("generate_answer requires at least one source chunk")

    settings = get_settings()
    if not settings.deepseek_api_key:
        raise AppError(503, "LLM_UNAVAILABLE", "问答生成服务未配置。")

    system_prompt = (
        "你是 SeekCourse 课程学习助教。请仅依据提供的课程课件与学生个人笔记片段回答问题，"
        "并在正文中用 [1]、[2] 等方括号编号标注引用来源。"
        '输出必须是一个合法 JSON 对象，格式为 {"answer": "..."}，不要输出额外字段或 Markdown 代码块。'
    )
    user_prompt = (
        f"参考资料：\n{_format_context(sources)}\n\n"
        f"学生问题：{question}"
    )

    try:
        client = OpenAI(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            timeout=httpx.Timeout(30.0, connect=5.0),
            max_retries=0,
        )
        completion = client.chat.completions.create(
            model=settings.deepseek_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
        )
    except APITimeoutError as exc:
        raise AppError(504, "LLM_TIMEOUT", "问答生成超时，请稍后重试。") from exc
    except (APIConnectionError, APIError, httpx.TimeoutException) as exc:
        raise AppError(503, "LLM_UNAVAILABLE", "问答生成服务暂不可用。") from exc
    except Exception as exc:
        raise AppError(503, "LLM_UNAVAILABLE", "问答生成服务调用失败。") from exc

    choices = getattr(completion, "choices", None) or []
    if not choices or getattr(choices[0].message, "content", None) is None:
        raise AppError(502, "LLM_BAD_RESPONSE", "模型未返回有效文本内容。")

    raw_content = choices[0].message.content
    answer, cited_numbers = _parse_model_payload(raw_content, len(sources))
    used_model = getattr(completion, "model", None) or settings.deepseek_model
    return GeneratedAnswer(
        answer=answer,
        model=str(used_model),
        cited_numbers=cited_numbers,
    )
