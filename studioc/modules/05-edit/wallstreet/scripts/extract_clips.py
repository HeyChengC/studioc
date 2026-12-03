# -*- coding: utf-8 -*-
"""05-edit 本地视频抽帧工具（纯本地 ffmpeg，不做素材搜索和下载；搜索下载归 04-assets/addons/mediaclip）。

渲染器用确定性帧序列渲染实拍与口播（assets/clips/<名>/%04d.jpg + counts.json）：
  python scripts/extract_clips.py host <项目> [--keep-size]
      按口播原片（03-voice/host.mp4）原生帧率抽帧到 05-edit/work/assets/clips/host/，
      更新 counts.json 和 timeline.json 的 fps / host 尺寸，避免 24fps 抽成 30fps 卡顿。

  python scripts/extract_clips.py clip <项目> <clip名> <sources_id或视频路径> --from <起秒> --dur <时长>
      [--fps 30] [--zoom 1.0] [--ax 0.5] [--ay 0.5] [--size 1920x1080]
      把 04-assets/ 里已备好的实拍片段抽成帧序列并登记 counts.json。

  python scripts/extract_clips.py batch <项目> <clips.json> [clip名 ...]
      按 clips.json 批量抽帧并更新 counts.json。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import studioc_io as io  # noqa: E402


def update_counts(work_dir: Path, updates: dict):
    cp = work_dir / 'assets' / 'clips' / 'counts.json'
    cp.parent.mkdir(parents=True, exist_ok=True)
    old = io.load_json(cp, {}) or {}
    old.update(updates)
    io.save_json(cp, old)
    return cp


def resolve_video(ctx, ref):
    # 先查 04-assets/sources.json 的 id
    sources = ctx.get('sources') or {}
    for it in sources.get('items') or []:
        if isinstance(it, dict) and it.get('id') == ref and it.get('file'):
            p = Path(ctx['proj_dir']) / it['file']
            if p.exists():
                return p
    return io.resolve_path(ref, ctx['work_dir'], ctx.get('proj_dir'))


def cmd_host(args):
    ctx = io.load_context(args.project)
    work_dir = ctx['work_dir']
    words = ctx.get('words') or {}
    vid_rel = words.get('video') or '03-voice/host.mp4'
    vid_path = io.resolve_path(vid_rel, work_dir, ctx.get('proj_dir'))
    if not vid_path.is_file():
        sys.exit(f'找不到口播视频：{vid_path}')

    info = io.ffprobe_media(vid_path)
    if not info or not info.get('has_video'):
        sys.exit(f'ffprobe 读取口播视频失败：{vid_path}')

    w, h, fps = info['width'], info['height'], info['fps'] or 30
    dst = work_dir / 'assets' / 'clips' / 'host'
    dst.mkdir(parents=True, exist_ok=True)
    for old_f in dst.glob('*.jpg'):
        old_f.unlink()

    # 尺寸策略：横屏口播统一到 1920×1080（host.js / vert.js 均兼容）；竖屏原片默认保持原分辨率（或 --keep-size）
    if args.keep_size or (h and w and h > w):
        tw, th = w, h
        vf = 'null'
    else:
        tw, th = 1920, 1080
        vf = 'scale=1920:1080:flags=lanczos'

    cmd = [io.get_ffmpeg(), '-v', 'error', '-y', '-i', str(vid_path)]
    if vf != 'null':
        cmd += ['-vf', vf]
    cmd += ['-vsync', '0', '-q:v', '3', str(dst / '%04d.jpg')]
    subprocess.run(cmd, check=True)

    n = len(list(dst.glob('*.jpg')))
    update_counts(work_dir, {'host': n})

    # 同步更新 work/timeline.json 的 fps 与 host 尺寸信息
    tl_path = work_dir / 'timeline.json'
    tl = io.load_json(tl_path)
    if isinstance(tl, dict):
        tl['fps'] = fps
        host_obj = tl.get('host') if isinstance(tl.get('host'), dict) else {}
        host_obj.update({'src': vid_rel, 'fps': fps, 'w': tw, 'h': th})
        host_obj.setdefault('offset', 0)
        tl['host'] = host_obj
        io.save_json(tl_path, tl)

    print(f'口播抽帧完成：host {n} 帧（{tw}×{th} @ {fps}fps）→ {dst}')


def extract_one(src: Path, dst: Path, start: float, dur: float, fps: float, zoom: float, ax: float, ay: float, size: str):
    if not src.is_file():
        sys.exit(f'找不到视频素材：{src}')
    dst.mkdir(parents=True, exist_ok=True)
    for old_f in dst.glob('*.jpg'):
        old_f.unlink()
    sw, sh = size.lower().split('x')
    filters = []
    if zoom and zoom != 1.0:
        filters.append(f'crop=iw/{zoom}:ih/{zoom}:(iw-iw/{zoom})*{ax}:(ih-ih/{zoom})*{ay}')
    filters.append(f'scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos,crop={sw}:{sh}')
    if fps:
        filters.append(f'fps={fps}')
    vf = ','.join(filters)
    # -ss 放 -i 后面保证精确 seek（避开关键帧偏移切错镜头）
    cmd = [
        io.get_ffmpeg(), '-v', 'error', '-y',
        '-i', str(src), '-ss', f'{start:.3f}', '-t', f'{dur:.3f}',
        '-vf', vf, '-q:v', '3', str(dst / '%04d.jpg'),
    ]
    subprocess.run(cmd, check=True)
    return len(list(dst.glob('*.jpg')))


def cmd_clip(args):
    ctx = io.load_context(args.project)
    work_dir = ctx['work_dir']
    src = resolve_video(ctx, args.source)
    dst = work_dir / 'assets' / 'clips' / args.name
    n = extract_one(src, dst, args.start, args.dur, args.fps, args.zoom, args.ax, args.ay, args.size)
    update_counts(work_dir, {args.name: n})
    print(f'实拍抽帧完成：{args.name} {n} 帧 → {dst}')


def cmd_batch(args):
    ctx = io.load_context(args.project)
    work_dir = ctx['work_dir']
    cfg_path = Path(args.config).resolve()
    cfg = io.load_json(cfg_path)
    if not isinstance(cfg, dict) or not isinstance(cfg.get('clips'), dict):
        sys.exit(f'无效的 clips.json：{cfg_path}')
    only = set(args.only or [])
    counts = {}
    for name, spec in cfg['clips'].items():
        if only and name not in only:
            continue
        ref, t0, dur = spec[0], float(spec[1]), float(spec[2])
        o = spec[3] if len(spec) > 3 and isinstance(spec[3], dict) else {}
        src = resolve_video(ctx, ref)
        if not src.exists():
            src = cfg_path.parent / ref
        n = extract_one(
            src,
            work_dir / 'assets' / 'clips' / name,
            t0, dur,
            float(o.get('fps', 30)),
            float(o.get('zoom', 1.0)),
            float(o.get('ax', 0.5)),
            float(o.get('ay', 0.5)),
            str(o.get('size', '1920x1080')),
        )
        counts[name] = n
        print(f'{name}: {n} 帧')
    update_counts(work_dir, counts)
    print(f'批量抽帧完成，共更新 {len(counts)} 个片段。')


def main():
    ap = argparse.ArgumentParser(description='wallstreet 05-edit 本地视频抽帧工具')
    sp = ap.add_subparsers(dest='cmd')

    p1 = sp.add_parser('host', help='按原生帧率抽 03-voice/host.mp4 口播帧')
    p1.add_argument('project', help='Studio C 项目目录或工作目录')
    p1.add_argument('--keep-size', action='store_true', help='保持原片分辨率不缩放')

    p2 = sp.add_parser('clip', help='抽单个实拍片段帧序列')
    p2.add_argument('project', help='Studio C 项目目录或工作目录')
    p2.add_argument('name', help='clip 名称（写入 counts.json）')
    p2.add_argument('source', help='04-assets/sources.json 的 id 或视频路径')
    p2.add_argument('--from', dest='start', type=float, default=0.0, help='起秒')
    p2.add_argument('--dur', type=float, required=True, help='时长（秒）')
    p2.add_argument('--fps', type=float, default=30.0, help='抽帧帧率（默认 30）')
    p2.add_argument('--zoom', type=float, default=1.0, help='放大裁切倍数')
    p2.add_argument('--ax', type=float, default=0.5, help='裁切水平锚点 0..1')
    p2.add_argument('--ay', type=float, default=0.5, help='裁切垂直锚点 0..1')
    p2.add_argument('--size', default='1920x1080', help='输出尺寸 WxH（默认 1920x1080）')

    p3 = sp.add_parser('batch', help='按 clips.json 批量抽帧')
    p3.add_argument('project', help='Studio C 项目目录或工作目录')
    p3.add_argument('config', help='clips.json 路径')
    p3.add_argument('only', nargs='*', help='只抽指定名字')

    args = ap.parse_args()
    if args.cmd == 'host':
        cmd_host(args)
    elif args.cmd == 'clip':
        cmd_clip(args)
    elif args.cmd == 'batch':
        cmd_batch(args)
    else:
        ap.print_help()
        sys.exit(1)


if __name__ == '__main__':
    main()
