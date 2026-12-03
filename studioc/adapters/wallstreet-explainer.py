# -*- coding: utf-8 -*-
"""Studio C <-> wallstreet-explainer mechanical format adapter (stdlib only).

Subcommands:
  prepare <project> --skill <wallstreet-explainer-dir> [options]
      Initialize or sync <project>/05-edit/work/ via new_film.mjs, and convert
      Studio C studio/1 inputs (02-script/script.json, 03-voice/words.json,
      03-voice/voice.wav, optional 03-voice/host.mp4, 04-assets/sources.json)
      into wallstreet-explainer's working directory structure.

  pack <project> [options]
      Mux <work>/out/visual_<H>.mp4 with <work>/mix_master.wav (or fallback
      voice.wav), apply two-pass EBU R128 loudness normalization to -14 LUFS
      when needed, write <project>/05-edit/film.mp4, and report verified
      duration, resolution, LUFS, true peak, and black-frame metrics.
"""
import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

FONT_EXTS = {'.ttf', '.otf', '.woff', '.woff2'}
WANTED_FONT_PREFIXES = (
    'bebasneue',
    'alimamashuheiti',
    'misans',
    'montserrat',
    'notosanssc',
)


def _configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def _read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding='utf-8-sig'))


def _write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def _safe_id(name):
    s = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(name or '')).strip('._')
    return s or 'item'


def _ffmpeg_bin(custom=None):
    return custom or os.environ.get('FFMPEG') or 'ffmpeg'


def _ffprobe_bin(ffmpeg_bin):
    if os.path.isabs(ffmpeg_bin):
        cand = Path(ffmpeg_bin).with_name('ffprobe' + Path(ffmpeg_bin).suffix)
        if cand.exists():
            return str(cand)
    return os.environ.get('FFPROBE') or 'ffprobe'


def _run(cmd, cwd=None, check=True):
    res = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
    )
    if check and res.returncode != 0:
        msg = (res.stderr or res.stdout or '').strip()
        raise SystemExit(f'Command failed ({res.returncode}): {" ".join(cmd)}\n{msg}')
    return res


def _probe_video(media_path, ffprobe_bin):
    res = _run([
        ffprobe_bin, '-v', 'error',
        '-show_entries', 'format=duration:stream=codec_type,width,height,r_frame_rate',
        '-of', 'json', str(media_path),
    ])
    info = json.loads(res.stdout)
    dur = float((info.get('format') or {}).get('duration') or 0.0)
    vs = [s for s in info.get('streams', []) if s.get('codec_type') == 'video']
    au = [s for s in info.get('streams', []) if s.get('codec_type') == 'audio']
    width = int(vs[0]['width']) if vs and vs[0].get('width') else 0
    height = int(vs[0]['height']) if vs and vs[0].get('height') else 0
    fps = 30
    if vs and vs[0].get('r_frame_rate'):
        rf = vs[0]['r_frame_rate']
        if '/' in rf:
            a, b = rf.split('/', 1)
            if float(b) > 0:
                val = round(float(a) / float(b), 3)
                fps = int(val) if abs(val - round(val)) < 1e-3 else val
        else:
            val = round(float(rf), 3)
            fps = int(val) if abs(val - round(val)) < 1e-3 else val
    return {
        'duration': dur,
        'width': width,
        'height': height,
        'fps': fps,
        'has_video': bool(vs),
        'has_audio': bool(au),
    }


