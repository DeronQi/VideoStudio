# 分镜和声音字段

实际可运行的文档是 `projects/<项目>/film.json`。`init` 建骨架，在仓库根调用 `.\studio.ps1 plan <项目>` 检查。文件编码 UTF-8。标识符不带路径或后缀，首位英文字母或数字，余下可用下划线、连字符，最多 64 位。文件名区分大小写的写法保持一致。

## 一部八秒小片的配置

以下片段保存为项目的 `film.json` 后，还需要提供 `art/window.png`、`art/street.png`。使用默认本地生成环境。两个镜头在 4.0–4.3 秒叠化。第一条配音开始时间显式给出，第二条相对前一句录音结束安排。

```json
{
  "version": 1,
  "title": "雨后的信",
  "seconds": 8,
  "style": "江南小城手绘水粉，灰绿和略暖的晨光，平静，构图留白。",
  "cast": {"邮递员": "二十来岁，深绿外套，浅色自行车，主要拍背影。"},
  "roles": {"N": {"speaker": "Serena", "instruct": "普通话，安静温柔，像说给家人听。"}},
  "audio": {"mode": "compose", "music": "score", "seed": 861, "duck_db": 5},
  "lines": [
    {"id": "n01", "role": "N", "at": 1.0, "text": "雨停了。"},
    {"id": "n02", "role": "N", "gap": 1.6, "text": "信也到了。"}
  ],
  "shots": [
    {
      "id": "s001", "kind": "wan", "source": "window", "begin": 0, "finish": 4.3,
      "draw": "室内透过窗子看雨后的巷口，左侧暗墙留片名，窗框在右，无字。",
      "action": "玻璃雨珠顺着右侧慢慢滑落。相机稳定，远处的树叶微微摇动。",
      "title": [0.25, 3.8], "lens": [1.0, 1.035]
    },
    {
      "id": "s002", "kind": "wan", "source": "street", "begin": 4.0, "finish": 8,
      "draw": "同一巷口，远处骑车的邮递员背对镜头，潮湿路面有倒影，右侧门廊。",
      "action": "邮递员缓缓朝巷子深处骑去，车轮转动，倒影随车移动，始终背向镜头。",
      "risks": ["远景人物朝向", "车轮落地"],
      "roi": [{"label": "车与人物", "box": [640, 196, 520, 670]}]
    }
  ]
}
```

## 按台词触发的拟音

设置 `audio.effects` 数组。`synth` 可用 `pencil` 铅笔、`cloth` 衣料、`cicada` 蝉、`bird` 鸟鸣、`bubbles` 水泡、`air` 风声、`step` 脚步、`phone` 提示音。不填 `synth` 时读 `sfx/<id>.wav`。合成拟音至少 0.15 秒，提示音为固定的短音型。`pan` 从 −1 到 1。`fade` 为两端淡化时长，`offset` 仅用于外部录音的素材入点。

`at` 定位到影片绝对秒数。`sync` 以指定台词 ID 的开头 `start` 或结束 `end` 为基准，再加 `delay` 秒。二者二选一。下例从 0.2 秒开始铺风声，在第一句录音结束后 0.33 秒加入鸟鸣。

```json
[
  {"id":"outside","synth":"air","at":0.2,"duration":7.4,"fade":0.5,"db":-46},
  {"id":"flight","synth":"bird","duration":0.19,"fade":0.02,"pan":-0.35,"db":-44,
   "sync":{"line":"n01","edge":"end","delay":0.33}}
]
```

## 现成视频与总混

执行 `.\studio.ps1 init wind --title '风停了' --seconds 9 --shots 2`。用 `.\studio.ps1 clip wind river D:\素材\远景.mp4` 和 `.\studio.ps1 clip wind light D:\素材\水面.mp4` 导入视频，按以下配置覆盖新项目的空白分镜。把等长 48 kHz 双声道录音放到 `projects/wind/audio/master.wav`。运行 `.\studio.ps1 run wind`。此例不需要本地语音和扩散模型。

```json
{
  "version": 1,
  "title": "风停了",
  "seconds": 9,
  "fade_in": 0,
  "fade_out": 0,
  "audio": {"mode":"master"},
  "captions": [[1.0,1.77,"风停了","a"],[4.25,7.58,"水面还留着，一圈一圈的光","b"]],
  "shots": [
    {"id":"s001","begin":0,"finish":5,"kind":"clip","motion":"river","lens":[1,1]},
    {"id":"s002","begin":5,"finish":9,"kind":"clip","motion":"light","lens":[1,1]}
  ]
}
```

