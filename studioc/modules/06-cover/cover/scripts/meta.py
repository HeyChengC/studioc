# -*- coding: utf-8 -*-
"""06 封面·标题·标签元数据管理、跨平台强校验与文案导出工具（纯 Python 标准库）。

用法：
  python meta.py aspects <项目> [--aspect 9:16|16:9] [--json]
  python meta.py init <项目> (--input <draft.json> | --stdin)
  python meta.py check <项目> [--json]
  python meta.py choose <项目> [--cover <路径>] [--covers 3:4=...,16:9=...] [--title <下标>]
  python meta.py export <项目> [--out <路径>]
  python meta.py sanitize-channels <短标题> [--json]
"""
import argparse
import json
import os
import posixpath
import re
import struct
import sys
import time

SPEC = 'studio/1'
PLAT_NAMES = {
    'douyin': '抖音',
    'xiaohongshu': '小红书',
    'bilibili': 'B站',
    'channels': '视频号',
    'wechat_mp': '微信公众号',
    'x': 'X',
}
PLAT_ALIAS = {
    'dy': 'douyin',
    'xhs': 'xiaohongshu',
    'bili': 'bilibili',
    'wechat_channels': 'channels',
    'shipinhao': 'channels',
    'mp': 'wechat_mp',
    'gongzhonghao': 'wechat_mp',
    'twitter': 'x',
}
ASPECT_PX = {
    '3:4': '1080x1440',
    '4:3': '1440x1080',
    '16:9': '1920x1080',
    '9:16': '1080x1920',
    '1:1': '1080x1080',
    '4:5': '1080x1350',
}
ASPECT_ORDER = ('3:4', '4:3', '16:9', '9:16', '1:1', '4:5')
X_MAX, X_LONG_MAX = 280, 25000
CHANNELS_SYM = set('《》“”：+？%℃ ')
CHANNELS_MIN, CHANNELS_MAX = 6, 16


def read_json(path, default=None):
    """使用 utf-8-sig 读取 JSON（兼容带 BOM 文件）；解析失败返回 'BAD_JSON'。"""
    try:
        with open(path, 'r', encoding='utf-8-sig') as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except ValueError:
        return 'BAD_JSON'


def atomic_write(path, text):
    """原子写 UTF-8（无 BOM，LF 换行）文本文件。"""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = '%s.%d.%x.tmp' % (path, os.getpid(), time.time_ns())
    with open(tmp, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)
    os.replace(tmp, path)


def write_json(path, obj):
    atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def canon_plat(name):
    s = str(name or '').strip().lower()
    return PLAT_ALIAS.get(s, s)


def norm_aspect(raw):
    s = str(raw or '').strip()
    if not s:
        return ''
    low = s.lower()
    if low in ('portrait', 'landscape'):
        return low
    t = low.replace('：', ':').replace('×', ':').replace('x', ':')
    m = re.fullmatch(r'(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)', t)
    if m and float(m.group(1)) > 0 and float(m.group(2)) > 0:
        return '%s:%s' % (m.group(1), m.group(2))
    return s


def project_platforms(pj):
    if not isinstance(pj, dict):
        return []
    raw = None
    if isinstance(pj.get('platforms'), list) and pj['platforms']:
        raw = pj['platforms']
    else:
        rec = (pj.get('recipe') or {}).get('08-publish')
        if isinstance(rec, list) and rec:
            cand = [canon_plat(x) for x in rec if str(x).strip()]
            if cand and all(p in PLAT_NAMES for p in cand):
                return list(dict.fromkeys(cand))
        elif isinstance(rec, dict) and isinstance(rec.get('platforms'), list) and rec['platforms']:
            raw = rec['platforms']
    if not raw:
        return ['douyin', 'channels', 'bilibili', 'wechat_mp', 'x'] if 'publish' in (pj.get('goal') or []) else []
    return list(dict.fromkeys(canon_plat(x) for x in raw if str(x).strip()))


def norm_rel_path(proj, raw_path):
    """规范化路径为相对项目根目录的正斜杠路径。"""
    s = str(raw_path or '').strip()
    if not s:
        return ''
    proj_abs = os.path.abspath(proj)
    if os.path.isabs(s):
        rel = os.path.relpath(os.path.abspath(s), proj_abs).replace('\\', '/')
        return posixpath.normpath(rel)
    cleaned = posixpath.normpath(s.replace('\\', '/'))
    if cleaned.startswith('./'):
        cleaned = cleaned[2:]
    if not os.path.exists(os.path.join(proj_abs, cleaned)):
        alt = posixpath.normpath('06-cover/' + cleaned)
        if not cleaned.startswith('06-cover/') and os.path.exists(os.path.join(proj_abs, alt)):
            return alt
    return cleaned


def clean_tags(tags):
    """清洗标签前导 # 与多余空白并保序去重。"""
    if isinstance(tags, str):
        items = re.split(r'[\s,，、;；]+', tags.strip())
    elif isinstance(tags, list):
        items = tags
    else:
        return []
    out = []
    for item in items:
        t = str(item or '').strip().lstrip('#').strip()
        if t and t not in out:
            out.append(t)
    return out


# ---------- 与 08 publish/scripts/fill.py 100% 同源的计数与校验 ----------
def x_len(s):
    """X 计数：网址算 23；拉丁/常用标点算 1，中日韩/全角/表情算 2（同 fill.py）。"""
    s = re.sub(r'https?://\S+', 'x' * 23, s or '')
    return sum(
        1 if (c <= 4351 or 8192 <= c <= 8205 or 8208 <= c <= 8223 or 8242 <= c <= 8247) else 2
        for c in map(ord, s)
    )