def _align_chars(text, raw_chars, t0, t1):
    """Ensure timeline beat.chars has exact 1:1 length with beat.text as [char, start]."""
    if not text:
        return []
    pairs = []
    for item in raw_chars or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            pairs.append((str(item[0]), float(item[1])))
    if len(pairs) == len(text) and ''.join(c for c, _ in pairs) == text:
        return [[c, round(t, 4)] for c, t in pairs]

    a = list(text)
    b = [c for c, _ in pairs]
    times = [None] * len(a)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            times[blk.a + k] = pairs[blk.b + k][1]

    known = [i for i, x in enumerate(times) if x is not None]
    if not known:
        step = max(0.0, t1 - t0) / max(1, len(a))
        return [[c, round(t0 + i * step, 4)] for i, c in enumerate(a)]

    for i in range(len(times)):
        if times[i] is not None:
            continue
        prev = max((k for k in known if k < i), default=None)
        nxt = min((k for k in known if k > i), default=None)
        if prev is None:
            times[i] = max(t0, times[nxt] - 0.12 * (nxt - i))
        elif nxt is None:
            times[i] = min(t1, times[prev] + 0.12 * (i - prev))
        else:
            times[i] = times[prev] + (times[nxt] - times[prev]) * (i - prev) / (nxt - prev)

    for i in range(1, len(times)):
        if times[i] < times[i - 1]:
            times[i] = times[i - 1]
    return [[c, round(max(0.0, t), 4)] for c, t in zip(a, times)]


def _copy_fonts(fonts_dir, dst_fonts):
    src = Path(fonts_dir)
    if not src.is_dir():
        return 0
    dst = Path(dst_fonts)
    dst.mkdir(parents=True, exist_ok=True)
    copied = 0
    for f in src.iterdir():
        if not f.is_file() or f.suffix.lower() not in FONT_EXTS:
            continue
        low = f.name.lower()
        if any(low.startswith(p) for p in WANTED_FONT_PREFIXES):
            target = dst / f.name
            if not target.exists() or target.stat().st_size != f.stat().st_size:
                shutil.copy2(f, target)
            copied += 1
    if copied == 0:
        for f in src.iterdir():
            if f.is_file() and f.suffix.lower() in FONT_EXTS:
                target = dst / f.name
                if not target.exists():
                    shutil.copy2(f, target)
                copied += 1
    return copied


def _resolve_aspect(proj_json, cli_aspect):
    if cli_aspect and cli_aspect != 'auto':
        return cli_aspect
    asp = str((proj_json.get('format') or {}).get('aspect') or '16:9').strip()
    asp = asp.replace('：', ':').replace('x', ':').replace('×', ':')
    return '9:16' if asp == '9:16' else '16:9'


def _clear_work_dir(work_dir):
    """Safely remove contents of work_dir, unlinking fonts junction first if needed."""
    fonts = work_dir / 'fonts'
    if fonts.exists() and (fonts.is_symlink() or os.path.islink(fonts)):
        os.rmdir(fonts)
    elif fonts.exists():
        try:
            # On Windows, NTFS directory junctions report is_dir()=True and can be
            # removed safely with os.rmdir() without touching the target directory.
            if os.name == 'nt' and getattr(fonts.lstat(), 'st_reparse_tag', 0):
                os.rmdir(fonts)
        except OSError:
            pass
    for child in list(work_dir.iterdir()):
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def _detect_stage_vertical(index_html):
    p = Path(index_html)
    if not p.exists():
        return None
    text = p.read_text(encoding='utf-8', errors='replace')
    m = re.search(r'STAGE\s*=\s*\{\s*w\s*:\s*(\d+)\s*,\s*h\s*:\s*(\d+)', text)
    if not m:
        return False
    return int(m.group(2)) > int(m.group(1))


