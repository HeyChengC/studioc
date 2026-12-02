# -*- coding: utf-8 -*-
"""镜头运动自检：逐帧光流量「画面死不死、平不平」，和参考片的 B-roll 区间比。

用法：
  python scripts/motion_check.py <项目目录或视频.mp4> [另一版.mp4 ...] [--top 0.8] [--from 0 --to 999] [--json 输出.json]

每帧：ffmpeg 解成低清灰度（默认只看上面 80%，避开底部字幕带）→ Farneback 光流 → 拟合整体平移/缩放；
拟合不了的那部分（残差）= 各处动得不一样（前后层视差、画里有东西在演）。
指标解释和参考值见 references/motion.md「量化目标」。数字过了不等于好看，没过一定有问题。
"""
import json
import subprocess
import sys
from pathlib import Path
import cv2
import numpy as np

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import studioc_io as io  # noqa: E402

REF = {
    'still': (0.149, 0.287, '画面完全不动的时间'),
    'hold2': (0.64, 1.0, '定住超过 2 秒（次/分）'),
    'cam': (0.213, 0.271, '镜头在动的时间'),
    'layer': (0.09, 0.123, '有前后层的镜头运动'),
    'nonuni': (0.52, 0.62, '镜头动时各处动得不一样'),
    'pushpull': (1.3, 2.9, '往里推 : 往外拉'),
    'zoom': (2.8, 3.6, '慢漂速度（缩放 %/秒）'),
    'p75': (2.37, 3.03, '一镜时长 75 分位（秒）'),
    'cutmin': (25.6, 32.3, '每分钟切点'),
}


def resolve_video_arg(item):
    p = Path(item).resolve()
    if p.is_dir() and io.is_studio_project(p):
        film = p / '05-edit' / 'film.mp4'
        if not film.is_file():
            film = p / '05-edit' / 'work' / 'preview.mp4'
        return str(film)
    return str(p)


