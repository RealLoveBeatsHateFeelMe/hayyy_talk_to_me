import os
import json
from typing import Dict, Any, List, Optional

from openai import OpenAI

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is not set. Please set it in your environment."
            )
        _client = OpenAI(api_key=api_key)
    return _client


def _fallback_scores(engine_input: Dict[str, Any]) -> Dict[str, Any]:
    """
    LLM 挂掉时的兜底：随便选一个已知实体，或者生成一个模糊对象，
    分数 = 5 / 5，态度 = neutral。
    """
    raw_text = engine_input.get("raw_text", "")
    known_entities: List[Dict[str, Any]] = engine_input.get("known_entities") or []

    matched_entity_id = known_entities[0]["entity_id"] if known_entities else None

    return {
        "subject": {
            "canonical_name": "某个东西",
            "surface_form": raw_text[:20] or "未命名对象",
            "suggested_type": "other",
            "matched_entity_id": matched_entity_id,
        },
        "scores": {
            "recommend": 5.0,
            "not_recommend": 5.0,
        },
        "attitude": "neutral",
        "comment_summary": "fallback scores",
    }


def score_text(engine_input: Dict[str, Any]) -> Dict[str, Any]:
    """
    输入:
      {
        "raw_text": str,
        "known_entities": [
          {
            "entity_id": int,
            "display_name": str,
            "type_key": str,
            "aliases": [str, ...]
          }, ...
        ]
      }

    输出:
      {
        "subject": {
          "canonical_name": str,
          "surface_form": str,
          "suggested_type": str,       # "course" / "person" / "place" / ...
          "matched_entity_id": int|null
        },
        "scores": {
          "recommend": float,          # 0-10，高 = 更想安利
          "not_recommend": float       # 0-10，高 = 更想劝退
        },
        "attitude": "positive"|"negative"|"mixed"|"neutral",
        "comment_summary": str
      }
    """
    raw_text = engine_input.get("raw_text", "")
    known_entities: List[Dict[str, Any]] = engine_input.get("known_entities") or []

    if not raw_text:
        raise ValueError("raw_text is required for scoring")

    system_prompt = """
你是 hayyy 的“通用评价引擎”。

任务：把一段用户的碎碎念，转换成：
- 说的是谁 / 什么东西
- 对它的推荐程度（我想安利给别人吗？）
- 对它的不推荐程度（我想劝别人别来吗？）

定义：
- recommend：推荐程度，0-10，越高 = 越想安利给别人试试。
- not_recommend：不推荐程度，0-10，越高 = 越想劝退别人不要来踩坑。

注意：
- 两个分数不是简单 10 - x，可以同时都高（又爱又恨，也想安利也想劝退）。
- 也可以同时很低（其实没什么感觉，不太在乎）。

你还会拿到 known_entities：系统里已经存在的一些对象。
你需要：
1. 判断用户主要在说谁（primary subject）；
2. 看看能不能匹配到 known_entities 里的某个对象，如果非常明显就是其中一个，
   就用 matched_entity_id 指向那个对象；
3. 如果都不合适，就 matched_entity_id = null，并给出一个 canonical_name，
   用来创建新的 entity。

attitude 的含义：
- positive：整体偏夸 / 正向；
- negative：整体偏吐槽 / 负面；
- mixed：正反都很强烈（又爱又恨）；
- neutral：信息不足 / 非评价类陈述。

返回时必须只输出一个 JSON 对象，不要加任何解释、注释或反引号。
"""

    payload = {
        "raw_text": raw_text,
        "known_entities": known_entities,
    }

    output_format_hint = {
        "subject": {
            "canonical_name": "string",
            "surface_form": "string",
            "suggested_type": "string (e.g. course / person / place / dorm / restaurant / other)",
            "matched_entity_id": "integer or null (must be one of known_entities.entity_id if not null)",
        },
        "scores": {
            "recommend": "float between 0 and 10",
            "not_recommend": "float between 0 and 10",
        },
        "attitude": '"positive" | "negative" | "mixed" | "neutral"',
        "comment_summary": "short summary (any language)",
    }

    messages = [
        {"role": "system", "content": system_prompt.strip()},
        {
            "role": "user",
            "content": (
                "下面是输入数据，请根据说明输出一个 JSON 对象。\n\n"
                "【必须遵守】只输出 JSON，不要解释，不要加反引号。\n\n"
                "期望字段结构示例（不是让你照抄内容，只是格式）：\n"
                f"{json.dumps(output_format_hint, ensure_ascii=False, indent=2)}\n\n"
                "输入数据（JSON）如下：\n"
                f"{json.dumps(payload, ensure_ascii=False)}"
            ),
        },
    ]

    try:
        client = _get_client()
        resp = client.chat.completions.create(
            model="gpt-4.1-mini",
            messages=messages,
            temperature=0.1,
        )
        content = resp.choices[0].message.content.strip()

        if content.startswith("```"):
            content = content.strip("`")
            if content.lower().startswith("json"):
                content = content[4:].strip()

        data = json.loads(content)
    except Exception as e:
        print("score_text error, fallback used:", e)
        return _fallback_scores(engine_input)

    subject = data.get("subject") or {}
    scores = data.get("scores") or {}
    attitude = data.get("attitude", "neutral")
    comment_summary = data.get("comment_summary") or ""

    # clamp scores to [0, 10]
    def _clamp(v, default=5.0):
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = default
        return max(0.0, min(10.0, v))

    rec = _clamp(scores.get("recommend", 5.0))
    not_rec = _clamp(scores.get("not_recommend", 5.0))

    if attitude not in ("positive", "negative", "mixed", "neutral"):
        attitude = "neutral"

    # sanitize subject fields
    canonical_name = subject.get("canonical_name") or ""
    surface_form = subject.get("surface_form") or canonical_name or raw_text[:20] or "未命名对象"
    suggested_type = subject.get("suggested_type") or "other"

    matched_entity_id = subject.get("matched_entity_id")
    if isinstance(matched_entity_id, str) and matched_entity_id.isdigit():
        matched_entity_id = int(matched_entity_id)
    if not isinstance(matched_entity_id, int):
        matched_entity_id = None

    return {
        "subject": {
            "canonical_name": canonical_name or surface_form,
            "surface_form": surface_form,
            "suggested_type": suggested_type,
            "matched_entity_id": matched_entity_id,
        },
        "scores": {
            "recommend": round(rec, 2),
            "not_recommend": round(not_rec, 2),
        },
        "attitude": attitude,
        "comment_summary": comment_summary,
    }