def cmd_prepare(args):
    proj = Path(args.project).resolve()
    skill = Path(args.skill).resolve()
    work = (proj / args.work).resolve() if not Path(args.work).is_absolute() else Path(args.work).resolve()

    new_film_mjs = skill / 'scripts' / 'new_film.mjs'
    if not new_film_mjs.is_file():
        raise SystemExit(f'wallstreet-explainer script not found: {new_film_mjs}')

    proj_json = _read_json(proj / 'project.json')
    if not isinstance(proj_json, dict):
        raise SystemExit(f'Missing or invalid Studio C project.json: {proj / "project.json"}')

    aspect = _resolve_aspect(proj_json, args.aspect)
    vertical = aspect == '9:16'

    if args.reset and work.exists():
        _clear_work_dir(work)

    index_html = work / 'index.html'
    if index_html.exists():
        cur_vert = _detect_stage_vertical(index_html)
        if cur_vert is not None and cur_vert != vertical:
            print(
                f'[warn] Existing {index_html} orientation (vertical={cur_vert}) '
                f'differs from target aspect {aspect}; pass --reset to rebuild.',
                file=sys.stderr,
            )
        _run(['node', str(new_film_mjs), str(work), '--sync'])
    else:
        if work.exists() and any(work.iterdir()):
            raise SystemExit(
                f'Work directory is non-empty without index.html: {work}. '
                f'Pass --reset to clear it or --work to specify a clean subdirectory.'
            )
        cmd = ['node', str(new_film_mjs), str(work)]
        if vertical:
            cmd.append('--vertical')
        _run(cmd)

    # Fonts fallback if new_film.mjs did not find local.json or <skill>/fonts
    fonts_dir = args.fonts_dir or os.environ.get('WALLSTREET_FONTS_DIR')
    if fonts_dir and not (work / 'fonts').exists():
        n_fonts = _copy_fonts(fonts_dir, work / 'fonts')
        print(f'[fonts] copied {n_fonts} font files -> {work / "fonts"}')
    elif not (work / 'fonts').exists():
        print('[warn] No fonts/ directory in work dir; pass --fonts-dir or set WALLSTREET_FONTS_DIR for exact typography.')

    ffmpeg_bin = _ffmpeg_bin(args.ffmpeg)
    ffprobe_bin = _ffprobe_bin(ffmpeg_bin)

    # 1. Convert 02-script/script.json & 03-voice/words.json -> work/script.json & work/timeline.json
    script_src = _read_json(proj / '02-script' / 'script.json')
    words_src = _read_json(proj / '03-voice' / 'words.json')
    if not isinstance(words_src, dict) or not words_src.get('lines'):
        raise SystemExit(f'Missing or empty 03-voice/words.json in {proj}')

    ws_lines = []
    say_by_id = {}
    gap_by_id = {}
    bite_by_id = {}
    if isinstance(script_src, dict):
        for ln in script_src.get('lines') or []:
            if isinstance(ln, dict) and ln.get('id'):
                lid = ln['id']
                if ln.get('say'):
                    say_by_id[lid] = ln['say']
                if 'gap' in ln or 'x_gap' in ln:
                    gap_by_id[lid] = float(ln.get('gap', ln.get('x_gap')))
                if 'bite' in ln:
                    bite_by_id[lid] = ln['bite']

    beats = []
    for ln in words_src['lines']:
        lid = ln['id']
        text = str(ln['text'])
        s = float(ln['start'])
        e = float(ln['end'])
        chars = _align_chars(text, ln.get('chars'), s, e)
        beats.append({
            'id': lid,
            'text': text,
            'start': round(s, 4),
            'end': round(e, 4),
            'wav': None,
            'chars': chars,
        })
        item = {'id': lid, 'text': text}
        if lid in say_by_id:
            item['say'] = say_by_id[lid]
        if lid in gap_by_id:
            item['gap'] = gap_by_id[lid]
        if lid in bite_by_id:
            item['bite'] = bite_by_id[lid]
        ws_lines.append(item)

    pre = round(beats[0]['start'], 4) if beats and 0.0 <= beats[0]['start'] <= 0.35 else 0.0
    ws_script = {'pre': pre, 'lines': ws_lines}
    if isinstance(script_src, dict):
        if isinstance(script_src.get('title'), str):
            ws_script['x_title'] = script_src['title']
        if isinstance(script_src.get('x_ws_title'), dict):
            ws_script['title'] = script_src['x_ws_title']
    _write_json(work / 'script.json', ws_script)

    # Copy voice audio & optional presenter video into work/voice/
    voice_dir = work / 'voice'
    voice_dir.mkdir(parents=True, exist_ok=True)
    host_audio_rel = None
    fps = 30

    audio_rel = words_src.get('audio') or '03-voice/voice.wav'
    audio_path = proj / audio_rel
    if audio_path.is_file():
        dst_voice = voice_dir / ('voice' + audio_path.suffix.lower())
        shutil.copy2(audio_path, dst_voice)
        host_audio_rel = f'voice/{dst_voice.name}'

    video_rel = words_src.get('video')
    host_video_dst = None
    if video_rel:
        video_path = proj / video_rel
        if video_path.is_file():
            host_video_dst = voice_dir / ('host' + video_path.suffix.lower())
            shutil.copy2(video_path, host_video_dst)
            vinfo = _probe_video(host_video_dst, ffprobe_bin)
            fps = vinfo['fps']
            if not host_audio_rel:
                host_audio_rel = f'voice/{host_video_dst.name}'

    if not host_audio_rel:
        raise SystemExit(f'Neither audio nor video file found from words.json in {proj}')

    raw_dur = float(words_src.get('duration') or 0.0)
    last_end = beats[-1]['end'] if beats else 0.0
    duration = round(max(raw_dur, last_end) + float(args.tail), 4)

    timeline = {
        'fps': fps,
        'duration': duration,
        'pre': pre,
        'title': None,
        'beats': beats,
        'inserts': [],
        'host': {'src': host_audio_rel, 'offset': 0},
    }
    _write_json(work / 'timeline.json', timeline)

    # Optional presenter frame extraction
    counts_path = work / 'assets' / 'clips' / 'counts.json'
    counts = _read_json(counts_path, {}) or {}
    if args.extract_host and host_video_dst and host_video_dst.is_file():
        host_frames = work / 'assets' / 'clips' / 'host'
        host_frames.mkdir(parents=True, exist_ok=True)
        for old in host_frames.glob('*.jpg'):
            old.unlink()
        _run([
            ffmpeg_bin, '-v', 'error', '-y', '-i', str(host_video_dst),
            '-vf', 'scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2',
            '-q:v', '2', '-threads', '4', str(host_frames / '%04d.jpg'),
        ])
        counts['host'] = len(list(host_frames.glob('*.jpg')))
        print(f'[host] extracted {counts["host"]} frames at {fps} fps -> assets/clips/host/')

    # 2. Convert 04-assets/sources.json -> work/assets/img/, work/sfx/, work/assets/footage/
    sources = _read_json(proj / '04-assets' / 'sources.json')
    assets_index = {'spec': 'studio/1', 'aspect': aspect, 'items': []}
    if isinstance(sources, dict) and isinstance(sources.get('items'), list):
        img_dir = work / 'assets' / 'img'
        sfx_dir = work / 'sfx'
        ftg_dir = work / 'assets' / 'footage'
        img_dir.mkdir(parents=True, exist_ok=True)
        sfx_dir.mkdir(parents=True, exist_ok=True)
        ftg_dir.mkdir(parents=True, exist_ok=True)

        used_names = set()
        for idx, it in enumerate(sources['items'], 1):
            if not isinstance(it, dict) or it.get('x_unused'):
                continue
            rel_file = it.get('file')
            if not rel_file:
                continue
            src_file = proj / rel_file
            if not src_file.is_file():
                print(f'[warn] Asset file missing, skipped: {rel_file}', file=sys.stderr)
                continue
            kind = it.get('kind', 'image')
            base_id = _safe_id(it.get('id') or src_file.stem or f'asset_{idx:02d}')
            stem = base_id
            n = 2
            while (kind, stem + src_file.suffix.lower()) in used_names:
                stem = f'{base_id}_{n}'
                n += 1
            used_names.add((kind, stem + src_file.suffix.lower()))

            if kind == 'image':
                dst = img_dir / (stem + src_file.suffix.lower())
                shutil.copy2(src_file, dst)
                work_rel = f'assets/img/{dst.name}'
            elif kind == 'audio':
                dst = sfx_dir / (stem + src_file.suffix.lower())
                shutil.copy2(src_file, dst)
                work_rel = f'sfx/{dst.name}'
            elif kind == 'video':
                dst = ftg_dir / (stem + src_file.suffix.lower())
                shutil.copy2(src_file, dst)
                work_rel = f'assets/footage/{dst.name}'
                if args.extract_clips:
                    clip_dir = work / 'assets' / 'clips' / stem
                    clip_dir.mkdir(parents=True, exist_ok=True)
                    for old in clip_dir.glob('*.jpg'):
                        old.unlink()
                    _run([
                        ffmpeg_bin, '-v', 'error', '-y', '-i', str(dst),
                        '-vf', 'fps=30,scale=1920:-2', '-q:v', '2', '-threads', '4',
                        str(clip_dir / '%04d.jpg'),
                    ])
                    counts[stem] = len(list(clip_dir.glob('*.jpg')))
            else:
                continue

            assets_index['items'].append({
                'id': it.get('id') or stem,
                'kind': kind,
                'source': rel_file.replace('\\', '/'),
                'work_path': work_rel,
                'for': it.get('for') or [],
                'src_url': it.get('src_url'),
                'license': it.get('license'),
                'author': it.get('author'),
                'note': it.get('note'),
            })

    _write_json(counts_path, counts)
    _write_json(work / 'assets' / 'assets_index.json', assets_index)

    print(f'[prepare] ok: {work}')
    print(f'  aspect={aspect}  fps={fps}  duration={duration:.3f}s  beats={len(beats)}  assets={len(assets_index["items"])}')
    print(f'  voice={host_audio_rel}')
    print('  next: edit 05-edit/shots.md & 05-edit/work/film.js, then run render.mjs (--check / --sheet / --video) and mix.py')


