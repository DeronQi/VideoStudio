# 参与 VideoStudio

欢迎改进命令行、Skill、审片体验和样片。请优先提供可在干净目录复现的小例子。描述画面问题时，给出镜头 ID、目标帧号、实际结果与期望变化。可用 `demo` 的镜头复现时，无须附加私人素材。

## 本地测试

先按 [README](README.md) 安装基础环境，然后在仓库根目录执行。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tools\smoke.py
```

单元测试覆盖时间轴、字幕、素材依赖、音频锁定和统计去重。`smoke.py` 用合成测试图和音轨走完整的合成、混音、复核和交付路径。它会检查改配乐时画面可复用、修改单镜时只重算该镜，以及锁定音频的数据和时码是否一致。

修改演示或审片页时，另运行 `.\studio.ps1 demo --name check-demo`，打开审片页核对字幕、灯室和船帆的局部图，再检查片尾。测试名称已存在时换一个名称。只改 Python 可另用 Ruff 检查。

```powershell
ruff check film.py studio tests tools
ruff format --check film.py studio tests tools
git diff --check
```

已完整配置 NVIDIA 环境时，还可以运行 GPU 集成测试。它仅使用程序生成的输入，在临时目录生成一镜动画和一句普通话，跑完听写、采样配乐、合成、审片和第二次复用检查。运行前请留出显存。

```powershell
.\studio.ps1 doctor --gpu --hash
.\.venv\Scripts\python.exe tools\smoke_gpu.py
```

## 提交前

- 改动 `film.json`、缓存规则或 CLI 时，更新相应的[字段文档](.agents/skills/produce-video/references/manifest.md)、Skill 和测试。更改命令用法时同步更新中英文首页。
- 分开说明实际通过的检查、跳过的检查、需要手工复核的地方。测试夹具尽量使用固定种子和小文件。
- 在 `git diff --cached --stat` 和 `git diff --cached --check` 之外，也要检查具体内容及提交邮箱。不要提交个人路径、会话、音视频、可识别信息、账号凭据、运行环境或模型文件。
- 若增加外部依赖或可选素材，说明来源、用途、版本、安装大小和授权范围。文件清单应包含可复核的源地址、大小和 SHA-256。
- 仅提交自己有权按 [MIT](LICENSE) 发布的改动。第三方文件保留各自的授权说明。

## For contributors

Use the commands above from a fresh Windows checkout. The standard test suite needs only the base installation. Run the optional GPU test when changing the generation workers and record which checks ran. Include a minimal synthetic reproduction for bugs. Keep raw sessions, private media, credentials, model files and installed environments out of commits and issue reports. Update both READMEs when changing setup or public commands.
