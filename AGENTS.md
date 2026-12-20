# VideoStudio 协作约定

- 这是 Windows 本地短片工作区。收到制作、重剪、逐镜返修或审片请求时，先读 `.agents/skills/produce-video/SKILL.md`。仓库自身的维护、用量分析可以直接按 README 做。
- 在仓库根运行 `.\studio.ps1`。剪辑进程使用 `.venv`，生成进程使用 `.cine`。先执行 `doctor` 和相应的 `status`，避免重复下载安装或重建已有项目。
- 用户素材和交付文件放在 `projects/<英文代号>/`。同名项目先检查版本，不覆盖成片，不移动用户原件。制作期间不要提交项目目录、环境、权重、会话记录或凭据。无明确要求不推送、不对外发布。
- 对耗时阶段用一次长命令，读取简短总结、异常和定点抽帧。避免短间隔轮询、原样返回大段日志或重复加载全部原画。
- 修改管线后运行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`。涉及图像、声音或导出时再跑 `.\.venv\Scripts\python.exe tools\smoke.py`。改技能后用 skill-creator 自带的 quick_validate.py 检查格式。