def _measure_ebur128(media_path, ffmpeg_bin):
    res = _run([
        ffmpeg_bin, '-nostdin', '-hide_banner', '-i', str(media_path),
        '-af', 'ebur128=peak=true', '-f', 'null', '-',
    ], check=False)
    lufs_m = re.findall(r'I:\s*(-?[\d.]+)\s*LUFS', res.stderr)
    peak_m = re.findall(r'Peak:\s*(-?[\d.]+)\s*dBFS', res.stderr)
    lufs = float(lufs_m[-1]) if lufs_m else None
    peak = float(peak_m[-1]) if peak_m else None
    return lufs, peak


def _measure_blackdetect(media_path, ffmpeg_bin):
    res = _run([
        ffmpeg_bin, '-nostdin', '-hide_banner', '-i', str(media_path),
        '-vf', 'blackdetect=d=0.5:pix_th=0.08', '-an', '-f', 'null', '-',
    ], check=False)
    return len(re.findall(r'black_start', res.stderr))


def _loudnorm_two_pass(src_audio, dst_wav, duration, target_lufs, target_tp, ffmpeg_bin, threads):
    # Pass 1: measure stats on the target duration slice
    flt1 = (
        f'aresample=48000,aformat=channel_layouts=stereo,'
        f'apad=whole_dur={duration:.4f},atrim=0:{duration:.4f},'
        f'loudnorm=I={target_lufs}:TP={target_tp}:LRA=11:print_format=json'
    )
    res1 = _run([
        ffmpeg_bin, '-nostdin', '-hide_banner', '-i', str(src_audio),
        '-af', flt1, '-f', 'null', '-',
    ])
    blocks = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', res1.stderr, flags=re.S)
    if not blocks:
        raise SystemExit(f'loudnorm pass 1 failed to output JSON stats for {src_audio}')
    stats = json.loads(blocks[-1])

    # Pass 2: linear normalization with exact measured parameters
    flt2 = (
        f'aresample=48000,aformat=channel_layouts=stereo,'
        f'apad=whole_dur={duration:.4f},atrim=0:{duration:.4f},'
        f'loudnorm=I={target_lufs}:TP={target_tp}:LRA=11:'
        f'measured_I={stats["input_i"]}:measured_LRA={stats["input_lra"]}:'
        f'measured_TP={stats["input_tp"]}:measured_thresh={stats["input_thresh"]}:'
        f'offset={stats["target_offset"]}:linear=true:print_format=summary'
    )
    _run([
        ffmpeg_bin, '-v', 'error', '-y', '-i', str(src_audio),
        '-af', flt2, '-ar', '48000', '-ac', '2', '-threads', str(threads),
        str(dst_wav),
    ])


