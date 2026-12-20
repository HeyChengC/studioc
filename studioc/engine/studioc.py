# -*- coding: utf-8 -*-
"""Studio C（studioc）的小工具：建项目、收文件、记状态、写日志、检查格式、更新进度页、存配方。只用 Python 标准库。

  python studioc.py new <放项目的文件夹> "<题目>" [--goal film,cover,publish] [--aspect 9:16] [--duration 60] [--platforms douyin,bilibili]
  python studioc.py add <项目> <文件或文件夹> --kind host|ref|script|audio|other [--partial] [--note "用户怎么说的"]
  python studioc.py set <项目> <模块> todo|doing|done|skip|back [--skill 名] [--addons a,b] [--note 说明] [--progress 0.4]
  python studioc.py log <项目> <模块> <skill> [--in 文件 ...] [--out 文件 ...] [--fail] [--note 说明] [--version 1.2.0]
  python studioc.py check <项目> [模块 ...] [--deep]
  python studioc.py progress <项目>
  python studioc.py open <项目>
  python studioc.py recipe <项目> "<配方名>"
  python studioc.py ask <项目> <模块> "<问题>" [--skill 名] [--options 甲 乙] [--default 0]
  python studioc.py answer <项目> <问题号> "<答案>"
  python studioc.py doctor [--fix] [--only 名 ...]
  python studioc.py prefer [<模块> [<skill>] [--addons a,b] | --clear <模块>]
  python studioc.py estimate <项目>
  python studioc.py format <项目> [--full] [--aspect 9:16] [--duration 60] [--platforms douyin,bilibili]
  python studioc.py version

模块写全名（05-edit）或只写编号（05）都行。check 不写模块，就查已完成的和已经有产出的模块。
--deep 会用 ffprobe/ffmpeg 查成片的画幅、时长、响度、黑屏。退出码：0 通过，1 有要改的。
"""
import argparse, datetime, hashlib, json, os, re, sys, time

SPEC = 'studio/1'
VERSION = '0.9.10'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = [('01-topic', '选题'), ('02-script', '写稿'), ('03-voice', '配音'), ('04-assets', '素材'),
           ('05-edit', '剪辑出片'), ('06-cover', '封面·标题·标签'), ('07-compliance', '合规审核'), ('08-publish', '待发布')]
NAMES = dict(MODULES)
KINDS = ['host', 'ref', 'script', 'audio', 'other']
GOALS = ['film', 'cover', 'publish']
DEFAULT_PLATFORMS = ('douyin', 'channels', 'bilibili', 'wechat_mp', 'x')
PLATFORMS = {'wechat_mp': None, 'douyin': 30, 'xiaohongshu': 20, 'bilibili': 80, 'channels': 16, 'x': None}
PLAT_ALIAS = {'dy': 'douyin', 'xhs': 'xiaohongshu', 'bili': 'bilibili', 'wechat_channels': 'channels',
              'shipinhao': 'channels', 'twitter': 'x', 'mp': 'wechat_mp', 'gongzhonghao': 'wechat_mp'}
SKILL_ALIASES = {
    'spoken-script': 'script',
    'api-voice': 'voiceapi',
    'host-polish': 'voicehost',
    'temp-voice': 'voicetemp',
    'cn-sourcing': 'media',
    'footage': 'mediaclip',
    'news-snap': 'medianews',
    'bgm': 'mediabgm',
    'publish-check': 'check',
    'publish-fill': 'publish',
}
STATUS = ['todo', 'doing', 'done', 'skip', 'back']
LEVELS = ['block', 'warn', 'info']
WHERE = ['script', 'subtitle', 'frame', 'cover', 'title', 'tag', 'audio', 'desc', 'asset']
IMG = ('.png', '.jpg', '.jpeg', '.webp')


# ---------- 基础 ----------
def now():
    return datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')


def rj(p, default=None):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except ValueError:
        return 'BAD_JSON'


def _atomic(p, text):
    tmp = '%s.%x%x.tmp' % (p, int(time.time() * 1e6), id(object()))
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    os.replace(tmp, p)


def wj(p, obj):
    _atomic(p, json.dumps(obj, ensure_ascii=False, indent=1) + '\n')


class locked:
    """改 project.json / questions.json / log.jsonl / progress.js 之前先拿锁。
    同时跑的模块（比如 03 和 04）各自调 studioc.py，会在这里排队，不会互相覆盖。"""

    def __init__(self, proj):
        self.d = os.path.abspath(proj)
        self.p = os.path.join(self.d, '.lock')

    def __enter__(self):
        if not os.path.isdir(self.d) or not os.path.isfile(os.path.join(self.d, 'project.json')):
            raise SystemExit('不是 Studio C 项目（缺 project.json）：%s' % self.d)
        end = time.time() + 60
        while True:
            try:
                with open(self.p, 'x') as f:
                    f.write(now())
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.p) > 120:
                        os.remove(self.p)
                        continue
                except OSError:
                    continue
                if time.time() > end:
                    raise SystemExit('项目被另一个步骤占着超过 60 秒：%s（确认没在跑的话，删掉它再试）' % self.p)
                time.sleep(0.1)

    def __exit__(self, *exc):
        try:
            os.remove(self.p)
        except OSError:
            pass
        return False


def _copy(src, dst):
    if os.path.isdir(src):
        for dp, dn, fn in os.walk(src):
            sub = os.path.relpath(dp, src)
            os.makedirs(os.path.join(dst, sub), exist_ok=True)
            for f in fn:
                _copy(os.path.join(dp, f), os.path.join(dst, sub, f))
        return
    with open(src, 'rb') as a, open(dst, 'wb') as b:
        while True:
            chunk = a.read(8 << 20)
            if not chunk:
                break
            b.write(chunk)


def safe(name):
    s = str(name).replace('%', '\uFF05')
    return re.sub(r'[\\/:*?"<>|#&\s]+', '_', s).strip('_') or 'untitled'


def mod(m):
    m = str(m).strip()
    for k, _ in MODULES:
        if m in (k, k[:2]) or m.zfill(2) == k[:2]:
            return k
    raise SystemExit('没有这个模块：%s（可用：%s）' % (m, '、'.join(k for k, _ in MODULES)))


def P(proj, *a):
    return os.path.join(proj, *a)


def rel(proj, p):
    return os.path.relpath(p, proj).replace(os.sep, '/')


def load(proj):
    pj = rj(P(proj, 'project.json'))
    if not isinstance(pj, dict):
        raise SystemExit('不是 Studio C 项目（project.json 缺失或坏了）：%s' % proj)
    for k, v in (('input', []), ('recipe', {}), ('status', {}), ('live', {}), ('format', {}), ('goal', [])):
        pj.setdefault(k, v)
    return pj


def save(proj, pj):
    pj['updated'] = now()
    wj(P(proj, 'project.json'), pj)


def _parse_goal(goal):
    gs = [g.strip() for g in str(goal or '').split(',') if g.strip()]
    bad = [g for g in gs if g not in GOALS]
    if not gs or bad:
        raise SystemExit('goal 不对：%s（可用：%s）' % ('、'.join(bad) or '空', '、'.join(GOALS)))
    return list(dict.fromkeys(gs))


def _parse_aspect(aspect):
    s = str(aspect).strip().replace('：', ':').replace('x', ':').replace('×', ':')
    m = re.fullmatch(r'(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)', s)
    if not m or float(m.group(1)) <= 0 or float(m.group(2)) <= 0:
        raise SystemExit('aspect 写法不对：%s（写成 9:16、16:9、3:4、1:1）' % aspect)
    return '%s:%s' % (m.group(1), m.group(2))


def _parse_platforms(plats):
    ps = [PLAT_ALIAS.get(p.strip().lower(), p.strip().lower()) for p in str(plats or '').split(',') if p.strip()]
    bad = [p for p in ps if p not in PLATFORMS]
    if bad:
        raise SystemExit('不认识的平台：%s（可用：%s）' % ('、'.join(bad), '、'.join(PLATFORMS)))
    return list(dict.fromkeys(ps))


def _canon_skill(name):
    if not isinstance(name, str):
        return name
    s = name.strip()
    return SKILL_ALIASES.get(s, s)


def _canon_addons(adds):
    out = []
    for a in adds or []:
        ca = _canon_skill(a) if isinstance(a, str) else a
        if ca and ca not in out:
            out.append(ca)
    return out


def _canon_recipe_entry(v):
    if isinstance(v, str):
        return _canon_skill(v)
    if isinstance(v, dict):
        nv = dict(v)
        if isinstance(nv.get('main'), str):
            nv['main'] = _canon_skill(nv['main'])
        if isinstance(nv.get('addons'), list):
            nv['addons'] = _canon_addons(nv['addons'])
        return nv
    return v


def _reg_skills():
    reg = rj(os.path.join(ROOT, 'registry.json'), {})
    return [s for s in (reg.get('skills') or []) if isinstance(s, dict)] if isinstance(reg, dict) else []


def _check_skill_reg(m, skill, strict=False):
    if not skill or skill == 'manual':
        return
    cskill = _canon_skill(skill)
    sks = _reg_skills()
    hit = next((s for s in sks if _canon_skill(s.get('name')) == cskill), None)
    if hit and hit.get('module') != m:
        raise SystemExit('skill "%s" 属于模块 %s，不属于 %s' % (cskill, hit.get('module'), m))
    if not hit:
        if strict:
            avail = [s.get('name') for s in sks if s.get('module') == m]
            raise SystemExit('registry.json 里没有 "%s"（%s 可用：%s）' % (cskill, m, '、'.join(avail) or '暂无'))
        print('! 注意：registry.json 里没有 "%s"（如属自用或临时标记可忽略）' % cskill)


# ---------- new / add / set / log ----------
def cmd_new(parent, title, goal, aspect=None, duration=None, platforms=None):
    gs = _parse_goal(goal)
    fmt = {}
    if aspect:
        fmt['aspect'] = _parse_aspect(aspect)
    if duration is not None:
        if float(duration) <= 0:
            raise SystemExit('duration 必须是正数（秒），时长由内容定时不要传 --duration')
        fmt['duration'] = float(duration)
    plats = _parse_platforms(platforms) if platforms else (list(DEFAULT_PLATFORMS) if 'publish' in gs else [])
    os.makedirs(parent, exist_ok=True)
    base = '%s_%s' % (datetime.date.today().isoformat(), safe(title))
    proj, n = os.path.join(parent, base), 2
    while os.path.exists(proj):
        proj, n = os.path.join(parent, '%s_%d' % (base, n)), n + 1
    for k in KINDS:
        os.makedirs(P(proj, '00-input', k))
    for k, _ in MODULES:
        os.makedirs(P(proj, k), exist_ok=True)
    os.makedirs(P(proj, '05-edit', 'work'), exist_ok=True)
    pj = {'spec': SPEC, 'studio': VERSION, 'id': os.path.basename(proj), 'title': title, 'created': now(),
          'goal': gs, 'format': fmt,
          'input': [], 'recipe': {}, 'status': {k: 'todo' for k, _ in MODULES}, 'live': {}}
    if plats:
        pj['platforms'] = plats
    save(proj, pj)
    wj(P(proj, 'questions.json'), [])
    open(P(proj, 'log.jsonl'), 'a', encoding='utf-8').close()
    _sync_progress_html(proj, force=True)
    _refresh(proj)
    print(os.path.normpath(proj))
    return 0


def _add(proj, src, kind, note='', partial=False):
    if partial and kind not in ('audio', 'host'):
        raise SystemExit('--partial 仅适用于配音或口播片段')
    pj = load(proj)
    if not os.path.exists(src):
        raise SystemExit('找不到：%s' % src)
    d = P(proj, '00-input', kind)
    os.makedirs(d, exist_ok=True)
    name = os.path.basename(os.path.normpath(src))
    stem, ext = os.path.splitext(name)
    dst, n = os.path.join(d, name), 2
    while os.path.exists(dst):
        dst, n = os.path.join(d, '%s_%d%s' % (stem, n, ext)), n + 1
    _copy(src, dst)
    r = rel(proj, dst)
    entry = {'file': r, 'kind': kind, 'note': note, 'at': now()}
    if partial:
        entry['x_partial'] = True
    pj['input'].append(entry)
    save(proj, pj)
    _refresh(proj)
    print(r)
    return 0


