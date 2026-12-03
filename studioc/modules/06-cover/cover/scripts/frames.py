# -*- coding: utf-8 -*-
"""从视频/口播智能抽帧：挑出最清晰、曝光正常且时间分散的候选封面帧，并拼出联系表。

用法：
  python frames.py <视频路径> --out <输出目录> [--count 8] [--at 1.2,5.6] [--sheet | --no-sheet] [--width 1280]

输出：
  - frame_01_<秒数>s.jpg ... 高质量候选帧
  - frames.json              路径、时间戳、清晰度、亮度、综合分与尺寸
  - frames_sheet.jpg         自适应列数联系表（宽 <= 988px，纯 ASCII 标签）

依赖：ffmpeg、ffprobe、Pillow（无 cv2/numpy 时纯 Pillow 也能完整运行）。
"""
import argparse
import concurrent.futures
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageStat

try:
    import numpy as _np
except Exception:
    _np = None

_LAP_KERNEL = ImageFilter.Kernel(
    (3, 3),
    (0, -1, 0, -1, 4, -1, 0, -1, 0),
    scale=8,
    offset=128,
)
_RESAMPLE = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', Image.BICUBIC)


def _run(cmd):
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
        )
    except FileNotFoundError:
        sys.exit('找不到命令：%s（请先安装并加入 PATH）' % cmd[0])


def probe_video(video_path):
    """用 ffprobe 读取视频时长与宽高。"""
    r = _run([
        'ffprobe', '-v', 'error',
        '-select_streams', 'v:0',
        '-show_entries', 'format=duration:stream=width,height,duration',
        '-of', 'json',
        video_path,
    ])
    if r.returncode != 0:
        sys.exit('ffprobe 读取视频失败：%s\n%s' % (video_path, r.stderr.strip()[:400]))
    try:
        info = json.loads(r.stdout or '{}')
    except ValueError:
        sys.exit('ffprobe 输出解析失败：%s' % video_path)

    dur = 0.0
    fmt_dur = (info.get('format') or {}).get('duration')
    if fmt_dur not in (None, '', 'N/A'):
        try:
            dur = float(fmt_dur)
        except ValueError:
            dur = 0.0
    streams = info.get('streams') or []
    w = h = 0
    if streams:
        s0 = streams[0]
        w = int(s0.get('width') or 0)
        h = int(s0.get('height') or 0)
        if dur <= 0 and s0.get('duration') not in (None, '', 'N/A'):
            try:
                dur = float(s0['duration'])
            except ValueError:
                pass
    return {'duration': max(0.0, dur), 'width': w, 'height': h}


def parse_timestamp(tok):
    """解析秒数（如 1.2）或 mm:ss / hh:mm:ss 格式。"""
    s = tok.strip()
    if not s:
        return None
    if s.endswith(('s', 'S')):
        s = s[:-1].strip()
    if ':' in s:
        parts = s.split(':')
        if len(parts) not in (2, 3):
            raise ValueError('无效时间戳：%s' % tok)
        vals = [float(p) for p in parts]
        if len(vals) == 2:
            return vals[0] * 60.0 + vals[1]
        return vals[0] * 3600.0 + vals[1] * 60.0 + vals[2]
    return float(s)


def parse_at_list(raw, duration):
    tokens = [t for t in re.split(r'[,;\s]+', raw.strip()) if t]
    out = []
    for tok in tokens:
        t = parse_timestamp(tok)
        if t is None:
            continue
        if t < 0:
            t = 0.0
        if duration > 0.05:
            t = min(t, max(0.0, duration - 0.03))
        out.append(round(t, 3))
    if not out:
        sys.exit('--at 未提供有效时间戳：%s' % raw)
    return out


def extract_one_frame(video_path, t_sec, dst_path, width, accurate=False):
    """用 ffmpeg 抽取单个时刻的高质量 JPEG 帧。"""
    vf = "scale='min(%d,iw)':-2" % width if width and width > 0 else None

    def _build(two_stage, slow_fallback=False):
        cmd = ['ffmpeg', '-hide_banner', '-v', 'error', '-y']
        if slow_fallback:
            cmd += ['-i', video_path, '-ss', '%.3f' % t_sec]
        elif two_stage and t_sec > 1.2:
            coarse = max(0.0, t_sec - 0.6)
            fine = t_sec - coarse
            cmd += ['-ss', '%.3f' % coarse, '-i', video_path, '-ss', '%.3f' % fine]
        else:
            cmd += ['-ss', '%.3f' % max(0.0, t_sec), '-i', video_path]
        if vf:
            cmd += ['-vf', vf]
        cmd += ['-frames:v', '1', '-q:v', '2', dst_path]
        return cmd

    r = _run(_build(two_stage=accurate, slow_fallback=False))
    if r.returncode == 0 and os.path.isfile(dst_path) and os.path.getsize(dst_path) > 0:
        return True
    # 贴近片尾时快速 seek 可能空帧，自动回退精确解码
    r2 = _run(_build(two_stage=False, slow_fallback=True))
    return r2.returncode == 0 and os.path.isfile(dst_path) and os.path.getsize(dst_path) > 0


