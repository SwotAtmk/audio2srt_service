"""按时间重叠把 Whisper 字幕段归属到说话人。"""

from __future__ import annotations

from typing import Any

UNKNOWN_SPEAKER = "UNKNOWN"


def assign_speakers(
    segments: list[dict[str, Any]], turns: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """为每个字幕段选择重叠时长最长的说话人，并加上 ``[SPEAKER_xx]`` 前缀。

    - 并列时保留时间更早的 turn（先按 start/end 排序）
    - 没有任何重叠（含 turns 为空）时标注 ``UNKNOWN``
    - 保留原 start/end 与输入顺序
    """
    ordered_turns = sorted(
        turns, key=lambda item: (float(item["start"]), float(item["end"]))
    )

    merged: list[dict[str, Any]] = []
    for seg in segments:
        start = float(seg["start"])
        end = float(seg["end"])
        text = str(seg["text"]).strip()

        speaker = UNKNOWN_SPEAKER
        best_overlap = 0.0
        for turn in ordered_turns:
            turn_start = float(turn["start"])
            turn_end = float(turn["end"])
            overlap = min(end, turn_end) - max(start, turn_start)
            if overlap > best_overlap:
                best_overlap = overlap
                speaker = str(turn.get("speaker") or UNKNOWN_SPEAKER)

        merged.append(
            {
                "start": seg["start"],
                "end": seg["end"],
                "text": f"[{speaker}] {text}",
            }
        )
    return merged