def measure(src, top=0.8, t0=0.0, t1=1e9):
    info = io.ffprobe_media(src) or {}
    vw, vh = info.get('width') or 1920, info.get('height') or 1080
    fps = float(info.get('fps') or 30.0)
    vert = vh > vw
    W, H = (180, 320) if vert else (320, 180)
    h = int(H * top)

    cmd = [io.get_ffmpeg(), '-nostdin', '-v', 'error', '-ss', str(t0), '-i', src]
    if t1 < 1e8:
        cmd += ['-t', str(max(0.1, t1 - t0))]
    cmd += ['-vf', f'scale={W}:{H},format=gray', '-f', 'rawvideo', '-']

    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    ys, xs = np.mgrid[6:h - 6:8, 6:W - 6:8]
    X = (xs - W / 2).ravel().astype(np.float32)
    Y = (ys - h / 2).ravel().astype(np.float32)
    A = np.zeros((2 * len(X), 4), np.float32)
    A[0::2, 0] = X
    A[0::2, 1] = -Y
    A[0::2, 2] = 1
    A[1::2, 0] = Y
    A[1::2, 1] = X
    A[1::2, 3] = 1

    rows = []
    prev = None
    while True:
        b = p.stdout.read(W * H)
        if len(b) < W * H:
            break
        g = np.frombuffer(b, np.uint8).reshape(H, W)[:h]
        if prev is not None:
            diff = float(np.abs(g.astype(np.int16) - prev).mean())
            fl = cv2.calcOpticalFlowFarneback(prev, g, None, 0.5, 3, 15, 3, 5, 1.2, 0)
            u = fl[ys, xs, 0].ravel()
            v = fl[ys, xs, 1].ravel()
            tex = np.hypot(cv2.Sobel(prev, cv2.CV_32F, 1, 0), cv2.Sobel(prev, cv2.CV_32F, 0, 1))[ys, xs].ravel() > 20
            mag = float(np.hypot(u, v)[tex].mean()) if tex.sum() > 20 else 0.0
            if tex.sum() > 30:
                idx = np.where(tex)[0]
                Ai = A.reshape(-1, 2, 4)[idx].reshape(-1, 4)
                bi = np.stack([u[idx], v[idx]], 1).ravel()
                Af, bf = Ai, bi
                sol = np.zeros(4, np.float32)
                for _ in range(3):
                    sol, *_ = np.linalg.lstsq(Ai, bi, rcond=None)
                    rn = np.hypot(*(Ai @ sol - bi).reshape(-1, 2).T)
                    keep = rn < max(0.3, np.percentile(rn, 70) * 2)
                    if keep.all() or keep.sum() < 10:
                        break
                    Ai = Ai.reshape(-1, 2, 4)[keep].reshape(-1, 4)
                    bi = bi.reshape(-1, 2)[keep].ravel()
                rn = np.hypot(*(Af @ sol - bf).reshape(-1, 2).T)
                res = float(rn.mean())
                fit = float((rn < 0.5).mean())
                z, _, tx, ty = sol
            else:
                z = tx = ty = res = 0.0
                fit = 1.0
            rows.append((diff, z, np.hypot(tx, ty) * 6, mag, res, fit))
        prev = g.copy()
    p.wait()

    if len(rows) < 2:
        return {k: 0.0 for k in REF} | {'_holds': [], '_frames': len(rows)}

    r = np.array(rows)
    n = len(r)
    diff, zoom, tr, mag, res, fit = r.T
    cut = np.zeros(n, bool)
    last = -9
    for i in range(n):
        nb_arr = np.r_[diff[max(0, i - 6):i], diff[i + 1:i + 7]]
        nb = float(np.median(nb_arr)) if len(nb_arr) else 0.0
        if diff[i] > 6 and diff[i] > 3 * nb + 2 and fit[i] < 0.7 and i - last > 4:
            cut[i] = True
            last = i
    cam = (fit > 0.5) & ~cut & ((np.abs(zoom) > 0.0007) | (tr > 1.2))
    still = (mag < 0.04) & ~cut

    def runs(m):
        o, s = [], None
        for i, x in enumerate(np.r_[m, False]):
            if x and s is None:
                s = i
            if not x and s is not None:
                o.append((i - s) / fps)
                s = None
        return np.array(o)

    b = np.r_[0, np.where(cut)[0], n]
    seg = np.diff(b) / fps
    seg = seg[seg > 0.1]
    holds = runs(still)
    mins = max(1e-6, n / fps / 60.0)
    zin, zout = ((zoom > 0.0007) & cam).sum(), ((zoom < -0.0007) & cam).sum()
    return {
        'still': float(still.mean()),
        'hold2': float((holds > 2).sum() / mins),
        'cam': float(cam.mean()),
        'layer': float((cam & (res > 0.25)).mean()),
        'nonuni': float(np.median(res[cam] / np.maximum(mag[cam], 1e-3))) if cam.any() else 0.0,
        'pushpull': float(zin / max(1, zout)),
        'zoom': float(np.median(np.abs(zoom[cam]))) * fps * 100.0 if cam.any() else 0.0,
        'p75': float(np.percentile(seg, 75)) if len(seg) else 0.0,
        'cutmin': float(cut.sum() / mins),
        '_holds': sorted([round(float(x), 1) for x in holds if x > 2]),
        '_frames': n,
    }


def main():
    a = sys.argv[1:]
    val_flags = {'--top', '--from', '--to', '--json'}
    vids = []
    i = 0
    while i < len(a):
        if a[i] in val_flags:
            i += 2
            continue
        if not a[i].startswith('--'):
            vids.append(resolve_video_arg(a[i]))
        i += 1
    if not vids:
        sys.exit(__doc__)

    def opt(k, d, cast=float):
        return cast(a[a.index(k) + 1]) if k in a else d

    top, t0, t1 = opt('--top', 0.8), opt('--from', 0.0), opt('--to', 1e9)
    json_out = opt('--json', None, str)
    res = {v: measure(v, top=top, t0=t0, t1=t1) for v in vids}

    print('指标'.ljust(22), '参考片区间'.rjust(14), *[(v[-24:]).rjust(26) for v in vids])
    for k, (lo, hi, name) in REF.items():
        cells = []
        for v in vids:
            x = res[v][k]
            bad = (k in ('still', 'hold2', 'p75') and x > hi * 1.15) or (k in ('cam', 'layer', 'nonuni', 'pushpull') and x < lo * 0.85)
            cells.append((f'{x:.3f}' + (' ✗' if bad else '  ')).rjust(26))
        print(name.ljust(18), f'{lo:g}–{hi:g}'.rjust(14), *cells)
    for v in vids:
        if res[v]['_holds']:
            print(v[-30:], '定住超过 2 秒的段（秒）:', res[v]['_holds'])
    if json_out:
        Path(json_out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