def analyze_frame(img_path):
    """评估清晰度（拉普拉斯方差）、亮度合理性与视觉指纹。无 cv2/numpy 时纯 Pillow 即可运行。"""
    with Image.open(img_path) as im:
        orig_w, orig_h = im.size
        gray = im.convert('L')

    # 统一缩放到不超过 480px 计算梯度与亮度，兼顾速度与跨分辨率一致性
    work = gray.copy()
    work.thumbnail((480, 480), _RESAMPLE)

    stat = ImageStat.Stat(work)
    mean_luma = float(stat.mean[0])
    std_luma = float(stat.stddev[0])

    hist = work.histogram()
    total_px = float(sum(hist) or 1)
    dark_ratio = sum(hist[:20]) / total_px
    bright_ratio = sum(hist[240:]) / total_px

    # 清晰度：优先 numpy 精确浮点拉普拉斯方差，回退纯 Pillow 卷积核（无截断 scale=8, offset=128）
    if _np is not None:
        arr = _np.asarray(work, dtype=_np.float32)
        if arr.shape[0] >= 3 and arr.shape[1] >= 3:
            lap = (
                4.0 * arr[1:-1, 1:-1]
                - arr[:-2, 1:-1]
                - arr[2:, 1:-1]
                - arr[1:-1, :-2]
                - arr[1:-1, 2:]
            )
            sharpness = float(lap.var())
        else:
            sharpness = 0.0
    else:
        lap_img = work.filter(_LAP_KERNEL)
        sharpness = float(ImageStat.Stat(lap_img).var[0]) * 64.0

    # 亮度与动态范围合理性评分（0..1），重罚纯黑屏、过曝白屏与纯色平帧
    if mean_luma < 18.0 or mean_luma > 242.0 or std_luma < 6.0:
        bright_score = 0.02
    else:
        if mean_luma < 55.0:
            luma_factor = max(0.05, (mean_luma - 15.0) / 40.0)
        elif mean_luma > 210.0:
            luma_factor = max(0.05, (245.0 - mean_luma) / 35.0)
        else:
            luma_factor = 1.0

        contrast_factor = min(1.0, max(0.1, (std_luma - 6.0) / 34.0))
        clip_penalty = 1.0
        if dark_ratio > 0.72:
            clip_penalty *= max(0.08, 1.0 - (dark_ratio - 0.72) * 3.2)
        if bright_ratio > 0.72:
            clip_penalty *= max(0.08, 1.0 - (bright_ratio - 0.72) * 3.2)
        bright_score = max(0.02, min(1.0, luma_factor * contrast_factor * clip_penalty))

    # 16x16 灰度指纹，用于去重静止画面
    sig_im = work.resize((16, 16), _RESAMPLE)
    sig = list(sig_im.getdata())

    return {
        'width': orig_w,
        'height': orig_h,
        'sharpness': round(sharpness, 2),
        'brightness': round(mean_luma, 2),
        'contrast': round(std_luma, 2),
        'bright_score': round(bright_score, 4),
        '_sig': sig,
    }


def _sig_diff(sig_a, sig_b):
    if not sig_a or not sig_b or len(sig_a) != len(sig_b):
        return 255.0
    return sum(abs(a - b) for a, b in zip(sig_a, sig_b)) / float(len(sig_a))


