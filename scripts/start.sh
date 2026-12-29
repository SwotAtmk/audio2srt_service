#!/usr/bin/env bash
# audio2srt API 启动脚本
#
# 用法:
#   scripts/start.sh                 # 前台启动，读取 config.yml 中的 server/paths 配置
#   nohup scripts/start.sh > data/server.log 2>&1 &   # 后台启动
#
# 若当前 .venv 没有安装 openai-whisper/torch，脚本会尝试复用外部 venv
# （可在 config.yml 的 paths.whisper_site 指定，留空则尝试参考项目路径）。
set -euo pipefail

cd "$(dirname "$0")/.."

VENV=".venv"
PY="$VENV/bin/python"

if [ ! -x "$PY" ]; then
  echo "未找到虚拟环境: $VENV（请先 python -m venv .venv && pip install -r requirements.txt）" >&2
  exit 1
fi

# 从 config.yml 读取运行时数据目录与可选的外部 whisper 路径
DATA_DIR="$("$PY" -c 'from app.core.config import get_settings; print(get_settings().data_dir)')"
WHISPER_SITE="$("$PY" -c 'from app.core.config import get_settings; print(get_settings().whisper_site or "")')"

mkdir -p "$DATA_DIR"

# openai-whisper 体积大：未安装时允许复用已有环境（仅本地开发便利）
if ! "$PY" -c "import whisper" >/dev/null 2>&1; then
  CANDIDATE="${WHISPER_SITE:-$PWD/../audio2srt/.venv/lib/python3.12/site-packages}"
  if [ -d "$CANDIDATE" ] && PYTHONPATH="$CANDIDATE" "$PY" -c "import whisper" >/dev/null 2>&1; then
    export PYTHONPATH="$CANDIDATE${PYTHONPATH:+:$PYTHONPATH}"
    echo "[start] 复用外部 whisper/torch: $CANDIDATE"
  else
    echo "[start] 当前环境缺少 openai-whisper，请先执行: pip install -r requirements.txt" >&2
    exit 1
  fi
fi

echo $$ > "$DATA_DIR/server.pid"
echo "[start] pid=$(cat "$DATA_DIR/server.pid")  pid_file=$DATA_DIR/server.pid"

exec "$PY" main.py
