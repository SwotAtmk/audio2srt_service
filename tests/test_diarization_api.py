"""多人说话人分离转写（type=2）接口测试。"""

from __future__ import annotations

import io

import pytest

from tests.conftest import wait_for_status


def _upload(client, filename="demo.mp3", content=b"fake-audio-bytes", **form):
    return client.post(
        "/api/v1/transcriptions",
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
        data=form,
    )


@pytest.mark.parametrize("form", [{}, {"type": "1"}])
def test_standard_type_does_not_call_diarization(client, fake_pipeline, monkeypatch, form):
    from app.services import diarization

    def fail_diarize(audio_path, manager, **kwargs):
        raise AssertionError("type=1 不应调用说话人分离")

    monkeypatch.setattr(diarization, "diarize", fail_diarize)

    response = _upload(client, **form)
    assert response.status_code == 202, response.text
    task = response.json()
    assert task["type"] == 1

    finished = wait_for_status(client, task["task_id"])
    assert finished["status"] == "completed"
    assert finished["type"] == 1

    download = client.get(finished["download_url"])
    assert download.status_code == 200
    assert "[SPEAKER_" not in download.text


def test_type_2_assigns_speakers(client, fake_pipeline, monkeypatch):
    from app.services import diarization

    def fake_diarize(audio_path, manager, **kwargs):
        return [
            {"start": 0.0, "end": 1.4, "speaker": "SPEAKER_00"},
            {"start": 1.4, "end": 4.0, "speaker": "SPEAKER_01"},
        ]

    monkeypatch.setattr(diarization, "diarize", fake_diarize)

    response = _upload(client, type="2")
    assert response.status_code == 202, response.text
    task = response.json()
    assert task["type"] == 2

    finished = wait_for_status(client, task["task_id"])
    assert finished["status"] == "completed"
    assert finished["type"] == 2
    assert finished["download_url"] == f"/api/v1/transcriptions/{task['task_id']}/srt"

    download = client.get(finished["download_url"])
    assert download.status_code == 200
    assert "[SPEAKER_00] 第一句字幕" in download.text
    assert "[SPEAKER_01] 第二句字幕" in download.text
    assert "00:00:00,000 --> 00:00:01,500" in download.text


@pytest.mark.parametrize("value", ["0", "3", "abc"])
def test_invalid_type_returns_422(client, fake_pipeline, value):
    response = _upload(client, type=value)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_type_2_diarization_failure_recorded(client, fake_pipeline, monkeypatch):
    from app.core.errors import ApiError, ErrorCode
    from app.services import diarization

    def boom(audio_path, manager, **kwargs):
        raise ApiError(ErrorCode.DIARIZATION_FAILED, "模拟说话人分离失败")

    monkeypatch.setattr(diarization, "diarize", boom)

    response = _upload(client, filename="broken.wav", type="2")
    assert response.status_code == 202, response.text
    task_id = response.json()["task_id"]

    finished = wait_for_status(client, task_id)
    assert finished["status"] == "failed"
    assert finished["error"]["code"] == "DIARIZATION_FAILED"
    assert finished["download_url"] is None

    download = client.get(f"/api/v1/transcriptions/{task_id}/srt")
    assert download.status_code == 409
    assert download.json()["error"]["code"] == "TASK_NOT_COMPLETED"