def _set(proj, m, status, skill=None, addons=None, note=None, progress=None):
    pj = load(proj)
    m = mod(m)
    old_st = pj['status'].get(m)
    pj['status'][m] = status
    if skill is not None:
        skill = _canon_skill(skill)
    if skill:
        _check_skill_reg(m, skill, strict=False)
    cur = _canon_recipe_entry(pj['recipe'].get(m))
    cur_main = cur.get('main') if isinstance(cur, dict) else (cur if isinstance(cur, str) else None)
    cur_adds = list(cur.get('addons') or []) if isinstance(cur, dict) else []
    if skill is not None or addons is not None:
        main_s = skill if skill is not None else cur_main
        adds = _canon_addons(a.strip() for a in addons.split(',') if a.strip()) if addons is not None else cur_adds
        if addons is not None:
            for a in adds:
                _check_skill_reg(m, a, strict=False)
        if main_s:
            pj['recipe'][m] = {'main': main_s, 'addons': adds} if adds else main_s
        elif adds:
            pj['recipe'][m] = {'main': None, 'addons': adds}
    live = pj['live'].get(m, {})
    t = now()
    if note is not None:
        live['note'] = note
    elif status == 'done' and old_st == 'doing':
        live.pop('note', None)
    if progress is not None:
        live['progress'] = max(0.0, min(1.0, float(progress)))
    if status != 'doing':
        live.pop('progress', None)
    if status in ('todo', 'skip'):
        live.pop('started', None)
        live.pop('ended', None)
        if note is None:
            live.pop('note', None)
    if status == 'back':
        live.pop('ended', None)
        live.pop('started', None)
    if status == 'doing':
        if old_st != 'doing' and note is None:
            live.pop('note', None)
        if old_st != 'doing' or not live.get('started'):
            live['started'] = t
        live.pop('ended', None)
    if status == 'done' and (old_st != 'done' or not live.get('ended')):
        live['ended'] = t
    live['at'] = t
    pj['live'][m] = live
    save(proj, pj)
    _refresh(proj, generate_posters=(m == '04-assets' and status == 'done'))
    return 0


