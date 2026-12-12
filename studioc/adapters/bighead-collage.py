# -*- coding: utf-8 -*-
"""Studio C (spec: studio/1) <-> bighead-collage 格式转换与回写脚本（仅用 Python 标准库 + ffmpeg/ffprobe）。

用法：
  python adapters/bighead-collage.py prepare <项目目录> [--skill <bighead-collage目录>] [--work <工作目录>] [--fps 30] [--force-scaffold]
  python adapters/bighead-collage.py finalize <项目目录> [--work <工作目录>] [--visual <mp4>] [--audio <wav>] [--out <mp4>] [--target-lufs -14.0] [--target-tp -1.5] [--crf 21] [--skip-loudnorm]
  python adapters/bighead-collage.py measure <视频文件>
"""
import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

ADAPTER_DIR = Path(__file__).resolve().parent
STUDIOC_ROOT = ADAPTER_DIR.parent
ENGINE_FILES = ('stage.js', 'acts.js', 'look.css')
FONT_FILES = ('Anton-Regular.ttf', 'NotoSansSC-VF.ttf', 'SmileySans-Oblique.ttf')

INDEX_HTML = (
    '<!doctype html><html><head><meta charset="utf-8">'
    '<link rel="stylesheet" href="a/look.css"></head>\n'
    '<body><script src="a/stage.js"></script><script src="a/acts.js"></script>'
    '<script src="scene.js"></script></body></html>\n'
)

SCENE_STUB = (
    '// 画面：一场一个小舞台。时间一律从 timeline.json 取（STAGE.at / STAGE.beat），不手填秒数。\n'
    'const {scene, word, row, captions, sfx, TX, LOOK, at, beat, W, H, kf, spline, clamp} = STAGE;\n'
    'const {person, actor, drop, rise, slap, dust, shakeOf, ring_, out, plus} = ACTS;\n'
)


# ── 加速（2026-12-12）：视频优先用显卡压，用不了自动退回 CPU（libx264），画质一样 ──
# 环境变量 RENDER_ENC=libx264（或 h264_nvenc / h264_amf / h264_qsv / h264_videotoolbox）指定编码器，不自动试
def enc_args(enc, crf, preset="medium", cap=None):
    """同一个画质档（crf）在各编码器上的参数。实测（1080×1920，SSIM/PSNR）：nvenc -cq N 画质 ≥ libx264 -crf N；amf 要 qp = N-2 才追平。
    cap = 码率上限（比如 "16M"），不给就不限"""
    q = int(crf); buf = f"{2 * int(cap[:-1])}M" if cap else None
    if enc == "h264_nvenc":
        return ["-c:v", enc, "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(q), "-b:v", "0", "-maxrate", cap or "200M", "-bufsize", buf or "400M", "-bf", "3", "-profile:v", "high"]
    if enc == "h264_amf": return ["-c:v", enc, "-quality", "quality", "-rc", "cqp", "-qp_i", str(q - 2), "-qp_p", str(q - 2), "-qp_b", str(q - 2)]
    if enc == "h264_qsv": return ["-c:v", enc, "-preset", "veryslow", "-global_quality", str(q - 2)]
    if enc == "h264_videotoolbox": return ["-c:v", enc, "-q:v", str(round(100 - 2 * q)), "-allow_sw", "0"]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(q)] + (["-maxrate", cap, "-bufsize", buf] if cap else [])


def pick_encoder(ff="ffmpeg"):
    """按 N卡 → A卡 → Intel核显 → Mac → CPU 的顺序，真的拿每个编码器压 8 帧试，压得出来才用（只看 ffmpeg -encoders 不可靠）。
    结果写进环境变量，子进程继承：每段编码器一样，才能无损拼接"""
    if os.environ.get("RENDER_ENC"): return os.environ["RENDER_ENC"]
    order = ["h264_nvenc", "h264_amf", "h264_qsv"] + (["h264_videotoolbox"] if sys.platform == "darwin" else [])
    def ok(e):
        try:
            return subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=640x360:r=30", "-frames:v", "8", *enc_args(e, 18),
                                   "-pix_fmt", "yuv420p", "-f", "null", "-"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode == 0
        except Exception: return False
    os.environ["RENDER_ENC"] = next((e for e in order if ok(e)), "libx264")
    return os.environ["RENDER_ENC"]


