# audio2srt_service

把音频/视频转换成 SRT 字幕的 HTTP 服务。转写基于 **openai-whisper**，
用 FastAPI 提供上传、异步任务、状态查询与 SRT 下载接口。

本仓库的实现参考了桌面端项目 `audio2srt` 的核心链路（ffmpeg 处理、Whisper 转写、
SRT 生成、模型档位与输出命名），去掉了 PySide6 界面与 Qt 线程，改成适合服务端部署的分层结构。

- 技术栈：Python 3.12 / FastAPI / uvicorn / openai-whisper / ffmpeg
- 默认地址：`http://127.0.0.1:8000`，Swagger 文档：`/docs`

## 核心能力

- **音频与视频统一处理**：mp3、wav、m4a、flac、mp4、mov、mkv 等格式统一经 ffmpeg
  转成 16 kHz 单声道 WAV 后送 Whisper。
- **两个模型档位**：`large-v3-turbo`（极速版，默认）、`large-v3`（专业版）。
- **多人说话人分离（`type=2`）**：可选启用 pyannote.audio 说话人分离 + Whisper 转写，
  按时间重叠把每条字幕归属到重叠最长的说话人，SRT 文本前标注 `[SPEAKER_00]`；
  首次使用自动从 ModelScope 下载约 33MB 的
  `pyannote/speaker-diarization-community-1` 模型。
- **模型单例复用**：模型加载一次后常驻内存，避免每个请求重复加载；同时按模型维度
  加推理锁，保证并发请求下的安全。
- **异步任务 + 轮询**：上传立即返回 `task_id`（202），转写在后台线程池执行，
  长音频不会撑爆 HTTP 超时；任务元信息落盘，重启后仍可查询。
- **SRT 命名规则**：默认用输入文件名 + `.srt`；重名时自动追加 6 位随机字符。
- **统一错误码**：不支持格式、ffmpeg 缺失、模型未下载、转写失败等都有明确
  HTTP 状态码与 `error.code`。
- **健康检查与配置查询**：`/health`、`/api/v1/config`、`/api/v1/models`。

## 目录结构

```
audio2srt_service/
├── main.py                        # 启动入口：python main.py
├── config.yml.example             # 配置模板（复制为 config.yml 使用）
├── scripts/
│   ├── start.sh                   # 启动包装（写 pid 文件，可选复用外部 whisper 环境）
│   └── stop.sh                    # 按 data_dir/server.pid 停止服务
├── app/
│   ├── main.py                    # FastAPI 应用、异常处理、生命周期
│   ├── api/
│   │   ├── transcriptions.py      # 上传 / 查询 / 下载
│   │   └── system.py              # 健康检查 / 配置 / 模型信息
│   ├── core/
│   │   ├── config.py              # config.yml 配置加载
│   │   ├── errors.py              # 错误码与统一异常
│   │   ├── ffmpeg.py              # ffmpeg 定位与音频归一化
│   │   └── formats.py             # 支持的扩展名
│   ├── schemas/
│   │   ├── task.py                # 任务模型与响应
│   │   └── system.py              # 系统接口响应
│   └── services/
│       ├── pipeline.py            # 上传落盘、排队、后台执行
│       ├── model_manager.py       # Whisper 模型路径 / 单例缓存 / 推理锁
│       ├── diarization.py         # pyannote 说话人分离 / ModelScope 自动下载 / 单例
│       ├── speaker_merge.py       # Whisper 字幕段与说话人时间段重叠合并
│       ├── transcriber.py         # openai-whisper 封装
│       ├── audio_extractor.py     # 格式校验与音频准备
│       ├── srt_writer.py          # SRT 渲染与输出命名
│       └── task_store.py          # 内存索引 + JSON 落盘
├── tests/                         # pytest 测试
├── data/                          # 运行时数据（自动创建，已 gitignore）
├── config.yml                     # 本地配置（已 gitignore，不会提交）
├── requirements.txt
├── LICENSE
└── README.md
```

完整的接口参数、请求/响应示例、错误码表与设计取舍见
[接口文档](audio2srt-api.md)。

## 快速开始

### 1. 环境要求

- Python 3.11+（本项目在 3.12 上验证）
- ffmpeg（macOS: `brew install ffmpeg`；Ubuntu: `sudo apt install ffmpeg`）
- 至少一个 Whisper 模型文件（见第 3 步）