def _pick_visual(work, cli_visual):
    if cli_visual:
        p = Path(cli_visual)
        if not p.is_absolute():
            p = (work / p) if (work / p).exists() else p.resolve()
        if not p.is_file():
            raise SystemExit(f'Visual video not found: {p}')
        return p
    out_dir = work / 'out'
    for name in ('visual_1080.mp4', 'visual_720.mp4'):
        cand = out_dir / name
        if cand.is_file():
            return cand
    mp4s = sorted(out_dir.glob('visual_*.mp4'), key=lambda x: x.stat().st_mtime, reverse=True) if out_dir.is_dir() else []
    if mp4s:
        return mp4s[0]
    raise SystemExit(f'No rendered visual_*.mp4 found in {out_dir}; run render.mjs --video first.')


def _pick_audio(proj, work, cli_audio):
    if cli_audio:
        p = Path(cli_audio)
        if not p.is_absolute():
            p = (work / p) if (work / p).exists() else (proj / p)
        if not p.is_file():
            raise SystemExit(f'Audio file not found: {p}')
        return p
    for cand in (work / 'mix_master.wav', work / 'voice' / 'voice.wav', proj / '03-voice' / 'voice.wav'):
        if cand.is_file():
            return cand
    raise SystemExit(f'No audio found (checked mix_master.wav and voice.wav) for {proj}')


