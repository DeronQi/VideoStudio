import math
import subprocess
from pathlib import Path
from bisect import bisect_right
import numpy as np
import av
import moderngl
import cv2

from PIL import Image
from imageio_ffmpeg import get_ffmpeg_exe
from .lettering import label, title, W, H

cv2.setNumThreads(4)
SHADERS = Path(__file__).resolve().parent
FPS = 24
FF = get_ffmpeg_exe()


def clip01(x):
    return min(1, max(0, x))


def smooth(x):
    x = clip01(x)
    return x * x * (3.0 - 2.0 * x)


def mix(a, b, x):
    return a + (b - a) * x


vert = """#version 430
void main(){
  vec2 idx=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2));
  gl_Position=vec4(idx*2.-1.,0.,1.);
}"""


def uniforms(p, **kwargs):
    for k, v in kwargs.items():
        if k in p:
            p[k].value = v


class Stage:
    def __init__(self, plan):
        self.gl = c = moderngl.create_standalone_context(require=430)
        self.fbs = [c.simple_framebuffer((W, H), components=4, dtype="f1") for x in range(1)]
        for i in range(2):
            tex = c.texture((W, H), 4, dtype="f1")
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.fbs.append(c.framebuffer(color_attachments=[tex]))
        self.draw = c.program(
            vertex_shader=vert, fragment_shader=(SHADERS / "picture.glsl").read_text(encoding="utf-8")
        )
        self.grade = c.program(
            vertex_shader=vert, fragment_shader=(SHADERS / "finish.glsl").read_text(encoding="utf-8")
        )
        self.v1 = c.vertex_array(self.draw, [])
        self.v2 = c.vertex_array(self.grade, [])
        uniforms(self.draw, rawA=0, rawB=1, vectors=6)
        uniforms(self.grade, first=2, next=3, subtitle=4, lettering=5)
        self.tit = None
        self.swap_title(plan)
        self.cached = None
        self.sub = self.tex(np.zeros((1, 1, 3), np.uint8))
        self.xy = (0.0, 0.0)

    def tex(self, f):
        h, w, ch = f.shape
        z = self.gl.texture((w, h), ch, np.ascontiguousarray(f).tobytes())
        z.filter = (moderngl.LINEAR, moderngl.LINEAR)
        z.repeat_x = z.repeat_y = False
        return z

    def swap_title(self, index):
        if self.tit:
            self.tit.release()
        self.tit = self.tex(title(index))

    def expose(
        self,
        a,
        b=None,
        frac=0,
        idx=1,
        t=0,
        zoom=1.0,
        target=(0.5, 0.5),
        detail=0.36,
        warmth=0,
        gold=0,
        motes=0,
        ev=0,
        win=0,
        white=(1.0, 1.0, 1.0),
        sat=1.0,
        flow=None,
    ):
        self.fbs[idx].use()
        a.use(0)
        (b or a).use(1)
        if flow is not None:
            flow.use(6)
        uniforms(self.draw, advect=(flow is not None))
        ratio = (W / H) / (a.width / a.height)
        adj = (min(ratio, 1.0), min(1 / ratio, 1.0))
        center = (
            target[0] - (target[0] - 0.5) * adj[0] / zoom,
            target[1] - (target[1] - 0.5) * adj[1] / zoom,
        )
        uniforms(
            self.draw,
            frac=float(frac),
            time=float(t),
            panZ=float(zoom),
            adjust=adj,
            center=center,
            detail=float(detail),
            ev=float(ev),
            warmth=float(warmth),
            gold=float(gold),
            win=float(win),
            motes=float(motes),
            whitegain=tuple(white),
            saturation=float(sat),
        )
        self.v1.render(mode=moderngl.TRIANGLES, vertices=3)

    def output(
        self,
        t,
        sub="",
        ca=1.0,
        veil=1.0,
        style="serif",
        size=56,
        ta=0.0,
        ink=1.4,
        fade=1.0,
        diss=0.0,
        grain=0.013,
        bleed=False,
    ):
        self.fbs[0].use()
        self.fbs[1].color_attachments[0].use(2)
        self.fbs[2].color_attachments[0].use(3)
        if sub and (sub, style, size) != self.cached:
            arr, x, y = label(sub, style, size)
            self.xy = (float(x), float(y))
            self.sub.release()
            self.sub = self.tex(arr)
            self.cached = (sub, style, size)
        self.sub.use(4)
        self.tit.use(5)
        uniforms(
            self.grade,
            fade=float(fade),
            dissolve=float(diss),
            colorReturn=bool(bleed),
            clockTime=float(t),
            titleAlpha=float(ta),
            inkPos=float(ink),
            cAlpha=float(ca) if sub else 0.0,
            subVeil=float(veil),
            grain=float(grain),
            cPos=self.xy,
        )
        self.v2.render(mode=moderngl.TRIANGLES, vertices=3)
        return self.fbs[0].read(components=3, alignment=1)


