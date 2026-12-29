"""服务配置 — 统一由项目根目录的 config.yml 提供（模板见 config.yml.example）。

config.yml 已被 .gitignore 忽略，不同环境各自维护；
文件缺失时使用与 config.yml.example 一致的默认值。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# app/core/config.py -> app/core -> app -> 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config.yml"

DEFAULT_MODEL_DIR = Path.home() / ".audio2srt" / "models"
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_LOG_LEVEL = "info"
DEFAULT_MODEL = "large-v3-turbo"
DEFAULT_MAX_UPLOAD_MB = 500
DEFAULT_MAX_WORKERS = 1


def _load_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"配置文件格式错误（顶层必须是映射）: {path}")
    return data


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"配置文件格式错误（{name} 必须是映射）")
    return value


def _str(section: dict[str, Any], key: str, default: str) -> str:
    value = section.get(key)
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def _opt_str(section: dict[str, Any], key: str) -> str | None:
    value = section.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int(section: dict[str, Any], key: str, default: int) -> int:
    value = section.get(key)
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _bool(section: dict[str, Any], key: str, default: bool = False) -> bool:
    value = section.get(key)
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _resolve_path(value: Any, default: Path | None) -> Path | None:
    if value is None or str(value).strip() == "":
        return default
    path = Path(str(value).strip()).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


@dataclass(frozen=True)
class Settings:
    """运行时配置快照。"""

    host: str
    port: int
    reload: bool
    log_level: str
    data_dir: Path
    model_dir: Path
    diarization_model_dir: Path
    default_model: str
    max_upload_mb: int
    max_workers: int
    model_device: str | None
    keep_uploads: bool
    ffmpeg_path: Path | None
    ffprobe_path: Path | None
    whisper_site: Path | None

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def srt_dir(self) -> Path:
        return self.data_dir / "srt"

    @property
    def task_dir(self) -> Path:
        return self.data_dir / "tasks"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for directory in (self.upload_dir, self.srt_dir, self.task_dir, self.tmp_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    raw = _load_config(CONFIG_PATH)
    server = _section(raw, "server")
    paths = _section(raw, "paths")
    transcription = _section(raw, "transcription")

    model_dir = _resolve_path(paths.get("model_dir"), DEFAULT_MODEL_DIR)
    data_dir = _resolve_path(paths.get("data_dir"), DEFAULT_DATA_DIR)
    assert model_dir is not None and data_dir is not None
    diarization_model_dir = _resolve_path(
        paths.get("diarization_model_dir"),
        model_dir / "pyannote-speaker-diarization-community-1",
    )
    assert diarization_model_dir is not None

    return Settings(
        host=_str(server, "host", DEFAULT_HOST),
        port=_int(server, "port", DEFAULT_PORT),
        reload=_bool(server, "reload"),
        log_level=_str(server, "log_level", DEFAULT_LOG_LEVEL).lower(),
        data_dir=data_dir,
        model_dir=model_dir,
        diarization_model_dir=diarization_model_dir,
        default_model=_str(transcription, "default_model", DEFAULT_MODEL),
        max_upload_mb=_int(transcription, "max_upload_mb", DEFAULT_MAX_UPLOAD_MB),
        max_workers=max(1, _int(transcription, "max_workers", DEFAULT_MAX_WORKERS)),
        model_device=_opt_str(transcription, "model_device"),
        keep_uploads=_bool(transcription, "keep_uploads"),
        ffmpeg_path=_resolve_path(paths.get("ffmpeg_path"), None),
        ffprobe_path=_resolve_path(paths.get("ffprobe_path"), None),
        whisper_site=_resolve_path(paths.get("whisper_site"), None),
    )
