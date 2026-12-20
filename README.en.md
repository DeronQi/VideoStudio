# VideoStudio

[简体中文](README.md) · [Project skill](.agents/skills/produce-video/SKILL.md) · [MIT](LICENSE)

A Windows filmmaking workflow for narrated short films in Mandarin. Plan shots in JSON, record or synthesize dialogue, add music and effects, and review a local MP4 one shot at a time. The included Codex skill guides story development, shot planning, visual checks and revisions. The renderer also works on its own.

![A sailboat returns at sunset as the lighthouse turns on.](docs/assets/beacon.webp)

*The silent preview shows the included 12-second film, Homeward. The local demo renders the animation, soundtrack, subtitles and review page from source.*

## Render the demo

Use 64-bit Windows with PowerShell 7, [Git](https://git-scm.com/), [uv](https://docs.astral.sh/uv/), a driver supporting OpenGL 4.3 and a Chinese font. The installer creates a Python 3.12 environment and installs pinned dependencies. The demo needs no API key, CUDA installation or model weights.

```powershell
git clone https://github.com/DeronQi/VideoStudio.git
Set-Location VideoStudio
.\tools\setup.ps1
.\studio.ps1 demo
Invoke-Item .\projects\beacon\build\final\review\index.html
```

When a Simplified Chinese desktop voice is installed, the demo records the lines with Windows SAPI. Otherwise it keeps music, sound effects and subtitles. Choose `.\studio.ps1 demo --no-voice --name quiet` to skip speech. If the font check fails, set `FILM_FONT` and optionally `FILM_TITLE_FONT` to licensed local font files with Chinese glyphs.

Find the MP4 and SRT in `projects/beacon/build/final/`. Inspect the [source timeline](examples/beacon/film.json) or open `review/index.html` to play each shot, inspect detail strips and export notes. The interface, prompts and detailed production notes are in Chinese.

## Change a shot without changing the audio

1. Run `.\studio.ps1 run beacon` again. All three segments should be reused.
2. Run `.\studio.ps1 revise beacon beacon-v2` to create an independent copy.
3. In `projects/beacon-v2/film.json`, change the last shot's `"lens": [1, 1.025]` to `"lens": [1, 1.06]`.
4. Run `.\studio.ps1 run beacon-v2` and `.\studio.ps1 verify beacon-v2`. Expect one new segment and two reused segments. The verifier compares the AAC packet data and timestamps against the original.
5. Review the new cut and soundtrack before running `.\studio.ps1 release beacon-v2 --reviewed`. This creates a local copy in `deliveries/`. No publishing service is involved.

## Start your own project

Open the repository in Codex and ask `$produce-video` to develop a short from a topic. Alternatively, run `.\studio.ps1 init story --title '归途' --seconds 300 --shots 70`, edit `projects/story/film.json` and run `.\studio.ps1 plan story`. The plan lists artwork and missing inputs. Supply artwork yourself or through an image tool you choose. Check permissions and costs before using any external service.

- Use `kind=clip` to cut existing footage. Import it with `.\studio.ps1 clip story dock 'D:\footage\dock.mp4'` and set `motion` to `dock`. Use `take` for recorded lines or `audio.mode=master` for a full mix with timed captions.
- Run `.\tools\setup.ps1 -Quality -Samples` to add face detection, speech recognition and sampled instruments. The switches work independently.
- Run `.\tools\setup.ps1 -GPU` to add all of the above, Wan 2.2 image-to-video via ComfyUI and Qwen3-TTS. This path targets NVIDIA GPUs compatible with CUDA 12.8. The [model](tools/models.json) and [sample](tools/samples.json) manifests total about 26.94 GB, before environments and working files. Start with a short test. Check the installation with `.\studio.ps1 doctor --gpu --hash`.
- Use `.\studio.ps1 run story --preview` for a 960×540 draft and `.\studio.ps1 run story` for the final candidate. The export is H.264 at 1920×1080 and 24 fps with 48 kHz stereo AAC. A five-minute film has 7,200 frames.

Inspect the whole film for background faces, age continuity, anatomy, motion and pronunciation. Automated checks flag likely issues. A human still needs to decide whether the performance reads naturally.

See the [timeline reference](.agents/skills/produce-video/references/manifest.md), [runtime notes and upstream sources](docs/runtime.md), [local usage analysis](docs/usage.md) and [test instructions](CONTRIBUTING.md). Per-project media, environments, weights, cache files and session logs are excluded from Git.

The original code, documentation and procedural example are available under the [MIT License](LICENSE). Third-party software, models, voices, fonts, samples and user-provided media retain their own terms.