def count_x_hashtags(s):
    """统计 X 正文中独立的 #标签 数量（排除 URL 锚点与 HTML 实体）。"""
    cleaned = re.sub(r'https?://\S+', ' ', s or '')
    return len(re.findall(r'(?<![A-Za-z0-9_&#])#([^\s#，。！？、；：（）()【】《》"\']+)', cleaned))


def _is_channels_char(c):
    return (
        '\u4e00' <= c <= '\u9fff'
        or '\u3400' <= c <= '\u4dbf'
        or ('A' <= c <= 'Z')
        or ('a' <= c <= 'z')
        or ('0' <= c <= '9')
        or c in CHANNELS_SYM
    )


def channels_title_weight(s):
    """视频号短标题加权字数：中文/非ASCII=1.0，ASCII字母数字空格及半角允许符号=0.5。"""
    return sum(0.5 if ord(c) < 128 else 1.0 for c in (s or ''))


def check_channels_short_title(s):
    """按视频号短标题真实规则校验，返回错误说明列表；空列表表示合规（同 fill.py）。"""
    s = (s or '').strip()
    if not s:
        return ['视频号短标题为空（须 6–16 加权字数）']
    errs = []
    bad = list(dict.fromkeys(c for c in s if not _is_channels_char(c)))
    if bad:
        errs.append(
            '视频号短标题含不支持的符号「%s」（仅允许中英文、数字、空格及 《》“”：+？%%℃）'
            % ''.join(bad)
        )
    w = channels_title_weight(s)
    if w < CHANNELS_MIN or w > CHANNELS_MAX:
        errs.append(
            '视频号短标题加权 %g 字，须在 %d–%d 字之间（中文=1，英文/数字/空格=0.5）'
            % (w, CHANNELS_MIN, CHANNELS_MAX)
        )
    return errs


# ---------- 封面尺寸与画幅识别（纯标准库） ----------
def _probe_image_size(path):
    try:
        with open(path, 'rb') as fh:
            head = fh.read(32)
            if len(head) >= 24 and head[:8] == b'\x89PNG\r\n\x1a\n':
                return struct.unpack('>II', head[16:24])
            if len(head) >= 30 and head[:4] == b'RIFF' and head[8:12] == b'WEBP':
                chunk = head[12:16]
                if chunk == b'VP8X':
                    w = 1 + int.from_bytes(head[24:27], 'little')
                    h = 1 + int.from_bytes(head[27:30], 'little')
                    return w, h
                if chunk == b'VP8L' and head[20] == 0x2F:
                    b0, b1, b2, b3 = head[21:25]
                    return 1 + (((b1 & 0x3F) << 8) | b0), 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
                if chunk == b'VP8 ' and head[23:26] == b'\x9d\x01\x2a':
                    w, h = struct.unpack('<HH', head[26:30])
                    return w & 0x3FFF, h & 0x3FFF
            if head[:2] == b'\xff\xd8':
                fh.seek(2)
                while True:
                    b = fh.read(1)
                    if not b:
                        break
                    if b != b'\xff':
                        continue
                    while b == b'\xff':
                        b = fh.read(1)
                    if not b:
                        break
                    m = b[0]
                    if m in (0xD8, 0xD9) or (0xD0 <= m <= 0xD7):
                        continue
                    seg = fh.read(2)
                    if len(seg) < 2:
                        break
                    length = struct.unpack('>H', seg)[0]
                    if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                        sof = fh.read(5)
                        if len(sof) == 5:
                            h, w = struct.unpack('>HH', sof[1:5])
                            return w, h
                        break
                    fh.seek(max(0, length - 2), os.SEEK_CUR)
    except OSError:
        return None
    return None


def _aspect_from_name(path):
    low = os.path.basename(str(path or '')).lower()
    for pat, asp in (
        (r'(^|[_-])3x4([_.-]|$)', '3:4'),
        (r'(^|[_-])9x16([_.-]|$)', '9:16'),
        (r'(^|[_-])16x9([_.-]|$)', '16:9'),
        (r'(^|[_-])4x3([_.-]|$)', '4:3'),
        (r'(^|[_-])1x1([_.-]|$)', '1:1'),
        (r'(^|[_-])4x5([_.-]|$)', '4:5'),
        (r'(^|[_-])(portrait|vertical)([_.-]|$)', 'portrait'),
        (r'(^|[_-])(landscape|horiz)([_.-]|$)', 'landscape'),
    ):
        if re.search(pat, low):
            return asp
    return None


def _aspect_from_size(size):
    if not size or size[0] <= 0 or size[1] <= 0:
        return None
    ratio = size[0] / float(size[1])
    for asp, target in (('3:4', 0.75), ('9:16', 9 / 16.0), ('16:9', 16 / 9.0), ('4:3', 4 / 3.0), ('1:1', 1.0), ('4:5', 0.8)):
        if abs(ratio - target) <= 0.04:
            return asp
    return 'portrait' if size[1] > size[0] else 'landscape'


def detect_cover_aspects(proj, meta):
    """识别现有封面的画幅集合（结合 chosen.covers 键名、文件名和图片头尺寸）。"""
    found = set()
    by_aspect = {}
    chosen = meta.get('chosen') if isinstance(meta.get('chosen'), dict) else {}
    cmap = chosen.get('covers') if isinstance(chosen.get('covers'), dict) else {}
    for k, p in cmap.items():
        if isinstance(p, str) and p and os.path.exists(os.path.join(proj, p)):
            ak = norm_aspect(k)
            if ak:
                found.add(ak)
                by_aspect.setdefault(ak, p)
    pool = []
    if isinstance(chosen.get('cover'), str) and chosen['cover']:
        pool.append(chosen['cover'])
    for p in cmap.values():
        if isinstance(p, str) and p and p not in pool:
            pool.append(p)
    for p in (meta.get('covers') or []):
        if isinstance(p, str) and p and p not in pool:
            pool.append(p)
    for p in pool:
        full = os.path.join(proj, p)
        if not os.path.exists(full):
            continue
        from_size = _aspect_from_size(_probe_image_size(full))
        from_name = _aspect_from_name(p)
        asp = from_size if (from_size and ':' in from_size) else (from_name or from_size)
        if asp:
            found.add(asp)
            by_aspect.setdefault(asp, p)
    return found, by_aspect