def _log(proj, m, skill, ins, outs, ok=True, note='', version=None):
    load(proj)
    rec = {'t': now(), 'module': mod(m), 'skill': _canon_skill(skill), 'version': version,
           'in': ins or [], 'out': outs or [], 'ok': ok, 'note': note}
    with open(P(proj, 'log.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    _refresh(proj)
    return 0


# ---------- check ----------
def _spec(obj, name, E):
    if obj == 'BAD_JSON':
        E.append('%s 不是合法的 json' % name)
        return False
    if obj is None:
        E.append('缺 %s' % name)
        return False
    if not isinstance(obj, dict):
        E.append('%s 顶层要是 JSON 对象' % name)
        return False
    if not str(obj.get('spec', '')).startswith('studio/'):
        E.append('%s 缺 "spec": "%s"' % (name, SPEC))
    return True


def _is_temp_voice(proj):
    w = rj(P(proj, '03-voice', 'words.json'))
    return isinstance(w, dict) and isinstance(w.get('x_tts'), dict) and bool(w['x_tts'].get('temp'))


def _is_excerpt(entry):
    if 'x_partial' in entry:
        return entry['x_partial'] is True
    # 旧项目只在备注里标明“仅前三段”等范围，不能按音频长短猜测。
    return bool(re.match(r'^(?:仅含?|只有|只含|只录了)(?:开头|片头|前\s*[\d一二三四五六七八九十两]+\s*(?:段|句|秒))',
                         str(entry.get('note') or '').strip()))


def _partial_voice(proj, words):
    if words.get('x_partial'):
        return True
    lines = words.get('lines')
    return isinstance(lines, list) and len(lines) < len(_script_ids(proj) or [])


def _voice_dur(proj):
    w = rj(P(proj, '03-voice', 'words.json'))
    if isinstance(w, dict) and isinstance(w.get('duration'), (int, float)) and w['duration'] > 0:
        return None if _partial_voice(proj, w) else float(w['duration'])
    return None


def _project_platforms(pj):
    if isinstance(pj.get('platforms'), list) and pj['platforms']:
        return [PLAT_ALIAS.get(str(p).strip().lower(), str(p).strip().lower()) for p in pj['platforms'] if str(p).strip()]
    rec = (pj.get('recipe') or {}).get('08-publish')
    if isinstance(rec, list):
        ps = [PLAT_ALIAS.get(str(p).strip().lower(), str(p).strip().lower()) for p in rec if str(p).strip()]
        if ps and all(p in PLATFORMS for p in ps):
            return ps
    if isinstance(rec, dict) and isinstance(rec.get('platforms'), list):
        return [PLAT_ALIAS.get(str(p).strip().lower(), str(p).strip().lower()) for p in rec['platforms'] if str(p).strip()]
    return list(DEFAULT_PLATFORMS) if 'publish' in (pj.get('goal') or []) else []


def _exists(proj, f, what, E):
    if not f or not os.path.exists(P(proj, f)):
        E.append('%s 指向的文件不存在：%s' % (what, f))
        return False
    return True


def _script_ids(proj):
    s = rj(P(proj, '02-script', 'script.json'))
    if isinstance(s, dict) and isinstance(s.get('lines'), list):
        return [l.get('id') for l in s['lines'] if isinstance(l, dict)]
    return None


def c_project(proj, E, W, deep):
    pj = rj(P(proj, 'project.json'))
    if not _spec(pj, 'project.json', E):
        return
    for it in pj.get('input', []):
        if isinstance(it, dict):
            _exists(proj, it.get('file'), '00-input 登记的文件', E)
    for k, st in (pj.get('status') or {}).items():
        if st not in STATUS:
            E.append('project.json 里 %s 的状态不认识：%s' % (k, st))
    if isinstance(pj.get('platforms'), list):
        bad = [p for p in pj['platforms'] if PLAT_ALIAS.get(str(p).lower(), str(p).lower()) not in PLATFORMS]
        if bad:
            E.append('project.json 的 platforms 里有不认识的平台：%s' % '、'.join(map(str, bad)))
    q = rj(P(proj, 'questions.json'), [])
    if q == 'BAD_JSON':
        E.append('questions.json 不是合法的 json')
    elif isinstance(q, list):
        n = len([x for x in q if isinstance(x, dict) and x.get('answer') is None])
        if n:
            W.append('questions.json 里还有 %d 个问题没问用户' % n)


def c_topic(proj, E, W, deep):
    p = P(proj, '01-topic', 'topic.md')
    if not os.path.exists(p):
        E.append('缺 01-topic/topic.md')
        return
    t = open(p, encoding='utf-8').read()
    if not re.search(r'^# \S', t, re.M):
        E.append('topic.md 第一行要是 "# 题目"')
    if '一句话' not in t:
        W.append('topic.md 没写"一句话"')


def c_script(proj, E, W, deep):
    s = rj(P(proj, '02-script', 'script.json'))
    if not _spec(s, '02-script/script.json', E):
        return
    lines = s.get('lines')
    if not isinstance(lines, list) or not lines:
        E.append('script.json 的 lines 是空的')
        return
    seen = set()
    for i, l in enumerate(lines, 1):
        if not isinstance(l, dict):
            E.append('script.json 第 %d 行不是对象' % i)
            continue
        lid = l.get('id')
        if not lid:
            E.append('script.json 第 %d 行缺 id' % i)
        elif lid in seen:
            E.append('script.json 的 id 重复：%s' % lid)
        seen.add(lid)
        if not str(l.get('text', '')).strip():
            E.append('script.json 的 %s 没有 text' % (lid or i))
        if 'say' in l and not isinstance(l.get('say'), str):
            E.append('script.json 的 %s 的 say 要是文字' % (lid or i))
    fp = P(proj, '02-script', 'facts.md')
    if os.path.exists(fp):
        n = len(re.findall(r'^\|.*待核', open(fp, encoding='utf-8').read(), re.M))
        if n:
            W.append('facts.md 里有 %d 条事实待核，给用户看稿子时一起说' % n)


def c_voice(proj, E, W, deep):
    w = rj(P(proj, '03-voice', 'words.json'))
    if not _spec(w, '03-voice/words.json', E):
        return
    if w.get('x_partial'):
        E.append('当前为片段配音，请补齐全稿配音后再确认完成')
    if not w.get('audio') and not w.get('video'):
        E.append('words.json 要写 audio 或 video')
    for k in ('audio', 'video'):
        if w.get(k):
            _exists(proj, w.get(k), 'words.json 的 %s' % k, E)
    dur = w.get('duration')
    if not isinstance(dur, (int, float)) or dur <= 0:
        E.append('words.json 的 duration 要是正数（秒）')
        dur = None
    lines = w.get('lines')
    if not isinstance(lines, list) or not lines:
        E.append('words.json 的 lines 是空的')
        return
    prev, two = -1.0, 0
    valid_lines = []
    for i, l in enumerate(lines, 1):
        if not isinstance(l, dict):
            E.append('words.json 第 %d 行不是对象' % i)
            continue
        valid_lines.append(l)
        lid = l.get('id', '?')
        s, e = l.get('start'), l.get('end')
        if not isinstance(s, (int, float)) or not isinstance(e, (int, float)) or e < s:
            E.append('%s 的 start/end 不对' % lid)
            continue
        if s < prev - 0.5:
            W.append('%s 比上一句开始得还早' % lid)
        prev = s
        if dur and e > dur + 0.05:
            E.append('%s 的 end 超过了 duration' % lid)
        ch = l.get('chars')
        if not isinstance(ch, list) or not ch:
            E.append('%s 缺 chars（逐字时间）' % lid)
            continue
        bad_ch = any(not (isinstance(c, list) and len(c) >= 2 and isinstance(c[1], (int, float))
                          and (len(c) < 3 or isinstance(c[2], (int, float)))) for c in ch)
        if bad_ch:
            E.append('%s 的 chars 要写成 [字, 起, 止]' % lid)
        elif any(len(c) == 2 for c in ch):
            two += 1
    if two:
        W.append('%d 句的 chars 只有起时间，缺止时间' % two)
    if _is_temp_voice(proj):
        W.append('03-voice 还是临时占位配音（temp: true），交片和发布前必须换成正式配音')
    ids = _script_ids(proj)
    if ids is not None and len(valid_lines) == len(lines) and [l.get('id') for l in valid_lines] != ids:
        E.append('words.json 的句子 id 和 script.json 对不上（数量或顺序不同）')


def c_assets(proj, E, W, deep):
    s = rj(P(proj, '04-assets', 'sources.json'))
    if not _spec(s, '04-assets/sources.json', E):
        return
    items = s.get('items')
    if not isinstance(items, list):
        E.append('sources.json 缺 items')
        return
    unk, seen = [], set()
    script_ids = set(_script_ids(proj) or [])
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            E.append('sources.json 第 %d 条不是对象' % i)
            continue
        iid = it.get('id') or it.get('file') or '?'
        if it.get('id'):
            if it['id'] in seen:
                E.append('sources.json 的素材 id 重复：%s' % it['id'])
            seen.add(it['id'])
        _exists(proj, it.get('file'), '素材 %s' % iid, E)
        if it.get('kind') not in ('image', 'video', 'audio'):
            E.append('素材 %s 的 kind 要是 image / video / audio' % iid)
        if not it.get('src_url'):
            E.append('素材 %s 缺出处 src_url（自己做的写 self，AI 生成的写 generated）' % iid)
        if not it.get('x_unused') and str(it.get('license') or '').strip().lower() in ('', 'unknown'):
            unk.append(str(iid))
        if script_ids and isinstance(it.get('for'), list):
            bad_for = [x for x in it['for'] if x not in script_ids]
            if bad_for:
                W.append('素材 %s 的 for 指向了 script.json 里没有的句子：%s' % (iid, '、'.join(map(str, bad_for))))
    if unk:
        W.append('%d 个素材授权未知（%s%s），提醒用户自己确认' % (len(unk), '、'.join(unk[:5]), '…' if len(unk) > 5 else ''))


SHOT_HEAD = re.compile(r'^## 镜\s*(\d+)\s*[｜|]\s*([^–\-—~\s]+)\s*[–\-—~]\s*([^\s秒]+)\s*秒?', re.M)
SHOT_FIELDS = ['观众要懂', '屏上有什么', '怎么变', '怎么接上一镜', '对应参考', '哇点', '素材来源']


def _sec(t):
    if ':' in t:
        m, s = t.split(':', 1)
        return int(m) * 60 + float(s)
    return float(t)


def c_shots(proj, E, W):
    p = P(proj, '05-edit', 'shots.md')
    if not os.path.exists(p):
        E.append('缺分镜表 05-edit/shots.md')
        return
    t = re.sub(r'<!--.*?-->', '', open(p, encoding='utf-8').read(), flags=re.S)
    heads = list(SHOT_HEAD.finditer(t))
    if not heads:
        E.append('shots.md 里没有 "## 镜 1 ｜ 0.0–3.2 秒" 这样的镜头标题')
        return
    prev_end = 0.0
    for i, h in enumerate(heads):
        n = h.group(1)
        try:
            a, b = _sec(h.group(2)), _sec(h.group(3))
        except ValueError:
            E.append('镜 %s 的起止秒没填或写法不对：%s–%s' % (n, h.group(2), h.group(3)))
            continue
        if abs(a - prev_end) > 0.05:
            E.append('镜 %s 从 %s 秒开始，没接上上一镜的 %s 秒' % (n, a, prev_end))
        if b <= a:
            E.append('镜 %s 的结束不晚于开始' % n)
        prev_end = b
        body = t[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(t)]
        miss = []
        for fld in SHOT_FIELDS:
            m = re.search(r'^- ' + fld + r'[^：:\n]*[：:](.*)$', body, re.M)
            v = m.group(1).strip() if m else ''
            if not v or v == '同上' or '<' in v:
                miss.append(fld)
        if miss:
            E.append('镜 %s 没填：%s' % (n, '、'.join(miss)))
    dur = (load(proj).get('format') or {}).get('duration') or _voice_dur(proj)
    if dur and abs(prev_end - float(dur)) > max(3, 0.1 * float(dur)):
        W.append('分镜总长 %.1f 秒，和目标/配音时长 %.1f 秒差得多' % (prev_end, float(dur)))


def _run(cmd):
    import subprocess
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='ignore')


def _deep_film(proj, film, E, W):
    import shutil
    if not shutil.which('ffprobe') or not shutil.which('ffmpeg'):
        W.append('没找到 ffmpeg / ffprobe，跳过成片底线检查')
        return
    pr = _run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type,width,height', '-of', 'json', film])
    try:
        info = json.loads(pr.stdout)
    except ValueError:
        E.append('成片读不出来（ffprobe 失败）')
        return
    dur = float((info.get('format') or {}).get('duration') or 0)
    vs = [s for s in info.get('streams', []) if s.get('codec_type') == 'video']
    au = [s for s in info.get('streams', []) if s.get('codec_type') == 'audio']
    if not vs:
        E.append('成片没有画面')
        return
    if not au:
        E.append('成片没有声音')
    fmt = load(proj).get('format') or {}
    w, h = vs[0].get('width'), vs[0].get('height')
    asp = fmt.get('aspect')
    if asp and w and h:
        try:
            x, y = (float(v) for v in str(asp).split(':'))
            if abs(w / h - x / y) > 0.02:
                E.append('成片画幅 %sx%s，和要的 %s 不一样' % (w, h, asp))
        except ValueError:
            pass
    want = fmt.get('duration') or _voice_dur(proj)
    if want and abs(dur - float(want)) > max(3, 0.1 * float(want)):
        W.append('成片 %.1f 秒，和目标/配音时长 %.1f 秒差得多' % (dur, float(want)))
    if au:
        r = _run(['ffmpeg', '-nostdin', '-hide_banner', '-i', film, '-af', 'ebur128=peak=true', '-f', 'null', '-'])
        m = re.findall(r'I:\s*(-?[\d.]+) LUFS', r.stderr)
        if m:
            lufs = float(m[-1])
            if abs(lufs + 14) > 1.0:
                E.append('响度 %.1f LUFS，要在 -14 上下 1 以内' % lufs)
        pk = re.findall(r'Peak:\s*(-?[\d.]+) dBFS', r.stderr)
        if pk and float(pk[-1]) > -1.0:
            W.append('真峰值 %s dBFS，超过 -1，可能爆音' % pk[-1])
    r = _run(['ffmpeg', '-nostdin', '-hide_banner', '-i', film, '-vf', 'blackdetect=d=0.5:pix_th=0.08', '-an', '-f', 'null', '-'])
    n = len(re.findall(r'black_start', r.stderr))
    if n:
        W.append('成片里有 %d 段超过 0.5 秒的黑屏，看一眼是不是故意的' % n)


def _is_prebuilt_film(proj):
    """已有成片路线（modules.md：00-input/other/ 里给了现成 mp4，拷成 film.mp4，从 06 开始）"""
    pj = load(proj)
    rec = pj.get('recipe', {}).get('05-edit')
    if rec not in (None, 'existing', 'prebuilt'):
        return False
    has_other_vid = any(it.get('kind') == 'other' and str(it.get('file', '')).lower().endswith(('.mp4', '.mov', '.mkv', '.webm', '.m4v'))
                        for it in pj.get('input', []) if isinstance(it, dict))
    return has_other_vid and not os.path.exists(P(proj, '05-edit', 'shots.md')) and not os.path.exists(P(proj, '05-edit', 'review.json'))


def c_edit(proj, E, W, deep):
    film = P(proj, '05-edit', 'film.mp4')
    if os.path.exists(film) and _is_prebuilt_film(proj):
        W.append('已有成片路线：跳过 shots.md 和 review.json 检查')
        if deep:
            _deep_film(proj, film, E, W)
        return
    c_shots(proj, E, W)
    if not os.path.exists(film):
        E.append('缺成片 05-edit/film.mp4')
    r = rj(P(proj, '05-edit', 'review.json'))
    if r is None:
        E.append('还没审片（缺 05-edit/review.json）')
    elif _spec(r, '05-edit/review.json', E):
        if not isinstance(r.get('pass'), bool):
            E.append('review.json 要写 pass: true / false')
        elif r.get('pass') is False:
            E.append('审片没过（pass: false）：%d 条问题，按 back_to 退回改完再过' % len(r.get('issues') or []))
    if deep and os.path.exists(film):
        _deep_film(proj, film, E, W)


def c_cover(proj, E, W, deep):
    m = rj(P(proj, '06-cover', 'meta.json'))
    if not _spec(m, '06-cover/meta.json', E):
        return
    covers = m.get('covers')
    if not isinstance(covers, list) or not covers:
        E.append('meta.json 的 covers 要是非空列表')
        covers = []
    for c in covers:
        if not isinstance(c, str):
            E.append('meta.json 的 covers 里有非路径项：%r' % (c,))
        else:
            _exists(proj, c, '封面', E)
    titles = m.get('titles')
    if not isinstance(titles, list) or not titles:
        E.append('meta.json 的 titles 要是非空列表')
        titles = []
    if not m.get('tags'):
        W.append('meta.json 里没有标签')
    chosen = m.get('chosen')
    if not isinstance(chosen, dict) or not chosen:
        W.append('用户还没挑封面和标题（chosen）')
    else:
        ti = chosen.get('title')
        if isinstance(ti, int) and not (0 <= ti < len(titles)):
            E.append('chosen.title 下标 %d 越界（共 %d 个标题）' % (ti, len(titles)))
        cc = chosen.get('cover')
        if isinstance(cc, str) and covers and cc not in covers:
            W.append('chosen.cover (%s) 不在 covers 列表里' % cc)
        if isinstance(chosen.get('covers'), dict):
            for ak, ap in chosen['covers'].items():
                _exists(proj, ap, 'chosen.covers[%s]' % ak, E)
    pj = load(proj)
    plats = _project_platforms(pj)
    pp = m.get('per_platform') if isinstance(m.get('per_platform'), dict) else {}
    ti = chosen.get('title', 0) if isinstance(chosen, dict) else 0
    base_title = titles[ti] if isinstance(ti, int) and 0 <= ti < len(titles) else (ti if isinstance(ti, str) else (titles[0] if titles else ''))
    for p in plats:
        pinfo = pp.get(p) if isinstance(pp.get(p), dict) else {}
        if p == 'x':
            if not str(pinfo.get('text') or '').strip():
                W.append('目标平台含 X，但 per_platform.x.text 还没写正文')
            continue
        if p == 'channels':
            pt = str(pinfo.get('short_title') or pinfo.get('title') or base_title or '').strip()
            wt = sum(0.5 if ord(ch) < 128 else 1.0 for ch in pt)
            if wt < 6 or wt > 16:
                W.append('channels 短标题加权 %.1f 字不在 6–16 字范围，在 per_platform.channels.short_title 调整' % wt)
            bad = sorted(set(ch for ch in pt if not (ch.isalnum() or ch == ' ' or ch in '《》“”：+？%℃')))
            if bad:
                W.append('channels 短标题含不支持的符号（%s），仅支持《》“”：+？%%℃和空格' % ''.join(bad))
            continue
        cap = PLATFORMS.get(p)
        pt = str(pinfo.get('title') or base_title or '')
        if cap and len(pt) > cap:
            W.append('%s 标题 %d 字超过上限 %d 字，在 per_platform.%s.title 写短一点' % (p, len(pt), cap, p))


def c_comp(proj, E, W, deep):
    c = rj(P(proj, '07-compliance', 'issues.json'))
    if not _spec(c, '07-compliance/issues.json', E):
        return
    if c.get('stage') not in ('script', 'final'):
        E.append('issues.json 的 stage 要是 script 或 final')
    raw = c.get('items') or []
    items = [it for it in raw if isinstance(it, dict)]
    if len(items) != len(raw):
        E.append('issues.json 的 items 里有不是对象的条目')
    mods = [k for k, _ in MODULES]
    for it in items:
        tag = it.get('text') or it.get('ref') or '?'
        if it.get('level') not in LEVELS:
            E.append('合规问题"%s"的 level 要是 block / warn / info' % tag)
        if it.get('where') not in WHERE:
            W.append('合规问题"%s"的 where 不认识：%s' % (tag, it.get('where')))
        if it.get('level') in ('block', 'warn'):
            if not it.get('fix'):
                E.append('合规问题"%s"没写怎么改（fix）' % tag)
            if it.get('back_to') not in mods:
                E.append('合规问题"%s"的 back_to 要写退回哪个模块（比如 02-script）' % tag)
    if c.get('stage') == 'final' and _is_temp_voice(proj):
        E.append('03-voice 仍是临时占位配音（x_tts.temp=true），不能通过发布前合规，先回 03 换正式配音')
    if not os.path.exists(P(proj, '07-compliance', 'report.md')):
        W.append('缺 07-compliance/report.md（给用户看的报告）')
    blk = [it for it in items if it.get('level') == 'block']
    if blk:
        E.append('有 %d 处会发不出去，按 back_to 退回去改' % len(blk))
    wn = [it for it in items if it.get('level') == 'warn']
    if wn:
        W.append('有 %d 处提醒或待复核（可能限流、待核事实等），告诉用户由他定' % len(wn))


def c_publish(proj, E, W, deep):
    if _is_temp_voice(proj):
        E.append('03-voice 仍是临时占位配音（x_tts.temp=true），禁止进入发布（铁规矩 9），先换正式配音重出')
    iss = rj(P(proj, '07-compliance', 'issues.json'))
    if not isinstance(iss, dict) or iss.get('stage') != 'final':
        E.append('发布前还没做 07 最终检查（issues.json 的 stage 要是 final）')
    d = P(proj, '08-publish')
    fs = sorted(f for f in os.listdir(d) if f.endswith('.json') and f != 'vertical.json') if os.path.isdir(d) else []
    if not fs:
        E.append('08-publish 里没有平台文件')
        return
    for f in fs:
        o = rj(os.path.join(d, f))
        if not _spec(o, '08-publish/' + f, E):
            continue
        for k in ('platform', 'video', 'title'):
            if not o.get(k):
                E.append('%s 缺 %s' % (f, k))
        if o.get('video'):
            _exists(proj, o.get('video'), '%s 的 video' % f, E)
        if o.get('cover'):
            _exists(proj, o.get('cover'), '%s 的 cover' % f, E)
        for ratio, path in (o.get('x_covers') or {}).items():
            _exists(proj, path, '%s 的 %s 封面' % (f, ratio), E)
        if o.get('status') not in ('filled', 'ready', 'published'):
            E.append('%s 未完成（%s） %s' % (f, o.get('status'), '、'.join(o.get('x_todo') or [])))
        if o.get('status') == 'published' and not o.get('url'):
            W.append('%s 标了 published 但还没回填 url' % f)
        if o.get('status') in ('filled', 'ready') and o.get('x_todo'):
            W.append('%s 还有 %d 项要用户自己补：%s' % (f, len(o['x_todo']), '；'.join(o['x_todo'])[:120]))


CHECKS = {'01-topic': c_topic, '02-script': c_script, '03-voice': c_voice, '04-assets': c_assets,
          '05-edit': c_edit, '06-cover': c_cover, '07-compliance': c_comp, '08-publish': c_publish}


def _has_output(proj, k):
    d = P(proj, k)
    return os.path.isdir(d) and any(os.path.isfile(os.path.join(d, f)) for f in os.listdir(d))


def cmd_check(proj, mods, deep=False):
    pj = load(proj)
    if mods:
        targets = [mod(m) for m in mods]
    else:
        targets = [k for k, _ in MODULES if pj['status'].get(k) == 'done' or _has_output(proj, k)]
    ne = nw = 0
    for k, fn in [('项目', c_project)] + [(k, CHECKS[k]) for k in targets]:
        E, W = [], []
        fn(proj, E, W, deep)
        ne, nw = ne + len(E), nw + len(W)
        tag = k if k == '项目' else '%s %s' % (k, NAMES[k])
        if not E and not W:
            print('[%s] 通过' % tag)
        for x in E:
            print('[%s] ✗ %s' % (tag, x))
        for x in W:
            print('[%s] ! %s' % (tag, x))
    print('结果：%s' % ('通过' if not ne else '%d 处要改' % ne) + ('，%d 处提醒' % nw if nw else ''))
    return 1 if ne else 0


# ---------- 进度页 ----------
PROGRESS_TPL_RE = re.compile(r'<!--\s*studioc-progress:([^>]+?)-->')
# 旧版模板标记会重复。按原版内容升级，保留项目定制的审片页。
_PROGRESS_V3_ORIGINALS = {
    '74c86242722fb97f093adbcbc73ec9bb5a794cc6dcdc8339539be2f0190d2fbf',
    '000a9eb875f64c2a78a9a2559d9c956492ee9da5c8fd8d004304a1da94cb3ced',
    '24f567b7b7c7ed048a06896fc71ca0ea2a86cf91013fee6fbb7d9f82267ee345',
    '53ff8597288d6ca01d2344c2ad6c509294b4e8f6f142906b5394d26c6f28930d',
    '9c14166d88b89d15d6747493534b491149f076bf16f792008feff35f2f8c9919',
    '72b57e846d4b55024c935ce4031ae01e32cfc7cc81517452853d827daac8c6ac',
    '7948256b9cbf56e425aabccdd218df8478ea442955621c13a7393e4c91f09cb3',
    '44192ee368050b90e93c3cbc63f3353d70d38aa1046d0155fec9381916a3ea38',
    '1737261a3e398cd26ee5f99677b3d3f505eb99e979035f729b2b3f415f46de49',
    'ee432a2557f1a1c6839778b9ae2f5a67d8b5c200d0f6e8007b67550c5ec760c6',
    'd604d20b55659707f0c02f32fd0d46ecbec52fabc23de382c33a1e69cd5df9d4',
    '8b3f042f37d83f62193a1ee10a79db6a6ab88d02243991689caa7c80a6cd5716',
    'b3913d0ded5cb3c83ee7bcea3aab48d86994c00b6dac062a489357f9c3dae884',
}
_MOD_DOING = {
    '01-topic': ('敲定选题方向', '正在帮你定选题方向'),
    '02-script': ('打磨口播稿', '正在帮你写口播稿'),
    '03-voice': ('制作旁白配音', '正在制作旁白配音'),
    '04-assets': ('搜集配图和音乐', '正在搜集配图和背景音乐'),
    '05-edit': ('剪辑合成成片', '正在剪辑合成视频成片'),
    '06-cover': ('设计封面和文案', '正在设计封面和各平台文案'),
    '07-compliance': ('发前合规体检', '正在做发布前的合规体检'),
    '08-publish': ('整理发布草稿', '正在整理各平台发布草稿'),
}


def _sync_progress_html(proj, force=False):
    tpl = os.path.join(ROOT, 'assets', 'progress.html')
    if not os.path.isfile(tpl):
        return False
    dst = P(proj, 'progress.html')
    need = force or not os.path.exists(dst)
    if not need:
        try:
            with open(tpl, encoding='utf-8', errors='ignore') as f:
                tpl_txt = f.read()
            with open(dst, encoding='utf-8', errors='ignore') as f:
                dst_txt = f.read()
        except OSError:
            return False
        m_tpl = PROGRESS_TPL_RE.search(tpl_txt)
        tpl_ver = m_tpl.group(1).strip() if m_tpl else None
        m_dst = PROGRESS_TPL_RE.search(dst_txt)
        if '<!-- 占位页' in dst_txt:
            need = (tpl_ver is not None) or (dst_txt != tpl_txt)
        elif m_dst:
            dst_ver = m_dst.group(1).strip()
            need = bool(tpl_ver and dst_ver != tpl_ver)
            if need and dst_ver in ('v3.0.0-liquid-glass', 'v3.0.1-liquid-glass', 'v3.0.2-liquid-glass', 'v3.0.3-liquid-glass',
                                    'v3.0.4-liquid-glass', 'v3.0.5-liquid-glass', 'v3.0.6-liquid-glass',
                                    'v3.0.7-liquid-glass', 'v3.0.8-liquid-glass', 'v3.0.9-liquid-glass',
                                    'v3.0.10-liquid-glass'):
                need = hashlib.sha256(dst_txt.encode('utf-8')).hexdigest() in _PROGRESS_V3_ORIGINALS
        else:
            need = False
    if need:
        tmp = '%s.%x%x.tmp' % (dst, int(time.time() * 1e6), id(object()))
        try:
            _copy(tpl, tmp)
            os.replace(tmp, dst)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise
        return True
    return False


def _read_text(p, max_bytes=200000):
    try:
        with open(p, encoding='utf-8', errors='ignore') as f:
            return f.read(max_bytes)
    except OSError:
        return None


def _rj_dict(p):
    obj = rj(p)
    return obj if isinstance(obj, dict) else None


def _norm_rel(proj, p):
    if not p or not isinstance(p, str):
        return None
    s = p.strip().replace('\\', '/')
    if not s:
        return None
    if os.path.isabs(s) or re.match(r'^[A-Za-z]:/', s):
        try:
            full = os.path.abspath(s)
            base = os.path.abspath(proj)
            if os.path.commonpath([base, full]) != base:
                return None
            s = os.path.relpath(full, base).replace(os.sep, '/')
        except ValueError:
            return None
    else:
        s = os.path.normpath(s).replace(os.sep, '/')
        if s == '.' or s == '..' or s.startswith('../'):
            return None
    while s.startswith('./'):
        s = s[2:]
    return s or None


def _existing_rel(proj, p):
    r = _norm_rel(proj, p)
    if not r:
        return None
    full = os.path.join(proj, *r.split('/'))
    return r if os.path.isfile(full) else None


def _md_field(text, labels):
    pat = '|'.join(labels)
    m = re.search(
        r'^\s*[-*•]\s*(?:\*\*)?(?:' + pat + r')(?:[^：:\n]{0,12})?(?:\*\*)?\s*[：:]\s*(.+)$',
        text,
        re.M,
    )
    if m:
        return m.group(1).strip().strip('*').strip()
    m = re.search(r'^##+\s*(?:' + pat + r')[^\n]*\n+([^\n#>\-*•].+)$', text, re.M)
    if m:
        return m.group(1).strip()
    return ''


def _art_topic(proj):
    txt = _read_text(P(proj, '01-topic', 'topic.md'))
    if not txt:
        return None
    clean = re.sub(r'<!--.*?-->', '', txt, flags=re.S).strip()
    if not clean:
        return None
    m_title = re.search(r'^#\s+(.+)$', clean, re.M)
    title = m_title.group(1).strip().strip('*').strip() if m_title else ''
    return {
        'title': title,
        'one_liner': _md_field(clean, ('一句话',)),
        'audience': _md_field(clean, ('给谁看', '目标受众', '目标观众', '受众')),
        'why_now': _md_field(clean, ('为什么现在', '切入时机', '时效')),
        'raw': clean[:1200],
    }


def _art_script(proj):
    s = _rj_dict(P(proj, '02-script', 'script.json'))
    ftxt = _read_text(P(proj, '02-script', 'facts.md'))
    if not s and not ftxt:
        return None
    title = s.get('title') if (s and isinstance(s.get('title'), str)) else None
    raw_lines = [l for l in (s.get('lines') if (s and isinstance(s.get('lines'), list)) else []) if isinstance(l, dict)]
    line_count = len(raw_lines)
    char_count = sum(_count_chars(str(l.get('say') or l.get('text') or '')) for l in raw_lines)
    est_sec = round(char_count / CPS, 1) if char_count > 0 else None
    lines = [{'id': str(l.get('id') or ''), 'text': str(l.get('text') or '').strip()} for l in raw_lines[:80]]
    facts_count = 0
    unverified_count = 0
    if ftxt:
        rows = [ln.strip() for ln in ftxt.splitlines() if ln.strip().startswith('|')]
        sep_re = re.compile(r'^\|\s*[-:]+(?:\s*\|\s*[-:]+)+\s*\|?$')
        sep_idx = next((i for i, ln in enumerate(rows) if sep_re.match(ln)), None)
        data_rows = rows[sep_idx + 1:] if sep_idx is not None else [
            ln for ln in rows if not ('说法' in ln and '状态' in ln)
        ]
        data_rows = [ln for ln in data_rows if not sep_re.match(ln)]
        facts_count = len(data_rows)
        unverified_count = sum(1 for ln in data_rows if '待核' in ln)
    return {
        'title': title,
        'line_count': line_count,
        'char_count': char_count,
        'est_sec': est_sec,
        'lines': lines,
        'facts_count': facts_count,
        'unverified_count': unverified_count,
    }


def _art_voice(proj):
    w = _rj_dict(P(proj, '03-voice', 'words.json'))
    if not w:
        return None
    dur = w.get('duration')
    tts = w.get('x_tts') if isinstance(w.get('x_tts'), dict) else {}
    lufs = w.get('x_lufs')
    return {
        'audio': _existing_rel(proj, w.get('audio')),
        'video': _existing_rel(proj, w.get('video')),
        'duration': round(float(dur), 2) if isinstance(dur, (int, float)) and dur > 0 else None,
        'partial': _partial_voice(proj, w),
        'is_temp': bool(tts.get('temp')),
        'engine': tts.get('engine') if isinstance(tts.get('engine'), str) else None,
        'lufs': round(float(lufs), 1) if isinstance(lufs, (int, float)) else None,
    }


def _video_poster(proj, video, generate):
    """缓存等比缩略帧。浏览素材时无需同时加载所有视频。"""
    source = P(proj, video)
    try:
        stat = os.stat(source)
        key = "%s:%s:%s" % (video, stat.st_size, stat.st_mtime_ns)
        name = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24] + ".jpg"
        poster = P(proj, "04-assets", "work", "previews", name)
        if os.path.isfile(poster) and os.path.getsize(poster):
            return rel(proj, poster)
        if not generate or not _which("ffmpeg"):
            return None
        os.makedirs(os.path.dirname(poster), exist_ok=True)
        temp = poster + ".tmp.jpg"
        try:
            code, message = _out([
                "ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2", "-i", source,
                "-an", "-vf", "scale=720:720:force_original_aspect_ratio=decrease,thumbnail=20",
                "-frames:v", "1", "-q:v", "3", temp,
            ], timeout=12)
            if code or not os.path.isfile(temp) or not os.path.getsize(temp):
                print("视频缩略帧生成失败，使用原视频预览：%s %s" % (video, message.strip()[-120:]), file=sys.stderr)
                return None
            os.replace(temp, poster)
        finally:
            if os.path.exists(temp):
                os.remove(temp)
        return rel(proj, poster)
    except OSError as exc:
        print("视频缩略帧不可用：%s %s" % (video, exc), file=sys.stderr)
        return None