def cmd_pack(args):
    proj = Path(args.project).resolve()
    work = (proj / args.work).resolve() if not Path(args.work).is_absolute() else Path(args.work).resolve()
    out_path = (proj / args.out).resolve() if not Path(args.out).is_absolute() else Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg_bin = _ffmpeg_bin(args.ffmpeg)
    ffprobe_bin = _ffprobe_bin(ffmpeg_bin)

    visual = _pick_visual(work, args.visual)
    audio = _pick_audio(proj, work, args.audio)
    vinfo = _probe_video(visual, ffprobe_bin)
    if not vinfo['has_video'] or vinfo['duration'] <= 0:
        raise SystemExit(f'Invalid visual video: {visual}')

    in_lufs, in_peak = _measure_ebur128(audio, ffmpeg_bin)
    need_norm = (
        args.force_loudnorm
        or in_lufs is None
        or abs(in_lufs - args.target_lufs) > 0.6
        or (in_peak is not None and in_peak > -1.4)
    )

    mux_audio = audio
    tmp_wav = work / 'out' / '_pack_norm.wav'
    if need_norm:
        tmp_wav.parent.mkdir(parents=True, exist_ok=True)
        _loudnorm_two_pass(
            audio, tmp_wav, vinfo['duration'],
            args.target_lufs, args.target_tp, ffmpeg_bin, args.threads,
        )
        mux_audio = tmp_wav

    _run([
        ffmpeg_bin, '-v', 'error', '-y',
        '-i', str(visual),
        '-i', str(mux_audio),
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'copy',
        '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '2',
        '-shortest', '-movflags', '+faststart',
        '-threads', str(args.threads),
        str(out_path),
    ])

    if tmp_wav.exists() and not args.keep_temp:
        try:
            tmp_wav.unlink()
        except OSError:
            pass

    finfo = _probe_video(out_path, ffprobe_bin)
    out_lufs, out_peak = _measure_ebur128(out_path, ffmpeg_bin)
    black_n = _measure_blackdetect(out_path, ffmpeg_bin)

    report = {
        'film': str(out_path.relative_to(proj)).replace('\\', '/') if out_path.is_relative_to(proj) else str(out_path),
        'visual_src': str(visual.relative_to(proj)).replace('\\', '/') if visual.is_relative_to(proj) else str(visual),
        'audio_src': str(audio.relative_to(proj)).replace('\\', '/') if audio.is_relative_to(proj) else str(audio),
        'normalized': need_norm,
        'duration': round(finfo['duration'], 3),
        'width': finfo['width'],
        'height': finfo['height'],
        'lufs': round(out_lufs, 2) if out_lufs is not None else None,
        'true_peak_dbfs': round(out_peak, 2) if out_peak is not None else None,
        'black_frames': black_n,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main(argv=None):
    _configure_stdio()
    ap = argparse.ArgumentParser(
        prog='wallstreet-explainer.py',
        description='Studio C <-> wallstreet-explainer format conversion adapter',
    )
    sp = ap.add_subparsers(dest='cmd', required=True)

    p = sp.add_parser('prepare', help='Convert Studio C 02/03/04 outputs into 05-edit/work/')
    p.add_argument('project', help='Path to Studio C project root')
    p.add_argument('--skill', required=True, help='Path to wallstreet-explainer skill directory')
    p.add_argument('--work', default='05-edit/work', help='Working directory (relative to project or absolute)')
    p.add_argument('--aspect', default='auto', choices=['auto', '16:9', '9:16'], help='Target aspect ratio')
    p.add_argument('--fonts-dir', default=None, help='Directory containing BebasNeue/AlimamaShuHeiTi/MiSans/Montserrat fonts')
    p.add_argument('--extract-host', action='store_true', help='Extract 03-voice/host.mp4 frames into assets/clips/host/')
    p.add_argument('--extract-clips', action='store_true', help='Extract 04-assets videos into 30fps assets/clips/<id>/')
    p.add_argument('--tail', type=float, default=0.0, help='Extra tail seconds appended to timeline duration')
    p.add_argument('--reset', action='store_true', help='Clear existing work directory before initializing')
    p.add_argument('--ffmpeg', default=None, help='Path to ffmpeg binary (default: FFMPEG env or PATH)')

    q = sp.add_parser('pack', help='Mux rendered video + audio with -14 LUFS normalization into 05-edit/film.mp4')
    q.add_argument('project', help='Path to Studio C project root')
    q.add_argument('--work', default='05-edit/work', help='Working directory (relative to project or absolute)')
    q.add_argument('--visual', default=None, help='Rendered silent video (default: auto visual_1080.mp4 / visual_720.mp4)')
    q.add_argument('--audio', default=None, help='Mixed audio (default: mix_master.wav -> voice.wav)')
    q.add_argument('--out', default='05-edit/film.mp4', help='Output mp4 path (relative to project or absolute)')
    q.add_argument('--target-lufs', type=float, default=-14.0, help='Target integrated loudness in LUFS')
    q.add_argument('--target-tp', type=float, default=-1.8, help='Target true peak ceiling in dBTP')
    q.add_argument('--force-loudnorm', action='store_true', help='Always run two-pass loudnorm')
    q.add_argument('--threads', type=int, default=4, help='ffmpeg thread limit (default: 4)')
    q.add_argument('--keep-temp', action='store_true', help='Keep temporary normalized wav file')
    q.add_argument('--ffmpeg', default=None, help='Path to ffmpeg binary (default: FFMPEG env or PATH)')

    args = ap.parse_args(argv)
    if args.cmd == 'prepare':
        cmd_prepare(args)
    elif args.cmd == 'pack':
        cmd_pack(args)


if __name__ == '__main__':
    main()
