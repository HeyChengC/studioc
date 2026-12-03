# -*- coding: utf-8 -*-
"""Studio C (studio/1) <-> comic-scroll-explainer 格式转换脚本。

只做纯机械转换与成片回写，不改动原 skill 仓库任何文件：
  prep: 02-script/script.json + 03-voice/words.json + 04-assets/sources.json
        -> 05-edit/work/film/ (index.html, tokens.json, assets/, assets_manifest.json,
           subs.js, 可选新建 film.js 脚手架) + 05-edit/work/voice/ (chars.json, subs.json)
  post: 05-edit/work/film/renders/raw.mp4 + 03-voice/voice.wav (+ 可选 BGM)
        -> 两遍 EBU R128 响度归一 (-14 LUFS, TP <= -1.5 dBFS) -> 05-edit/film.mp4

用法：
  python adapters/comic-scroll-explainer.py prep <proj> [--skill-dir <dir>] [--theme sea|dog]
      [--film-tokens <json>] [--accent #HEX] [--accent-dark #HEX] [--accent-light #HEX]
      [--lead 0.2] [--max-chars 14] [--inject-film]
  python adapters/comic-scroll-explainer.py post <proj> [--raw <mp4>] [--voice <wav>]
      [--bgm <audio>] [--bgm-db -19] [--offset 0.0] [--target-lufs -14.0] [--target-tp -1.5]
      [--out <mp4>] [--no-loudnorm]
"""
import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

PUNCT = set('，。：、！？“”"‘’「」『』；;,.!?()（）《》【】…—- \t\r\n\u3000')
SOFT_BREAK = '是在把被都还要去和与跟就也一'
DEFAULT_SKILL_REL = Path('modules') / '05-edit' / 'comic-scroll-explainer'


def _configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def _read_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def _write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def _deep_merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _resolve_skill_dir(arg):
    if arg:
        p = Path(arg).resolve()
        if not (p / 'engine' / 'index.html').is_file():
            raise SystemExit(f'skill 目录缺少 engine/index.html: {p}')
        return p
    studio_root = Path(__file__).resolve().parent.parent
    candidates = [
        studio_root / DEFAULT_SKILL_REL,
        studio_root.parent / 'comic-scroll-explainer',
    ]
    for cand in candidates:
        if (cand / 'engine' / 'index.html').is_file():
            return cand.resolve()
    raise SystemExit('找不到 comic-scroll-explainer 目录，请通过 --skill-dir 指定')


def _img_size(path):
    """纯标准库读取 PNG / GIF / JPEG / WEBP 像素尺寸，读不到再回退 Pillow。"""
    p = Path(path)
    try:
        with open(p, 'rb') as f:
            head = f.read(32)
            if len(head) >= 24 and head[:8] == b'\x89PNG\r\n\x1a\n':
                w, h = struct.unpack('>II', head[16:24])
                return int(w), int(h)
            if len(head) >= 10 and head[:6] in (b'GIF87a', b'GIF89a'):
                w, h = struct.unpack('<HH', head[6:10])
                return int(w), int(h)
            if len(head) >= 30 and head[:4] == b'RIFF' and head[8:12] == b'WEBP':
                chunk = head[12:16]
                if chunk == b'VP8X':
                    w = 1 + int.from_bytes(head[24:27], 'little')
                    h = 1 + int.from_bytes(head[27:30], 'little')
                    return w, h
                if chunk == b'VP8 ' and head[23:26] == b'\x9d\x01\x2a':
                    w, h = struct.unpack('<HH', head[26:30])
                    return w & 0x3FFF, h & 0x3FFF
                if chunk == b'VP8L' and head[20] == 0x2F:
                    bits = struct.unpack('<I', head[21:25])[0]
                    return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if head[:2] == b'\xff\xd8':
                f.seek(2)
                while True:
                    b = f.read(1)
                    if not b:
                        break
                    while b == b'\xff':
                        b = f.read(1)
                    if not b:
                        break
                    marker = b[0]
                    if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                        continue
                    seg_len_b = f.read(2)
                    if len(seg_len_b) < 2:
                        break
                    seg_len = struct.unpack('>H', seg_len_b)[0]
                    if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        sof = f.read(5)
                        if len(sof) == 5:
                            h, w = struct.unpack('>HH', sof[1:5])
                            return int(w), int(h)
                        break
                    f.seek(max(0, seg_len - 2), os.SEEK_CUR)
    except OSError:
        pass
    try:
        from PIL import Image
        with Image.open(p) as im:
            return int(im.width), int(im.height)
    except Exception:
        return 512, 512