def _art_assets(proj, generate_posters=False):
    s = _rj_dict(P(proj, '04-assets', 'sources.json'))
    if not s or not isinstance(s.get('items'), list):
        return None
    images, videos, bgm = [], [], []
    sfx_count = 0
    unknown_license_count = 0
    for it in s['items']:
        if not isinstance(it, dict) or it.get('x_unused'):
            continue
        rf = _existing_rel(proj, it.get('file'))
        if not rf:
            continue
        lic_raw = it.get('license')
        lic = str(lic_raw).strip() if lic_raw is not None else ''
        if not lic or lic.lower() == 'unknown':
            unknown_license_count += 1
        lic_out = lic or 'unknown'
        iid = str(it.get('id') or os.path.basename(rf))
        note = str(it.get('note') or '').strip()
        kind = it.get('kind')
        if kind == 'image':
            images.append({'id': iid, 'file': rf, 'note': note, 'license': lic_out})
        elif kind == 'video':
            poster = _video_poster(proj, rf, generate_posters)
            videos.append({'id': iid, 'file': rf, 'note': note, 'license': lic_out, 'poster': poster})
        elif kind == 'audio':
            low_id = iid.lower()
            low_rf = rf.lower()
            low_note = note.lower()
            is_sfx = (
                low_id.startswith('sfx')
                or '/sfx/' in low_rf
                or it.get('x_role') == 'sfx'
                or it.get('role') == 'sfx'
                or (bool(it.get('x_freesound_key')) and isinstance(it.get('x_dur'), (int, float)) and it['x_dur'] < 10)
                or (('音效' in note or '拟音' in note) and '底乐' not in note and '背景音乐' not in note and 'bgm' not in low_note)
            )
            if is_sfx:
                sfx_count += 1
            else:
                credit = str(it.get('credit') or it.get('x_credit') or it.get('author') or '').strip()
                bgm.append({'id': iid, 'file': rf, 'note': note, 'license': lic_out, 'credit': credit})
    return {
        'images': images,
        'videos': videos,
        'bgm': bgm,
        'sfx_count': sfx_count,
        'unknown_license_count': unknown_license_count,
    }


def _art_edit(proj):
    film = _existing_rel(proj, '05-edit/film.mp4')
    preview_video = None
    for cand in ('05-edit/work/preview.mp4', '05-edit/film_preview.mp4'):
        p = _existing_rel(proj, cand)
        if p:
            preview_video = p
            break
    review_sheet = None
    for cand in ('05-edit/work/review_sheet.jpg', '05-edit/work/sheet.jpg', '05-edit/work/frame_latest.jpg', '05-edit/work/frame_latest.png'):
        p = _existing_rel(proj, cand)
        if p:
            review_sheet = p
            break
    shots_txt = _read_text(P(proj, '05-edit', 'shots.md'))
    shots_count = 0
    if shots_txt:
        shots_clean = re.sub(r'<!--.*?-->', '', shots_txt, flags=re.S)
        shots_count = len(re.findall(r'^##\s+镜', shots_clean, re.M))
    rev = _rj_dict(P(proj, '05-edit', 'review.json'))
    review = None
    if rev:
        base = rev.get('base') if isinstance(rev.get('base'), dict) else {}
        issues = rev.get('issues') if isinstance(rev.get('issues'), list) else []
        review = {
            'pass': rev.get('pass') if isinstance(rev.get('pass'), bool) else None,
            'lufs': base.get('lufs') if 'lufs' in base else rev.get('lufs'),
            'safe_area': base.get('safe_area') if 'safe_area' in base else rev.get('safe_area'),
            'black_frames': base.get('black_frames') if 'black_frames' in base else rev.get('black_frames'),
            'issues_count': len(issues),
        }
    if not any((film, preview_video, review_sheet, shots_count, review)):
        return None
    return {
        'film': film,
        'film_bytes': os.path.getsize(P(proj, film)) if film else None,
        'preview_video': preview_video,
        'review_sheet': review_sheet,
        'shots_count': shots_count,
        'review': review,
    }


