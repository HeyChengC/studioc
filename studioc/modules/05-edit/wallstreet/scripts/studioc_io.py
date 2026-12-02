# -*- coding: utf-8 -*-
"""Studio C 原生读写桥接（Python 侧）：让 05-edit/wallstreet 的所有脚本直接接受 Studio C 项目目录。

自动读取：
  - project.json（画幅、目标时长）
  - 02-script/script.json
  - 03-voice/words.json（[字, 起, 止] 兼容转换）与 [03-voice/host.mp4]
  - 04-assets/sources.json
同时兼容独立工作目录（仅含 timeline.json）。
"""
import json
import os
import subprocess
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent


def load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return default


def save_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def is_studio_project(target):
    return (Path(target).resolve() / 'project.json').is_file()


def get_ffmpeg():
    local = load_json(SKILL_DIR / 'scripts' / 'local.json', {}) or {}
    return os.environ.get('FFMPEG') or local.get('ffmpeg') or 'ffmpeg'


def get_ffprobe():
    local = load_json(SKILL_DIR / 'scripts' / 'local.json', {}) or {}
    if os.environ.get('FFPROBE'):
        return os.environ['FFPROBE']
    if local.get('ffprobe'):
        return local['ffprobe']
    ff = get_ffmpeg()
    if ff != 'ffmpeg':
        cand = str(ff).replace('ffmpeg', 'ffprobe')
        if os.path.exists(cand):
            return cand
    return 'ffprobe'


def ffprobe_media(path):
    p = Path(path)
    if not p.is_file():
        return None
    r = subprocess.run(
        [
            get_ffprobe(), '-v', 'error',
            '-show_entries', 'stream=codec_type,width,height,avg_frame_rate,r_frame_rate:format=duration',
            '-of', 'json', str(p),
        ],
        capture_output=True, text=True, encoding='utf-8', errors='ignore',
    )
    if r.returncode != 0 or not r.stdout:
        return None
    try:
        info = json.loads(r.stdout)
    except ValueError:
        return None
    vs = next((s for s in info.get('streams', []) if s.get('codec_type') == 'video'), None)
    au = next((s for s in info.get('streams', []) if s.get('codec_type') == 'audio'), None)

    def parse_fps(s):
        if not s or s == '0/0':
            return None
        if '/' in s:
            a, b = s.split('/', 1)
            if float(b) == 0:
                return None
            v = round(float(a) / float(b), 3)
            return int(round(v)) if abs(v - round(v)) < 0.01 else v
        v = float(s)
        return v if v > 0 else None

    fps = None
    if vs:
        fps = parse_fps(vs.get('avg_frame_rate')) or parse_fps(vs.get('r_frame_rate')) or 30
    return {
        'width': vs.get('width') if vs else None,
        'height': vs.get('height') if vs else None,
        'fps': fps,
        'duration': float((info.get('format') or {}).get('duration') or 0.0),
        'has_video': bool(vs),
        'has_audio': bool(au),
    }


def align_chars_to_text(text, raw_chars, start, end):
    text = str(text or '')
    s0 = float(start or 0.0)
    s1 = max(s0, float(end if end is not None else s0))
    if not text:
        return []

    flat = []
    if isinstance(raw_chars, list):
        for entry in raw_chars:
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            tok = str(entry[0] or '')
            t0 = float(entry[1])
            t1 = float(entry[2]) if len(entry) >= 3 and entry[2] is not None else t0
            if not tok:
                continue
            n = len(tok)
            dt = max(0.0, t1 - t0) / n
            for i, ch in enumerate(tok):
                flat.append((ch, t0 + i * dt, t0 + (i + 1) * dt))

    if len(flat) == len(text):
        return [[ch, round(a, 4), round(b, 4)] for ch, a, b in flat]

    ta = [None] * len(text)
    tb = [None] * len(text)
    j = 0
    for i, ch in enumerate(text):
        if j >= len(flat):
            break
        found = -1
        for k in range(j, min(len(flat), j + 6)):
            if flat[k][0] == ch:
                found = k
                break
        if found >= 0:
            ta[i], tb[i] = flat[found][1], flat[found][2]
            j = found + 1

    known = [i for i, v in enumerate(ta) if v is not None]
    if not known:
        dt = (s1 - s0) / len(text)
        return [[text[i], round(s0 + i * dt, 4), round(s0 + (i + 1) * dt, 4)] for i in range(len(text))]

    for i in range(len(text)):
        if ta[i] is not None:
            continue
        lo = max((k for k in known if k < i), default=-1)
        hi = min((k for k in known if k > i), default=-1)
        if lo < 0:
            step = max(0.0, ta[hi] - s0) / (hi + 1)
            ta[i] = s0 + i * step
            tb[i] = ta[i] + step
        elif hi < 0:
            rem = len(text) - lo - 1
            step = max(0.0, s1 - tb[lo]) / rem if rem > 0 else 0.0
            ta[i] = tb[lo] + (i - lo - 1) * step
            tb[i] = ta[i] + step
        else:
            step = (ta[hi] - tb[lo]) / (hi - lo)
            ta[i] = tb[lo] + (i - lo - 0.5) * step
            tb[i] = ta[i] + max(0.0, step)

    for i in range(1, len(text)):
        if ta[i] < ta[i - 1]:
            ta[i] = ta[i - 1]
        if tb[i] < ta[i]:
            tb[i] = ta[i]
    return [[text[i], round(max(0.0, ta[i]), 4), round(max(0.0, tb[i]), 4)] for i in range(len(text))]


