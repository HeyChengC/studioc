# -*- coding: utf-8 -*-
"""合成四样无版权基础音效（无需下载、无版权风险）：
  python scripts/sfx_synth.py <Studio C 项目目录 | 输出目录>

若传入 Studio C 项目目录（含 project.json），自动输出到 <项目>/05-edit/work/sfx/。
产物（48kHz 立体声 16-bit WAV）：
  whoosh_soft.wav  软风声 0.45 秒：转场（推满屏、缩进圆窗/竖窗、长回全屏、图形往下掉）
  whoosh_up.wav    往上扬的风声 0.6 秒：身后换世界（巨字长出来那一下）
  impact_low.wav   低沉的撞击 1.2 秒：决定性的大数字落定（如 -6.9%）
  tick_soft.wav    很轻的「嗒」0.12 秒：东西挂上墙、卡片亮起、荧光笔刷过
"""
import sys
import wave
from pathlib import Path
import numpy as np

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import studioc_io as io  # noqa: E402

SR = 48000


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    target = Path(sys.argv[1]).resolve()
    out = (target / '05-edit' / 'work' / 'sfx') if io.is_studio_project(target) else target
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)

    def save(name, x):
        x = x / (np.max(np.abs(x)) + 1e-9) * 0.89
        st = np.stack([x, x], 1) if x.ndim == 1 else x
        with wave.open(str(out / name), 'wb') as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((st * 32767).astype('<i2').tobytes())

    def bandnoise(n, f_lo, f_hi):
        x = rng.standard_normal(n)
        y = np.zeros(n)
        blk = 1024
        win = np.hanning(blk * 2)
        for i in range(0, n - blk, blk):
            seg = x[i:i + blk * 2] if i + blk * 2 <= n else np.pad(x[i:], (0, i + blk * 2 - n))
            F = np.fft.rfft(seg * win)
            fr = np.fft.rfftfreq(blk * 2, 1 / SR)
            k = i / n
            lo, hi = f_lo(k), f_hi(k)
            F[(fr < lo) | (fr > hi)] *= 0.05
            y[i:i + blk * 2] += np.fft.irfft(F)[:min(blk * 2, n - i)]
        return y

    def env(n, a, peak_at):
        t = np.linspace(0, 1, n)
        p = peak_at
        return np.where(t < p, (t / p) ** a, np.exp(-(t - p) / (1 - p) * 4.5))

    n = int(0.45 * SR)
    w = bandnoise(n, lambda k: 300 + 900 * k, lambda k: 1800 + 4200 * k) * env(n, 2.2, 0.55)
    pan = np.linspace(-0.35, 0.35, n)
    save('whoosh_soft.wav', np.stack([w * (1 - pan), w * (1 + pan)], 1))

    n = int(0.6 * SR)
    w = bandnoise(n, lambda k: 200 + 1400 * k, lambda k: 1200 + 7000 * k) * env(n, 2.8, 0.78)
    save('whoosh_up.wav', w)

    n = int(1.2 * SR)
    t = np.arange(n) / SR
    f = 46 + 70 * np.exp(-t * 18)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t * 3.2) + 0.35 * np.sin(2 * ph) * np.exp(-t * 6)
    click = bandnoise(n, lambda k: 80, lambda k: 2500) * np.exp(-t * 60) * 0.5
    save('impact_low.wav', body + click)

    n = int(0.12 * SR)
    t = np.arange(n) / SR
    tick = np.sin(2 * np.pi * 1850 * t) * np.exp(-t * 70) * 0.6 + bandnoise(n, lambda k: 1500, lambda k: 6000) * np.exp(-t * 90) * 0.4
    save('tick_soft.wav', tick)

    print('合成完成：', ', '.join(p.name for p in sorted(out.glob('*.wav'))), '→', out)


if __name__ == '__main__':
    main()
