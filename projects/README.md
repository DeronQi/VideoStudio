# 本机项目区

每个子目录对应一个版本。这里的项目被 Git 忽略，重要项目需另行备份。不要把环境、缓存或会话日志混进媒体备份。迁移最简方案是复制整个项目目录。节约空间时可排除 `build` 后重跑。不希望重新生成的 Wan 和语音素材要保留 `build/motion` 与 `build/speech` 的媒体和旁车文件。

| 路径 | 用途 |
|---|---|
| `film.json` | 项目计划，唯一执行入口。使用 UTF-8 |
| `art/*.png` | 原画，单图或上下双联图 |
| `clips/*.mkv` | 24 fps 外部素材或已选定的动画 |
| `takes/*.wav` | 按台词 ID 或别名引用的外部配音 |
| `audio/`、`sfx/` | 总混、原片音轨、配乐、音符和音效 |
| `build/art-queue.json` | 待画清单与可用原画 |
| `build/speech`、`build/audio` | 配音、同步结果、分轨和总混缓存 |
| `build/latent`、`build/motion` | 图生视频中间张量、动画候选和采样参数 |
| `build/segments` | 各镜合成后的编码片段和校验值 |
| `build/status.json`、`build/events.jsonl` | 最近的阶段状态和本地事件日志 |
| `build/final/`、`build/preview/` | 候选片、时间轴、SRT 和可在本机打开的审片页 |
| `revision.json` | 用 revise 创建的基准片校验与锁定状态 |
| `deliveries/` | 已完成复核的本地交付片。工作流不会覆盖已有不同内容的文件 |

手工换原画或素材后重新运行 `run`。每次仅编辑一个项目版本。需要保留既有版本时先 `revise`。文件名仅用英文、数字、连字符和下划线，片名和文案可使用中文。
