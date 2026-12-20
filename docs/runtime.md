# 运行环境和素材边界

## 哪一步在哪里执行

| 工作 | 执行位置 | 使用的输入与输出 |
|---|---|---|
| 故事、台词、角色与分镜、审片判断 | 当前 Codex 会话 | 读取题目及必要的参考，写入本地工程 |
| 原画、局部重绘 | 当前可用的图像服务，或用户已有素材 | 由创作者操作并保存到 art。后端服务的用量独立于本地脚本 |
| 中文配音、图生视频 | 本地 `.cine`、NVIDIA GPU | Qwen3-TTS 预置音色，ComfyUI 节点加载 Wan 2.2 TI2V 5B 和 Turbo LoRA。不开 Web UI |
| 听写、声音剪辑、拟音、混音 | 本地 `.venv` | SenseVoice、NumPy、SciPy、VSCO 采样、FFmpeg |
| 画面合成 | 本机图形驱动、CPU、磁盘 | PyAV、OpenCV 光流、ModernGL 两遍着色、Pillow 字体层、FFmpeg H.264 编码 |
| 技术质检和人工复核 | 本地解码与浏览器，必要的画面或声音可回到当前会话 | 核对全部帧的 PTS、检测编码后响度和峰值、生成局部检查图和审片页面 |
| 用量复盘 | 本地 Python | 按明确轮次从指定会话文件生成去重的请求、工具和事件统计 |

本地脚本不会自动调用收费 API，不需要把视频上传到服务器。Codex 读取文字、图片或声音时，回传内容进入当前模型上下文。处理私有素材时选择允许分享的部分。安装阶段访问软件包、源代码和权重下载地址。常规制作使用离线模型路径。

## 固定依赖

- `requirements.txt` 为剪辑、识别、采样、质检和 FFmpeg 环境的 Windows Python 3.12 版本集合。`requirements-gpu-win.lock` 为 GPU 依赖集合，PyTorch 三个 CUDA 包由 `tools/setup.ps1` 单独安装。
- `tools/runtime.json` 固定 ComfyUI 提交。`tools/models.json` 固定模型文件大小、下载源和 SHA-256，`tools/samples.json` 固定 130 个 VSCO 乐器采样。本地资源目录 `.runtime/` 可迁移到相同平台，使用 `doctor --gpu --hash` 核对。Python 虚拟环境按新路径重建。
- 需要的字体从已安装字体选择。优先使用 Noto Serif SC 和系统书法字体。可把环境变量 `FILM_FONT` 和 `FILM_TITLE_FONT` 指向已获授权的 CJK 字体文件。换字体后检查标题和字幕安全区。仓库不附带系统字体。
- 主要上游项目为 [Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice)、[ComfyUI](https://github.com/Comfy-Org/ComfyUI)、[Wan 2.2](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged)、[Turbo LoRA](https://huggingface.co/Kijai/WanVideo_comfy)、[SenseVoice](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17)、[YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)、[VSCO 2 CE](https://github.com/sgossner/VSCO-2-CE)。这些是安装清单的上游入口，精确文件见清单。模型、图像、音色、音乐、字体和素材沿用各自的许可及使用范围。
- 公共演示的动画、音乐和拟音由代码生成。语音来自运行者电脑上可用的本地声音，Git 仓库不含录音、字体和模型文件。新片应记录媒体来源与授权。

## 缓存和故障恢复

| 情况 | 处理 |
|---|---|
| 大文件下载中断 | 重跑同一 setup 命令。保留 `.part` 与 `.chunks` 以继续传输。校验不符时会报告实际文件，先另存有问题的文件再试 |
| `doctor` 报 OpenGL 错误 | 检查本地图形驱动、桌面会话和 OpenGL 4.3 能力。只安装 CPU 依赖仍需图形上下文 |
| `motion` 或 `speech` 停止 | 查看项目 `build/motion.jobs.log` 或 `build/speech.jobs.log` 末尾，先排查显存、驱动和未完成的资源，再重新执行原命令 |
| CUDA 显存不足 | 结束同机不必要的生成任务，先用单镜低分辨率检查动作。减小 `options.n`、`w`、`h`，或采用分块解码。长镜拆镜，避免同时跑两个生成任务 |
| 旁白超过时间 | 保留原录音，缩短文字或缩小停顿，重配目标句。不要单纯剪掉句尾。`at` 绝对时间与 `gap` 相对时间择一使用 |
| 更换同名文件 | 原画、原视频、配音和配乐会按内容重新核对。编辑声画前用 `revise` 保留上一次版本。当前分镜引用已选视频时，单改原画不会改变源视频 |
| 播放器提示找不到文件 | 保持 `review/index.html`、相邻的 `film.mp4` 和 `audio/locked.mp4` 的目录关系。某些浏览器禁止读取同目录媒体，可直接在本地播放器中打开 MP4 并配合检查图 |
| 远景误检、漏检 | 看原尺寸连续画面，填写 `risks` 或 `roi`，再 `review` 或 `run`。自动结果是线索，没有人脸识别、身份比对或年龄推断 |
| 源素材运动不匀 | `.\.venv\Scripts\python.exe tools\cadence.py <id> --only s001`，读取 `build/cadence/selection.json`。去掉 `--only` 分析完整时间轴，结果在 `final.json`。数值为源片帧号，叠化和调速后需另看成片。工具只查找局部光流变化，不自动修剪 |
| 被打断后继续 | 确认前一程序已退出即可重跑。项目锁随进程释放，已完成阶段按内容复用。核对 `status` 和实际产物，避免无条件推倒重做 |

## 动作校正的边界

先确认变化是演员动作还是相机跳动。看源帧前后至少 4–6 帧，再看调速后的输出。只出现一帧速度异常时可在分镜 `cadence` 中按 `[[源帧号,补偿量]]` 指定很小的修正，例如 `[[44,0.12]]`。相邻修正窗口不能重叠。作品若已有按帧的 `phase`，两者不可同用。姿态突变、肢体损坏或换脸要回到源图或生成动作处理。
