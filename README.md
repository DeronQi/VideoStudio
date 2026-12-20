# VideoStudio

[English](README.en.md) · [分镜格式](.agents/skills/produce-video/references/manifest.md) · [审片与返工](.agents/skills/produce-video/references/review.md) · [MIT](LICENSE)

一套在 Windows 上制作中文叙事短片的 **Codex Skill 和本地命令行工作流**。把故事写成可编辑的分镜表，把镜头、配音与配乐合成 MP4。要改某一镜时，可以保留原来的旁白、字幕和节奏，只重算受影响的片段。

![《归航》片段。夕阳下的灯塔亮起，帆船沿海岸归航。](docs/assets/beacon.webp)

*《归航》是仓库自带的 12 秒练习片。上方为无声预览。运行示例可生成完整的 1080p 视频、声音、字幕和审片页。*

## 先跑一部短片

使用 Windows 64 位、PowerShell 7、[Git](https://git-scm.com/) 和 [uv](https://docs.astral.sh/uv/)。需要可创建 OpenGL 4.3 上下文的显卡驱动，以及可用的中文字体。安装脚本用 uv 创建 Python 3.12 环境。示例无需 API 密钥、CUDA、外部图片或模型权重。

```powershell
git clone https://github.com/DeronQi/VideoStudio.git
Set-Location VideoStudio
.\tools\setup.ps1
.\studio.ps1 demo
Invoke-Item .\projects\beacon\build\final\review\index.html
```

首次安装需要联网。`doctor` 在基础安装后将可选资源显示为 `false` 是正常情况。示例用代码绘制三段动画、合成乐声和风声，优先使用 Windows 已安装的简体中文桌面语音。没有对应音色时保留音乐、拟音和字幕。也可显式运行 `.\studio.ps1 demo --no-voice --name quiet`。

| 想查看的内容 | 相对 `projects/beacon/` 的路径 |
|---|---|
| 分镜、对白、镜头时间和检查框 | [film.json 示例](examples/beacon/film.json) |
| 候选片与独立字幕 | `build/final/film.mp4`、`build/final/captions.srt` |
| 逐镜播放、局部放大、批注 | `build/final/review/index.html` |
| 帧数、响度、抽查结果及待复核项 | `build/final/review/report.json` |

`demo` 只创建新项目。再次合成用 `.\studio.ps1 run beacon`，查看已有进度用 `.\studio.ps1 status beacon`。未修改输入时应看到 `new=0`、`reused=3`。

## 试着只改最后一镜

1. 运行 `.\studio.ps1 revise beacon beacon-v2`。新版本会锁定音轨、片长和字幕。
2. 在 `projects/beacon-v2/film.json` 中把最后一镜 `sail` 的 `"lens": [1, 1.025]` 改为 `"lens": [1, 1.06]`。
3. 运行以下命令，检查镜头复用数量和音频锁定结果。

```powershell
.\studio.ps1 run beacon-v2
.\studio.ps1 verify beacon-v2
Invoke-Item .\projects\beacon-v2\build\final\review\index.html
```

在相同环境下应复用前两段，仅渲染第三段。`audio_locked=true` 表示程序逐包比对了 AAC 内容和时间戳。需要重配音时，从原项目另用 `.\studio.ps1 revise beacon beacon-remix --remix`。

## 制作自己的短片

**用 Codex 创作**　以仓库为工作目录打开 Codex，调用 [`$produce-video`](.agents/skills/produce-video/SKILL.md)。例如可以这样提出要求。

> 用 $produce-video 做一部五分钟的中文短片《最后一班渡船》。让一个具体的选择推动故事。先出含旁白、人物远景和动作的试片，再扩展为全片。交付带配乐、配音和字幕的 MP4。

Skill 负责组织选题、写作、分镜、素材制作和审片。原画由创作者使用有权使用的素材或另行选择的图像工具提供。需要外部服务时，请先确认费用和素材分享范围。

**直接用命令行**　创建镜头骨架后，按[字段说明和完整示例](.agents/skills/produce-video/references/manifest.md)编辑 `projects/ferry/film.json`。每次都可以从文件继续。

```powershell
.\studio.ps1 init ferry --title '最后一班渡船' --seconds 300 --shots 70
# 填好台词、镜头动作、原画说明和审片风险后生成素材清单
.\studio.ps1 plan ferry
# 备好原画、视频及录音后检查缺项
.\studio.ps1 status ferry
.\studio.ps1 run ferry --preview
.\studio.ps1 run ferry
.\studio.ps1 verify ferry
```

- **已有素材**　用 `.\studio.ps1 clip ferry dock 'D:\素材\码头.mp4'` 导入视频，分镜选 `kind=clip` 和 `motion=dock`。可用 `take` 引用人声录音，或以 `audio.mode=master` 提供总混和字幕。示例中的 `music=synth` 可直接合成配乐。
- **从原画生成动态镜头**　安装 GPU 组件后，将 PNG 放入 `art/`，给 `kind=wan` 的镜头填写 `action`。`plan` 会生成 `build/art-queue.json`。可以用 `.\studio.ps1 animate ferry --only s001 s002 --preview` 单独试镜，或用 `.\studio.ps1 voice ferry` 先听台词。
- **交付前复核**　打开正式版审片页，看完整动作、人物细节、前后切点，听完旁白和音乐。确认后运行 `.\studio.ps1 release ferry --reviewed`，或把完整的审片记录传给 `--notes`。只会复制到本机的 `deliveries/`，不会上传影片。

正式导出为 1920×1080、24 fps、H.264 和 48 kHz 双声道 AAC。五分钟共 7,200 帧。预览为 960×540。系统核验帧数、时间戳和响度，可以对远景小脸及指定区域生成检查图。角色年龄、手脚形态、表情和台词情绪仍需看画面、听录音来判断。

## 按需要安装

| 目标 | 命令 | 增加的能力 |
|---|---|---|
| 运行示例、剪辑已有素材 | `.\tools\setup.ps1` | 合成、字幕、配乐合成器、拟音、审片和导出 |
| 增加质检和乐器采样 | `.\tools\setup.ps1 -Quality -Samples` | YuNet 人脸定位、SenseVoice 听写、130 个 VSCO 乐器采样，可单选 |
| 本机生成画面运动和配音 | `.\tools\setup.ps1 -GPU` | 以上全部及 Wan 2.2、ComfyUI、Qwen3-TTS 和独立 CUDA 环境 |

GPU 路径面向兼容 CUDA 12.8 的 NVIDIA 显卡。[资源清单](tools/models.json)和[采样清单](tools/samples.json)所列文件合计约 26.94 GB，另需 Python 环境、运行时和工作空间。显存占用随镜头尺寸与帧数变化。先用短镜测试。完整安装后可执行 `.\studio.ps1 doctor --gpu --hash` 核验。字体、驱动、下载中断和显存问题见[运行环境](docs/runtime.md)。

## 深入了解

- [制作方法](.agents/skills/produce-video/references/production.md)和[审片指南](.agents/skills/produce-video/references/review.md)介绍五分钟试排、音画同步与同类缺陷排查。
- [项目目录](projects/README.md)说明哪些文件要备份、哪些可以重新生成。`projects/` 的实际工程、模型、缓存和本地日志均由 Git 忽略。
- [按工具统计用量](docs/usage.md)说明如何在本机分析选定的 Codex 记录。运行剪辑流程不需要会话日志。
- [贡献与测试](CONTRIBUTING.md)提供单元测试、实际编码、局部返工及可选 GPU 验证步骤。

仓库自有代码、文档和程序化示例采用 [MIT 许可](LICENSE)。第三方软件、模型、采样、音色、字体及用户素材适用各自的许可。仓库不分发模型权重、原始录音或个人项目。