def frame_source(name, f):
    src = name.split(":")
    with Image.open(f) as im:
        w, h = im.size
    if len(src) > 1:
        with Image.open(f) as im:
            ar = np.array(im.convert("RGB"), dtype="int16")
        m = h // 2
        diff = abs(ar[m - 65 : m + 65] - ar[m - 66 : m + 64]).mean(axis=(1, 2))
        cut = m - 65 + int(diff.argmax()) if diff.max() > 12 else m
        y = 0 if src[1] == "a" else cut + 5
        h = cut - 5 if y == 0 else h - y
    else:
        y = 0
    x = subprocess.check_output(
        [
            FF,
            "-loglevel",
            "error",
            "-i",
            str(f),
            "-vf",
            f"crop={w}:{h}:0:{y}",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    return np.frombuffer(x, dtype="uint8").reshape(h, w, 3)


def writer(out, crf=15, pre="fast", scale=0, fps=FPS):
    filt = f"scale={scale or W}:-2:flags=lanczos:out_color_matrix=bt709,format=yuv420p"
    args = [
        FF,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-s",
        f"{W}x{H}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-an",
        "-vf",
        filt,
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        str(crf),
        "-preset",
        pre,
        "-g",
        str(fps * 2),
        "-threads",
        "10",
        "-movflags",
        "+faststart",
        str(out),
    ]
    return subprocess.Popen(args, stdin=subprocess.PIPE)


class Source:
    def __init__(self, st, j, proxy=False):
        self.st = st
        self.j = j
        self.tex = {}
        self.video = False
        self.last = -1
        self.closed = False
        self.flow = None
        self.flow_key = None
        self.luma = {}
        self.flow_now = None
        self.solver = None
        self.flow_on = j.get("flow", True)
        # A few pans contain isolated source intervals that span nearly
        # two frames of camera travel. Distribute that movement over the
        # neighbouring exposures without shifting the cut or the dialogue.
        self.correction = None
        if j.get("cadence"):
            path = []
            for i, d in j["cadence"]:
                path.extend([(i - 5, i - 5), (i - 1 - d, i - 1), (i + d, i), (i + 4, i + 4)])
            self.correction = np.asarray(path).T
            assert np.all(np.diff(self.correction, axis=1) > 0)
        if j.get("phase"):
            assert self.correction is None
            ind = np.arange(len(j["phase"]), dtype=np.float64)
            self.correction = (ind + np.asarray(j["phase"]), ind)
            assert min(np.diff(self.correction[0])) > 0.4
        m = Path(j["_file"])
        if j["kind"] != "still" and not proxy:
            self.length = j["_n"]
            self.video = True
            self.reader = av.open(str(m))
            self.reader.streams.video[0].codec_context.thread_type = "AUTO"
            self.frames = self.reader.decode(video=0)
            if j.get("phase") and len(j["phase"]) != self.length:
                raise ValueError("phase 长度与视频帧数不匹配")
            if j.get("reverse_time"):
                frames = list(self.frames)
                assert len(frames) == self.length
                self.frames = reversed(frames)
        else:
            self.length = 1
            self.tex[0] = st.tex(frame_source(j["source"], j["_art"]))

    def texture(self, index):
        if index in self.tex:
            return self.tex[index]
        assert index > self.last, "Forward play only"
        while self.last < index:
            try:
                f = next(self.frames)
            except StopIteration:
                raise ValueError(self.j["id"] + ": missing frame " + str(index))
            self.last += 1
        for k in list(self.tex):
            if k < index - 1:
                self.tex.pop(k).release()
                self.luma.pop(k, None)
        rgb = f.to_ndarray(format="rgb24")
        if self.j.get("reverse_angle"):
            rgb = cv2.flip(rgb, 1)
        if self.flow_on:
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            self.luma[index] = cv2.resize(
                gray, (gray.shape[1] // 2, gray.shape[0] // 2), interpolation=cv2.INTER_AREA
            )
        a = self.st.tex(rgb)
        self.tex[index] = a
        return a

    def interpolate(self, a, b):
        if self.flow_key == (a, b):
            return self.flow
        A = self.luma[a]
        B = self.luma[b]
        if self.solver is None:
            self.solver = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
            self.solver.setFinestScale(1)
            self.solver.setGradientDescentIterations(16)
            self.solver.setVariationalRefinementIterations(4)
        u = self.solver.calc(A, B, None)
        v = self.solver.calc(B, A, None)
        h, w = A.shape
        q = np.concatenate([u, v], axis=2).astype("float16")
        if not self.flow:
            self.flow = self.st.gl.texture((w, h), 4, dtype="f2")
            self.flow.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.flow.repeat_x = self.flow.repeat_y = False
        self.flow.write(q.tobytes())
        self.flow_key = a, b
        return self.flow

    def at(self, prog):
        j = self.j
        if not self.video:
            return self.tex[0], self.tex[0], 0.0
        start, end = j.get("range", [0, self.length - 1])
        u = np.interp(prog, *np.array(j["rate"]).T) if "rate" in j else prog
        pos = float(mix(start, end, clip01(u)))
        if self.correction is not None:
            ts, orig = self.correction
            if ts[0] < pos < ts[-1]:
                pos = float(np.interp(pos, ts, orig))
        a = math.floor(pos)
        b = min(a + 1, self.length - 1)
        f = pos - a
        tex_a = self.texture(a)
        tex_b = self.texture(b)
        if self.flow_on:
            self.flow_now = self.interpolate(a, b) if a != b and 0.01 < f < 0.99 else None
        else:
            f = mix(f, smooth((f - 0.12) / 0.76), 0.43)
        return tex_a, tex_b, f

    def render(self, t, which):
        j = self.j
        p = clip01((t - j["begin"]) / (j["finish"] - j["begin"]))
        ease = p * 0.35 + 0.65 * smooth(p)
        z0, z1 = j.get("lens", [1, 1])
        a, b, frac = self.at(p)
        tx, ty = j.get("point", [0.5, 0.5])
        if "point2" in j:
            tx = mix(tx, j["point2"][0], ease)
            ty = mix(ty, j["point2"][1], ease)
        self.st.expose(
            a,
            b,
            frac,
            idx=which,
            t=t,
            zoom=mix(z0, z1, ease),
            target=(tx, ty),
            warmth=j.get("warmth", 0.0),
            gold=j.get("water", 0.0),
            motes=j.get("dust", 0.0),
            detail=j.get("detail", 0.34 if self.video else 0.21),
            ev=j.get("ev", 0.0),
            win=j.get("light", 0.0),
            white=j.get("balance", (1.0, 1.0, 1.0)),
            sat=j.get("sat", 1.0),
            flow=self.flow_now,
        )

    def close(self):
        if self.closed:
            return
        for img in self.tex.values():
            img.release()
        if self.flow:
            self.flow.release()
        self.luma.clear()
        if self.video:
            self.reader.close()
        self.closed = True


class Edit:
    def __init__(self, plan, shots, subs, st=None, proxy=False):
        self.duration = plan["seconds"]
        self.fade_in = plan.get("fade_in", 0.77)
        self.fade_out = plan.get("fade_out", min(1.61, self.duration / 4))
        self.st = st or Stage(plan)
        self.shots = shots
        self.subs = subs
        self.proxy = proxy
        self.cache = {}
        self.starts = [j["begin"] for j in shots]
        self.cstarts = [s[0] for s in subs]

    def frame(self, t):
        i = max(0, bisect_right(self.starts, t) - 1)
        q = max(0, bisect_right(self.cstarts, t) - 1)
        cur = self.shots[i]
        dual = i > 0 and self.shots[i - 1]["finish"] > t
        active = [i - 1, i] if dual else [i]
        for k in list(self.cache):
            if k not in active:
                self.cache.pop(k).close()
        for index, k in enumerate(active):
            if k not in self.cache:
                self.cache[k] = Source(self.st, self.shots[k], self.proxy)
            self.cache[k].render(t, index + 1)
        dis = smooth((t - cur["begin"]) / (self.shots[i - 1]["finish"] - cur["begin"])) if dual else 0.0
        ca, veil, sub = 0.0, 0.0, ""
        for k in range(max(0, q - 1), min(len(self.subs), q + 3)):
            a, b, letters, idd = self.subs[k]
            if a <= t < b:
                sub = letters
                ca = 1.0
                if k == 0 or a - self.subs[k - 1][1] > 0.22:
                    ca *= smooth((t - a + 0.042) / 0.117)
                if k + 1 == len(self.subs) or self.subs[k + 1][0] - b > 0.22:
                    ca *= smooth((b - t) / 0.126)
            veil = max(veil, smooth((t - a + 0.5) / 0.42) * smooth((b - t + 0.46) / 0.42))
        mask = 0.0
        ink = 1.4
        for k in active:
            if "title" in self.shots[k]:
                a, b = self.shots[k]["title"]
                mask = smooth((t - a) / 0.84) * smooth((b - t) / 0.78)
                ink = mix(0.015, 1.14, smooth((t - a) / 1.95))
        fade = smooth((t + 0.025) / self.fade_in) if self.fade_in else 1.0
        if self.fade_out:
            fade *= smooth((self.duration - t - min(0.09, self.fade_out * 0.1)) / self.fade_out)
        return self.st.output(
            t, sub, ca, veil, ta=mask, ink=ink, fade=fade, diss=dis, bleed=cur.get("colorReturn", False)
        )

    def clear(self):
        for k in list(self.cache):
            self.cache.pop(k).close()
