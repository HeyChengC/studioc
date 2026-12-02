# -*- coding: utf-8 -*-
"""混音：Studio C 配音/口播（03-voice/voice.wav 或 host.mp4）+ 原声插段 + sfx.json（音效、配乐）
→ 05-edit/work/mix_master.wav（两遍 loudnorm 精控 -14 LUFS，真峰值 ≤ -1.5 dBTP）。

用法：
  python scripts/mix.py <项目目录>                 # 写 <项目>/05-edit/work/mix_master.wav
  python scripts/mix.py <项目目录> --check         # 混完量各段与整条响度、真峰值
  python scripts/mix.py <项目目录> --mux           # 混完顺带与 visual_1080.mp4 封装成 05-edit/film.mp4
  python scripts/mix.py <项目目录> --mux <视频> --out-film <输出.mp4>

sfx.json（放在 05-edit/work/sfx.json，可选）：
{
  "dir": "sfx",
  "bed": {"file": "04-assets/audio/bgm_fit.wav", "gain": -15, "from_pre": false, "fade_in": 0.5, "lift_title": 1.8},
  "events": [
    {"file": "impact_low.wav", "at": ["l03", "7%"], "shift": -0.05, "peak": -13, "len": 1.2},
    {"file": "whoosh_soft.wav", "t": 4.9, "peak": -19, "len": 0.45}
  ]
}
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import studioc_io as io  # noqa: E402


def audio_peak(ff, path):
    out = subprocess.run(
        [ff, '-nostdin', '-hide_banner', '-i', str(path), '-af', 'volumedetect', '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='ignore',
    ).stderr
    m = re.search(r'max_volume:\s*(-?[\d.]+)\s*dB', out)
    return float(m.group(1)) if m else 0.0


def two_pass_loudnorm(ff, raw_wav: Path, out_wav: Path, target_i=-14.0, target_tp=-1.5, target_lra=11.0):
    """两遍 EBU R128 loudnorm：短片也能精准命中 -14 ± 0.5 LUFS 且真峰值不超标。"""
    p1 = subprocess.run(
        [
            ff, '-nostdin', '-hide_banner', '-i', str(raw_wav),
            '-af', f'loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json',
            '-f', 'null', '-',
        ],
        capture_output=True, text=True, encoding='utf-8', errors='ignore',
    )
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', p1.stderr, re.S)
    stats = None
    if m:
        try:
            stats = json.loads(m.group(0))
        except ValueError:
            stats = None

    use_linear = False
    if stats:
        try:
            inp_i = float(stats.get('input_i', '-inf'))
            inp_tp = float(stats.get('input_tp', '-inf'))
            if inp_i > -60.0 and inp_tp > -60.0:
                use_linear = True
        except ValueError:
            use_linear = False

    if use_linear:
        af = (
            f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:"
            f"measured_I={stats['input_i']}:measured_LRA={stats['input_lra']}:"
            f"measured_TP={stats['input_tp']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}:linear=true"
        )
    else:
        af = f'loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}'

    subprocess.run(
        [ff, '-nostdin', '-v', 'error', '-y', '-i', str(raw_wav), '-af', af, '-ar', '48000', '-ac', '2', str(out_wav)],
        check=True,
    )


def measure_ebur128(ff, wav: Path, start=None, dur=None):
    cmd = [ff, '-nostdin', '-hide_banner']
    if start is not None:
        cmd += ['-ss', f'{start:.3f}']
    if dur is not None:
        cmd += ['-t', f'{dur:.3f}']
    cmd += ['-i', str(wav), '-af', 'ebur128=peak=true', '-f', 'null', '-']
    err = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='ignore').stderr
    mi = re.findall(r'I:\s*(-?[\d.]+)\s*LUFS', err)
    mp = re.findall(r'Peak:\s*(-?[\d.inf]+)\s*dBFS', err)
    lufs = float(mi[-1]) if mi else None
    pk = float(mp[-1]) if mp and mp[-1] not in ('-inf', 'inf') else None
    return lufs, pk


def main():
    ap = argparse.ArgumentParser(description='wallstreet 05-edit 混音器（Studio C 原生）')
    ap.add_argument('target', help='Studio C 项目目录或 05-edit/work 目录')
    ap.add_argument('--check', action='store_true', help='混完量响度与真峰值')
    ap.add_argument('--out', help='输出 wav 路径（默认 05-edit/work/mix_master.wav）')
    ap.add_argument('--mux', nargs='?', const='AUTO', help='混完封装成片（可传视频路径，默认自动找 visual_1080.mp4）')
    ap.add_argument('--out-film', help='封装后的成片路径（默认 05-edit/film.mp4）')
    args = ap.parse_args()

    ff = io.get_ffmpeg()
    ctx = io.load_context(args.target)
    work_dir = ctx['work_dir']
    proj_dir = ctx['proj_dir']
    T = ctx['timeline']
    if not T:
        sys.exit(f'找不到时间线（03-voice/words.json 或 05-edit/work/timeline.json）：{args.target}')

    work_dir.mkdir(parents=True, exist_ok=True)
    sfx_path = work_dir / 'sfx.json'
    X = io.load_json(sfx_path, {'events': []}) or {'events': []}
    sfx_dir = io.resolve_path(X.get('dir', 'sfx'), work_dir, proj_dir)
    DUR = float(T['duration'])
    PRE = float(T.get('pre', 0.0) or 0.0)
    BT = {b['id']: b for b in T.get('beats', [])}

    def cue(bid, word=''):
        b = BT[bid]
        if not word:
            return float(b['start'])
        k = b['text'].index(word)
        return float(b['chars'][k][1])

    ins, flt, voice = [], [], []
    n = 0

    # 1. 人声轨：Studio C 优先用 03-voice/voice.wav（已精修的干净 48k 人声）；其次 host.mp4 原声；最后兼容旧分句 wav
    voice_single = None
    voice_offset = 0.0
    voice_gain = 0.0
    use_hp = False

    if T.get('audio'):
        cand = io.resolve_path(T['audio'], work_dir, proj_dir)
        if cand.is_file():
            voice_single = cand
            use_hp = bool(T.get('host') or T.get('video'))
    if not voice_single and T.get('host') and isinstance(T['host'], dict) and T['host'].get('src'):
        cand = io.resolve_path(T['host']['src'], work_dir, proj_dir)
        if cand.is_file():
            voice_single = cand
            voice_offset = float(T['host'].get('offset', 0.0) or 0.0)
            voice_gain = float(T['host'].get('gain_db', 0.0) or 0.0)
            use_hp = True
    if not voice_single and T.get('video'):
        cand = io.resolve_path(T['video'], work_dir, proj_dir)
        if cand.is_file():
            voice_single = cand
            use_hp = True

    if voice_single:
        ins += ['-i', str(voice_single)]
        ms = max(0, int(round(voice_offset * 1000)))
        hp = 'highpass=f=70,' if use_hp else ''
        flt.append(
            f'[{n}:a]aresample=48000,aformat=channel_layouts=stereo,{hp}'
            f'volume={voice_gain}dB,adelay={ms}|{ms}[v{n}]'
        )
        voice.append(f'[v{n}]')
        n += 1
    else:
        for b in T.get('beats', []):
            if not b.get('wav'):
                continue
            cand = io.resolve_path(b['wav'], work_dir, proj_dir)
            if not cand.is_file():
                continue
            ins += ['-i', str(cand)]
            ms = max(0, int(round(float(b['start']) * 1000)))
            flt.append(f'[{n}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[v{n}]')
            voice.append(f'[v{n}]')
            n += 1

    # 2. 原声插段（如有）
    bites_dir = work_dir / 'voice' / 'bites'
    for it in T.get('inserts') or []:
        for p in it.get('parts') or []:
            bites_dir.mkdir(parents=True, exist_ok=True)
            src_p = io.resolve_path(p['src'], work_dir, proj_dir)
            wav = bites_dir / f"{src_p.stem}_{p['in']:.2f}_{p['dur']:.2f}.wav"
            if not wav.exists():
                subprocess.run(
                    [ff, '-nostdin', '-v', 'error', '-y', '-ss', f"{p['in']:.3f}", '-t', f"{p['dur']:.3f}",
                     '-i', str(src_p), '-vn', '-ac', '2', '-ar', '48000', str(wav)],
                    check=True,
                )
            ins += ['-i', str(wav)]
            ms = max(0, int(round(float(p['start']) * 1000)))
            flt.append(
                f"[{n}:a]volume={p.get('gain_db', 0)}dB,afade=t=in:d=0.03,"
                f"afade=t=out:st={max(0.0, float(p['dur']) - 0.08):.3f}:d=0.08,adelay={ms}|{ms}[v{n}]"
            )
            voice.append(f'[v{n}]')
            n += 1

    if not voice:
        sys.exit('找不到任何人声输入（请检查 03-voice/voice.wav 或 03-voice/host.mp4）')

    flt.append(''.join(voice) + f'amix=inputs={len(voice)}:normalize=0,apad=whole_dur={DUR:.4f}[voice]')
    flt.append('[voice]asplit=2[vmain][vkey]')

    # 3. 音效事件
    sl = []
    peak_cache = {}
    for k, e in enumerate(X.get('events') or []):
        f = io.resolve_path(e['file'], work_dir, proj_dir, extra_dirs=(sfx_dir,))
        if not f.is_file():
            print('缺音效（跳过）：', e['file'])
            continue
        t = cue(*e['at']) if 'at' in e else float(e.get('t', 0.0))
        t = max(0.0, t + float(e.get('shift', 0.0)))
        if f not in peak_cache:
            peak_cache[f] = audio_peak(ff, f)
        g = float(e.get('peak', -20.0)) - peak_cache[f]
        ln = e.get('len')
        ins += ['-i', str(f)]
        ms = int(round(t * 1000))
        tr = f"atrim=0:{ln},afade=t=out:st={max(0.0, float(ln) - 0.25):.3f}:d=0.25," if ln else ''
        flt.append(f'[{n}:a]aresample=48000,aformat=channel_layouts=stereo,{tr}volume={g:.2f}dB,adelay={ms}|{ms}[s{k}]')
        sl.append(f'[s{k}]')
        n += 1

    mix = ['[vv]']
    flt.append('[vmain]aformat=channel_layouts=stereo,volume=2dB[vv]')
    if sl:
        flt.append(''.join(sl) + f'amix=inputs={len(sl)}:normalize=0[sfx]')
        mix.append('[sfx]')

    # 4. 配乐（自动侧链给人声让路；支持 04-assets/audio/ 或 work/sfx/）
    bed = X.get('bed')
    if isinstance(bed, dict) and bed.get('file'):
        bed_file = io.resolve_path(bed['file'], work_dir, proj_dir, extra_dirs=(sfx_dir,))
        if not bed_file.is_file():
            print('缺配乐（跳过）：', bed['file'])
            flt.append('[vkey]anullsink')
        else:
            off = max(0.0, cue(*bed['at']) + float(bed.get('shift', 0.0))) if 'at' in bed else (PRE if bed.get('from_pre', True) else 0.0)
            L = max(0.1, DUR - off)
            ts, te = (float(T['title']['start']) - off, float(T['title']['end']) - off) if T.get('title') else (-9.0, -9.0)
            up = f"if(between(t,{ts - 0.3:.2f},{te + 0.1:.2f}),{bed.get('lift_title', 1.9)},1)"
            fade_in = float(bed.get('fade_in', 0.6))
            fade_out = min(1.4, L * 0.4)
            ins += ['-stream_loop', '-1', '-i', str(bed_file)]
            flt.append(
                f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{L:.3f},"
                f"volume={bed.get('gain', -15)}dB,volume='{up}':eval=frame,"
                f"afade=t=in:d={fade_in:.2f},afade=t=out:st={max(0.0, L - fade_out):.2f}:d={fade_out:.2f},"
                f"adelay={int(off * 1000)}|{int(off * 1000)}[m0]"
            )
            n += 1
            flt.append('[vkey]aformat=channel_layouts=stereo[key]')
            flt.append('[m0][key]sidechaincompress=threshold=0.06:ratio=3:attack=60:release=450:makeup=1[music]')
            mix.append('[music]')
    else:
        flt.append('[vkey]anullsink')

    flt.append(''.join(mix) + f'amix=inputs={len(mix)}:normalize=0,atrim=0:{DUR:.4f}[raw]')

    out_wav = Path(args.out).resolve() if args.out else (work_dir / 'mix_master.wav')
    raw_wav = work_dir / '_mix_raw_tmp.wav'
    subprocess.run(
        [ff, '-nostdin', '-v', 'error', '-y', *ins, '-filter_complex', ';'.join(flt),
         '-map', '[raw]', '-ar', '48000', '-ac', '2', str(raw_wav)],
        check=True,
    )
    try:
        two_pass_loudnorm(ff, raw_wav, out_wav)
    finally:
        if raw_wav.exists():
            raw_wav.unlink()

    print(f'混音完成：{out_wav}（{DUR:.2f}s，音效 {len(sl)} 个）')

    if args.check:
        tot_i, tot_pk = measure_ebur128(ff, out_wav)
        st_i, _ = measure_ebur128(ff, out_wav, 0.0, min(2.0, DUR))
        print(f'整条响度：{tot_i} LUFS，真峰值：{tot_pk} dBFS（底线：-14±1 LUFS，峰值 ≤ -1.0 dBFS）')
        print(f'开头 2 秒：{st_i} LUFS')
        beats = T.get('beats') or []
        if beats:
            b = beats[len(beats) // 2]
            bi, _ = measure_ebur128(ff, out_wav, float(b['start']), max(0.4, float(b['end']) - float(b['start'])))
            print(f"中段人声 {b['id']}：{bi} LUFS")
        for it in T.get('inserts') or []:
            ii, _ = measure_ebur128(ff, out_wav, float(it['start']), max(0.4, float(it['end']) - float(it['start'])))
            print(f"原声插段 {it['id']}：{ii} LUFS")

    if args.mux:
        if args.mux == 'AUTO':
            vid = work_dir / 'out' / 'visual_1080.mp4'
            if not vid.is_file():
                vid = work_dir / 'out' / 'visual_720.mp4'
        else:
            vid = Path(args.mux).resolve()
        if not vid.is_file():
            sys.exit(f'找不到无声画面用于封装：{vid}')
        film_out = Path(args.out_film).resolve() if args.out_film else (
            (ctx['edit_dir'] / 'film.mp4') if ctx['is_project'] else (work_dir / 'out' / 'film.mp4')
        )
        film_out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                ff, '-nostdin', '-v', 'error', '-y',
                '-i', str(vid), '-i', str(out_wav),
                '-map', '0:v:0', '-map', '1:a:0',
                '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
                '-shortest', '-movflags', '+faststart', str(film_out),
            ],
            check=True,
        )
        print(f'封装完成：{film_out}')


if __name__ == '__main__':
    main()