def _is_vertical_aspect(aspect_str):
    a = norm_aspect(aspect_str)
    if a == 'portrait':
        return True
    if a == 'landscape':
        return False
    m = re.fullmatch(r'(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)', a)
    if m:
        return float(m.group(1)) < float(m.group(2))
    return True


def compute_aspects(proj, aspect_override=None, platforms_override=None):
    """按 project.json.platforms 与 format.aspect 推算本次必出封面比例。"""
    pj = read_json(os.path.join(proj, 'project.json'), {})
    if not isinstance(pj, dict):
        pj = {}
    raw_asp = aspect_override or (pj.get('format') or {}).get('aspect') or '9:16'
    video_aspect = norm_aspect(raw_asp) or '9:16'
    vertical = _is_vertical_aspect(video_aspect)
    if platforms_override:
        plats = list(dict.fromkeys(canon_plat(p) for p in str(platforms_override).split(',') if p.strip()))
    else:
        plats = project_platforms(pj)
    req, opt, per_plat, notes = ['9:16', '3:4', '4:3', '16:9'], [], {}, []
    notes.append('选定一版后独立重构四个比例，上传时按实际封面位取图。')
    for p in plats:
        if p == 'douyin':
            r, o, note = ['3:4', '4:3'], [], '竖封面 3:4 + 横封面 4:3，分别上传'
        elif p == 'wechat_mp':
            r, o, note = [], [], '公众号按后台所选稿件类型确认封面位'
        elif p == 'xiaohongshu':
            r, o, note = ['3:4'], [], '双列瀑布流 3:4（必）'
        elif p == 'bilibili':
            r, o, note = ['16:9', '4:3'], [], '个人空间 16:9 + 首页推荐 4:3（双必）'
        elif p == 'channels':
            r = ['3:4'] if vertical else ['3:4', '4:3']
            o = []
            note = '竖片 3:4（必）' if vertical else '横片主页 3:4 + 转发卡片 4:3（双必）'
        elif p == 'x':
            r, o, note = [], [], '不要求单传封面（靠成片第 0 帧 + per_platform.x.text）'
            notes.append('X：%s' % note)
        else:
            r, o, note = [], [], '未内置比例规则的平台：%s' % p
            notes.append(note)
        per_plat[p] = {'required': r, 'optional': o, 'note': note}
        for a in r:
            if a not in req:
                req.append(a)
        for a in o:
            if a not in opt:
                opt.append(a)
    order_key = lambda a: (ASPECT_ORDER.index(a) if a in ASPECT_ORDER else 99, a)
    req = sorted(req, key=order_key)
    opt = sorted([a for a in opt if a not in req], key=order_key)
    return {
        'video_aspect': video_aspect,
        'vertical': vertical,
        'platforms': plats,
        'required': req,
        'optional': opt,
        'per_platform': per_plat,
        'notes': notes,
    }


def normalize_meta(proj, raw):
    """规范化 draft/meta 数据：相对路径、去 # 去重标签、保留 x_*、保底 spec。"""
    if not isinstance(raw, dict):
        raise ValueError('meta 数据顶层必须是 JSON 对象')
    out = {'spec': SPEC}
    covers = []
    for c in (raw.get('covers') or []):
        if isinstance(c, str) and c.strip():
            np = norm_rel_path(proj, c)
            if np and np not in covers:
                covers.append(np)
    out['covers'] = covers
    out['titles'] = [str(t).strip() for t in (raw.get('titles') or []) if str(t or '').strip()]
    out['desc'] = str(raw.get('desc') or '').strip()
    out['tags'] = clean_tags(raw.get('tags'))
    raw_chosen = raw.get('chosen')
    if isinstance(raw_chosen, dict) and raw_chosen:
        ch = {}
        if 'cover' in raw_chosen and raw_chosen['cover']:
            cc = norm_rel_path(proj, raw_chosen['cover'])
            ch['cover'] = cc
            if cc and cc not in covers:
                covers.append(cc)
        if isinstance(raw_chosen.get('covers'), dict) and raw_chosen['covers']:
            cm = {}
            for ak, ap in raw_chosen['covers'].items():
                if not ap:
                    continue
                nk = norm_aspect(ak) or str(ak).strip()
                np = norm_rel_path(proj, ap)
                cm[nk] = np
                if np and np not in covers:
                    covers.append(np)
            if cm:
                ch['covers'] = cm
        if 'title' in raw_chosen and raw_chosen['title'] is not None:
            ch['title'] = raw_chosen['title']
        for k, v in raw_chosen.items():
            if k not in ('cover', 'covers', 'title'):
                ch[k] = v
        out['chosen'] = ch
    raw_pp = raw.get('per_platform')
    if isinstance(raw_pp, dict) and raw_pp:
        pp = {}
        for pk, pv in raw_pp.items():
            ck = pk if str(pk).startswith('x_') else canon_plat(pk)
            if not isinstance(pv, dict):
                pp[ck] = pv
                continue
            item = {}
            for ik, iv in pv.items():
                if ik == 'tags':
                    item[ik] = clean_tags(iv)
                elif ik in ('title', 'desc', 'short_title', 'zone', 'source', 'mark', 'text') and isinstance(iv, str):
                    item[ik] = iv.strip()
                else:
                    item[ik] = iv
            pp[ck] = item
        out['per_platform'] = pp
    for k, v in raw.items():
        if str(k).startswith('x_'):
            out[k] = v
    return out