def _art_cover(proj):
    m = _rj_dict(P(proj, '06-cover', 'meta.json'))
    sheet = _existing_rel(proj, '06-cover/work/sheet.jpg')
    drafts = _rj_dict(P(proj, '06-cover', 'work', 'for-review.json')) or {}
    if not m and not sheet and not drafts:
        return None
    m = m or {}
    covers = []
    for c in (m.get('covers') if isinstance(m.get('covers'), list) else []):
        rc = _existing_rel(proj, c)
        if rc:
            covers.append(rc)
    titles = [str(t).strip() for t in (m.get('titles') if isinstance(m.get('titles'), list) else [])
              if isinstance(t, str) and t.strip()]
    desc = m.get('desc') if isinstance(m.get('desc'), str) else ''
    tags = [str(t).strip() for t in (m.get('tags') if isinstance(m.get('tags'), list) else [])
            if isinstance(t, str) and t.strip()]
    raw_ch = m.get('chosen')
    chosen = None
    if isinstance(raw_ch, dict) and raw_ch:
        chosen = dict(raw_ch)
        if isinstance(chosen.get('cover'), str):
            chosen['cover'] = _norm_rel(proj, chosen['cover'])
        if isinstance(chosen.get('covers'), dict):
            chosen['covers'] = {str(k): _norm_rel(proj, v) for k, v in chosen['covers'].items() if _norm_rel(proj, v)}
    raw_pp = m.get('per_platform')
    per_platform = {}
    if isinstance(raw_pp, dict):
        for pk, pv in raw_pp.items():
            if isinstance(pv, dict):
                npv = dict(pv)
                if isinstance(npv.get('cover'), str):
                    npv['cover'] = _norm_rel(proj, npv['cover'])
                per_platform[str(pk)] = npv
    return {
        'covers': covers,
        'sheet': sheet,
        'titles': titles,
        'desc': desc,
        'tags': tags,
        'chosen': chosen,
        'per_platform': per_platform,
        'drafts': {key: {field: item[field] for field in ('platform', 'title', 'short_title', 'desc', 'tags', 'text', 'x_separate_desc',
                                                                               'zone', 'source', 'mark', 'author', 'summary')
                         if field in item}
                   for key, item in drafts.items() if isinstance(item, dict)},
    }


def _art_compliance(proj):
    folder = P(proj, '07-compliance')
    c = _rj_dict(os.path.join(folder, 'issues.json')) or {}
    report = (_read_text(os.path.join(folder, 'report.md')) or '').strip()
    scan = _rj_dict(os.path.join(folder, 'work', 'candidates.json')) or {}
    stage = c.get('stage') or scan.get('stage')
    if not (c or report or scan):
        return None

    # 初筛只用来定位抽帧。风险等级和结论取自复核后的 issues 和报告。
    frames = []
    if stage == 'final':
        directory = '07-compliance/work/frames'
        index = _rj_dict(P(proj, directory, 'index.json')) or {}
        candidates = scan.get('items') if scan.get('stage') == stage else None
        marked = {it['ref'] for it in (candidates if isinstance(candidates, list) else [])
                  if isinstance(it, dict) and isinstance(it.get('ref'), str)
                  and it.get('kind') in ('疑似二维码', '画面二维码')}
        for frame in index['frames'] if isinstance(index.get('frames'), list) else []:
            name = frame.get('file') if isinstance(frame, dict) else None
            if not isinstance(name, str) or os.path.basename(name) != name or not name.lower().endswith(IMG):
                continue
            path = _existing_rel(proj, directory + '/' + name)
            if path:
                frames.append({'src': path, 't': frame.get('t'), 'kind': frame.get('kind'), 'marked': path in marked})

    raw_items = c.get('items')
    raw_items = [it for it in raw_items if isinstance(it, dict)] if isinstance(raw_items, list) else []
    rank = {'block': 0, 'warn': 1, 'info': 2}
    ordered = sorted(raw_items, key=lambda it: rank.get(it.get('level'), 3))
    items = [{
        'level': it.get('level'),
        'where': it.get('where'),
        'text': it.get('text'),
        'why': it.get('why'),
        'fix': it.get('fix'),
        'back_to': it.get('back_to'),
        'ref': it.get('ref'), 'kind': it.get('x_kind'), 'basis': it.get('x_basis'), 'at': it.get('x_at'),
    } for it in ordered]
    return {
        'stage': stage,
        'recorded': (c.get('stage') in ('script', 'final') and isinstance(c.get('items'), list)
                     and len(raw_items) == len(c['items']) and all(it.get('level') in rank for it in raw_items)),
        'report': report,
        'frames': frames,
        'ai_declare': c.get('x_ai_declare') if isinstance(c.get('x_ai_declare'), bool) else None,
        'block_count': sum(1 for it in raw_items if it.get('level') == 'block'),
        'warn_count': sum(1 for it in raw_items if it.get('level') == 'warn'),
        'info_count': sum(1 for it in raw_items if it.get('level') == 'info'),
        'items': items,
    }


def _art_publish(proj):
    d = P(proj, '08-publish')
    out = []
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if not f.endswith('.json') or f == 'vertical.json':
                continue
            o = _rj_dict(os.path.join(d, f))
            if o and o.get('platform') != '通用竖屏稿':
                out.append({
                    'platform': o.get('platform') or os.path.splitext(f)[0],
                    'status': o.get('status'),
                    'url': o.get('url'),
                    'title': o.get('title'),
                    'desc': o.get('desc'),
                    'ai_declare': o.get('x_ai') if isinstance(o.get('x_ai'), bool) else None,
                    'x_separate_desc': o.get('x_separate_desc'),
                    'short_title': o.get('short_title'),
                    **{key: o[key] for key in ('zone', 'source', 'mark', 'author', 'summary') if o.get(key)},
                    'covers': o.get('x_covers'),
                    'todo': o.get('x_todo'),
                    'note': o.get('x_note'),
                    'tags': o.get('tags'),
                })
    return out


def _collect_artifacts(proj, generate_posters=False):
    parsers = (
        ('topic', _art_topic, None),
        ('script', _art_script, None),
        ('voice', _art_voice, None),
        ('assets', lambda folder: _art_assets(folder, generate_posters), None),
        ('edit', _art_edit, None),
        ('cover', _art_cover, None),
        ('compliance', _art_compliance, None),
        ('publish', _art_publish, []),
    )
    out = {}
    for key, fn, fallback in parsers:
        try:
            out[key] = fn(proj)
        except Exception:
            out[key] = fallback
    return out


def _pending_output(proj, module, artifacts):
    """校正看板中的交付状态，保留项目里人工登记的状态。"""
    if module == '03-voice' and (artifacts.get('voice') or {}).get('partial'):
        return '配音待补齐', '当前音频只覆盖部分稿件，请补齐剩余配音'
    if module == '05-edit':
        edit = artifacts.get('edit') or {}
        if not edit.get('film'):
            return '待生成成片', '剪辑已标记完成，尚未找到成片文件'
        if (edit.get('review') or {}).get('pass') is not True and not _is_prebuilt_film(proj):
            return '审片待处理', '请核对审片意见，确认通过后再交片'
    return None


def _build_summary(pj, mods, open_qs, artifacts):
    act = [m for m in mods if m.get('status') != 'skip']
    total = len(act)
    done = sum(1 for m in act if m.get('status') == 'done')
    doing_mods = [m for m in act if m.get('status') == 'doing']
    back_mods = [m for m in act if m.get('status') == 'back']
    todo_mods = [m for m in act if m.get('status') == 'todo']
    doing = len(doing_mods)
    back = len(back_mods)
    # 每个实际参与的步骤权重相同。并行任务只累计已上报的进度。
    score = float(done)
    for stage in doing_mods:
        progress = stage.get('progress')
        if isinstance(progress, (int, float)):
            score += max(0.0, min(1.0, progress))
    percent = int(score / total * 100 + 0.5) if total else 0
    if done < total:
        percent = min(99, percent)

    voice_art = artifacts.get('voice') or {}
    script_art = artifacts.get('script') or {}
    fmt_dur = (pj.get('format') or {}).get('duration')
    voice_duration = None if voice_art.get('partial') else voice_art.get('duration')
    if isinstance(voice_duration, (int, float)) and voice_duration > 0:
        duration_sec = round(float(voice_duration), 1)
    elif isinstance(script_art.get('est_sec'), (int, float)) and script_art['est_sec'] > 0:
        duration_sec = round(float(script_art['est_sec']), 1)
    elif isinstance(fmt_dur, (int, float)) and fmt_dur > 0:
        duration_sec = round(float(fmt_dur), 1)
    else:
        duration_sec = None

    comp = artifacts.get('compliance') or {}
    block_count = comp.get('block_count') or 0
    is_temp_voice = bool(voice_art.get('is_temp'))
    cover_art = artifacts.get('cover') or {}
    has_cover = bool(cover_art.get('covers'))
    cover_unchosen = bool(has_cover and not cover_art.get('chosen'))
    has_film = bool((artifacts.get('edit') or {}).get('film'))

    pending = next((m for m in act if m.get('pending_reason')), None)
    needs_action = False
    action_text = ''
    attention_module = None
    if not act:
        stage_label = '未选择步骤'
        headline = '当前项目已跳过全部步骤'
    elif open_qs:
        stage_label = '等你拍板'
        if len(open_qs) == 1:
            headline = '有个小问题等你拍板，确认后马上继续'
        else:
            headline = '有 %d 个小问题等你拍板，确认后马上继续' % len(open_qs)
        needs_action = True
        action_text = '请看下方待确认的问题，直接回复你的想法就行'
    elif pending:
        attention_module = pending['id']
        stage_label = pending['pending_reason']
        headline = action_text = pending['note']
        needs_action = True
    elif back_mods:
        stage_label = '打磨修改中'
        headline = '正在按意见重新打磨「%s」' % back_mods[0]['name']
    elif doing_mods:
        if len(doing_mods) == 1:
            stage_label, verb = _MOD_DOING.get(doing_mods[0]['id'], (doing_mods[0]['name'], '正在推进' + doing_mods[0]['name']))
            headline = '%s，进展会自动同步到这里' % verb
        else:
            names = '和'.join(m['name'] for m in doing_mods) if doing == 2 else '%d 个步骤' % doing
            stage_label = '%s同步进行' % names
            headline = '%s，进展会自动更新' % stage_label
    elif total > 0 and done == total:
        if block_count > 0:
            stage_label = '发前待确认'
            attention_module = '07-compliance'
            if has_film and has_cover:
                headline = '成片和封面已就绪，发前还有 %d 项需处理' % block_count
            elif has_film:
                headline = '成片已就绪，发前还有 %d 项需处理' % block_count
            else:
                headline = '制作已基本完成，发前还有 %d 项需处理' % block_count
            needs_action = True
            if is_temp_voice and block_count == 1 and cover_unchosen:
                action_text = '当前为试听配音，看完样片后换正式声音并挑一版封面就能发布'
            elif is_temp_voice and block_count == 1:
                action_text = '当前为试听配音，确认样片满意后换正式声音即可发布'
            elif cover_unchosen:
                action_text = '请先处理发前体检的 %d 项必改内容，再挑一版喜欢的封面' % block_count
            else:
                action_text = '请查看发前体检中的 %d 项必改内容，处理完即可放心发布' % block_count
        elif is_temp_voice and 'film' in (pj.get('goal') or []):
            stage_label = '待更换试听配音'
            attention_module = '03-voice'
            headline = '样片使用了试听配音，正式交片前请更换'
            needs_action = True
            action_text = '确认样片后换正式配音，再检查成片'
        elif cover_unchosen:
            stage_label = '等你挑封面'
            attention_module = '06-cover'
            headline = '封面方案已准备好，请挑选一版'
            needs_action = True
            action_text = '看看封面和标题方案，告诉我你最喜欢哪一版'
        else:
            stage_label = '全部完成'
            headline = '全部制作完成，可以查看成片和文案' if has_film else '所选步骤已完成，可以查看产出'
    elif done == 0:
        stage_label = '准备开工'
        headline = '项目已建好，准备开始第一步'
    else:
        nxt = todo_mods[0] if todo_mods else None
        stage_label = ('下一步：' + nxt['name']) if nxt else '等待下一步'
        headline = ('已完成 %d/%d 步，接下来准备%s' % (done, total, nxt['name'])) if nxt else ('已完成 %d/%d 步' % (done, total))
        if block_count > 0:
            needs_action = True
            attention_module = '07-compliance'
            stage_label = '发前待确认'
            action_text = '发前体检发现 %d 项需处理，建议先看一眼再继续' % block_count
        elif cover_unchosen:
            needs_action = True
            attention_module = '06-cover'
            stage_label = '等你挑封面'
            action_text = '封面方案已出，可以顺手挑一版喜欢的封面和标题'

    return {
        'total': total,
        'done': done,
        'doing': doing,
        'back': back,
        'percent': percent,
        'stage_label': stage_label,
        'headline': headline,
        'needs_action': needs_action,
        'action_text': action_text,
        'attention_module': attention_module,
        'duration_sec': duration_sec,
    }


