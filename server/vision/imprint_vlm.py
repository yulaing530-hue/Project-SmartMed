from __future__ import annotations

import json
import os
from typing import Any


def _get_api_key() -> str:
    return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()


def is_vlm_enabled() -> bool:
    if os.environ.get("SMARTMED_ENABLE_VLM", "1").strip() == "0":
        return False
    return bool(_get_api_key())


def verify_imprints_with_vlm(
    pill_crops: list[tuple[int, bytes]],
    candidates: list[dict[str, Any]],
    model: str = "gemini-2.5-flash",
) -> dict[int, dict[str, Any]]:
    """Optional VLM imprint reader for cropped pills only (zero PII / zero prescription image).

    Returns {pill_index: {"readable": bool, "imprint": str|None, "matched_candidate": str|None, "confidence": float}}.
    Always returns {} cleanly on disabled state, network error, or invalid JSON.
    """
    if not pill_crops or not candidates or not is_vlm_enabled():
        return {}

    api_key = _get_api_key()
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        cand_lines = []
        valid_names = set()
        for c in candidates:
            name = c.get("name", "")
            if not name:
                continue
            valid_names.add(name)
            imp = c.get("imprint") or "未知"
            cand_lines.append(f"- {name} | {c.get('color_zh','')} {c.get('shape_zh','')} | 刻字: {imp}")

        prompt = (
            "你是藥丸刻字核對助手。請只根據提供的單顆藥丸放大裁切圖判讀表面刻字。\n"
            "嚴格規則：\n"
            "1. 如果藥丸反面空白、反光過強或字跡模糊，必須輸出 readable=false, imprint=null, matched_candidate=null，嚴禁猜測。\n"
            "2. 只有當你清楚看到刻字且能明確對應候選清單中的唯一藥品時，才填入 matched_candidate（必須完全等於清單中的藥品名稱）。\n"
            "3. 輸出格式必須為 JSON 陣列，每項包含：index(整數), readable(布林), imprint(字串或null), matched_candidate(字串或null), confidence(0到1浮點數)。\n\n"
            "候選藥品清單：\n" + "\n".join(cand_lines)
        )

        contents: list[Any] = [prompt]
        for pidx, jpeg_bytes in pill_crops:
            contents.append(f"藥丸 #{pidx}：")
            contents.append(types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"))

        resp = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
        parsed = json.loads((resp.text or "").strip() or "[]")
        if not isinstance(parsed, list):
            return {}

        out: dict[int, dict[str, Any]] = {}
        for item in parsed:
            if not isinstance(item, dict):
                continue
            try:
                pidx = int(item.get("index"))
            except Exception:
                continue
            readable = item.get("readable") is True
            conf = float(item.get("confidence") or 0.0)
            imp = item.get("imprint")
            matched = item.get("matched_candidate")
            if not readable or conf < 0.65:
                matched = None
                if not readable:
                    imp = None
            elif matched not in valid_names:
                matched = None
            out[pidx] = {
                "readable": readable,
                "imprint": str(imp).strip() if imp else None,
                "matched_candidate": matched,
                "confidence": round(conf, 3),
            }
        return out
    except Exception:
        return {}