def _resolve_base_title(meta):
    titles = [t for t in (meta.get('titles') or []) if isinstance(t, str) and t.strip()]
    chosen = meta.get('chosen') if isinstance(meta.get('chosen'), dict) else {}
    ti = chosen.get('title', 0)
    if isinstance(ti, int) and not isinstance(ti, bool):
        if 0 <= ti < len(titles):
            return titles[ti].strip()
        return titles[0].strip() if titles else ''
    if isinstance(ti, str) and ti.strip():
        return ti.strip()
    return titles[0].strip() if titles else ''


def _target_platforms(proj, meta):
    pj = read_json(os.path.join(proj, 'project.json'), {})
    plats = list(project_platforms(pj if isinstance(pj, dict) else {}))
    raw_pp = meta.get('per_platform') if isinstance(meta.get('per_platform'), dict) else {}
    pp = {}
    for pk, pv in raw_pp.items():
        ck = canon_plat(pk)
        if isinstance(pv, dict):
            pp[ck] = pv
            if ck in PLAT_NAMES and pv and ck not in plats:
                plats.append(ck)
    return plats, pp


def validate_meta(proj):
    """全面校验 06-cover/meta.json（完全对齐 fill.py 与 studioc.py check 06）。"""
    errors, warnings = [], []
    meta_path = os.path.join(proj, '06-cover', 'meta.json')
    m = read_json(meta_path)
    if m == 'BAD_JSON':
        return {'ok': False, 'errors': ['06-cover/meta.json 不是合法的 JSON'], 'warnings': [], 'platforms': [], 'stats': {}}
    if m is None:
        return {'ok': False, 'errors': ['缺 06-cover/meta.json'], 'warnings': [], 'platforms': [], 'stats': {}}
    if not isinstance(m, dict):
        return {'ok': False, 'errors': ['06-cover/meta.json 顶层要是 JSON 对象'], 'warnings': [], 'platforms': [], 'stats': {}}
    if not str(m.get('spec', '')).startswith('studio/'):
        errors.append('06-cover/meta.json 缺 "spec": "%s"' % SPEC)
    covers = m.get('covers')
    if not isinstance(covers, list) or not covers:
        errors.append('meta.json 的 covers 要是非空列表')
        covers = []
    for c in covers:
        if not isinstance(c, str) or not c.strip():
            errors.append('meta.json 的 covers 里有无效路径项：%r' % (c,))
        elif not os.path.exists(os.path.join(proj, c)):
            errors.append('封面指向的文件不存在：%s' % c)
    titles = m.get('titles')
    if not isinstance(titles, list) or not titles:
        errors.append('meta.json 的 titles 要是非空列表')
        titles = []
    elif any(not isinstance(t, str) or not t.strip() for t in titles):
        errors.append('meta.json 的 titles 中包含空标题或非字符串项')
    base_tags = clean_tags(m.get('tags'))
    if not base_tags:
        warnings.append('meta.json 里没有标签')
    chosen = m.get('chosen')
    if not isinstance(chosen, dict) or not chosen:
        warnings.append('用户还没挑封面和标题（chosen）')
    else:
        ti = chosen.get('title')
        if isinstance(ti, bool):
            errors.append('chosen.title 不能是布尔值')
        elif isinstance(ti, int):
            if not (0 <= ti < len(titles)):
                errors.append('chosen.title 下标 %d 越界（共 %d 个标题）' % (ti, len(titles)))
        elif ti is not None and not (isinstance(ti, str) and ti.strip()):
            errors.append('chosen.title 须为有效标题下标或非空字符串')
        cc = chosen.get('cover')
        if cc is not None:
            if not isinstance(cc, str) or not cc.strip():
                errors.append('chosen.cover 须为非空路径')
            elif not os.path.exists(os.path.join(proj, cc)):
                errors.append('chosen.cover 指向的文件不存在：%s' % cc)
            elif covers and cc not in covers:
                warnings.append('chosen.cover (%s) 不在 covers 列表里' % cc)
        cmap = chosen.get('covers')
        if cmap is not None:
            if not isinstance(cmap, dict):
                errors.append('chosen.covers 须为比例到路径的映射对象')
            else:
                for ak, ap in cmap.items():
                    if not isinstance(ap, str) or not ap.strip():
                        errors.append('chosen.covers[%s] 路径为空' % ak)
                    elif not os.path.exists(os.path.join(proj, ap)):
                        errors.append('chosen.covers[%s] 指向的文件不存在：%s' % (ak, ap))
                    elif covers and ap not in covers:
                        warnings.append('chosen.covers[%s] (%s) 不在 covers 列表里' % (ak, ap))
    plats, pp = _target_platforms(proj, m)
    base_title = _resolve_base_title(m)
    base_desc = str(m.get('desc') or '')
    aspects_found, _ = detect_cover_aspects(proj, m)
    plat_stats = {}
    for p in plats:
        pinfo = pp.get(p, {})
        pt = str(pinfo.get('title') or base_title or '').strip()
        ptags = clean_tags(pinfo.get('tags', base_tags))
        if p == 'douyin':
            plat_stats[p] = {'title_len': len(pt), 'tags': len(ptags)}
            if not pt:
                errors.append('抖音标题为空')
            elif len(pt) > 30:
                errors.append('抖音标题 %d 字，超过上限 30 字' % len(pt))
            if not (3 <= len(ptags) <= 5):
                warnings.append('抖音标签 %d 个，建议 3–5 个' % len(ptags))
            if not ({'3:4', '9:16', 'portrait'} & aspects_found):
                warnings.append('抖音建议准备竖版封面（3:4 或 9:16）')
        elif p == 'xiaohongshu':
            plat_stats[p] = {'title_len': len(pt), 'tags': len(ptags)}
            if not pt:
                errors.append('小红书标题为空')
            elif len(pt) > 20:
                errors.append('小红书标题 %d 字，超过上限 20 字' % len(pt))
            if not (5 <= len(ptags) <= 8):
                warnings.append('小红书标签 %d 个，建议 5–8 个' % len(ptags))
            if '3:4' not in aspects_found:
                warnings.append('小红书建议准备 3:4 竖版封面')
        elif p == 'bilibili':
            zone = str(pinfo.get('zone') or '').strip()
            plat_stats[p] = {'title_len': len(pt), 'tags': len(ptags), 'zone': zone}
            if not pt:
                errors.append('B站标题为空')
            elif len(pt) > 80:
                errors.append('B站标题 %d 字，超过上限 80 字' % len(pt))
            desc = str(pinfo.get('desc', base_desc) or '').strip()
            if not desc:
                warnings.append('B站缺独立简介 per_platform.bilibili.desc')
            if len(desc) > 2000:
                errors.append('B站简介超过 2000 字')
            if len(ptags) > 10:
                errors.append('B站标签 %d 个，超过上限 10 个' % len(ptags))
            if not zone:
                warnings.append('B站缺固定分区 per_platform.bilibili.zone（按当前菜单选择，如「人工智能」）')
            if not ({'16:9', '4:3', 'landscape'} & aspects_found):
                warnings.append('B站建议准备横版封面（16:9 或 4:3）')
        elif p == 'channels':
            st_val = str(pinfo.get('short_title') or pt or '').strip()
            bad = list(dict.fromkeys(c for c in st_val if not _is_channels_char(c)))
            w = channels_title_weight(st_val)
            plat_stats[p] = {'short_title': st_val, 'weight': w, 'bad_chars': bad}
            errors.extend(check_channels_short_title(st_val))
        elif p == 'x':
            xtext = str(pinfo.get('text') or '').strip()
            is_long = bool(pinfo.get('long'))
            xn = x_len(xtext)
            ht = count_x_hashtags(xtext)
            cap = X_LONG_MAX if is_long else X_MAX
            plat_stats[p] = {'x_len': xn, 'limit': cap, 'long': is_long, 'hashtags': ht}
            if not xtext:
                errors.append('X 正文 per_platform.x.text 不能为空（X 要求文字当先）')
            else:
                if xn > cap:
                    if not is_long:
                        errors.append('X 正文加权长度 %d，超过上限 280（中文/全角/emoji=2、ASCII=1、URL=23；Premium 长帖请写 "long": true）' % xn)
                    else:
                        errors.append('X 长帖加权长度 %d，超过上限 %d' % (xn, X_LONG_MAX))
                if ht > 2:
                    warnings.append('X 正文含 %d 个 #标签，建议不超过 2 个' % ht)
    return {
        'ok': not errors,
        'errors': errors,
        'warnings': warnings,
        'platforms': plats,
        'stats': {'covers': len(covers), 'titles': len(titles), 'detected_aspects': sorted(aspects_found), 'per_platform': plat_stats},
    }