def _nchar(text):
    return sum(1 for c in text if c not in PUNCT)


def _hard_split(piece, max_chars):
    out = []
    p = piece.strip()
    while _nchar(p) > max_chars:
        n = _nchar(p)
        best, best_score = None, 1e9
        for cut in range(4, len(p) - 2):
            left = _nchar(p[:cut])
            if left == 0 or left > max_chars or n - left > max_chars + 4:
                continue
            score = (
                abs(left - n / 2.0)
                - (3.0 if p[cut] in SOFT_BREAK else 0.0)
                - (2.0 if p[cut - 1] in '的了' else 0.0)
                + (6.0 if p[cut] in '的了着过' else 0.0)
            )
            if score < best_score:
                best, best_score = cut, score
        if best is None:
            # 按有效字数硬切
            cnt = 0
            best = len(p)
            for idx, ch in enumerate(p):
                if ch not in PUNCT:
                    cnt += 1
                if cnt >= max_chars:
                    best = idx + 1
                    break
        out.append(p[:best].strip())
        p = p[best:].strip()
    if p:
        out.append(p)
    return out


def _split_line_display(text, max_chars):
    """按 comic-scroll-explainer 字幕规矩切行：<= max_chars 字，保留问号，去其余句末标点。"""
    cleaned = re.sub(r'\s+', ' ', str(text or '').strip())
    if not cleaned:
        return []
    merged = []
    for sent in re.split(r'(?<=[。！？!?])', cleaned):
        sent = sent.strip()
        if not sent:
            continue
        is_q = sent.endswith('？') or sent.endswith('?')
        core = sent.rstrip('。！？!?.')
        raw_parts = [
            re.sub(r'[“”"「」『』]', '', p).strip()
            for p in re.split(r'[，、：；,;]', core)
        ]
        parts = [p for p in raw_parts if _nchar(p) > 0]
        if not parts:
            continue
        lines = []
        for p in parts:
            lines.extend(_hard_split(p, max_chars))
        for j, ln in enumerate(lines):
            if j > 0 and _nchar(ln) <= 3 and merged and _nchar(merged[-1]) + _nchar(ln) <= max_chars:
                merged[-1] = merged[-1] + ' ' + ln
            elif j == 0 and _nchar(ln) <= 2 and len(lines) > 1:
                lines[1] = ln + ' ' + lines[1]
            else:
                merged.append(ln)
        if is_q and merged:
            merged[-1] = merged[-1] + '？'
    return [re.sub(r'\s+', ' ', m).strip() for m in merged if m.strip()]


def _normalize_line_chars(line):
    """返回本句非标点字符列表 [(char, t0, t1), ...]。"""
    l_start = float(line.get('start', 0.0))
    l_end = float(line.get('end', l_start))
    raw_chars = line.get('chars') or []
    non_punc = []
    for idx, item in enumerate(raw_chars):
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        ch = str(item[0])
        if ch in PUNCT:
            continue
        t0 = float(item[1])
        if len(item) >= 3 and isinstance(item[2], (int, float)):
            t1 = float(item[2])
        else:
            nxt = None
            for nxt_it in raw_chars[idx + 1:]:
                if isinstance(nxt_it, (list, tuple)) and len(nxt_it) >= 2 and isinstance(nxt_it[1], (int, float)):
                    nxt = float(nxt_it[1])
                    break
            t1 = nxt if nxt is not None and nxt >= t0 else l_end
        non_punc.append((ch, t0, max(t0, t1)))
    if not non_punc:
        text_chars = [c for c in str(line.get('text', '')) if c not in PUNCT]
        n = max(1, len(text_chars))
        step = max(0.0, l_end - l_start) / n
        non_punc = [(c, l_start + i * step, l_start + (i + 1) * step) for i, c in enumerate(text_chars)]
    return non_punc