### 2. 安装依赖

```bash
cd audio2srt_service
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

`openai-whisper` 会一并安装 torch，首次安装体积较大（本机 venv 约 1 GB）。
`pyannote.audio`、`modelscope`、`soundfile` 用于 `type=2` 多人说话人分离，已包含在
`requirements.txt` 中。

### 3. 准备模型

Whisper 模型默认放在 `~/.audio2srt/models`，服务不会自动下载：

```bash
mkdir -p ~/.audio2srt/models

# 极速版 large-v3-turbo（约 1.5 GB）
curl -L -o ~/.audio2srt/models/large-v3-turbo.pt \
  https://openaipublic.azureedge.net/main/whisper/models/aff26ae408abcba5fbf8813c21e62b0941638c5f6eebfb145be0c9839262a19a/large-v3-turbo.pt
```

专业版 `large-v3`（约 2.9 GB）按需下载，地址见接口文档 2.3 节。

多人说话人分离模型（仅 `type=2` 使用）无需手动下载：首次执行会自动从
[ModelScope](https://www.modelscope.cn/models/pyannote/speaker-diarization-community-1)
下载约 33MB 到 `~/.audio2srt/models/pyannote-speaker-diarization-community-1`，
之后直接复用本地目录离线加载。

### 4. 准备配置

```bash
cp config.yml.example config.yml
```

按需修改 `config.yml`（`config.yml` 已被 `.gitignore` 忽略，不会提交到仓库）。
文件缺失时使用与模板一致的默认值。

### 5. 启动

```bash
python main.py
# 浏览器打开 http://127.0.0.1:8000/docs
```

后台常驻：

```bash
nohup python main.py > data/server.log 2>&1 &
echo $! > data/server.pid

kill $(cat data/server.pid)    # 停止
# 或：scripts/stop.sh
```

### 配置项（config.yml）

命令行参数 `--host`、`--port`、`--reload` 可临时覆盖配置文件中的对应项。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `server.host` | `127.0.0.1` | 监听地址，局域网访问用 `0.0.0.0` |
| `server.port` | `8000` | 监听端口 |
| `server.reload` | `false` | 开发热重载 |
| `server.log_level` | `info` | 日志级别 |
| `paths.data_dir` | `data` | 运行时数据目录（相对路径以项目根目录为基准） |
| `paths.model_dir` | `~/.audio2srt/models` | 模型目录 |
| `paths.diarization_model_dir` | `<model_dir>/pyannote-speaker-diarization-community-1` | 说话人分离模型目录，`type=2` 首次执行自动下载 |
| `paths.ffmpeg_path` | 自动查找 | 指定 ffmpeg 可执行文件 |
| `paths.ffprobe_path` | 自动查找 | 指定 ffprobe |
| `paths.whisper_site` | 空 | 可选，复用外部 whisper/torch 的 site-packages（仅 `scripts/start.sh` 使用） |
| `transcription.default_model` | `large-v3-turbo` | 默认模型 |
| `transcription.max_upload_mb` | `500` | 上传大小上限 |
| `transcription.max_workers` | `1` | 后台转写并发数 |
| `transcription.model_device` | 自动 | `cpu` / `cuda` |
| `transcription.keep_uploads` | `false` | 是否保留上传文件 |

ffmpeg 查找优先级：`paths.ffmpeg_path` → 项目内置 `assets/ffmpeg/{mac,win,linux}` → 系统 `PATH`。

## 接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/health` | 健康检查（ffmpeg、模型目录、已加载模型） |
| `GET` | `/api/v1/config` | 服务配置与支持的格式 |
| `GET` | `/api/v1/models` | 模型下载/加载状态 |
| `POST` | `/api/v1/transcriptions` | 上传音/视频创建转写任务（202） |
| `GET` | `/api/v1/transcriptions` | 任务列表 |
| `GET` | `/api/v1/transcriptions/{task_id}` | 查询状态与结果 |
| `GET` | `/api/v1/transcriptions/{task_id}/srt` | 下载 SRT |

最小调用示例：