def _format_tags_line(tags):
    cleaned = clean_tags(tags)
    return ' '.join('#' + t for t in cleaned) if cleaned else '（无）'


def _pick_plat_covers(plat, by_aspect, chosen, covers, vertical=True):
    def pick(keys):
        out = []
        for k in keys:
            p = by_aspect.get(k)
            if p and p not in out:
                out.append('%s（%s）' % (p, k))
        return out

    if plat == 'x':
        return ['不单传封面（靠成片第 0 帧）']
    if plat == 'douyin':
        res = pick(('3:4', '4:3')) or pick(('9:16', 'portrait', '16:9'))
    elif plat == 'xiaohongshu':
        res = pick(('3:4', 'portrait', '1:1', '4:3'))
    elif plat == 'bilibili':
        res = pick(('4:3', '16:9')) or pick(('landscape',))
    elif plat == 'channels':
        res = pick(('3:4',) if vertical else ('3:4', '4:3')) or pick(('portrait', '9:16'))
    elif plat == 'wechat_mp':
        return ['按所选稿件类型核对后台比例']
    else:
        res = []
    if not res:
        cc = chosen.get('cover') if isinstance(chosen, dict) else None
        fallback = cc or (covers[0] if covers else None)
        if fallback:
            res = [fallback]
    return res or ['（待补封面）']


def _load_credits(proj):
    src = read_json(os.path.join(proj, '04-assets', 'sources.json'), {})
    if not isinstance(src, dict):
        return []
    out = []
    for it in (src.get('items') or []):
        if isinstance(it, dict) and not it.get('x_unused'):
            c = str(it.get('x_credit') or '').strip()
            if c and c not in out:
                out.append(c)
    return out


