"""说话人分离服务：pyannote.audio + ModelScope 模型自动下载。

模型 ``pyannote/speaker-diarization-community-1`` 在 ModelScope 上是自包含的
（segmentation / embedding / PLDA），首次使用自动下载到本地目录后可离线加载。
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.errors import ApiError, ErrorCode

logger = logging.getLogger("audio2srt.diarization")

MODELSCOPE_MODEL_ID = "pyannote/speaker-diarization-community-1"
MODELSCOPE_MODEL_URL = (
    "https://www.modelscope.cn/models/pyannote/speaker-diarization-community-1"
)
REQUIRED_FILES = (
    "config.yaml",
    "segmentation/pytorch_model.bin",
    "embedding/pytorch_model.bin",
    "plda/plda.npz",
    "plda/xvec_transform.npz",
)


class DiarizationManager:
    """说话人分离模型管理：自动下载 + 进程内单例 + 推理锁。"""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._model_dir = settings.diarization_model_dir
        self._pipeline: Any | None = None
        self._lock = threading.RLock()
        self._inference_lock = threading.Lock()

    @property
    def model_dir(self) -> Path:
        return self._model_dir

    @property
    def inference_lock(self) -> threading.Lock:
        return self._inference_lock

    def is_downloaded(self) -> bool:
        return not self._missing_files()

    def _missing_files(self) -> list[str]:
        missing: list[str] = []
        for relative in REQUIRED_FILES:
            path = self._model_dir / relative
            if not path.is_file() or path.stat().st_size <= 0:
                missing.append(relative)
        return missing

    def ensure_downloaded(self) -> Path:
        """确保模型文件齐全，缺失时从 ModelScope 自动下载。"""
        if self.is_downloaded():
            return self._model_dir

        with self._lock:
            if self.is_downloaded():
                return self._model_dir

            try:
                from modelscope.hub.snapshot_download import snapshot_download
            except Exception as exc:
                raise ApiError(
                    ErrorCode.DIARIZATION_MODEL_LOAD_FAILED,
                    "无法导入 modelscope，请先执行 pip install -r requirements.txt",
                    details={"error": str(exc)},
                ) from exc

            try:
                self._model_dir.mkdir(parents=True, exist_ok=True)
                snapshot_download(MODELSCOPE_MODEL_ID, local_dir=str(self._model_dir))
            except Exception as exc:
                raise ApiError(
                    ErrorCode.DIARIZATION_MODEL_DOWNLOAD_FAILED,
                    f"说话人分离模型下载失败: {exc}",
                    details={
                        "model_id": MODELSCOPE_MODEL_ID,
                        "url": MODELSCOPE_MODEL_URL,
                        "local_dir": str(self._model_dir),
                        "error": str(exc),
                    },
                ) from exc

            missing = self._missing_files()
            if missing:
                raise ApiError(
                    ErrorCode.DIARIZATION_MODEL_DOWNLOAD_FAILED,
                    "说话人分离模型下载不完整，缺少必要文件",
                    details={
                        "model_id": MODELSCOPE_MODEL_ID,
                        "url": MODELSCOPE_MODEL_URL,
                        "local_dir": str(self._model_dir),
                        "missing_files": missing,
                    },
                )

            logger.info(
                "说话人分离模型已下载: %s -> %s", MODELSCOPE_MODEL_ID, self._model_dir
            )
            return self._model_dir

    def get_pipeline(self) -> Any:
        """返回常驻内存的 pyannote Pipeline 实例，必要时先下载并加载。"""
        model_dir = self.ensure_downloaded()
        if self._pipeline is not None:
            return self._pipeline

        with self._lock:
            if self._pipeline is not None:
                return self._pipeline

            try:
                import torch
                from pyannote.audio import Pipeline
            except Exception as exc:
                raise ApiError(
                    ErrorCode.DIARIZATION_MODEL_LOAD_FAILED,
                    "无法导入 pyannote.audio，请先执行 pip install -r requirements.txt",
                    details={"error": str(exc)},
                ) from exc

            # oneDNN(mkldnn) 在 Apple Silicon + CPU 上创建 conv primitive 会报
            # "could not create a primitive"，禁用后 pyannote 可正常运行。
            torch.backends.mkldnn.enabled = False

            try:
                pipeline = Pipeline.from_pretrained(str(model_dir))
                device = self._settings.model_device
                if device:
                    pipeline.to(torch.device(device))
                elif torch.cuda.is_available():
                    pipeline.to(torch.device("cuda"))
            except Exception as exc:
                raise ApiError(
                    ErrorCode.DIARIZATION_MODEL_LOAD_FAILED,
                    f"说话人分离模型加载失败: {exc}",
                    details={"model_dir": str(model_dir), "error": str(exc)},
                ) from exc

            self._pipeline = pipeline
            logger.info("说话人分离模型已加载: %s", model_dir)
            return pipeline


def _normalize_speaker(label: Any) -> str:
    text = str(label).strip()
    if not text:
        return "UNKNOWN"
    if text.upper().startswith("SPEAKER_"):
        return text
    return f"SPEAKER_{text}"


def _extract_annotation(output: Any) -> Any:
    """优先使用 community-1 的 exclusive 分离结果，兼容旧版 Annotation 输出。"""
    annotation = getattr(output, "exclusive_speaker_diarization", None)
    if annotation is not None:
        return annotation
    annotation = getattr(output, "speaker_diarization", None)
    if annotation is not None:
        return annotation
    return output


def diarize(
    audio_path: Path,
    manager: DiarizationManager,
    num_speakers: int | None = None,
    min_speakers: int | None = None,
    max_speakers: int | None = None,
) -> list[dict[str, Any]]:
    """对音频执行说话人分离，返回按时间排序的 ``[{start, end, speaker}]``。

    ``num_speakers`` 精确指定说话人数量；``min_speakers``/``max_speakers`` 给出
    上下界；都为空时由模型自动聚类。
    """
    pipeline = manager.get_pipeline()

    import soundfile as sf
    import torch

    data, sample_rate = sf.read(str(audio_path), dtype="float32", always_2d=True)
    waveform = torch.from_numpy(data.T.copy())

    speaker_options: dict[str, Any] = {}
    if num_speakers is not None:
        speaker_options["num_speakers"] = num_speakers
    else:
        if min_speakers is not None:
            speaker_options["min_speakers"] = min_speakers
        if max_speakers is not None:
            speaker_options["max_speakers"] = max_speakers

    try:
        with manager.inference_lock:
            output = pipeline({"waveform": waveform, "sample_rate": sample_rate}, **speaker_options)
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(
            ErrorCode.DIARIZATION_FAILED,
            f"说话人分离失败: {exc}",
            details={"error": str(exc)},
        ) from exc

    annotation = _extract_annotation(output)
    try:
        turns = [
            {
                "start": round(float(turn.start), 3),
                "end": round(float(turn.end), 3),
                "speaker": _normalize_speaker(label),
            }
            for turn, _, label in annotation.itertracks(yield_label=True)
        ]
    except Exception as exc:
        raise ApiError(
            ErrorCode.DIARIZATION_FAILED,
            f"说话人分离结果解析失败: {exc}",
            details={"error": str(exc)},
        ) from exc

    turns.sort(key=lambda item: (item["start"], item["end"]))
    return turns