def _build_subs_and_chars(words_data, script_data, lead=0.2, max_chars=14):
    """将 studio/1 的 words.json 转为 comic-scroll-explainer 的 chars.json 与 subs.json。"""
    script_text_by_id = {}
    if isinstance(script_data, dict):
        for l in script_data.get('lines') or []:
            if isinstance(l, dict) and l.get('id'):
                script_text_by_id[l['id']] = l.get('text') or ''

    duration = float(words_data.get('duration') or 0.0)
    flat_chars = []
    subs = []

    for line in words_data.get('lines') or []:
        lid = line.get('id') or ''
        disp_text = line.get('text') or script_text_by_id.get(lid, '')
        l_start = float(line.get('start', 0.0))
        l_end = float(line.get('end', l_start))
        non_punc = _normalize_line_chars(line)
        for ch, t0, t1 in non_punc:
            flat_chars.append({'c': ch, 't': round(t0, 3), 'end': round(t1, 3), 'line_id': lid})

        chunks = _split_line_display(disp_text, max_chars)
        if not chunks:
            continue
        total_chunk_chars = sum(_nchar(c) for c in chunks)
        cursor = 0
        for chunk in chunks:
            nc = max(1, _nchar(chunk))
            if non_punc and total_chunk_chars == len(non_punc):
                first_t = non_punc[cursor][1]
                last_t = non_punc[min(len(non_punc) - 1, cursor + nc - 1)][2]
            elif non_punc:
                # 字符数略有出入时按比例映射到本句 chars
                i0 = min(len(non_punc) - 1, int(round(cursor * len(non_punc) / max(1, total_chunk_chars))))
                i1 = min(len(non_punc) - 1, max(i0, int(round((cursor + nc) * len(non_punc) / max(1, total_chunk_chars))) - 1))
                first_t = non_punc[i0][1]
                last_t = non_punc[i1][2]
            else:
                frac0 = cursor / max(1, total_chunk_chars)
                frac1 = (cursor + nc) / max(1, total_chunk_chars)
                first_t = l_start + (l_end - l_start) * frac0
                last_t = l_start + (l_end - l_start) * frac1
            cursor += nc
            subs.append({
                'line_id': lid,
                's': chunk,
                'text': chunk,
                'first_char_t': round(first_t, 3),
                'last_char_t': round(last_t, 3),
            })

    # 行首提前 lead 秒，确保单调递增；行尾与下一行首无缝相接
    for i, s in enumerate(subs):
        a = round(max(0.0, s['first_char_t'] - lead), 3)
        if i > 0 and a <= subs[i - 1]['a']:
            a = round(subs[i - 1]['a'] + 0.05, 3)
        s['a'] = a
    for i, s in enumerate(subs):
        if i + 1 < len(subs):
            s['b'] = subs[i + 1]['a']
        else:
            tail = round(s['last_char_t'] + 0.4, 3)
            s['b'] = round(min(duration, tail) if duration > s['a'] else tail, 3)

    return flat_chars, subs


def _safe_asset_id(raw_id, fallback_stem, used):
    key = re.sub(r'[^A-Za-z0-9_]+', '_', str(raw_id or fallback_stem)).strip('_') or 'asset'
    if key[0].isdigit():
        key = 'a_' + key
    base, n = key, 2
    while key in used:
        key = f'{base}_{n}'
        n += 1
    used.add(key)
    return key


