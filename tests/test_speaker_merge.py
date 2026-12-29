"""说话人时间重叠合并单元测试。"""

from __future__ import annotations

from app.services.speaker_merge import assign_speakers


def test_assign_speakers_by_max_overlap():
    segments = [
        {"start": 0.0, "end": 2.0, "text": "你好"},
        {"start": 2.0, "end": 4.0, "text": "我这边准备好了"},
    ]
    turns = [
        {"start": 0.0, "end": 1.8, "speaker": "SPEAKER_00"},
        {"start": 1.8, "end": 4.0, "speaker": "SPEAKER_01"},
    ]
    result = assign_speakers(segments, turns)
    assert result == [
        {"start": 0.0, "end": 2.0, "text": "[SPEAKER_00] 你好"},
        {"start": 2.0, "end": 4.0, "text": "[SPEAKER_01] 我这边准备好了"},
    ]


def test_segment_spanning_multiple_turns_uses_longest_overlap():
    segments = [{"start": 0.0, "end": 10.0, "text": "混合段落"}]
    turns = [
        {"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"},
        {"start": 2.0, "end": 9.0, "speaker": "SPEAKER_01"},
        {"start": 9.0, "end": 10.0, "speaker": "SPEAKER_02"},
    ]
    result = assign_speakers(segments, turns)
    assert result[0]["text"] == "[SPEAKER_01] 混合段落"


def test_no_overlap_or_empty_turns_uses_unknown():
    segments = [{"start": 5.0, "end": 6.0, "text": "静音段"}]
    turns = [{"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"}]
    assert assign_speakers(segments, turns)[0]["text"] == "[UNKNOWN] 静音段"
    assert assign_speakers(segments, [])[0]["text"] == "[UNKNOWN] 静音段"


def test_tie_keeps_earlier_turn_and_preserves_times():
    segments = [{"start": 1.0, "end": 3.0, "text": "并列"}]
    turns = [
        {"start": 2.0, "end": 3.0, "speaker": "SPEAKER_01"},
        {"start": 1.0, "end": 2.0, "speaker": "SPEAKER_00"},
    ]
    result = assign_speakers(segments, turns)
    assert result[0]["start"] == 1.0
    assert result[0]["end"] == 3.0
    assert result[0]["text"] == "[SPEAKER_00] 并列"