def _preview(proj, k, status):
    if k == '06-cover':
        m = _rj_dict(P(proj, '06-cover', 'meta.json'))
        if m:
            ch = m.get('chosen')
            if isinstance(ch, dict) and ch.get('cover'):
                p = _existing_rel(proj, ch.get('cover')) or _norm_rel(proj, ch.get('cover'))
                if p:
                    return p
            covers = m.get('covers')
            if isinstance(covers, list):
                for c in covers:
                    p = _existing_rel(proj, c)
                    if p:
                        return p
                if covers and isinstance(covers[0], str):
                    p = _norm_rel(proj, covers[0])
                    if p:
                        return p
        sh = _existing_rel(proj, '06-cover/work/sheet.jpg')
        if sh:
            return sh
    if k == '05-edit':
        order = ['work/frame_latest.jpg', 'work/frame_latest.png', 'work/review_sheet.jpg', 'work/sheet.jpg', 'film.mp4']
        if status == 'done':
            order = ['film.mp4', 'work/review_sheet.jpg', 'work/sheet.jpg', 'work/frame_latest.jpg', 'work/frame_latest.png']
        for f in order:
            p = _existing_rel(proj, '05-edit/' + f)
            if p:
                return p
    d = P(proj, k)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.lower().endswith(IMG) and os.path.isfile(os.path.join(d, f)):
                return '%s/%s' % (k, f)
    return None


def _refresh(proj, generate_posters=False):
    pj = load(proj)
    logs = []
    lp = P(proj, 'log.jsonl')
    if os.path.exists(lp):
        with open(lp, encoding='utf-8', errors='ignore') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        logs.append(json.loads(line))
                    except ValueError:
                        pass
    q = rj(P(proj, 'questions.json'), [])
    q = q if isinstance(q, list) else []
    open_qs = [x for x in q if isinstance(x, dict) and x.get('answer') is None]
    mods = []
    for k, name in MODULES:
        r = _canon_recipe_entry(pj['recipe'].get(k))
        st = pj['status'].get(k, 'todo')
        live = pj['live'].get(k, {})
        if not isinstance(live, dict):
            live = {}
        d = P(proj, k)
        outs = sorted(rel(proj, os.path.join(d, f)) for f in os.listdir(d)
                      if os.path.isfile(os.path.join(d, f)) and (k != '08-publish' or f != 'vertical.json')) if os.path.isdir(d) else []
        mods.append({'id': k, 'name': name, 'status': st,
                     'skill': r.get('main') if isinstance(r, dict) else r,
                     'addons': r.get('addons', []) if isinstance(r, dict) else [],
                     'progress': live.get('progress'), 'note': live.get('note'),
                     'started': live.get('started'), 'ended': live.get('ended'),
                     'outputs': outs[:12], 'preview': _preview(proj, k, st)})
    artifacts = _collect_artifacts(proj, generate_posters)
    if not artifacts.get('voice') and pj['status'].get('03-voice') in ('doing', 'back', 'done'):
        clips = [item for item in pj['input'] if isinstance(item, dict)
                 and item.get('kind') == 'audio' and _is_excerpt(item)]
        if len(clips) == 1:
            audio = _existing_rel(proj, clips[0].get('file'))
            if audio and audio.lower().endswith(MEDIA_EXT):
                artifacts['voice'] = {'audio': audio, 'partial': True, 'duration': None}
    for stage in mods:
        if stage['status'] != 'done':
            continue
        pending = _pending_output(proj, stage['id'], artifacts)
        if pending:
            stage.update(status='back', pending_reason=pending[0], note=pending[1],
                         progress=None, started=None, ended=None)
    summary = _build_summary(pj, mods, open_qs, artifacts)
    data = {'spec': SPEC, 'id': pj.get('id'), 'title': pj.get('title'), 'updated': now(),
            'created': pj.get('created'),
            'goal': pj.get('goal'), 'format': pj.get('format'), 'platforms': _project_platforms(pj),
            'input': pj.get('input'), 'summary': summary, 'modules': mods, 'artifacts': artifacts,
            'questions': open_qs,
            'log': [{'t': x.get('t'), 'module': x.get('module'), 'skill': x.get('skill'), 'ok': x.get('ok', True),
                     'text': '%s：%s' % (x.get('skill') or '', x.get('note') or ('完成' if x.get('ok', True) else '失败'))}
                    for x in logs[-30:]]}
    payload = json.dumps(data, ensure_ascii=False, indent=1).replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
    _atomic(P(proj, 'progress.js'), 'window.STUDIO_PROGRESS = ' + payload + ';\n')
    return 0


# ---------- 配方 ----------
def cmd_recipe(proj, name):
    pj = load(proj)
    d = os.path.join(ROOT, 'recipes')
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, safe(name) + '.json')
    fmt = dict(pj.get('format') or {})
    if any(it.get('kind') in ('host', 'audio', 'script') for it in pj.get('input', []) if isinstance(it, dict)):
        fmt.pop('duration', None)
    rec = {k: _canon_recipe_entry(v) for k, v in (pj.get('recipe') or {}).items()}
    obj = {'spec': SPEC, 'name': name, 'goal': pj.get('goal'), 'format': fmt,
           'recipe': rec, 'skip': [k for k, _ in MODULES if pj['status'].get(k) == 'skip'],
           'from': pj.get('id'), 'saved': now()}
    if pj.get('platforms'):
        obj['platforms'] = pj['platforms']
    wj(p, obj)
    print(p)
    return 0


# ---------- 带锁的入口 ----------
def cmd_add(proj, *a, **k):
    with locked(proj):
        return _add(proj, *a, **k)


def cmd_set(proj, *a, **k):
    with locked(proj):
        return _set(proj, *a, **k)


def cmd_log(proj, *a, **k):
    with locked(proj):
        return _log(proj, *a, **k)


def record_publish(proj, record):
    """平台写回和看板刷新共用项目锁。较晚结束的上传不能覆盖已确认的发布。"""
    platform = record['platform']
    if platform not in PLATFORMS:
        raise ValueError('未知平台 ' + platform)
    path = P(proj, '08-publish', platform + '.json')
    with locked(proj):
        previous = _rj_dict(path) or {}
        if previous.get('status') != 'published':
            wj(path, record)
        _refresh(proj)


def cmd_published(proj, platforms):
    """记录用户已经完成的发布，保留封面、文案和已有公开链接。"""
    ids = _parse_platforms(platforms)
    if not ids:
        raise SystemExit('请指定已发布的平台')
    with locked(proj):
        pj = load(proj)
        records = {}
        for platform in ids:
            path = P(proj, '08-publish', platform + '.json')
            row = _rj_dict(path)
            if not row or row.get('platform') != platform:
                raise SystemExit('缺少对应的平台记录 ' + platform)
            records[path] = row
        stamp = now()
        for path, row in records.items():
            if row.get('status') != 'published':
                row.pop('x_error', None)
                row.update(status='published', x_confirmed_at=stamp, x_confirmed_by='user',
                           x_note='', x_todo=[])
                wj(path, row)
        results = _art_publish(proj)
        published = {row['platform'] for row in results if row['status'] == 'published'}
        targets = set(_project_platforms(pj)) - {'xiaohongshu'}
        names = {'douyin': '抖音', 'channels': '微信视频号', 'bilibili': 'B 站',
                 'wechat_mp': '微信公众号', 'x': 'X', 'xiaohongshu': '小红书'}
        note = '、'.join(names[key] for key in names if key in published) + ' 已发布'
        live = pj.setdefault('live', {}).setdefault('08-publish', {})
        if targets and targets <= published and pj['status'].get('08-publish') != 'skip':
            return _set(proj, '08-publish', 'done', note=note)
        live.update(at=stamp, note=note)
        save(proj, pj)
        return _refresh(proj)


def cmd_progress(proj):
    with locked(proj):
        _sync_progress_html(proj)
        return _refresh(proj, generate_posters=True)


def _launch(target, is_url=False):
    """尽力用系统默认浏览器打开；真打开了才返回 True（不再吞掉失败）。"""
    import subprocess, webbrowser
    from pathlib import Path
    uri = target if is_url else Path(target).as_uri()
    try:
        if webbrowser.open(uri, new=2):
            return True
    except Exception:
        pass
    cmds = []
    if os.name == 'nt':
        try:
            os.startfile(target)
            return True
        except Exception:
            pass
        cmds.append(['cmd', '/c', 'start', '', target])
    elif sys.platform == 'darwin':
        cmds.append(['open', target])
    else:
        cmds += [['xdg-open', target], ['wslview', target], ['gio', 'open', target]]
    for c in cmds:
        try:
            r = subprocess.run(c, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=15)
            if r.returncode == 0:
                return True
        except Exception:
            continue
    return False


def _port_alive(port):
    import socket
    try:
        with socket.create_connection(('127.0.0.1', int(port)), timeout=0.5):
            return True
    except Exception:
        return False


def _serve(proj):
    """在 127.0.0.1 起一个只服务本项目目录的后台小服务器，返回 http 链接；已有就复用。"""
    import socket, subprocess
    root = os.path.abspath(proj)
    info_p = P(proj, '.progress_serve.json')
    info = rj(info_p, {})
    if isinstance(info, dict) and info.get('root') == root and info.get('port') and _port_alive(info['port']):
        return 'http://127.0.0.1:%d/progress.html' % int(info['port'])
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    kw = {}
    if os.name == 'nt':
        kw['creationflags'] = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED | NEW_GROUP | NO_WINDOW
    else:
        kw['start_new_session'] = True
    pr = subprocess.Popen([sys.executable, '-m', 'http.server', str(port), '--bind', '127.0.0.1',
                           '--directory', root], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kw)
    for _ in range(40):
        if _port_alive(port):
            break
        time.sleep(0.1)
    else:
        return None
    try:
        with open(info_p, 'w', encoding='utf-8') as f:
            json.dump({'root': root, 'port': port, 'pid': pr.pid, 'at': now()}, f, ensure_ascii=False)
    except OSError:
        pass
    return 'http://127.0.0.1:%d/progress.html' % port


def cmd_open(proj, serve=False, no_browser=False):
    """打开实时进度页。退出码：0 = 已打开；3 = 没能自动打开（照输出里的链接发给用户）。"""
    from pathlib import Path
    with locked(proj):
        _sync_progress_html(proj)
        _refresh(proj, generate_posters=True)
    path = os.path.abspath(P(proj, 'progress.html'))
    url = None
    if serve:
        url = _serve(proj)
        if not url:
            print('本地小服务器没起来，改用文件链接', file=sys.stderr)
    link = url or Path(path).as_uri()
    opened = False
    if not no_browser:
        opened = _launch(url, is_url=True) if url else _launch(path)
    print('进度页文件：' + path)
    print('进度页链接：' + link)
    if opened:
        print('已打开：是')
        return 0
    print('已打开：否' + ('（按要求没弹窗）' if no_browser else '（这个环境弹不出浏览器）'))
    print('下一步：把上面的文件或链接做成可点链接发给用户；对话界面点不开 file:// 链接时，改用 open --serve 拿 http 链接')
    return 3


# ---------- 问题：skill 交回给 Studio C，Studio C 一次问用户 ----------
def cmd_ask(proj, m, question, options=None, default=None, skill=None):
    with locked(proj):
        load(proj)
        q = rj(P(proj, 'questions.json'), [])
        if q == 'BAD_JSON':
            raise SystemExit('questions.json 已损坏，请先修复再 ask（不覆盖原文件）')
        q = q if isinstance(q, list) else []
        nums = [int(x['id'][1:]) for x in q if isinstance(x, dict) and re.match(r'^q\d+$', str(x.get('id', '')))]
        qid = 'q%d' % (max(nums + [0]) + 1)
        if isinstance(default, str) and default.isdigit():
            default = int(default)
        frm = '%s/%s' % (mod(m), _canon_skill(skill)) if skill else mod(m)
        q.append({'id': qid, 'from': frm, 'ask': question, 'options': options or None,
                  'default': default, 'answer': None, 'at': now()})
        wj(P(proj, 'questions.json'), q)
        _refresh(proj)
    print(qid)
    return 0


def cmd_answer(proj, qid, ans):
    with locked(proj):
        q = rj(P(proj, 'questions.json'), [])
        if q == 'BAD_JSON':
            raise SystemExit('questions.json 已损坏，请先修复')
        hit = [x for x in (q if isinstance(q, list) else []) if isinstance(x, dict) and x.get('id') == qid]
        if not hit:
            raise SystemExit('没有这个问题：%s' % qid)
        hit[0]['answer'] = ans
        hit[0]['answered'] = now()
        wj(P(proj, 'questions.json'), q)
        _refresh(proj)
    return 0