def render_copy_md(proj, meta):
    """生成给人看、可直接复制的 06-cover/copy.md 文本。"""
    pj = read_json(os.path.join(proj, 'project.json'), {})
    proj_title = (pj.get('title') if isinstance(pj, dict) else '') or os.path.basename(os.path.abspath(proj))
    covers = [c for c in (meta.get('covers') or []) if isinstance(c, str)]
    titles = [t for t in (meta.get('titles') or []) if isinstance(t, str)]
    chosen = meta.get('chosen') if isinstance(meta.get('chosen'), dict) else {}
    base_title = _resolve_base_title(meta)
    base_desc = str(meta.get('desc') or '').strip()
    base_tags = clean_tags(meta.get('tags'))
    _, by_aspect = detect_cover_aspects(proj, meta)
    plats, pp = _target_platforms(proj, meta)
    lines = ['# 封面与发布文案：%s' % proj_title, '']
    lines.append('## 封面')
    if chosen.get('covers') and isinstance(chosen['covers'], dict):
        for ak, ap in chosen['covers'].items():
            lines.append('- **%s（已选）**：`%s`' % (ak, ap))
    elif chosen.get('cover'):
        lines.append('- **已选封面**：`%s`' % chosen['cover'])
    if covers:
        variants = set((chosen.get('covers') or {}).values())
        options = [c for c in covers if c == chosen.get('cover') or c not in variants]
        if options:
            lines.append('- 候选方案 ' + '、'.join('`%s`' % c for c in options))
    else:
        lines.append('- （暂无封面）')
    lines.extend(['', '## 候选标题'])
    ti = chosen.get('title') if isinstance(chosen, dict) else None
    for idx, t in enumerate(titles):
        mark = '（已选）' if (isinstance(ti, int) and not isinstance(ti, bool) and ti == idx) else ('（推荐）' if idx == 0 and ti is None else '')
        lines.append('%d. %s%s（%d 字）' % (idx + 1, t, mark, len(t)))
    if not titles:
        lines.append('- （暂无候选标题）')
    vertical = _is_vertical_aspect((pj.get('format') or {}).get('aspect', '9:16'))
    if plats:
        lines.extend(['', '## 分平台可直接复制文案'])
    for p in plats:
        pname = PLAT_NAMES.get(p, p)
        pinfo = pp.get(p, {})
        pt = str(pinfo.get('title') or base_title or '').strip()
        pdesc = str(pinfo.get('desc', base_desc) or '').strip()
        ptags = clean_tags(pinfo.get('tags', base_tags))
        pcovers = _pick_plat_covers(p, by_aspect, chosen, covers, vertical)
        lines.extend(['', '### %s（`%s`）' % (pname, p), '- **封面**：%s' % '；'.join(pcovers)])
        if p == 'x':
            xtext = str(pinfo.get('text') or '').strip()
            is_long = bool(pinfo.get('long'))
            xn = x_len(xtext)
            cap = X_LONG_MAX if is_long else X_MAX
            ht = count_x_hashtags(xtext)
            mode = 'Premium 长帖' if is_long else '普通帖'
            lines.append('- **加权字数**：%d / %d（%s，含 %d 个 #标签）' % (xn, cap, mode, ht))
            lines.extend(['', '```text', xtext or '（待填写 per_platform.x.text）', '```'])
            continue
        if p == 'channels':
            st = str(pinfo.get('short_title') or pt or '').strip()
            w = channels_title_weight(st)
            st_errs = check_channels_short_title(st)
            status = '合规' if not st_errs else '需修改：' + '；'.join(st_errs)
            lines.append('- **短标题**：%s（加权 %g / 16 字，%s）' % (st or '（空）', w, status))
            if pinfo.get('mark'):
                lines.append('- **视频标注**：%s' % pinfo['mark'])
        else:
            cap = {'douyin': 30, 'xiaohongshu': 20, 'bilibili': 80}.get(p)
            suffix = '（%d / %d 字）' % (len(pt), cap) if cap else '（%d 字）' % len(pt)
            lines.append('- **标题**：%s %s' % (pt or '（空）', suffix))
            if p == 'bilibili':
                lines.append('- **分区**：%s' % (pinfo.get('zone') or '（待填 per_platform.bilibili.zone）'))
                if pinfo.get('source'):
                    lines.append('- **转载来源**：%s' % pinfo['source'])
        if p == 'xiaohongshu':
            lines.append('自动上传可能触发风控，建议手动粘贴发布。')
        if pdesc:
            field = {'xiaohongshu': '笔记正文', 'wechat_mp': '正文'}.get(p, '简介')
            lines.extend(['', '**%s**' % field, '', pdesc])
        if ptags:
            lines.extend(['', '**标签**', '', ','.join(ptags) if p == 'bilibili' else _format_tags_line(ptags)])
    credits = _load_credits(proj)
    if credits:
        lines.extend(['', '## 素材署名提醒（08 自动附至抖音/B站/视频号简介末尾；小红书/X 请手动补）'])
        for c in credits:
            lines.append('- %s' % c)
    return '\n'.join(lines) + '\n'


def export_copy_md(proj, out_path=None):
    meta = read_json(os.path.join(proj, '06-cover', 'meta.json'))
    if not isinstance(meta, dict):
        raise ValueError('读取 06-cover/meta.json 失败')
    target = out_path or os.path.join(proj, '06-cover', 'copy.md')
    atomic_write(target, render_copy_md(proj, meta))
    return target


_CHAR_HINTS = {
    '，': '改用半角空格',
    ',': '改用半角空格',
    '、': '改用半角空格',
    '；': '改用半角空格',
    ';': '改用半角空格',
    '—': '改用半角空格',
    '–': '改用半角空格',
    '-': '改用半角空格',
    '|': '改用半角空格',
    '｜': '改用半角空格',
    '/': '改用半角空格',
    '！': '删掉或改用空格',
    '!': '删掉或改用空格',
    '。': '删掉或改用空格',
    '.': '删掉（小数可用文字或空格）',
    ':': '改用全角冒号「：」',
    '?': '改用全角问号「？」',
    '"': '改用全角引号「“”」',
    '％': '改用半角「%」',
    '＋': '改用半角「+」',
    '\u3000': '改用半角空格',
    '（': '删掉或改用空格/《》',
    '）': '删掉或改用空格/《》',
    '(': '删掉或改用空格/《》',
    ')': '删掉或改用空格/《》',
    '【': '删掉或改用空格/《》',
    '】': '删掉或改用空格/《》',
    '<': '改用书名号「《」',
    '>': '改用书名号「》」',
}