def read_json(path: Path):
    if not path.is_file():
        raise SystemExit(f'找不到文件：{path}')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except ValueError as ex:
        raise SystemExit(f'JSON 格式错误：{path}（{ex}）')


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    os.replace(tmp, path)


def safe_stem(name: str, fallback: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', '_', str(name or '')).strip('._')
    return cleaned or fallback


def resolve_skill_dir(explicit: str | None) -> Path:
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    candidates.extend([
        STUDIOC_ROOT / 'modules' / '05-edit' / 'bighead-collage',
        STUDIOC_ROOT.parent / 'bighead-collage',
    ])
    for cand in candidates:
        c = cand.resolve()
        if (c / 'scripts' / 'stage.js').is_file():
            return c
    tried = '、'.join(str(c) for c in candidates)
    raise SystemExit(f'找不到 bighead-collage 目录（需包含 scripts/stage.js），已查找：{tried}；请通过 --skill 指定。')


def align_chars_to_text(text: str, raw_chars, start: float, end: float):
    """把 Studio C words.json 的 chars ([字, 起, 止]) 转为 bighead-collage 的 [[字, 起], ...] 且保证与 text 逐字等长。"""
    seq = []
    for item in raw_chars or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            ch = str(item[0])
            t0 = float(item[1])
            for sub in ch:
                seq.append((sub, t0))

    if len(seq) == len(text) and ''.join(c for c, _ in seq) == text:
        times = [t0 for _, t0 in seq]
    else:
        times = [None] * len(text)
        if seq:
            sm = difflib.SequenceMatcher(None, list(text), [c for c, _ in seq], autojunk=False)
            for blk in sm.get_matching_blocks():
                for k in range(blk.size):
                    times[blk.a + k] = seq[blk.b + k][1]
        known = [i for i, v in enumerate(times) if v is not None]
        if not known:
            n = max(1, len(text))
            span = max(0.0, end - start)
            times = [start + span * i / n for i in range(len(text))]
        else:
            for i in range(len(times)):
                if times[i] is None:
                    prev_i = max((k for k in known if k < i), default=None)
                    next_i = min((k for k in known if k > i), default=None)
                    if prev_i is None:
                        times[i] = max(start, times[next_i] - 0.08 * (next_i - i))
                    elif next_i is None:
                        times[i] = min(end, times[prev_i] + 0.08 * (i - prev_i))
                    else:
                        frac = (i - prev_i) / max(1, next_i - prev_i)
                        times[i] = times[prev_i] + (times[next_i] - times[prev_i]) * frac

    out = []
    prev_t = max(0.0, float(start))
    for i, ch in enumerate(text):
        t_val = float(times[i])
        if i == 0:
            t_val = max(0.0, t_val)
        else:
            t_val = max(prev_t, t_val)
        prev_t = t_val
        out.append([ch, round(t_val, 4)])
    return out


def ensure_mono_48k_wav(src: Path, dst: Path) -> float:
    """将配音转为 48kHz 单声道 16-bit PCM WAV，并返回实际时长（秒）。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    need_ffmpeg = True
    if src.suffix.lower() == '.wav':
        try:
            with wave.open(str(src), 'rb') as wf:
                if wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == 48000:
                    need_ffmpeg = False
        except wave.Error:
            need_ffmpeg = True
    if need_ffmpeg:
        subprocess.run(
            ['ffmpeg', '-v', 'error', '-y', '-i', str(src), '-vn', '-ar', '48000', '-ac', '1', '-sample_fmt', 's16', str(dst)],
            check=True,
        )
    else:
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
    with wave.open(str(dst), 'rb') as wf:
        return wf.getnframes() / float(wf.getframerate())


def slice_beat_wavs(main_wav: Path, voice_dir: Path, beats: list):
    """按句起止从 voice/main.wav 切出 voice/<id>.wav，供 verify.py --sync 等工具兼容读取。"""
    with wave.open(str(main_wav), 'rb') as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        sw = wf.getsampwidth()
        total_frames = wf.getnframes()
        raw = wf.readframes(total_frames)
    frame_bytes = nch * sw
    for i, bt in enumerate(beats):
        f0 = max(0, min(total_frames, int(round(bt['start'] * sr))))
        end_sec = beats[i + 1]['start'] if i + 1 < len(beats) else (total_frames / sr)
        f1 = max(f0 + int(0.02 * sr), min(total_frames, int(round(end_sec * sr))))
        if f1 > total_frames:
            f1 = total_frames
        if f0 >= f1:
            f0 = max(0, total_frames - int(0.02 * sr))
            f1 = total_frames
        seg = raw[f0 * frame_bytes: f1 * frame_bytes]
        out_wav = voice_dir / f"{bt['id']}.wav"
        with wave.open(str(out_wav), 'wb') as out_wf:
            out_wf.setnchannels(nch)
            out_wf.setsampwidth(sw)
            out_wf.setframerate(sr)
            out_wf.writeframes(seg)


def cmd_prepare(args):
    proj = Path(args.project).resolve()
    work = Path(args.work).resolve() if args.work else (proj / '05-edit' / 'work')
    skill = resolve_skill_dir(args.skill)

    pj = read_json(proj / 'project.json')
    script_sc = read_json(proj / '02-script' / 'script.json')
    words_sc = read_json(proj / '03-voice' / 'words.json')

    aspect = str((pj.get('format') or {}).get('aspect') or '9:16')
    if aspect != '9:16':
        print(f'! 注意：bighead-collage 默认按 9:16 竖屏设计，当前 project.json 画幅为 {aspect}', file=sys.stderr)

    # 1. 搭建脚手架（不污染原 skill 目录）
    a_dir = work / 'a'
    a_dir.mkdir(parents=True, exist_ok=True)
    for d in ('img', 'sfx', 'gen', 'voice', 'out'):
        (work / d).mkdir(parents=True, exist_ok=True)
    scripts_dir = skill / 'scripts'
    for fname in ENGINE_FILES:
        src = scripts_dir / fname
        if not src.is_file():
            raise SystemExit(f'原 skill 缺引擎文件：{src}')
        shutil.copy2(src, a_dir / fname)
    for fname in FONT_FILES:
        src = scripts_dir / 'fonts' / fname
        if src.is_file():
            shutil.copy2(src, a_dir / fname)
        else:
            print(f'! 提醒：未在 {scripts_dir / "fonts"} 找到字体 {fname}', file=sys.stderr)

    idx_path = work / 'index.html'
    if args.force_scaffold or not idx_path.is_file():
        idx_path.write_text(INDEX_HTML, encoding='utf-8', newline='\n')
    scene_path = work / 'scene.js'
    if args.force_scaffold or not scene_path.is_file():
        scene_path.write_text(SCENE_STUB, encoding='utf-8', newline='\n')

    # 2. 02-script/script.json -> work/script.json
    bh_lines = []
    for ln in script_sc.get('lines') or []:
        item = {'id': ln['id'], 'text': ln['text']}
        if ln.get('say'):
            item['say'] = ln['say']
        item['gap'] = float(ln.get('x_gap', script_sc.get('x_gap', 0.3)))
        if 'x_bite' in ln:
            item['bite'] = ln['x_bite']
        bh_lines.append(item)
    bh_script = {
        'pre': 0.0,
        'aspect': aspect,
        'title_text': script_sc.get('title') or pj.get('title') or '',
        'lines': bh_lines,
    }
    write_json(work / 'script.json', bh_script)

    # 3. 03-voice/words.json + voice.wav -> work/timeline.json + work/voice/main.wav
    audio_rel = words_sc.get('audio') or '03-voice/voice.wav'
    audio_src = (proj / audio_rel).resolve()
    if not audio_src.is_file():
        raise SystemExit(f'找不到配音文件：{audio_src}')
    main_wav = work / 'voice' / 'main.wav'
    wav_dur = ensure_mono_48k_wav(audio_src, main_wav)

    words_dur = float(words_sc.get('duration') or wav_dur)
    total_dur = round(max(words_dur, wav_dur), 4)

    beats = []
    for ln in words_sc.get('lines') or []:
        bid = str(ln['id'])
        text = str(ln['text'])
        s = round(float(ln['start']), 4)
        e = round(float(ln['end']), 4)
        chars = align_chars_to_text(text, ln.get('chars'), s, e)
        beats.append({
            'id': bid,
            'text': text,
            'start': s,
            'end': e,
            'wav': f'voice/{bid}.wav',
            'chars': chars,
        })
    if not beats:
        raise SystemExit('03-voice/words.json 的 lines 为空，无法生成 timeline.json')
    slice_beat_wavs(main_wav, work / 'voice', beats)

    timeline = {
        'fps': int(args.fps),
        'duration': total_dur,
        'aspect': aspect,
        'pre': 0.0,
        'voice_track': 'voice/main.wav',
        'beats': beats,
        'inserts': [],
    }
    write_json(work / 'timeline.json', timeline)

    # 4. 04-assets/sources.json -> work/img/, work/sfx/, work/SOURCES.txt, work/assets_manifest.json
    sources_path = proj / '04-assets' / 'sources.json'
    manifest = {'spec': 'studio/1', 'images': {}, 'audio': {}, 'video': {}}
    source_lines = ['# 素材来源汇总（由 adapters/bighead-collage.py 从 04-assets/sources.json 生成）', '']
    copied_img = copied_aud = 0
    if sources_path.is_file():
        src_obj = read_json(sources_path)
        used_names = {'image': set(), 'audio': set()}
        for idx, it in enumerate(src_obj.get('items') or [], 1):
            if not isinstance(it, dict) or it.get('x_unused'):
                continue
            kind = it.get('kind')
            rel_file = it.get('file')
            if not rel_file:
                continue
            src_file = (proj / rel_file).resolve()
            if not src_file.is_file():
                print(f'! 提醒：sources.json 指向的素材不存在，已跳过：{rel_file}', file=sys.stderr)
                continue
            raw_id = it.get('id') or src_file.stem
            base = safe_stem(raw_id, f'asset_{idx}')
            ext = src_file.suffix.lower() or '.bin'
            entry = {
                'id': str(raw_id),
                'source': rel_file,
                'for': it.get('for') or [],
                'src_url': it.get('src_url') or '',
                'license': it.get('license') or 'unknown',
                'author': it.get('author') or '',
                'note': it.get('note') or '',
            }
            if kind == 'image':
                name = base
                n = 2
                while f'{name}{ext}' in used_names['image']:
                    name = f'{base}_{n}'
                    n += 1
                used_names['image'].add(f'{name}{ext}')
                dst_file = work / 'img' / f'{name}{ext}'
                shutil.copy2(src_file, dst_file)
                anchor_src = src_file.with_suffix('.json')
                if anchor_src.is_file():
                    shutil.copy2(anchor_src, work / 'img' / f'{name}.json')
                    entry['anchor'] = f'img/{name}.json'
                entry['work_file'] = f'img/{name}{ext}'
                manifest['images'][str(raw_id)] = entry
                copied_img += 1
            elif kind == 'audio':
                name = base
                n = 2
                while f'{name}{ext}' in used_names['audio']:
                    name = f'{base}_{n}'
                    n += 1
                used_names['audio'].add(f'{name}{ext}')
                dst_file = work / 'sfx' / f'{name}{ext}'
                shutil.copy2(src_file, dst_file)
                entry['work_file'] = f'sfx/{name}{ext}'
                manifest['audio'][str(raw_id)] = entry
                copied_aud += 1
            elif kind == 'video':
                entry['work_file'] = rel_file
                manifest['video'][str(raw_id)] = entry
            source_lines.append(
                f"- [{kind}] {raw_id} -> {entry.get('work_file', rel_file)} | "
                f"出处: {entry['src_url']} | 授权: {entry['license']}"
                + (f" | 作者: {entry['author']}" if entry['author'] else '')
                + (f" | 备注: {entry['note']}" if entry['note'] else '')
            )
    (work / 'SOURCES.txt').write_text('\n'.join(source_lines) + '\n', encoding='utf-8', newline='\n')
    write_json(work / 'assets_manifest.json', manifest)

    print(
        f'准备完成：{work}\n'
        f'  画幅 {aspect} | {len(beats)} 句 | 时长 {total_dur:.2f}s | '
        f'图片 {copied_img} 个 | 音频 {copied_aud} 个\n'
        f'  下一步：编写 05-edit/shots.md 与 05-edit/work/scene.js，再运行 sfx / sfxlist / mix / frames'
    )
    return 0


def measure_video(video_path: Path) -> dict:
    pr = subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries',
         'format=duration,bit_rate:stream=codec_type,width,height,avg_frame_rate',
         '-of', 'json', str(video_path)],
        capture_output=True, text=True, encoding='utf-8', errors='replace', check=True,
    )
    info = json.loads(pr.stdout or '{}')
    streams = info.get('streams') or []
    vs = [s for s in streams if s.get('codec_type') == 'video']
    au = [s for s in streams if s.get('codec_type') == 'audio']
    dur = float((info.get('format') or {}).get('duration') or 0.0)
    w = vs[0].get('width') if vs else None
    h = vs[0].get('height') if vs else None
    fps = None
    if vs and vs[0].get('avg_frame_rate'):
        num, _, den = vs[0]['avg_frame_rate'].partition('/')
        if num.isdigit() and den.isdigit() and int(den) > 0:
            fps = round(int(num) / int(den), 3)

    lufs = None
    true_peak = None
    if au:
        r = subprocess.run(
            ['ffmpeg', '-nostdin', '-hide_banner', '-i', str(video_path),
             '-vn', '-af', 'ebur128=peak=true', '-f', 'null', '-'],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
        )
        m_i = re.findall(r'I:\s*(-?[\d.]+)\s*LUFS', r.stderr)
        if m_i:
            lufs = round(float(m_i[-1]), 2)
        m_pk = re.findall(r'Peak:\s*(-?[\d.]+)\s*dBFS', r.stderr)
        if m_pk:
            true_peak = round(float(m_pk[-1]), 2)

    rb = subprocess.run(
        ['ffmpeg', '-nostdin', '-hide_banner', '-i', str(video_path),
         '-vf', 'blackdetect=d=0.5:pix_th=0.08', '-an', '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    black_frames = len(re.findall(r'black_start:', rb.stderr))
    return {
        'file': str(video_path),
        'width': w,
        'height': h,
        'fps': fps,
        'duration': round(dur, 3),
        'lufs': lufs,
        'true_peak': true_peak,
        'black_frames': black_frames,
    }


def two_pass_loudnorm_filter(audio_input: Path, target_i: float, target_tp: float, target_lra: float = 11.0) -> str:
    """两遍 EBU R128 loudnorm 参数测算，保证短片也能精确落入 -14 ± 1 LUFS 与真峰值 ≤ -1 dBFS。"""
    p1 = subprocess.run(
        ['ffmpeg', '-nostdin', '-hide_banner', '-i', str(audio_input), '-vn',
         '-af', f'loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json',
         '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    blocks = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', p1.stderr, flags=re.S)
    if blocks:
        try:
            st = json.loads(blocks[-1])
            if all(st.get(k) not in (None, '-inf', 'inf', 'nan') for k in
                   ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset')):
                return (
                    f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"
                    f":measured_I={st['input_i']}:measured_TP={st['input_tp']}"
                    f":measured_LRA={st['input_lra']}:measured_thresh={st['input_thresh']}"
                    f":offset={st['target_offset']}:linear=true"
                )
        except ValueError:
            pass
    return f'loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}'


def pick_visual(work: Path) -> Path | None:
    out_dir = work / 'out'
    if not out_dir.is_dir():
        return None
    for name in ('visual_1920.mp4', 'visual_1080.mp4', 'visual_1280.mp4', 'visual_720.mp4'):
        p = out_dir / name
        if p.is_file():
            return p
    cands = sorted(out_dir.glob('visual_*.mp4'), key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0] if cands else None


def cmd_finalize(args):
    proj = Path(args.project).resolve()
    work = Path(args.work).resolve() if args.work else (proj / '05-edit' / 'work')
    out_film = Path(args.out).resolve() if args.out else (proj / '05-edit' / 'film.mp4')
    out_film.parent.mkdir(parents=True, exist_ok=True)

    visual = Path(args.visual).resolve() if args.visual else pick_visual(work)
    audio = Path(args.audio).resolve() if args.audio else (work / 'mix_master.wav')
    work_final = work / 'final.mp4'

    mux_mode = False
    if args.visual or args.audio:
        if not visual or not visual.is_file():
            raise SystemExit(f'找不到渲染画面文件：{visual}')
        if not audio or not audio.is_file():
            raise SystemExit(f'找不到混音文件：{audio}')
        mux_mode = True
    elif visual and visual.is_file() and audio.is_file():
        if not work_final.is_file() or max(visual.stat().st_mtime, audio.stat().st_mtime) >= work_final.stat().st_mtime:
            mux_mode = True
    elif not work_final.is_file():
        raise SystemExit(
            f'在 {work} 既未找到 out/visual_*.mp4 + mix_master.wav，也未找到 final.mp4；请先完成渲染与混音。'
        )

    tmp_out = out_film.with_suffix('.tmp.mp4')
    if mux_mode:
        af = (
            None
            if args.skip_loudnorm
            else two_pass_loudnorm_filter(audio, args.target_lufs, args.target_tp)
        )
        cmd = [
            'ffmpeg', '-v', 'error', '-y',
            '-i', str(visual), '-i', str(audio),
            '-map', '0:v:0', '-map', '1:a:0',
            *enc_args(pick_encoder('ffmpeg'), args.crf), '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart',
        ]
        if af:
            cmd += ['-af', af]
        cmd += ['-ar', '48000', '-c:a', 'aac', '-b:a', '192k', '-shortest', str(tmp_out)]
        subprocess.run(cmd, check=True)
        shutil.copy2(tmp_out, work_final)
    else:
        pre_stats = measure_video(work_final)
        need_norm = (
            not args.skip_loudnorm
            and (
                pre_stats['lufs'] is None
                or abs(pre_stats['lufs'] - args.target_lufs) > 0.9
                or (pre_stats['true_peak'] is not None and pre_stats['true_peak'] > -1.0)
            )
        )
        if need_norm:
            af = two_pass_loudnorm_filter(work_final, args.target_lufs, args.target_tp)
            subprocess.run(
                ['ffmpeg', '-v', 'error', '-y', '-i', str(work_final),
                 '-c:v', 'copy', '-movflags', '+faststart',
                 '-af', af, '-ar', '48000', '-c:a', 'aac', '-b:a', '192k', str(tmp_out)],
                check=True,
            )
        else:
            shutil.copy2(work_final, tmp_out)

    os.replace(tmp_out, out_film)

    stats = measure_video(out_film)
    # 抽一帧供 Studio C 进度页预览
    preview_t = max(0.5, min(stats['duration'] * 0.35, max(0.5, stats['duration'] - 0.5)))
    subprocess.run(
        ['ffmpeg', '-v', 'error', '-y', '-ss', f'{preview_t:.2f}', '-i', str(out_film),
         '-frames:v', '1', '-q:v', '3', str(work / 'frame_latest.jpg')],
        check=False,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


def cmd_measure(args):
    p = Path(args.video).resolve()
    if not p.is_file():
        raise SystemExit(f'找不到视频：{p}')
    print(json.dumps(measure_video(p), ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='Studio C <-> bighead-collage 格式转换与回写工具')
    sp = ap.add_subparsers(dest='cmd', required=True)

    p_prep = sp.add_parser('prepare', help='将 Studio C 项目文件转换为 05-edit/work/ 工程')
    p_prep.add_argument('project', help='Studio C 项目目录')
    p_prep.add_argument('--skill', help='bighead-collage 根目录（默认自动从 modules/05-edit/ 查找）')
    p_prep.add_argument('--work', help='中间工程目录（默认 <project>/05-edit/work）')
    p_prep.add_argument('--fps', type=int, default=30, help='目标帧率（默认 30）')
    p_prep.add_argument('--force-scaffold', action='store_true', help='强制覆盖 index.html 与 scene.js 模板')
    p_prep.set_defaults(func=cmd_prepare)

    p_fin = sp.add_parser('finalize', help='合成/响度归一并回写 05-edit/film.mp4')
    p_fin.add_argument('project', help='Studio C 项目目录')
    p_fin.add_argument('--work', help='中间工程目录（默认 <project>/05-edit/work）')
    p_fin.add_argument('--visual', help='指定无声画面 mp4（默认自动找 work/out/visual_*.mp4）')
    p_fin.add_argument('--audio', help='指定混音 wav（默认 work/mix_master.wav）')
    p_fin.add_argument('--out', help='输出成片路径（默认 <project>/05-edit/film.mp4）')
    p_fin.add_argument('--target-lufs', type=float, default=-14.0, help='目标综合响度 LUFS（默认 -14.0）')
    p_fin.add_argument('--target-tp', type=float, default=-1.5, help='目标真峰值 dBTP（默认 -1.5）')
    p_fin.add_argument('--crf', type=int, default=21, help='H.264 CRF（默认 21）')
    p_fin.add_argument('--skip-loudnorm', action='store_true', help='跳过两遍响度归一')
    p_fin.set_defaults(func=cmd_finalize)

    p_meas = sp.add_parser('measure', help='实测视频画幅、时长、响度、真峰值与黑屏段数')
    p_meas.add_argument('video', help='视频文件路径')
    p_meas.set_defaults(func=cmd_measure)

    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == '__main__':
    sys.exit(main())