```bash
# 创建任务（默认 type=1，普通转写）
curl -X POST http://127.0.0.1:8000/api/v1/transcriptions \
  -F "file=@demo.mp3" \
  -F "model=large-v3-turbo"

# 多人说话人分离转写（type=2）
curl -X POST http://127.0.0.1:8000/api/v1/transcriptions \
  -F "file=@meeting.mp3" \
  -F "type=2"

# 指定说话人数量范围（两人对话推荐）
curl -X POST http://127.0.0.1:8000/api/v1/transcriptions \
  -F "file=@meeting.mp3" \
  -F "type=2" \
  -F "min_speakers=2"

# 查询（task_id 来自上一步响应）
curl http://127.0.0.1:8000/api/v1/transcriptions/<task_id>

# 下载
curl -OJ http://127.0.0.1:8000/api/v1/transcriptions/<task_id>/srt
```

- 任务状态：`queued → extracting → transcribing → writing → completed / failed`
- 进度为阶段式（`0/5/15/95/100`）：openai-whisper 不提供转写中的细粒度回调
- `type=2` 的 SRT 文本带说话人前缀，例如 `[SPEAKER_00] 你好……`；字幕段与所有
  说话人时间段都没有重叠时标注 `[UNKNOWN]`
- `type=2` 可选参数 `num_speakers`（精确指定人数）、`min_speakers`/`max_speakers`
  （数量上下界，1–16）；两人对话且音色相似导致自动聚类只分出 1 人时，
  传 `min_speakers=2` 即可强制分离
- 详细参数、响应示例与错误码：[接口文档](audio2srt-api.md)

## 测试

```bash
pytest tests -v
```

测试覆盖 SRT 渲染与命名、上传校验、模型未下载、失败任务记录、下载状态等；
默认用替身实现，不需要真实模型即可运行。

## 常见问题

**Q: 启动报 `FFMPEG_NOT_FOUND`？**
安装 ffmpeg 或在 `config.yml` 中设置 `paths.ffmpeg_path`；`/health` 会显示当前使用的 ffmpeg 路径与版本。

**Q: 上传返回 409 `MODEL_NOT_DOWNLOADED`？**
对应模型文件不在模型目录中，按第 3 步下载到 `~/.audio2srt/models`。

**Q: 上传返回 415 `UNSUPPORTED_FORMAT`？**
仅接受白名单扩展名，完整列表见 `/api/v1/config` 的
`supported_audio_formats` / `supported_video_formats`。

**Q: 为什么转写进度一直停在 15？**
openai-whisper 的 `transcribe()` 是同步阻塞调用，没有逐段进度回调；服务用阶段式进度，
转写期间不会变化，完成后直接到 100。长音频请用轮询并适当放宽间隔。

**Q: 第一次转写特别慢？**
首次请求包含模型加载（large-v3-turbo 约数秒到十几秒）。模型加载后会常驻内存，
`/api/v1/models` 的 `loaded=true` 表示已复用。

**Q: `type=2` 第一次为什么更慢？**
首次执行会从 ModelScope 下载约 33MB 的说话人分离模型并加载 pyannote 与 Whisper
两个模型，之后模型常驻内存并复用。若任务失败，可查看 `error.code`：
`DIARIZATION_MODEL_DOWNLOAD_FAILED`（下载失败）、`DIARIZATION_MODEL_LOAD_FAILED`
（缺少 pyannote.audio/modelscope 或模型加载失败）、`DIARIZATION_FAILED`（分离推理失败）。

**Q: SRT 里的 `[UNKNOWN]` 是什么？**
Whisper 识别出的字幕段与 pyannote 返回的所有说话人时间段都没有时间重叠时，
该段会标注为 `[UNKNOWN]`。

**Q: 日志出现 `FP16 is not supported on CPU; using FP32 instead`？**
这是 whisper 在 CPU 上的正常提示，不影响结果；有 GPU 时可在 `config.yml` 中设置 `transcription.model_device: cuda`。

**Q: 想让局域网其他机器访问？**
`python main.py --host 0.0.0.0`，并确认防火墙放行对应端口。当前服务没有鉴权，
对外暴露前请自行加 API Key / 反向代理与 HTTPS。

**Q: 任务执行到一半服务重启了怎么办？**
启动时会把未完成任务标记为 `failed`（`error.code=SERVICE_INTERRUPTED`），重新提交即可。
需要多副本/高可用时，应把线程池执行端替换为 Celery/RQ + Redis。

## 开源协议

本项目基于 [MIT License](LICENSE) 开源，Copyright (c) 2026 jarming。