`captions=2` 表示两条字幕。`voice_lines_checked=0` 表示没有单句听写，外部总混仍带有自己的声音。`lines_to_listen` 只统计单句检查产生的提示。以 `revise wind wind-push` 另建版本，把新项目第二镜的 `lens` 改成 `[1,1.04]` 后运行 `run wind-push`，可以复用第一镜并保留声音。

## 字段约定

- `init` 默认 `lens=[1,1]`，不额外推近。显式指定 `[1,1.04]` 才会从原始构图推近 4%。`fade_in` 和 `fade_out` 的单位为秒，0 关闭。新项目默认采用片长的 4% 和 6%，上限分别为 0.77、1.61 秒。旧项目没写这两个字段时沿用初版的 0.77 秒淡入和不超过片长四分之一的 1.61 秒淡出。

- `seconds` 为秒，必须能精确表达为 24 fps 的整数帧。第一镜从 0 开始，末镜到终点。各镜时间用左闭右开区间。同一时刻至多两镜，上一镜结束不能早于下一镜开始。若有小数，入点取第一个覆盖到的帧。避免极短镜头。
- `title_lines` 用一至两行字符串，`title_layout` 每行可给 `[x,y,字号,字距]`，坐标参照 1920×1080。镜头内的 `title` 为显示起止秒数。无该字段的镜头不绘制片名。
- `kind=wan` 读 `art/<source>.png` 与 `action`。`kind=clip` 读 `clips/<motion>.mkv`，`motion` 默认为镜头 ID。`kind=still` 显式允许静帧，用于信纸或插画等情节。缺动画不会自动退化成静态图。
- `source` 默认是镜头 ID。`pair:a` 与 `pair:b` 分别是 `art/pair.png` 的上、下半张。`draw` 是原画简报，`action` 是随时间发生的变化，`style` 统一画风。`cast` 和 `draw` 进原画清单。已有原画需要改稿时手动产生新版本，脚本不会根据文字自动改图。
- `options` 可选 `w,h,n,steps,seed,cfg,shift,strength,sampler,scheduler,amp,tile,overlap,ttile`。默认正式分辨率 1280×704，采样 6 步，`n` 取临近 4k+1 帧且默认上限 145。长镜先拆分。低显存先降低到 960×544、65 帧并试验分块解码。预览档将尺寸限在 640×352、最多 4 步，输出 960×540。
- `range=[首帧,尾帧]` 包含两端，用源帧编号。`rate` 以若干 `[镜头进度,素材进度]` 表示分段线性曲线，从 `[0,0]` 到 `[1,1]` 单调递增。`reverse_time` 倒放，`reverse_angle` 左右翻转，`flow=false` 关闭双向光流。`phase`、`cadence` 只适合经过逐帧校准的旧片，换源时删除。
- `lens` 起止倍率均不小于 1。`point`、`point2` 是起止构图锚点，横纵坐标范围为 0–1。`ev`、`balance`、`sat`、`warmth`、`detail`、`water`、`dust`、`light` 是可选调色和环境控制，先看小样。选择自然的表演，不滥加效果。
- `risks` 是简短风险列表，`roi` 中的 `box` 是最终 1080p 画面的 `[左,上,宽,高]` 像素。两者任一非空时，完整质检将对该镜逐帧定位人脸。无 YuNet 时记录提示，检查框仍输出。
- `lines` 每句独立 `id`。`role` 对应 `roles` 的预置 `speaker` 和语气 `instruct`，额外可加 `direction`、`seed`、`temperature`、相对音量 `db`。`take` 直接使用 `takes/<take>.wav`。`at` 是绝对入点，未指定时由上一句结尾加 `gap` 计算。`|` 分字幕。重叠和超时会停止，绝不截断录音。
- `audio.mode=compose` 从配音和配乐合成。`music` 可选 `score` 采样自动配乐、`notes` 读 `audio/notes.json`、`file` 读不短于成片的 `audio/music.wav`、`synth` 轻量音色试片。五元音符 `[起始秒,乐器,音名,延音秒,dB]`，乐器可用 `soft,p,mf,harp,bell,mar,pizz,cello,viola`。`music_db` 控制音乐均方根电平，`duck_db` 控制说话时衰减量。`effects` 例 `[{"id":"rain","at":1.3,"offset":0.4,"duration":3,"db":-33,"fade":0.15}]`，读 `sfx/rain.wav`。把授权或来源记录在项目内。
- `audio.mode=master` 需要 `audio/master.wav`，等长、双声道、48 kHz。`audio.mode=locked` 从 `audio/locked.mp4` 直接复制等长 AAC 音频。两者使用顶层 `captions` 数组，每项 `[起始秒,结束秒,"字幕","台词ID"]`。不需要字幕才留空。原版画面中已经烧录的字幕无法仅从音频还原。