def _copy_assets(proj, film_dir):
    """04-assets/sources.json -> 05-edit/work/film/assets/ + assets_manifest.json + audio_manifest.json。"""
    src_json = proj / '04-assets' / 'sources.json'
    assets_dir = film_dir / 'assets'
    assets_dir.mkdir(parents=True, exist_ok=True)
    img_manifest = {}
    audio_manifest = []
    if not src_json.is_file():
        return img_manifest, audio_manifest

    data = _read_json(src_json)
    used_ids = set()
    used_names = set()
    for it in data.get('items') or []:
        if not isinstance(it, dict) or it.get('x_unused'):
            continue
        rel_file = it.get('file')
        if not rel_file:
            continue
        src_path = proj / rel_file
        if not src_path.is_file():
            print(f'! 跳过不存在的素材: {rel_file}', file=sys.stderr)
            continue
        kind = it.get('kind')
        if kind == 'image':
            aid = _safe_asset_id(it.get('id'), src_path.stem, used_ids)
            dst_name = src_path.name
            if dst_name.lower() in used_names:
                dst_name = f'{aid}{src_path.suffix.lower()}'
            used_names.add(dst_name.lower())
            dst_path = assets_dir / dst_name
            shutil.copy2(src_path, dst_path)
            w, h = _img_size(dst_path)
            img_manifest[aid] = {
                'src': f'assets/{dst_name}',
                'w': w,
                'h': h,
            }
        elif kind == 'audio':
            audio_manifest.append({
                'id': it.get('id') or src_path.stem,
                'file': rel_file.replace('\\', '/'),
                'for': it.get('for') or [],
                'note': it.get('note') or '',
            })
    return img_manifest, audio_manifest


def _subs_js_payload(subs):
    compact = [{'a': s['a'], 'b': s['b'], 's': s['s']} for s in subs]
    return json.dumps(compact, ensure_ascii=False)


def _starter_film_js(title, dur, theme, img_manifest, subs):
    assets_js = json.dumps(img_manifest, ensure_ascii=False, indent=2)
    subs_js = _subs_js_payload(subs)
    safe_title = json.dumps(title or '未命名漫画片', ensure_ascii=False)
    return f"""/* {title}：{theme} 主题，{dur:.2f} 秒。由 Studio C 转换层生成脚手架，请按 shots.md 编写每一页格子与动作。 */
(function () {{
'use strict';
const {{ W, H, g, path, rect, circle, ellipse, text, cam, keys, seg, E, ease, ss, lerp, clamp, rng, n2 }} = Q;
const K = QK, C = QC, T = () => Q.T;

/* STUDIO_ASSETS_BEGIN */
const A = {assets_js};
/* STUDIO_ASSETS_END */

/* STUDIO_SUBS_BEGIN */
const SUBS = {subs_js};
/* STUDIO_SUBS_END */

const P1a = [25, 25, 1030, 560], P1b = [25, 605, 1030, 1290];
const CAM = [{{ t: 0, x: 540, y: 960, zoom: 1 }}];

Q.film({{
  dur: {dur:.3f}, fps: 30, theme: {json.dumps(theme)}, assets: A,
  draw(t) {{
    let w = '';
    w += K.panel(t, P1a, K.speedlines(t, P1a, {{ ry: .66 }}) + K.title(t, [
      {{ y: 290, size: 96, segs: [{{ s: {safe_title} }}] }}
    ], {{ font: {json.dumps('round' if theme == 'sea' else 'sans')} }}));
    w += K.panel(t, P1b, (lt) => '', {{ in: 'none' }});
    return {{ cam: cam(CAM, t), shake: [], world: w, ui: K.subtitle(t, SUBS) }};
  }},
}});
}})();
"""