def select_best_frames(candidates, count, t_start, t_end):
    """综合清晰度、亮度合理性、时域分散度与画面差异，贪心挑选 Top count 帧。"""
    if not candidates:
        return []

    sharps = sorted(c['sharpness'] for c in candidates)
    ref_idx = max(0, min(len(sharps) - 1, int(math.ceil(len(sharps) * 0.90)) - 1))
    sharp_ref = max(sharps[ref_idx], 1.0)

    for c in candidates:
        norm_sharp = min(1.15, math.sqrt(max(0.0, c['sharpness']) / sharp_ref))
        norm_sharp = min(1.0, norm_sharp / 1.15)
        bs = c['bright_score']
        # 亮度极差（黑屏/过曝）的帧即便有局部文字锐边也要压低
        c['quality'] = round((0.72 * norm_sharp + 0.28 * bs) * (0.12 + 0.88 * bs), 4)

    span = max(0.0, t_end - t_start)
    target_n = min(count, len(candidates))
    min_gap = max(0.5, span / max(target_n * 1.45, 1.0)) if span > 0 else 0.0

    remaining = list(candidates)
    selected = []
    while remaining and len(selected) < target_n:
        best_item = None
        best_val = -1.0
        for c in remaining:
            if not selected:
                val = c['quality']
            else:
                if min_gap > 0:
                    dt = min(abs(c['t'] - s['t']) for s in selected)
                    if dt < min_gap * 0.35:
                        spread = 0.15 * (dt / max(min_gap * 0.35, 1e-6))
                    elif dt < min_gap:
                        spread = 0.35 + 0.65 * (dt / min_gap)
                    else:
                        spread = 1.0
                else:
                    spread = 1.0
                min_vis = min(_sig_diff(c['_sig'], s['_sig']) for s in selected)
                vis_factor = 0.65 if min_vis < 4.5 else (0.85 if min_vis < 10.0 else 1.0)
                val = c['quality'] * spread * vis_factor
            if val > best_val:
                best_val = val
                best_item = c
        best_item['score'] = round(best_val, 4)
        selected.append(best_item)
        remaining.remove(best_item)

    selected.sort(key=lambda x: x['t'])
    return selected