def sanitize_channels_report(raw):
    """检测视频号短标题加权字数与全部非法符号，并给出修改提示与建议稿。"""
    text = (raw or '').strip()
    weight = channels_title_weight(text)
    bad = list(dict.fromkeys(c for c in text if not _is_channels_char(c)))
    errors = check_channels_short_title(text)
    hints = []
    for c in bad:
        tip = _CHAR_HINTS.get(c, '删掉或改用半角空格（仅允许中英文、数字、空格及 《》“”：+？%℃）')
        hints.append('非法符号「%s」（U+%04X）：%s' % (c, ord(c), tip))
    if weight < CHANNELS_MIN:
        hints.append('加权字数 %g 低于下限 %d，请至少再补充 %g 加权字' % (weight, CHANNELS_MIN, CHANNELS_MIN - weight))
    elif weight > CHANNELS_MAX:
        hints.append('加权字数 %g 超过上限 %d，请精简至少 %g 加权字' % (weight, CHANNELS_MAX, weight - CHANNELS_MAX))
    buf = []
    q_open = True
    for c in text:
        if _is_channels_char(c):
            buf.append(c)
        elif c == ':':
            buf.append('：')
        elif c == '?':
            buf.append('？')
        elif c == '"':
            buf.append('“' if q_open else '”')
            q_open = not q_open
        elif c == '％':
            buf.append('%')
        elif c == '＋':
            buf.append('+')
        elif c == '<':
            buf.append('《')
        elif c == '>':
            buf.append('》')
        elif c in '，,、；;—–-|｜/（）()【】[]\u3000':
            buf.append(' ')
    suggested = re.sub(r' {2,}', ' ', ''.join(buf)).strip()
    sug_w = channels_title_weight(suggested)
    sug_errs = check_channels_short_title(suggested)
    return {
        'ok': not errors,
        'input': text,
        'weight': weight,
        'min_weight': CHANNELS_MIN,
        'max_weight': CHANNELS_MAX,
        'bad_chars': bad,
        'errors': errors,
        'hints': hints,
        'suggested': suggested,
        'suggested_weight': sug_w,
        'suggested_ok': not sug_errs,
    }


def _print_check_report(rep, as_json=False):
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep['ok'] else 1
    if rep['errors']:
        print('✗ 发现 %d 项错误：' % len(rep['errors']))
        for e in rep['errors']:
            print('  [ERROR] %s' % e)
    if rep['warnings']:
        print('! 发现 %d 项提醒：' % len(rep['warnings']))
        for w in rep['warnings']:
            print('  [WARN]  %s' % w)
    if rep['ok']:
        plats = '、'.join(PLAT_NAMES.get(p, p) for p in rep['platforms']) or '通用'
        print('✓ 06-cover/meta.json 校验通过（平台：%s）' % plats)
        return 0
    return 1


def cmd_aspects(args):
    res = compute_aspects(os.path.abspath(args.proj), args.aspect, args.platforms)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    orient = '竖片' if res['vertical'] else '横片'
    print('视频画幅：%s（%s）' % (res['video_aspect'], orient))
    print('目标平台：%s' % ('、'.join(PLAT_NAMES.get(p, p) for p in res['platforms']) or '未指定'))
    req_desc = '、'.join('%s（%s）' % (a, ASPECT_PX.get(a, '')) if a in ASPECT_PX else a for a in res['required'])
    print('必出封面比例：%s' % (req_desc or '无（无需单传封面）'))
    if res['required']:
        print('render.py 参数：--aspects %s' % ','.join(res['required']))
    if res['optional']:
        opt_desc = '、'.join('%s（%s）' % (a, ASPECT_PX.get(a, '')) if a in ASPECT_PX else a for a in res['optional'])
        print('可选封面比例：%s' % opt_desc)
    for p, info in res['per_platform'].items():
        print('  - %s（%s）：%s' % (PLAT_NAMES.get(p, p), p, info['note']))
    for n in res['notes']:
        if not n.startswith('X：'):
            print('提示：%s' % n)
    return 0


def cmd_init(args):
    proj = os.path.abspath(args.proj)
    if args.stdin or args.input == '-':
        raw_text = sys.stdin.buffer.read().decode('utf-8-sig')
        try:
            raw = json.loads(raw_text)
        except ValueError as exc:
            print('[ERROR] stdin 不是合法 JSON：%s' % exc, file=sys.stderr)
            return 1
    elif args.input:
        raw = read_json(args.input)
        if raw is None:
            print('[ERROR] 找不到输入文件：%s' % args.input, file=sys.stderr)
            return 1
        if raw == 'BAD_JSON':
            print('[ERROR] 输入文件不是合法 JSON：%s' % args.input, file=sys.stderr)
            return 1
    else:
        print('[ERROR] init 必须提供 --input <draft.json> 或 --stdin', file=sys.stderr)
        return 1
    try:
        norm = normalize_meta(proj, raw)
    except ValueError as exc:
        print('[ERROR] %s' % exc, file=sys.stderr)
        return 1
    meta_path = os.path.join(proj, '06-cover', 'meta.json')
    write_json(meta_path, norm)
    export_copy_md(proj)
    rep = validate_meta(proj)
    if not args.json:
        print('已写入：06-cover/meta.json 与 06-cover/copy.md')
    return _print_check_report(rep, as_json=args.json)


def cmd_check(args):
    rep = validate_meta(os.path.abspath(args.proj))
    return _print_check_report(rep, as_json=args.json)