def normalize_timeline(raw):
    """把 Studio C words.json 或 wallstreet timeline.json 统一为含 beats + 3-tuple chars 的结构。"""
    if not isinstance(raw, dict):
        return None
    if 'beats' in raw and isinstance(raw['beats'], list):
        beats = []
        for b in raw['beats']:
            chars = align_chars_to_text(b.get('text', ''), b.get('chars'), b.get('start', 0), b.get('end', 0))
            nb = dict(b)
            nb['chars'] = chars
            beats.append(nb)
        out = dict(raw)
        out['beats'] = beats
        return out
    if 'lines' in raw and isinstance(raw['lines'], list):
        beats = []
        for l in raw['lines']:
            s0 = float(l.get('start', 0.0))
            s1 = float(l.get('end', s0))
            beats.append({
                'id': l.get('id'),
                'text': str(l.get('text', '')),
                'start': round(s0, 4),
                'end': round(s1, 4),
                'wav': None,
                'chars': align_chars_to_text(l.get('text', ''), l.get('chars'), s0, s1),
            })
        dur = float(raw.get('duration') or (beats[-1]['end'] if beats else 0.0))
        return {
            'spec': raw.get('spec', 'studio/1'),
            'fps': raw.get('fps', 30),
            'duration': round(dur, 4),
            'pre': raw.get('pre', 0.0),
            'title': raw.get('title'),
            'beats': beats,
            'inserts': raw.get('inserts', []),
            'audio': raw.get('audio'),
            'video': raw.get('video'),
            'host': {'src': raw['video'], 'offset': 0.0} if raw.get('video') else None,
        }
    return None


def load_context(target):
    base = Path(target).resolve()
    if is_studio_project(base):
        edit_dir = base / '05-edit'
        work_dir = edit_dir / 'work'
        pj = load_json(base / 'project.json', {}) or {}
        script = load_json(base / '02-script' / 'script.json')
        words = load_json(base / '03-voice' / 'words.json')
        sources = load_json(base / '04-assets' / 'sources.json', {'spec': 'studio/1', 'items': []})
        work_tl = load_json(work_dir / 'timeline.json')
        tl = normalize_timeline(work_tl) if work_tl else normalize_timeline(words)
        # 保留 words.json 里的 audio/video，防止 work/timeline.json 旧副本缺失
        if tl and isinstance(words, dict):
            if words.get('audio') and not tl.get('audio'):
                tl['audio'] = words['audio']
            if words.get('video') and not tl.get('video'):
                tl['video'] = words['video']
        return {
            'is_project': True,
            'proj_dir': base,
            'edit_dir': edit_dir,
            'work_dir': work_dir,
            'project': pj,
            'script': script,
            'words': words,
            'sources': sources,
            'timeline': tl,
        }
    work_tl = load_json(base / 'timeline.json')
    return {
        'is_project': False,
        'proj_dir': None,
        'edit_dir': base,
        'work_dir': base,
        'project': {},
        'script': load_json(base / 'script.json'),
        'words': None,
        'sources': None,
        'timeline': normalize_timeline(work_tl),
    }


def resolve_path(ref, work_dir, proj_dir=None, extra_dirs=()):
    """按顺序查找相对路径：绝对路径 → extra_dirs → work_dir → proj_dir。"""
    p = Path(ref)
    if p.is_absolute() and p.exists():
        return p
    for d in extra_dirs:
        if d:
            cand = Path(d) / ref
            if cand.exists():
                return cand.resolve()
    cand = Path(work_dir) / ref
    if cand.exists():
        return cand.resolve()
    if proj_dir:
        cand = Path(proj_dir) / ref
        if cand.exists():
            return cand.resolve()
    return (Path(work_dir) / ref).resolve()