def _load_ascii_font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def make_contact_sheet(records, out_path, max_width=988):
    """拼出自适应列数的联系表（宽 <= 988px），左上角打纯 ASCII 标签避免豆腐块。"""
    if not records:
        return None
    ims = []
    for rec in records:
        with Image.open(rec['path']) as im:
            ims.append(im.convert('RGB'))

    n = len(ims)
    src_w, src_h = ims[0].size
    portrait = src_h > src_w * 1.1

    if n == 1:
        cols = 1
    elif portrait:
        cols = min(n, 4)
    else:
        cols = 2 if n <= 4 else (3 if n <= 9 else 4)
    rows = int(math.ceil(n / float(cols)))

    pad = 10
    gap = 8
    cell_w = max(120, (max_width - pad * 2 - gap * (cols - 1)) // cols)
    cell_h = max(80, int(round(cell_w * (src_h / float(max(1, src_w))))))
    sheet_w = pad * 2 + cols * cell_w + gap * (cols - 1)
    sheet_h = pad * 2 + rows * cell_h + gap * (rows - 1)

    sheet = Image.new('RGB', (sheet_w, sheet_h), (18, 20, 24))
    draw = ImageDraw.Draw(sheet)
    font_sz = max(13, min(22, cell_w // 15))
    font = _load_ascii_font(font_sz)

    for idx, (im, rec) in enumerate(zip(ims, records)):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (cell_w + gap)
        y0 = pad + r * (cell_h + gap)
        tile = im.resize((cell_w, cell_h), _RESAMPLE)
        sheet.paste(tile, (x0, y0))

        # 严格纯 ASCII 标签：如 "#1 1.4s"
        t_val = rec['t']
        t_str = ('%.1fs' % t_val) if abs(t_val - round(t_val, 1)) < 0.005 else ('%.2fs' % t_val)
        label = '#%d %s' % (rec['index'], t_str)
        lpad = max(4, font_sz // 3)
        try:
            bx0, by0, bx1, by1 = draw.textbbox((x0 + lpad, y0 + lpad), label, font=font)
            tw, th = bx1 - bx0, by1 - by0
        except Exception:
            tw, th = len(label) * max(7, font_sz // 2), font_sz + 2
        draw.rectangle(
            [x0, y0, x0 + tw + lpad * 2 + 2, y0 + th + lpad * 2],
            fill=(10, 12, 16),
        )
        draw.text((x0 + lpad, y0 + lpad), label, fill=(255, 224, 92), font=font)

    sheet.save(out_path, quality=88)
    return {'file': os.path.basename(out_path), 'path': out_path.replace('\\', '/'), 'width': sheet_w, 'height': sheet_h, 'cols': cols, 'rows': rows}


def _fmt_sec_tag(t_val):
    s = ('%.2f' % t_val).rstrip('0').rstrip('.')
    if '.' not in s:
        s += '.0'
    return s


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')

    ap = argparse.ArgumentParser(description='从视频/口播智能抽帧并生成联系表')
    ap.add_argument('video', help='输入视频路径')
    ap.add_argument('--out', required=True, help='输出目录')
    ap.add_argument('--count', type=int, default=8, help='自动挑帧数量（默认 8）')
    ap.add_argument('--at', help='精准抽取指定秒数，逗号分隔，如 1.2,5.6')
    ap.add_argument('--sheet', dest='sheet', action='store_true', default=True, help='生成联系表 frames_sheet.jpg（默认开启）')
    ap.add_argument('--no-sheet', dest='sheet', action='store_false', help='不生成联系表')
    ap.add_argument('--width', type=int, default=1280, help='抽帧最大宽度（默认 1280）')
    a = ap.parse_args()

    video = os.path.abspath(a.video)
    if not os.path.isfile(video):
        sys.exit('找不到视频文件：%s' % video)
    if a.count < 1:
        sys.exit('--count 必须 >= 1')

    out_dir = os.path.abspath(a.out)
    os.makedirs(out_dir, exist_ok=True)

    meta = probe_video(video)
    dur = meta['duration']

    with tempfile.TemporaryDirectory(prefix='studioc_frames_') as tmpdir:
        if a.at:
            mode = 'at'
            times = parse_at_list(a.at, dur)
            jobs = [(i, t, os.path.join(tmpdir, 'cand_%04d.jpg' % i)) for i, t in enumerate(times)]
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, max(1, len(jobs)))) as ex:
                futs = {ex.submit(extract_one_frame, video, t, p, a.width, True): (i, t, p) for i, t, p in jobs}
                raw_res = []
                for fut in concurrent.futures.as_completed(futs):
                    i, t, p = futs[fut]
                    if fut.result():
                        info = analyze_frame(p)
                        info.update({'_order': i, '_tmp': p, 't': round(t, 3), 'score': info['bright_score']})
                        raw_res.append(info)
            raw_res.sort(key=lambda x: x['_order'])
            chosen = raw_res
        else:
            mode = 'auto'
            n_cand = max(a.count * 3, 24)
            margin = min(0.2, dur * 0.05) if dur > 0.1 else 0.0
            t_start = margin
            t_end = max(t_start, dur - margin)
            if t_end <= t_start + 0.01:
                times = [round(t_start, 3)]
            else:
                step = (t_end - t_start) / float(max(1, n_cand - 1))
                times = [round(t_start + i * step, 3) for i in range(n_cand)]

            jobs = [(i, t, os.path.join(tmpdir, 'cand_%04d.jpg' % i)) for i, t in enumerate(times)]
            cands = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, max(1, os.cpu_count() or 2))) as ex:
                futs = {ex.submit(extract_one_frame, video, t, p, a.width, False): (i, t, p) for i, t, p in jobs}
                for fut in concurrent.futures.as_completed(futs):
                    i, t, p = futs[fut]
                    if fut.result():
                        info = analyze_frame(p)
                        info.update({'_order': i, '_tmp': p, 't': round(t, 3)})
                        cands.append(info)
            cands.sort(key=lambda x: x['t'])
            chosen = select_best_frames(cands, a.count, t_start, t_end)

        if not chosen:
            sys.exit('未能从视频中抽取到任何有效帧：%s' % video)

        records = []
        for idx, item in enumerate(chosen, 1):
            fname = 'frame_%02d_%ss.jpg' % (idx, _fmt_sec_tag(item['t']))
            dst = os.path.join(out_dir, fname)
            shutil.copyfile(item['_tmp'], dst)
            records.append({
                'index': idx,
                'file': fname,
                'path': dst.replace('\\', '/'),
                't': item['t'],
                'sharpness': item['sharpness'],
                'brightness': item['brightness'],
                'score': round(float(item.get('score', item.get('quality', 0.0))), 4),
                'width': item['width'],
                'height': item['height'],
            })

    sheet_info = None
    if a.sheet:
        sheet_info = make_contact_sheet(records, os.path.join(out_dir, 'frames_sheet.jpg'), max_width=988)

    report = {
        'video': video.replace('\\', '/'),
        'duration': round(dur, 3),
        'mode': mode,
        'count': len(records),
        'sheet': sheet_info,
        'frames': records,
    }
    json_path = os.path.join(out_dir, 'frames.json')
    with open(json_path, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