def cmd_choose(args):
    proj = os.path.abspath(args.proj)
    if not args.cover and not args.covers and args.title is None:
        print('[ERROR] choose 至少需要 --cover、--covers 或 --title 之一', file=sys.stderr)
        return 1
    meta_path = os.path.join(proj, '06-cover', 'meta.json')
    meta = read_json(meta_path)
    if not isinstance(meta, dict):
        print('[ERROR] 读取 06-cover/meta.json 失败，请先执行 init', file=sys.stderr)
        return 1
    chosen = dict(meta.get('chosen')) if isinstance(meta.get('chosen'), dict) else {}
    covers = list(meta.get('covers')) if isinstance(meta.get('covers'), list) else []
    if args.title is not None:
        raw_t = str(args.title).strip()
        if not re.fullmatch(r'-?\d+', raw_t):
            print('[ERROR] --title 必须是整数下标（收到：%s）' % raw_t, file=sys.stderr)
            return 1
        idx = int(raw_t)
        titles = meta.get('titles') if isinstance(meta.get('titles'), list) else []
        if not (0 <= idx < len(titles)):
            print('[ERROR] chosen.title 下标 %d 越界（共 %d 个标题）' % (idx, len(titles)), file=sys.stderr)
            return 1
        chosen['title'] = idx
    if args.cover:
        np = norm_rel_path(proj, args.cover)
        if not os.path.exists(os.path.join(proj, np)):
            print('[ERROR] --cover 指向的文件不存在：%s' % np, file=sys.stderr)
            return 1
        chosen['cover'] = np
        if np not in covers:
            covers.append(np)
    if args.covers:
        cmap = dict(chosen.get('covers')) if isinstance(chosen.get('covers'), dict) else {}
        for item in [x.strip() for x in args.covers.split(',') if x.strip()]:
            if '=' not in item:
                print('[ERROR] --covers 项格式须为 比例=路径（收到：%s）' % item, file=sys.stderr)
                return 1
            ak_raw, ap_raw = item.split('=', 1)
            ak = norm_aspect(ak_raw) or ak_raw.strip()
            np = norm_rel_path(proj, ap_raw)
            if not ak or not np:
                print('[ERROR] --covers 项不能为空：%s' % item, file=sys.stderr)
                return 1
            if not os.path.exists(os.path.join(proj, np)):
                print('[ERROR] --covers[%s] 指向的文件不存在：%s' % (ak, np), file=sys.stderr)
                return 1
            cmap[ak] = np
            if np not in covers:
                covers.append(np)
        if cmap:
            chosen['covers'] = cmap
            if not chosen.get('cover'):
                chosen['cover'] = cmap.get('3:4') or cmap.get('9:16') or next(iter(cmap.values()))
    meta['spec'] = SPEC
    meta['covers'] = covers
    meta['chosen'] = chosen
    write_json(meta_path, meta)
    export_copy_md(proj)
    rep = validate_meta(proj)
    if not args.json:
        print('已更新 chosen 并刷新 06-cover/copy.md')
    return _print_check_report(rep, as_json=args.json)


def cmd_export(args):
    proj = os.path.abspath(args.proj)
    try:
        out = export_copy_md(proj, args.out)
    except ValueError as exc:
        print('[ERROR] %s' % exc, file=sys.stderr)
        return 1
    print('已导出：%s' % norm_rel_path(proj, out))
    return 0


def cmd_sanitize_channels(args):
    rep = sanitize_channels_report(args.short_title)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep['ok'] else 1
    print('原短标题：%s' % rep['input'])
    print('加权字数：%g（要求 %d–%d，中文/非ASCII=1，ASCII字母数字空格=0.5）' % (rep['weight'], rep['min_weight'], rep['max_weight']))
    if rep['ok']:
        print('✓ 符合视频号短标题规范')
        return 0
    print('✗ 不合规：')
    for e in rep['errors']:
        print('  [ERROR] %s' % e)
    for h in rep['hints']:
        print('  [提示]  %s' % h)
    if rep['suggested'] and rep['suggested'] != rep['input']:
        status = '合规' if rep['suggested_ok'] else '仍需调整字数'
        print('建议修改：%s（加权 %g 字，%s）' % (rep['suggested'], rep['suggested_weight'], status))
    return 1


def build_parser():
    ap = argparse.ArgumentParser(description='Studio C 06 封面与元数据校验管理脚本')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p1 = sub.add_parser('aspects', help='推算目标平台必出封面比例')
    p1.add_argument('proj')
    p1.add_argument('--aspect')
    p1.add_argument('--platforms')
    p1.add_argument('--json', action='store_true')
    p1.set_defaults(func=cmd_aspects)
    p2 = sub.add_parser('init', help='规范化写入 06-cover/meta.json，导出 copy.md 并校验')
    p2.add_argument('proj')
    p2.add_argument('--input')
    p2.add_argument('--stdin', action='store_true')
    p2.add_argument('--json', action='store_true')
    p2.set_defaults(func=cmd_init)
    p3 = sub.add_parser('check', help='按分平台规则与 studioc check 06 强校验')
    p3.add_argument('proj')
    p3.add_argument('--json', action='store_true')
    p3.set_defaults(func=cmd_check)
    p4 = sub.add_parser('choose', help='写入 chosen、补全 covers、刷新 copy.md 并校验')
    p4.add_argument('proj')
    p4.add_argument('--cover')
    p4.add_argument('--covers')
    p4.add_argument('--title')
    p4.add_argument('--json', action='store_true')
    p4.set_defaults(func=cmd_choose)
    p5 = sub.add_parser('export', help='导出可读可复制的 06-cover/copy.md')
    p5.add_argument('proj')
    p5.add_argument('--out')
    p5.set_defaults(func=cmd_export)
    p6 = sub.add_parser('sanitize-channels', help='检测视频号短标题加权字数和非法符号并给修改建议')
    p6.add_argument('short_title')
    p6.add_argument('--json', action='store_true')
    p6.set_defaults(func=cmd_sanitize_channels)
    return ap


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