# ---------- 环境检查 ----------
MIRROR_PIP = 'https://repo.huaweicloud.com/repository/pypi/simple'
MIRROR_NPM = 'https://registry.npmmirror.com'
MIRROR_PW = 'https://registry.npmmirror.com/-/binary/playwright'
BASE_NEEDS = ['python>=3.10', 'ffmpeg', 'ffprobe']
WINGET = {'ffmpeg': 'Gyan.FFmpeg', 'ffprobe': 'Gyan.FFmpeg', 'node': 'OpenJS.NodeJS.LTS', 'npm': 'OpenJS.NodeJS.LTS',
          'npx': 'OpenJS.NodeJS.LTS', 'git': 'Git.Git', 'yt-dlp': 'yt-dlp.yt-dlp'}
BREW = {'ffmpeg': 'ffmpeg', 'ffprobe': 'ffmpeg', 'node': 'node', 'npm': 'node', 'npx': 'node', 'git': 'git', 'yt-dlp': 'yt-dlp'}
HINT_DL = {'node': '国内镜像：https://registry.npmmirror.com/-/binary/node/ 下 LTS 安装包',
           'npm': '跟 node 一起装：https://registry.npmmirror.com/-/binary/node/',
           'npx': '跟 node 一起装：https://registry.npmmirror.com/-/binary/node/',
           'ffmpeg': '国内镜像：https://registry.npmmirror.com/-/binary/ffmpeg-static/ 下对应系统的版本，放进 PATH',
           'ffprobe': '国内镜像：https://registry.npmmirror.com/-/binary/ffmpeg-static/ 下对应系统的版本，放进 PATH',
           'git': '国内镜像：https://registry.npmmirror.com/-/binary/git-for-windows/'}


def _which(name):
    import shutil
    return shutil.which(name)


def _out(cmd, cwd=None, env=None, timeout=1200):
    import subprocess
    e = dict(os.environ)
    for k, v in (env or {}).items():
        if v is None:
            e.pop(k, None)
        else:
            e[k] = v
    cmd = [_which(cmd[0]) or cmd[0]] + list(cmd[1:])
    try:
        r = subprocess.run(cmd, cwd=cwd, env=e, capture_output=True, text=True,
                           encoding='utf-8', errors='ignore', timeout=timeout)
        return r.returncode, (r.stdout or '') + (r.stderr or '')
    except Exception as ex:
        return -1, str(ex)


def _py():
    return sys.executable


def _has_py(m):
    import importlib, importlib.util
    try:
        importlib.invalidate_caches()
        return importlib.util.find_spec(m) is not None
    except Exception:
        return False


def _vnum(s):
    m = re.search(r'(\d+)(?:\.(\d+))?', s or '')
    return (int(m.group(1)), int(m.group(2) or 0)) if m else None


def _abs(path):
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(ROOT, path))


def _font_dirs():
    cfg = rj(os.path.join(ROOT, 'config.json'), {})
    ds = []
    env_fonts = (os.environ.get('WALLSTREET_FONTS_DIR') or '').strip()
    if env_fonts:
        ef = os.path.abspath(os.path.expanduser(env_fonts))
        if os.path.isdir(ef):
            ds.append(ef)
    if isinstance(cfg, dict):
        ds.extend(cfg.get('font_dirs') or [])
        pr = cfg.get('projects_root')
        if isinstance(pr, str) and pr.strip():
            pf = os.path.join(_abs(os.path.expanduser(pr.strip())), '_fonts')
            if os.path.isdir(pf):
                ds.append(pf)
    reg = rj(os.path.join(ROOT, 'registry.json'), {})
    for s in (reg.get('skills') or []) if isinstance(reg, dict) else []:
        p = s.get('path')
        if p:
            ds.append(os.path.join(p, 'fonts'))
    if os.name == 'nt':
        ds += [os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts'),
               os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'Windows', 'Fonts')]
    elif sys.platform == 'darwin':
        ds += ['/Library/Fonts', '/System/Library/Fonts', os.path.expanduser('~/Library/Fonts')]
    else:
        ds += ['/usr/share/fonts', '/usr/local/share/fonts', os.path.expanduser('~/.fonts'), os.path.expanduser('~/.local/share/fonts')]
    out = []
    for d in ds:
        if d:
            ad = _abs(os.path.expanduser(d))
            if ad not in out:
                out.append(ad)
    return out


def _py_ver(pkg):
    import importlib.metadata
    for cand in (pkg, pkg.replace('_', '-'), pkg.replace('-', '_')):
        try:
            return importlib.metadata.version(cand)
        except importlib.metadata.PackageNotFoundError:
            pass
    return None


def _extract_pw_exe(code, out):
    if code != 0:
        return ''
    for line in out.splitlines():
        if line.startswith('PW_EXE:'):
            return line[7:].strip()
    return ''


def _chromium_ok(node_dir=None):
    """核对 Chromium：优先查对应 Playwright 实际要求的可执行文件，未装包时再退回 ms-playwright 目录检查。"""
    is_node = bool(node_dir and os.path.isfile(os.path.join(node_dir, 'package.json')))
    if is_node:
        if os.path.isdir(os.path.join(node_dir, 'node_modules')):
            if not _which('node'):
                return False, '缺少 node，无法核对 Node Playwright Chromium'
            code, out = _out(
                ['node', '-e',
                 "let pw; try { pw = require('playwright'); } catch { pw = require('playwright-core'); } "
                 "console.log('PW_EXE:' + (pw.chromium.executablePath() || ''))"],
                cwd=node_dir, timeout=20)
            exe = _extract_pw_exe(code, out)
            if exe and os.path.isfile(exe):
                return True, exe
            return False, ('Node Playwright 缺对应版本 Chromium：%s' % exe) if exe else 'Node Playwright 缺对应版本 Chromium'
    elif _has_py('playwright'):
        code, out = _out(
            [_py(), '-c',
             'from playwright.sync_api import sync_playwright; '
             'p=sync_playwright().start(); e=p.chromium.executable_path or ""; p.stop(); '
             'print("PW_EXE:" + e)'],
            timeout=20)
        exe = _extract_pw_exe(code, out)
        if exe and os.path.isfile(exe):
            return True, exe
        return False, ('Python Playwright 缺对应版本 Chromium：%s' % exe) if exe else 'Python Playwright 缺对应版本 Chromium'
    ds = []
    if os.environ.get('PLAYWRIGHT_BROWSERS_PATH'):
        ds.append(os.environ['PLAYWRIGHT_BROWSERS_PATH'])
    if os.name == 'nt':
        ds.append(os.path.join(os.environ.get('LOCALAPPDATA', ''), 'ms-playwright'))
    elif sys.platform == 'darwin':
        ds.append(os.path.expanduser('~/Library/Caches/ms-playwright'))
    else:
        ds.append(os.path.expanduser('~/.cache/ms-playwright'))
    for d in ds:
        if os.path.isdir(d) and any(n.startswith('chromium') for n in os.listdir(d)):
            return True, d
    return False, 'ms-playwright 里没有 chromium'


def _need_list():
    reg = rj(os.path.join(ROOT, 'registry.json'), {})
    skills = reg.get('skills', []) if isinstance(reg, dict) else []
    items = [(n, 'Studio C', None) for n in BASE_NEEDS]
    for s in skills:
        for n in s.get('needs') or []:
            key, hint = (n.get('need'), n.get('hint')) if isinstance(n, dict) else (n, None)
            if key:
                items.append((str(key).strip(), s.get('name') or '?', hint))
    out, idx = [], {}
    for key, who, hint in items:
        if key in idx:
            it = out[idx[key]]
            if who not in it['for']:
                it['for'].append(who)
            it['hint'] = it['hint'] or hint
        else:
            idx[key] = len(out)
            out.append({'need': key, 'for': [who], 'hint': hint})
    return out


def _check_need(n):
    r = {'ok': False, 'detail': '', 'fix': None, 'hint': None}
    if n.startswith('python'):
        want = _vnum(n.split('>=', 1)[1]) if '>=' in n else (3, 10)
        have = tuple(sys.version_info[:2])
        r.update(ok=have >= want, detail='Python %d.%d' % have, hint='要 Python %d.%d 以上：https://registry.npmmirror.com/-/binary/python/' % want)
    elif n.startswith('py:'):
        body = n[3:]
        modpart, pippart = (body.split('=', 1) + [None])[:2]
        if '>=' in modpart and pippart is None:
            name, want_s = modpart.split('>=', 1)
            pip_spec, pip_pkg = body, name
        elif pippart and '>=' in pippart:
            name = modpart
            pip_pkg, want_s = pippart.split('>=', 1)
            pip_spec = pippart
        else:
            name, want_s = modpart, None
            pip_pkg = pippart or name
            pip_spec = pip_pkg
        ok = _has_py(name)
        det = name
        if ok and want_s:
            ver_s = _py_ver(pip_pkg) or _py_ver(name)
            have_v, want_v = _vnum(ver_s), _vnum(want_s)
            det = '%s %s' % (name, ver_s or '?')
            if have_v and want_v:
                ok = have_v >= want_v
        r.update(ok=ok, detail=det,
                 fix=[('pip 装 %s（华为云镜像）' % pip_spec, [_py(), '-m', 'pip', 'install', '-i', MIRROR_PIP, pip_spec], None, None)])
    elif n.startswith('npm:'):
        d = _abs(n[4:])
        r.update(ok=os.path.isdir(os.path.join(d, 'node_modules')), detail=d)
        if os.path.isfile(os.path.join(d, 'package.json')):
            r['fix'] = [('npm install（npmmirror）', ['npm', 'install', '--registry', MIRROR_NPM], d, None)]
        else:
            r['hint'] = '这个文件夹里没有 package.json：%s' % d
    elif n.startswith('chromium'):
        d = _abs(n.split(':', 1)[1]) if ':' in n else None
        is_node = bool(d and os.path.isfile(os.path.join(d, 'package.json')))
        ok, det = _chromium_ok(d)
        if is_node:
            fix = [('装 Chromium（npmmirror）', ['npx', '-y', 'playwright', 'install', 'chromium'],
                    d, {'PLAYWRIGHT_DOWNLOAD_HOST': MIRROR_PW, 'npm_config_registry': MIRROR_NPM})]
        else:
            fix = [('Python Playwright 装 Chromium（npmmirror）', [_py(), '-m', 'playwright', 'install', 'chromium'],
                    ROOT, {'PLAYWRIGHT_DOWNLOAD_HOST': MIRROR_PW})]
        r.update(ok=ok, detail=det or 'Playwright Chromium', fix=fix, hint=None if ok else det)
    elif n.startswith('font:'):
        key = n[5:].lower()
        hit = None
        for d in _font_dirs():
            if os.path.isdir(d):
                for dp, dn, fn in os.walk(d):
                    hit = next((f for f in fn if key in f.lower() and f.lower().endswith(('.ttf', '.otf', '.ttc', '.woff2'))), None)
                    if hit:
                        break
            if hit:
                break
        r.update(ok=bool(hit), detail=hit or '', hint='字体要自己装（注意授权），装完重开 agent')
    elif n.startswith('file:'):
        p = _abs(n[5:])
        r.update(ok=os.path.exists(p), detail=p, hint='缺文件：%s' % p)
    else:
        name, ver = (n.split('>=', 1) + [None])[:2]
        name = name.strip()
        path = _which(name)
        r.update(ok=bool(path), detail=path or '', hint=HINT_DL.get(name))
        if path and ver:
            code, o = _out([name, '--version'], timeout=30)
            have = _vnum(o)
            if have:
                r['detail'] = '%s %d.%d' % (name, have[0], have[1])
                r['ok'] = have >= _vnum(ver)
        if os.name == 'nt' and name in WINGET:
            r['fix'] = [('winget 装 %s' % WINGET[name], ['winget', 'install', '-e', '--id', WINGET[name],
                                                       '--accept-source-agreements', '--accept-package-agreements'], None, None)]
        elif sys.platform == 'darwin' and name in BREW:
            r['fix'] = [('brew install %s' % BREW[name], ['brew', 'install', BREW[name]], None, None)]
    return r


def _match_only(o, x, reg_names):
    co = _canon_skill(o)
    fors = [_canon_skill(w) for w in x['for']]
    if co in reg_names:
        return co in fors
    return o in x['need'] or co in x['need'] or o in x['for'] or co in fors