def _inject_film_markers(film_js_path, img_manifest, subs, dur):
    """若 film.js 包含 STUDIO_*_BEGIN/END 标记，机械更新 SUBS / A / dur，不触碰导演手写逻辑。"""
    src = film_js_path.read_text(encoding='utf-8')
    changed = False
    subs_block = f'/* STUDIO_SUBS_BEGIN */\nconst SUBS = {_subs_js_payload(subs)};\n/* STUDIO_SUBS_END */'
    new_src, n1 = re.subn(r'/\* STUDIO_SUBS_BEGIN \*/.*?/\* STUDIO_SUBS_END \*/', lambda _: subs_block, src, flags=re.S)
    if n1:
        src, changed = new_src, True
    assets_block = f'/* STUDIO_ASSETS_BEGIN */\nconst A = {json.dumps(img_manifest, ensure_ascii=False, indent=2)};\n/* STUDIO_ASSETS_END */'
    new_src, n2 = re.subn(r'/\* STUDIO_ASSETS_BEGIN \*/.*?/\* STUDIO_ASSETS_END \*/', lambda _: assets_block, src, flags=re.S)
    if n2:
        src, changed = new_src, True
    if changed:
        film_js_path.write_text(src, encoding='utf-8', newline='\n')
    return changed


def cmd_prep(args):
    proj = Path(args.proj).resolve()
    skill_dir = _resolve_skill_dir(args.skill_dir)

    pj = _read_json(proj / 'project.json')
    aspect = (pj.get('format') or {}).get('aspect')
    if aspect and aspect != '9:16':
        print(f'! 注意：comic-scroll-explainer 引擎固定输出 1080x1920（9:16），当前项目 format.aspect 为 {aspect}', file=sys.stderr)

    script_path = proj / '02-script' / 'script.json'
    words_path = proj / '03-voice' / 'words.json'
    if not words_path.is_file():
        raise SystemExit(f'缺少 03-voice/words.json: {words_path}')
    script_data = _read_json(script_path) if script_path.is_file() else {}
    words_data = _read_json(words_path)

    dur = float(words_data.get('duration') or 0.0)
    if dur <= 0:
        raise SystemExit('03-voice/words.json 缺少有效的 duration')

    work_dir = proj / '05-edit' / 'work'
    film_dir = work_dir / 'film'
    voice_dir = work_dir / 'voice'
    audio_dir = work_dir / 'audio'
    for d in (film_dir, film_dir / 'assets', voice_dir, audio_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. index.html
    shutil.copy2(skill_dir / 'engine' / 'index.html', film_dir / 'index.html')

    # 2. tokens.json（skill tokens + 可选 film 色板覆盖）
    tokens = _read_json(skill_dir / 'tokens.json')
    if args.film_tokens:
        ft = _read_json(Path(args.film_tokens))
        tokens = _deep_merge(tokens, ft)
    film_overrides = {}
    for flag, key in (
        ('accent', 'accent'),
        ('accent_dark', 'accent_dark'),
        ('accent_light', 'accent_light'),
        ('blue', 'blue'),
        ('blue_dark', 'blue_dark'),
        ('blue_light', 'blue_light'),
    ):
        val = getattr(args, flag, None)
        if val:
            film_overrides[key] = val
    if film_overrides:
        tokens = _deep_merge(tokens, {'film': film_overrides})
    _write_json(film_dir / 'tokens.json', tokens)

    # 3. 字幕与逐字时间轴
    flat_chars, subs = _build_subs_and_chars(words_data, script_data, lead=args.lead, max_chars=args.max_chars)
    _write_json(voice_dir / 'chars.json', flat_chars)
    _write_json(voice_dir / 'subs.json', subs)
    (film_dir / 'subs.js').write_text(
        '/* 由 Studio C 转换层生成 */\nwindow.STUDIO_SUBS = ' + _subs_js_payload(subs) + ';\n',
        encoding='utf-8',
        newline='\n',
    )

    # 4. 素材搬运与尺寸清点
    img_manifest, audio_manifest = _copy_assets(proj, film_dir)
    _write_json(film_dir / 'assets_manifest.json', img_manifest)
    _write_json(audio_dir / 'audio_manifest.json', audio_manifest)

    # 5. film.js 脚手架或标记段注入
    film_js = film_dir / 'film.js'
    title = script_data.get('title') or pj.get('title') or proj.name
    created_scaffold = False
    injected = False
    if not film_js.is_file():
        film_js.write_text(_starter_film_js(title, dur, args.theme, img_manifest, subs), encoding='utf-8', newline='\n')
        created_scaffold = True
    elif args.inject_film:
        injected = _inject_film_markers(film_js, img_manifest, subs, dur)

    # 6. 记录交接元信息
    voice_rel = words_data.get('audio') or '03-voice/voice.wav'
    meta = {
        'spec': 'studio/1',
        'adapter': 'comic-scroll-explainer',
        'title': title,
        'duration': round(dur, 3),
        'theme': args.theme,
        'voice_audio': voice_rel,
        'subs_count': len(subs),
        'chars_count': len(flat_chars),
        'image_assets': len(img_manifest),
        'audio_assets': len(audio_manifest),
        'film_dir': '05-edit/work/film',
    }
    _write_json(work_dir / 'meta.json', meta)

    print(f'prep 完成：{film_dir}')
    print(f'  时长：{dur:.3f}s | 字幕：{len(subs)} 行（最长 {max((_nchar(s["s"]) for s in subs), default=0)} 字）| 图片素材：{len(img_manifest)} 张 | 音频素材：{len(audio_manifest)} 条')
    if created_scaffold:
        print('  已新建 film.js 脚手架（请按 05-edit/shots.md 编写分镜页面与动作）')
    elif injected:
        print('  已按标记段更新 film.js 中的 SUBS 与 A')
    return 0


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0:
        raise SystemExit(f'命令失败（code={r.returncode}）：{" ".join(map(str, cmd))}\n{r.stderr[-800:]}')
    return r


def _probe_media(path):
    r = _run([
        'ffprobe', '-v', 'error',
        '-show_entries', 'format=duration:stream=codec_type,width,height,r_frame_rate',
        '-of', 'json', str(path),
    ])
    info = json.loads(r.stdout)
    dur = float((info.get('format') or {}).get('duration') or 0.0)
    vs = [s for s in info.get('streams') or [] if s.get('codec_type') == 'video']
    au = [s for s in info.get('streams') or [] if s.get('codec_type') == 'audio']
    w = vs[0].get('width') if vs else None
    h = vs[0].get('height') if vs else None
    fps = vs[0].get('r_frame_rate') if vs else None
    return {'duration': dur, 'width': w, 'height': h, 'fps': fps, 'has_audio': bool(au)}


def _measure_ebur128(path):
    r = subprocess.run(
        ['ffmpeg', '-nostdin', '-hide_banner', '-i', str(path), '-af', 'ebur128=peak=true', '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    lufs_m = re.findall(r'I:\s*(-?[\d.]+) LUFS', r.stderr)
    pk_m = re.findall(r'Peak:\s*(-?[\d.]+) dBFS', r.stderr)
    return (float(lufs_m[-1]) if lufs_m else None), (float(pk_m[-1]) if pk_m else None)


def _count_black(path):
    r = subprocess.run(
        ['ffmpeg', '-nostdin', '-hide_banner', '-i', str(path), '-vf', 'blackdetect=d=0.5:pix_th=0.08', '-an', '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    return len(re.findall(r'black_start', r.stderr))


def _two_pass_loudnorm(src_wav, dst_wav, target_i=-14.0, target_tp=-1.5, target_lra=11.0):
    """两遍 EBU R128 响度归一，确保成片精准落在 -14 ± 1 LUFS 且真峰值 <= -1 dBFS。"""
    p1 = subprocess.run(
        [
            'ffmpeg', '-nostdin', '-hide_banner', '-y', '-i', str(src_wav),
            '-af', f'loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json',
            '-f', 'null', '-',
        ],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    if p1.returncode != 0:
        raise SystemExit(f'loudnorm pass 1 失败：\n{p1.stderr[-600:]}')
    m = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', p1.stderr, flags=re.S)
    if not m:
        # 极短或异常信号回退单遍
        _run([
            'ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src_wav),
            '-af', f'loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}',
            '-ar', '48000', '-ac', '2', str(dst_wav),
        ])
        return
    st = json.loads(m[-1])
    af = (
        f'loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:linear=true'
        f':measured_I={st["input_i"]}:measured_LRA={st["input_lra"]}'
        f':measured_TP={st["input_tp"]}:measured_thresh={st["input_thresh"]}'
        f':offset={st["target_offset"]}'
    )
    _run([
        'ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src_wav),
        '-af', af, '-ar', '48000', '-ac', '2', str(dst_wav),
    ])


def cmd_post(args):
    proj = Path(args.proj).resolve()
    film_dir = proj / '05-edit' / 'work' / 'film'
    audio_work = proj / '05-edit' / 'work' / 'audio'
    audio_work.mkdir(parents=True, exist_ok=True)

    # 1. 找渲染视频
    raw_mp4 = Path(args.raw).resolve() if args.raw else None
    if raw_mp4 is None:
        for cand in (film_dir / 'renders' / 'raw.mp4', film_dir / 'renders' / 'final.mp4', film_dir / 'renders' / 'av.mp4'):
            if cand.is_file():
                raw_mp4 = cand
                break
    if raw_mp4 is None or not raw_mp4.is_file():
        raise SystemExit(f'找不到渲染输出视频，请先运行 engine/render.py 或通过 --raw 指定：{film_dir / "renders"}')

    vinfo = _probe_media(raw_mp4)
    vdur = vinfo['duration']
    if vdur <= 0:
        raise SystemExit(f'无法读取视频时长：{raw_mp4}')

    # 2. 找人声音轨
    if args.voice:
        voice_path = Path(args.voice).resolve()
    else:
        words_p = proj / '03-voice' / 'words.json'
        w_audio = _read_json(words_p).get('audio') if words_p.is_file() else None
        voice_path = (proj / w_audio).resolve() if w_audio else (proj / '03-voice' / 'voice.wav').resolve()
    if not voice_path.is_file():
        raise SystemExit(f'找不到配音文件：{voice_path}')

    # 3. 合成中间音轨（人声 + 可选 BGM，截齐视频时长）
    mixed_wav = audio_work / 'mixed.wav'
    off = float(args.offset or 0.0)
    voice_in = (
        ['-itsoffset', f'{off:.3f}', '-i', str(voice_path)] if off > 0
        else (['-ss', f'{-off:.3f}', '-i', str(voice_path)] if off < 0 else ['-i', str(voice_path)])
    )
    if args.bgm:
        bgm_path = Path(args.bgm).resolve()
        if not bgm_path.is_file():
            raise SystemExit(f'找不到配乐文件：{bgm_path}')
        fade_st = max(0.0, vdur - 1.2)
        fc = (
            f'[0:a]aresample=48000,aformat=channel_layouts=stereo,apad[v];'
            f'[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={args.bgm_db}dB,'
            f'afade=t=out:st={fade_st:.3f}:d=1.0[b];'
            f'[v][b]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,'
            f'atrim=0:{vdur:.3f}[out]'
        )
        _run([
            'ffmpeg', '-nostdin', '-v', 'error', '-y',
            *voice_in, '-stream_loop', '-1', '-i', str(bgm_path),
            '-filter_complex', fc, '-map', '[out]', '-ar', '48000', '-ac', '2', str(mixed_wav),
        ])
    else:
        _run([
            'ffmpeg', '-nostdin', '-v', 'error', '-y',
            *voice_in,
            '-af', f'aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{vdur:.3f}',
            '-ar', '48000', '-ac', '2', str(mixed_wav),
        ])

    # 4. 响度归一
    final_wav = audio_work / 'final_norm.wav'
    if args.no_loudnorm:
        shutil.copy2(mixed_wav, final_wav)
    else:
        _two_pass_loudnorm(mixed_wav, final_wav, target_i=args.target_lufs, target_tp=args.target_tp)

    # 5. 无损复用视频流 + 封装成片 -> 05-edit/film.mp4
    out_mp4 = Path(args.out).resolve() if args.out else (proj / '05-edit' / 'film.mp4')
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    _run([
        'ffmpeg', '-nostdin', '-v', 'error', '-y',
        '-i', str(raw_mp4), '-i', str(final_wav),
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
        '-t', f'{vdur:.3f}', '-movflags', '+faststart', str(out_mp4),
    ])

    # 6. 自测底线指标
    out_info = _probe_media(out_mp4)
    lufs, peak = _measure_ebur128(out_mp4)
    blacks = _count_black(out_mp4)
    report = {
        'film': str(out_mp4),
        'duration': round(out_info['duration'], 3),
        'width': out_info['width'],
        'height': out_info['height'],
        'fps': out_info['fps'],
        'lufs': lufs,
        'true_peak_dbfs': peak,
        'black_frames': blacks,
    }
    _write_json(proj / '05-edit' / 'work' / 'post_metrics.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    _configure_stdio()
    ap = argparse.ArgumentParser(description='Studio C <-> comic-scroll-explainer 格式转换工具')
    sp = ap.add_subparsers(dest='cmd', required=True)

    p_prep = sp.add_parser('prep', help='调用前：将 Studio C 标准文件转为 comic-scroll-explainer 工程目录')
    p_prep.add_argument('proj', help='Studio C 项目根目录')
    p_prep.add_argument('--skill-dir', help='comic-scroll-explainer 目录（默认 <studioc>/modules/05-edit/comic-scroll-explainer）')
    p_prep.add_argument('--theme', default='sea', choices=['sea', 'dog'], help='内置主题（默认 sea）')
    p_prep.add_argument('--film-tokens', help='可选：单条片色板 JSON（含 film 段）')
    p_prep.add_argument('--accent', help='覆盖第二强调色（如 #d8b44a）')
    p_prep.add_argument('--accent-dark', dest='accent_dark', help='覆盖第二强调暗色')
    p_prep.add_argument('--accent-light', dest='accent_light', help='覆盖第二强调亮色')
    p_prep.add_argument('--blue', help='覆盖 AI 蓝')
    p_prep.add_argument('--blue-dark', dest='blue_dark', help='覆盖 AI 蓝暗色')
    p_prep.add_argument('--blue-light', dest='blue_light', help='覆盖 AI 蓝亮色')
    p_prep.add_argument('--lead', type=float, default=0.2, help='字幕行首提前量（秒，默认 0.2）')
    p_prep.add_argument('--max-chars', dest='max_chars', type=int, default=14, help='单行字幕上限字数（默认 14）')
    p_prep.add_argument('--inject-film', dest='inject_film', action='store_true', help='更新已有 film.js 中的 STUDIO_SUBS/STUDIO_ASSETS 标记块')

    p_post = sp.add_parser('post', help='调用后：混音、响度归一并回写 05-edit/film.mp4')
    p_post.add_argument('proj', help='Studio C 项目根目录')
    p_post.add_argument('--raw', help='渲染视频路径（默认 05-edit/work/film/renders/raw.mp4）')
    p_post.add_argument('--voice', help='配音路径（默认读 03-voice/words.json 的 audio）')
    p_post.add_argument('--bgm', help='可选：配乐文件路径')
    p_post.add_argument('--bgm-db', dest='bgm_db', type=float, default=-19.0, help='配乐相对人声衰减 dB（默认 -19，建议 -17 到 -22）')
    p_post.add_argument('--offset', type=float, default=0.0, help='配音相对画面偏移秒（正数 = 声音晚进）')
    p_post.add_argument('--target-lufs', dest='target_lufs', type=float, default=-14.0, help='目标综合响度 LUFS（默认 -14.0）')
    p_post.add_argument('--target-tp', dest='target_tp', type=float, default=-1.5, help='目标真峰值 dBFS（默认 -1.5）')
    p_post.add_argument('--out', help='输出成片路径（默认 05-edit/film.mp4）')
    p_post.add_argument('--no-loudnorm', dest='no_loudnorm', action='store_true', help='跳过两遍响度归一')

    args = ap.parse_args(argv)
    if args.cmd == 'prep':
        return cmd_prep(args)
    if args.cmd == 'post':
        return cmd_post(args)
    return 2


if __name__ == '__main__':
    sys.exit(main())