def cmd_doctor(fix=False, only=None):
    needs = _need_list()
    if only:
        reg_names = {_canon_skill(s.get('name')) for s in _reg_skills() if s.get('name')}
        needs = [x for x in needs if any(_match_only(o, x, reg_names) for o in only)]
        zero_ok = [_canon_skill(o) for o in only if _canon_skill(o) in reg_names
                   and not any(_canon_skill(o) in [_canon_skill(w) for w in x['for']] for x in needs)]
        if not needs and not zero_ok:
            raise SystemExit('没有匹配到依赖或 skill：%s' % '、'.join(only))
        for sk in dict.fromkeys(zero_ok):
            print('[好] %s  无额外依赖' % sk)
    missing = []
    for it in needs:
        n = it['need']
        r = _check_need(n)
        tried = False
        if not r['ok'] and fix and r.get('fix'):
            for desc, cmd, cwd, env in r['fix']:
                if not _which(cmd[0]) and not os.path.isabs(cmd[0]):
                    print('[跳过] %s：这台电脑没有 %s' % (desc, cmd[0]))
                    continue
                print('[装] %s ……' % desc)
                sys.stdout.flush()
                tried = True
                code, out = _out(cmd, cwd, env)
                if code != 0:
                    print('      没装上：%s' % out.strip()[-300:])
                    if (env or {}).get('PLAYWRIGHT_DOWNLOAD_HOST') == MIRROR_PW:
                        print('[回退] npmmirror 下载 Chromium 失败，改用 Playwright 官方 CDN 重试一次 ……')
                        sys.stdout.flush()
                        retry_env = dict(env)
                        retry_env['PLAYWRIGHT_DOWNLOAD_HOST'] = None
                        code2, out2 = _out(cmd, cwd, retry_env)
                        if code2 != 0:
                            print('      官方源也没装上：%s' % out2.strip()[-300:])
            r = _check_need(n)
        if r['ok']:
            print('[好] %s  %s' % (n, r.get('detail') or ''))
            continue
        missing.append(n)
        line = '[缺] %s（%s 要用）' % (n, '、'.join(it['for']))
        hint = it['hint'] or r.get('hint')
        if hint:
            line += ' — ' + hint
        print(line)
        if tried:
            print('      装过了还是找不到：命令行工具装完常要重开终端或 agent 才认得到')
        elif r.get('fix') and not fix:
            print('      能自动装：python studioc.py doctor --fix')
    if not only:
        wj(os.path.join(ROOT, 'env.json'), {'spec': SPEC, 'studio': VERSION, 'checked': now(), 'ok': not missing, 'missing': missing})
    print('结果：' + ('环境齐了' if not missing else '缺 %d 样' % len(missing)))
    return 0 if not missing else 1


# ---------- 用户确认过的选择：每个模块用哪个 skill，第一次问，以后不问 ----------
def cmd_prefer(m=None, skill=None, addons=None, clear=None):
    p = os.path.join(ROOT, 'config.json')
    cfg = rj(p, {})
    cfg = cfg if isinstance(cfg, dict) else {}
    cfg.setdefault('spec', SPEC)
    ch = cfg.setdefault('choices', {})
    if clear:
        ch.pop(mod(clear), None)
        cfg['choices_at'] = now()
        wj(p, cfg)
        return 0
    sks = _reg_skills()
    if m is None:
        for k, name in MODULES:
            v = _canon_recipe_entry(ch.get(k))
            if isinstance(v, dict):
                v = (v.get('main') or '（每条片问风格）') + ''.join(' + ' + a for a in v.get('addons') or [])
            if not v:
                mains = [s.get('name') for s in sks if s.get('module') == k and s.get('role') != 'addon']
                if not mains:
                    v = '（本模块还没有接入 skill）'
                elif len(mains) == 1:
                    v = '（仅 1 个：%s，直接用）' % mains[0]
                else:
                    v = '（还没确认，第一次要问：%s）' % ' / '.join(mains)
            print('%s %s：%s' % (k, name, v))
        return 0
    m = mod(m)
    raw_skill = skill.strip() if isinstance(skill, str) and skill.strip() else None
    skill = _canon_skill(raw_skill) if raw_skill else None
    adds = _canon_addons(a.strip() for a in (addons or '').split(',') if a.strip())
    if not skill and not adds:
        raise SystemExit('要写 skill 名或 --addons：prefer <模块> <skill> [--addons a,b]')
    if m == '03-voice' and ({raw_skill, skill, *adds} & {'voicetemp', 'temp-voice'}):
        raise SystemExit('voicetemp 是临时占位音色，不记成默认配音；正式默认请设 voiceapi 或 voicehost')
    if skill:
        _check_skill_reg(m, skill, strict=True)
    for a in adds:
        _check_skill_reg(m, a, strict=True)
    if skill:
        ch[m] = {'main': skill, 'addons': adds} if adds else skill
    else:
        cur = _canon_recipe_entry(ch.get(m))
        cur_main = cur.get('main') if isinstance(cur, dict) else (cur if isinstance(cur, str) else None)
        ch[m] = {'main': cur_main, 'addons': adds}
    cfg['choices_at'] = now()
    wj(p, cfg)
    return 0


# ---------- 时长估算 / 画幅时长 ----------
CPS = 4.5          # 中文口播大约每秒 4.5 个字（每分钟 270 字），只是估算
TEXT_EXT = ('.txt', '.md', '.markdown')
MEDIA_EXT = ('.mp4', '.mov', '.mkv', '.webm', '.m4v', '.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg')
PUN_RE = re.compile(r'[\s\u3000，。？！：；、“”‘’（）《》【】…—\-,.?!:;"\'()\[\]<>#*`~|/\\]')


def _media_dur(path):
    import shutil
    if not shutil.which('ffprobe'):
        return None
    pr = _run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', path])
    try:
        return float(json.loads(pr.stdout)['format']['duration'])
    except (ValueError, KeyError, TypeError):
        return None


def _count_chars(text):
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    return len(PUN_RE.sub('', text))


def estimate(proj):
    """按已有的东西估这条片多长。返回 (秒数或 None, 依据)。
    完整配音、完整口播与音频、全稿、已有成片、项目目标依次优先。"""
    pj = load(proj)
    voice_duration = _voice_dur(proj)
    if voice_duration:
        return round(voice_duration, 1), '03-voice/words.json 的配音时长'
    for kind in ('host', 'audio'):
        ds = []
        for it in pj['input']:
            if not isinstance(it, dict) or it.get('kind') != kind or _is_excerpt(it):
                continue
            if str(it.get('file', '')).lower().endswith(MEDIA_EXT):
                d = _media_dur(P(proj, it['file']))
                if d:
                    ds.append(d)
        if ds:
            return round(sum(ds), 1), '%s 原件时长（%d 个文件）' % ('真人口播' if kind == 'host' else '音频', len(ds))
    s = rj(P(proj, '02-script', 'script.json'))
    if isinstance(s, dict) and s.get('lines'):
        n = sum(_count_chars(str(l.get('say') or l.get('text') or '')) for l in s['lines'] if isinstance(l, dict))
        if n:
            return round(n / CPS, 1), '02-script 稿子 %d 字，按每秒 %.1f 字估' % (n, CPS)
    n = 0
    for it in pj['input']:
        f = str(it.get('file', ''))
        if it.get('kind') == 'script' and f.lower().endswith(TEXT_EXT):
            try:
                n += _count_chars(open(P(proj, f), encoding='utf-8', errors='ignore').read())
            except OSError:
                pass
    if n:
        return round(n / CPS, 1), '稿子原件 %d 字，按每秒 %.1f 字估' % (n, CPS)
    ds = [_media_dur(P(proj, it['file'])) for it in pj['input']
          if isinstance(it, dict) and it.get('kind') == 'other' and str(it.get('file', '')).lower().endswith(MEDIA_EXT)]
    ds = [d for d in ds if d]
    if ds:
        return round(sum(ds), 1), '已有视频原件时长（%d 个文件）' % len(ds)
    target = pj['format'].get('duration')
    if isinstance(target, (int, float)) and target > 0:
        return round(target, 1), '项目目标时长'
    return None, '缺少完整的稿子、口播或音频，暂时估不了全片时长'


def cmd_estimate(proj):
    sec, why = estimate(proj)
    if sec is None:
        print('估不了：%s' % why)
        return 1
    tot = int(round(sec))
    print('约 %d 秒（%d 分 %02d 秒）· %s' % (tot, tot // 60, tot % 60, why))
    return 0


def cmd_format(proj, aspect=None, duration=None, platforms=None, full=False):
    with locked(proj):
        pj = load(proj)
        if aspect:
            pj['format']['aspect'] = _parse_aspect(aspect)
        if duration is not None:
            if float(duration) <= 0:
                pj['format'].pop('duration', None)
            else:
                pj['format']['duration'] = float(duration)
        if platforms is not None:
            ps = _parse_platforms(platforms)
            if ps:
                pj['platforms'] = ps
            else:
                pj.pop('platforms', None)
        if full:
            pj['goal'] = list(GOALS)
            # 接手旧视频时仅恢复跳过的收尾步骤，保留已完成的工作和原有配方。
            for module in ('06-cover', '07-compliance', '08-publish'):
                if pj['status'].get(module) in (None, 'skip'):
                    pj['status'][module] = 'todo'
                    pj['live'][module] = {'at': now()}
        save(proj, pj)
        _refresh(proj)
    out = dict(pj['format'])
    if full:
        out['goal'] = pj['goal']
    if pj.get('platforms'):
        out['platforms'] = pj['platforms']
    print(json.dumps(out, ensure_ascii=False))
    return 0


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog='studioc.py', description='Studio C 的小工具')
    sp = ap.add_subparsers(dest='cmd')
    p = sp.add_parser('new'); p.add_argument('parent'); p.add_argument('title')
    p.add_argument('--goal', default=','.join(GOALS)); p.add_argument('--aspect'); p.add_argument('--duration', type=float)
    p.add_argument('--platforms')
    p = sp.add_parser('add'); p.add_argument('proj'); p.add_argument('src')
    p.add_argument('--kind', required=True, choices=KINDS); p.add_argument('--note', default='')
    p.add_argument('--partial', action='store_true', help='配音或口播片段，仅供预览，不计入全片时长')
    p = sp.add_parser('set'); p.add_argument('proj'); p.add_argument('module'); p.add_argument('status', choices=STATUS)
    p.add_argument('--skill'); p.add_argument('--addons'); p.add_argument('--note'); p.add_argument('--progress', type=float)
    p = sp.add_parser('log'); p.add_argument('proj'); p.add_argument('module'); p.add_argument('skill')
    p.add_argument('--in', dest='ins', nargs='*', default=[]); p.add_argument('--out', dest='outs', nargs='*', default=[])
    p.add_argument('--fail', action='store_true'); p.add_argument('--note', default=''); p.add_argument('--version')
    p = sp.add_parser('check'); p.add_argument('proj'); p.add_argument('modules', nargs='*'); p.add_argument('--deep', action='store_true')
    p = sp.add_parser('published', help='同步已确认的发布结果到工作台')
    p.add_argument('proj')
    p.add_argument('--platforms', required=True)
    p = sp.add_parser('progress'); p.add_argument('proj')
    p = sp.add_parser('open'); p.add_argument('proj'); p.add_argument('--serve', action='store_true', help='起本机小服务器，给 http://127.0.0.1 链接（对话界面点不开 file:// 时用）'); p.add_argument('--no-browser', action='store_true', help='只给链接，不弹浏览器')
    p = sp.add_parser('recipe'); p.add_argument('proj'); p.add_argument('name')
    p = sp.add_parser('ask'); p.add_argument('proj'); p.add_argument('module'); p.add_argument('question')
    p.add_argument('--skill'); p.add_argument('--options', nargs='*'); p.add_argument('--default')
    p = sp.add_parser('answer'); p.add_argument('proj'); p.add_argument('qid'); p.add_argument('answer')
    p = sp.add_parser('doctor'); p.add_argument('--fix', action='store_true'); p.add_argument('--only', nargs='*')
    p = sp.add_parser('prefer'); p.add_argument('module', nargs='?'); p.add_argument('skill', nargs='?')
    p.add_argument('--addons'); p.add_argument('--clear')
    p = sp.add_parser('estimate'); p.add_argument('proj')
    p = sp.add_parser('format'); p.add_argument('proj'); p.add_argument('--aspect'); p.add_argument('--duration', type=float)
    p.add_argument('--platforms')
    p.add_argument('--full', action='store_true', help='接手视频时补开封面、体检和待发布步骤')
    sp.add_parser('version')
    a = ap.parse_args(argv)
    if a.cmd == 'new':
        return cmd_new(a.parent, a.title, a.goal, a.aspect, a.duration, a.platforms)
    if a.cmd == 'add':
        return cmd_add(a.proj, a.src, a.kind, a.note, partial=a.partial)
    if a.cmd == 'set':
        return cmd_set(a.proj, a.module, a.status, a.skill, a.addons, a.note, a.progress)
    if a.cmd == 'log':
        return cmd_log(a.proj, a.module, a.skill, a.ins, a.outs, not a.fail, a.note, a.version)
    if a.cmd == 'check':
        return cmd_check(a.proj, a.modules, a.deep)
    if a.cmd == 'published':
        return cmd_published(a.proj, a.platforms)
    if a.cmd == 'progress':
        return cmd_progress(a.proj)
    if a.cmd == 'open':
        return cmd_open(a.proj, serve=a.serve, no_browser=a.no_browser)
    if a.cmd == 'recipe':
        return cmd_recipe(a.proj, a.name)
    if a.cmd == 'ask':
        return cmd_ask(a.proj, a.module, a.question, a.options, a.default, a.skill)
    if a.cmd == 'answer':
        return cmd_answer(a.proj, a.qid, a.answer)
    if a.cmd == 'doctor':
        return cmd_doctor(a.fix, a.only)
    if a.cmd == 'prefer':
        return cmd_prefer(a.module, a.skill, a.addons, a.clear)
    if a.cmd == 'estimate':
        return cmd_estimate(a.proj)
    if a.cmd == 'format':
        return cmd_format(a.proj, a.aspect, a.duration, a.platforms, full=a.full)
    if a.cmd == 'version':
        print(VERSION)
        return 0
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
