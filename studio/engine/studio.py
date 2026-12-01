# -*- coding: utf-8 -*-
"""studio 的小工具：建项目、收文件、记状态、写日志、检查格式、更新进度页、存配方。只用 Python 标准库。

  python studio.py new <放项目的文件夹> "<题目>" [--goal film,cover,publish] [--aspect 9:16] [--duration 60]
  python studio.py add <项目> <文件或文件夹> --kind host|ref|script|audio|other [--note "用户怎么说的"]
  python studio.py set <项目> <模块> todo|doing|done|skip|back [--skill 名] [--addons a,b] [--note 说明] [--progress 0.4]
  python studio.py log <项目> <模块> <skill> [--in 文件 ...] [--out 文件 ...] [--fail] [--note 说明] [--version 1.2.0]
  python studio.py check <项目> [模块 ...] [--deep]
  python studio.py progress <项目>
  python studio.py recipe <项目> "<配方名>"
  python studio.py ask <项目> <模块> "<问题>" [--options 甲 乙] [--default 0]
  python studio.py answer <项目> <问题号> "<答案>"
  python studio.py doctor [--fix] [--only 名 ...]
  python studio.py prefer [<模块> <skill> [--addons a,b] | --clear <模块>]
  python studio.py estimate <项目>
  python studio.py format <项目> [--aspect 9:16] [--duration 60]
  python studio.py version

模块写全名（05-edit）或只写编号（05）都行。check 不写模块，就查已完成的和已经有产出的模块。
--deep 会用 ffprobe/ffmpeg 查成片的画幅、时长、响度、黑屏。退出码：0 通过，1 有要改的。
"""
import argparse, datetime, json, os, re, sys, time

SPEC = 'studio/1'
VERSION = '0.6.0'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = [('01-topic', '选题'), ('02-script', '写稿'), ('03-voice', '配音'), ('04-assets', '素材'),
           ('05-edit', '剪辑出片'), ('06-cover', '封面·标题·标签'), ('07-compliance', '合规审核'), ('08-publish', '待发布')]
NAMES = dict(MODULES)
KINDS = ['host', 'ref', 'script', 'audio', 'other']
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
    同时跑的模块（比如 03 和 04）各自调 studio.py，会在这里排队，不会互相覆盖。"""

    def __init__(self, proj):
        self.d = os.path.abspath(proj)
        self.p = os.path.join(self.d, '.lock')

    def __enter__(self):
        if not os.path.isdir(self.d):
            raise SystemExit('不是 studio 项目：%s' % self.d)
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
    return re.sub(r'[\\/:*?"<>|\s]+', '_', str(name)).strip('_') or 'untitled'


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
        raise SystemExit('不是 studio 项目（project.json 缺失或坏了）：%s' % proj)
    for k, v in (('input', []), ('recipe', {}), ('status', {}), ('live', {}), ('format', {}), ('goal', [])):
        pj.setdefault(k, v)
    return pj


def save(proj, pj):
    pj['updated'] = now()
    wj(P(proj, 'project.json'), pj)


# ---------- new / add / set / log ----------
def cmd_new(parent, title, goal, aspect=None, duration=None):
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
    fmt = {}
    if aspect:
        fmt['aspect'] = aspect
    if duration:
        fmt['duration'] = duration
    pj = {'spec': SPEC, 'studio': VERSION, 'id': os.path.basename(proj), 'title': title, 'created': now(),
          'goal': [g.strip() for g in goal.split(',') if g.strip()], 'format': fmt,
          'input': [], 'recipe': {}, 'status': {k: 'todo' for k, _ in MODULES}, 'live': {}}
    save(proj, pj)
    wj(P(proj, 'questions.json'), [])
    open(P(proj, 'log.jsonl'), 'a', encoding='utf-8').close()
    tpl = os.path.join(ROOT, 'assets', 'progress.html')
    if os.path.exists(tpl):
        _copy(tpl, P(proj, 'progress.html'))
    _refresh(proj)
    print(proj)
    return 0


def _add(proj, src, kind, note=''):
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
    pj['input'].append({'file': r, 'kind': kind, 'note': note, 'at': now()})
    save(proj, pj)
    _refresh(proj)
    print(r)
    return 0


def _set(proj, m, status, skill=None, addons=None, note=None, progress=None):
    pj = load(proj)
    m = mod(m)
    pj['status'][m] = status
    if skill:
        adds = [a.strip() for a in (addons or '').split(',') if a.strip()]
        pj['recipe'][m] = {'main': skill, 'addons': adds} if adds else skill
    live = pj['live'].get(m, {})
    t = now()
    if note is not None:
        live['note'] = note
    if progress is not None:
        live['progress'] = max(0.0, min(1.0, float(progress)))
    if status != 'doing':
        live.pop('progress', None)
    if status == 'doing' and not live.get('started'):
        live['started'] = t
    if status == 'done':
        live['ended'] = t
    live['at'] = t
    pj['live'][m] = live
    save(proj, pj)
    _refresh(proj)
    return 0


def _log(proj, m, skill, ins, outs, ok=True, note='', version=None):
    load(proj)
    rec = {'t': now(), 'module': mod(m), 'skill': skill, 'version': version,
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
    if not isinstance(obj, dict):
        E.append('缺 %s' % name)
        return False
    if not str(obj.get('spec', '')).startswith('studio/'):
        E.append('%s 缺 "spec": "%s"' % (name, SPEC))
    return True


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
        _exists(proj, it.get('file'), '00-input 登记的文件', E)
    q = rj(P(proj, 'questions.json'), [])
    if isinstance(q, list):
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
    if not w.get('audio') and not w.get('video'):
        E.append('words.json 要写 audio 或 video')
    for k in ('audio', 'video'):
        if w.get(k):
            _exists(proj, w.get(k), 'words.json 的 %s' % k, E)
    dur = w.get('duration')
    if not isinstance(dur, (int, float)) or dur <= 0:
        E.append('words.json 的 duration 要是正数（秒）')
        dur = None
    lines = w.get('lines') or []
    if not lines:
        E.append('words.json 的 lines 是空的')
        return
    prev, two = -1.0, 0
    for l in lines:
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
        if any(not (isinstance(c, list) and len(c) >= 2 and isinstance(c[1], (int, float))) for c in ch):
            E.append('%s 的 chars 要写成 [字, 起, 止]' % lid)
        elif any(len(c) == 2 for c in ch):
            two += 1
    if two:
        W.append('%d 句的 chars 只有起时间，缺止时间' % two)
    ids = _script_ids(proj)
    if ids is not None and [l.get('id') for l in lines] != ids:
        E.append('words.json 的句子 id 和 script.json 对不上（数量或顺序不同）')


def c_assets(proj, E, W, deep):
    s = rj(P(proj, '04-assets', 'sources.json'))
    if not _spec(s, '04-assets/sources.json', E):
        return
    items = s.get('items')
    if not isinstance(items, list):
        E.append('sources.json 缺 items')
        return
    unk = []
    for it in items:
        iid = it.get('id') or it.get('file') or '?'
        _exists(proj, it.get('file'), '素材 %s' % iid, E)
        if it.get('kind') not in ('image', 'video', 'audio'):
            E.append('素材 %s 的 kind 要是 image / video / audio' % iid)
        if not it.get('src_url'):
            E.append('素材 %s 缺出处 src_url（自己做的写 self，AI 生成的写 generated）' % iid)
        if not it.get('license') or it.get('license') == 'unknown':
            unk.append(str(iid))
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
    dur = (load(proj).get('format') or {}).get('duration')
    if dur and abs(prev_end - float(dur)) > max(3, 0.1 * float(dur)):
        W.append('分镜总长 %.1f 秒，和要的 %s 秒差得多' % (prev_end, dur))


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
    want = fmt.get('duration')
    if want and abs(dur - float(want)) > max(3, 0.1 * float(want)):
        W.append('成片 %.1f 秒，和要的 %s 秒差得多' % (dur, want))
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


def c_edit(proj, E, W, deep):
    c_shots(proj, E, W)
    film = P(proj, '05-edit', 'film.mp4')
    if not os.path.exists(film):
        E.append('缺成片 05-edit/film.mp4')
    r = rj(P(proj, '05-edit', 'review.json'))
    if r is None:
        E.append('还没审片（缺 05-edit/review.json）')
    elif _spec(r, '05-edit/review.json', E):
        if not isinstance(r.get('pass'), bool):
            E.append('review.json 要写 pass: true / false')
        elif r.get('pass') is False:
            W.append('审片没过：%d 条问题，按 back_to 退回' % len(r.get('issues') or []))
    if deep and os.path.exists(film):
        _deep_film(proj, film, E, W)


def c_cover(proj, E, W, deep):
    m = rj(P(proj, '06-cover', 'meta.json'))
    if not _spec(m, '06-cover/meta.json', E):
        return
    covers = m.get('covers') or []
    if not covers:
        E.append('meta.json 里没有封面')
    for c in covers:
        _exists(proj, c, '封面', E)
    if not m.get('titles'):
        E.append('meta.json 里没有标题')
    if not m.get('tags'):
        W.append('meta.json 里没有标签')
    if not m.get('chosen'):
        W.append('用户还没挑封面和标题（chosen）')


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
    if not os.path.exists(P(proj, '07-compliance', 'report.md')):
        W.append('缺 07-compliance/report.md（给用户看的报告）')
    blk = [it for it in items if it.get('level') == 'block']
    if blk:
        E.append('有 %d 处会发不出去，按 back_to 退回去改' % len(blk))
    wn = [it for it in items if it.get('level') == 'warn']
    if wn:
        W.append('有 %d 处可能限流，告诉用户由他定' % len(wn))


def c_publish(proj, E, W, deep):
    d = P(proj, '08-publish')
    fs = sorted(f for f in os.listdir(d) if f.endswith('.json')) if os.path.isdir(d) else []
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
        if o.get('status') not in ('filled', 'ready', 'published'):
            E.append('%s 的 status 要是 filled、ready 或 published' % f)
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
def _preview(proj, k, status):
    if k == '06-cover':
        m = rj(P(proj, '06-cover', 'meta.json'))
        if isinstance(m, dict):
            ch = m.get('chosen')
            if isinstance(ch, dict) and ch.get('cover'):
                return ch.get('cover')
            if m.get('covers'):
                return m.get('covers')[0]
    if k == '05-edit':
        order = ['work/frame_latest.jpg', 'work/frame_latest.png', 'film.mp4']
        if status == 'done':
            order = ['film.mp4'] + order[:2]
        for f in order:
            if os.path.exists(P(proj, '05-edit', f)):
                return '05-edit/' + f
    d = P(proj, k)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.lower().endswith(IMG):
                return '%s/%s' % (k, f)
    return None


def _refresh(proj):
    pj = load(proj)
    logs = []
    lp = P(proj, 'log.jsonl')
    if os.path.exists(lp):
        with open(lp, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        logs.append(json.loads(line))
                    except ValueError:
                        pass
    q = rj(P(proj, 'questions.json'), [])
    q = q if isinstance(q, list) else []
    mods = []
    for k, name in MODULES:
        r = pj['recipe'].get(k)
        st = pj['status'].get(k, 'todo')
        live = pj['live'].get(k, {})
        d = P(proj, k)
        outs = sorted(rel(proj, os.path.join(d, f)) for f in os.listdir(d)
                      if os.path.isfile(os.path.join(d, f))) if os.path.isdir(d) else []
        mods.append({'id': k, 'name': name, 'status': st,
                     'skill': r.get('main') if isinstance(r, dict) else r,
                     'addons': r.get('addons', []) if isinstance(r, dict) else [],
                     'progress': live.get('progress'), 'note': live.get('note'),
                     'started': live.get('started'), 'ended': live.get('ended'),
                     'outputs': outs[:12], 'preview': _preview(proj, k, st)})
    data = {'spec': SPEC, 'id': pj.get('id'), 'title': pj.get('title'), 'updated': now(),
            'goal': pj.get('goal'), 'format': pj.get('format'), 'input': pj.get('input'), 'modules': mods,
            'questions': [x for x in q if isinstance(x, dict) and x.get('answer') is None],
            'log': [{'t': x.get('t'), 'module': x.get('module'), 'skill': x.get('skill'), 'ok': x.get('ok', True),
                     'text': '%s：%s' % (x.get('skill') or '', x.get('note') or ('完成' if x.get('ok', True) else '失败'))}
                    for x in logs[-30:]]}
    _atomic(P(proj, 'progress.js'), 'window.STUDIO_PROGRESS = ' + json.dumps(data, ensure_ascii=False, indent=1) + ';\n')
    return 0


# ---------- 配方 ----------
def cmd_recipe(proj, name):
    pj = load(proj)
    d = os.path.join(ROOT, 'recipes')
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, safe(name) + '.json')
    wj(p, {'spec': SPEC, 'name': name, 'goal': pj.get('goal'), 'format': pj.get('format'),
           'recipe': pj['recipe'], 'skip': [k for k, _ in MODULES if pj['status'].get(k) == 'skip'],
           'from': pj.get('id'), 'saved': now()})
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


def cmd_progress(proj):
    with locked(proj):
        return _refresh(proj)


# ---------- 问题：skill 交回给 studio，studio 一次问用户 ----------
def cmd_ask(proj, m, question, options=None, default=None):
    with locked(proj):
        load(proj)
        q = rj(P(proj, 'questions.json'), [])
        q = q if isinstance(q, list) else []
        nums = [int(x['id'][1:]) for x in q if isinstance(x, dict) and re.match(r'^q\d+$', str(x.get('id', '')))]
        qid = 'q%d' % (max(nums + [0]) + 1)
        if isinstance(default, str) and default.isdigit():
            default = int(default)
        q.append({'id': qid, 'from': mod(m), 'ask': question, 'options': options or None,
                  'default': default, 'answer': None, 'at': now()})
        wj(P(proj, 'questions.json'), q)
        _refresh(proj)
    print(qid)
    return 0


def cmd_answer(proj, qid, ans):
    with locked(proj):
        q = rj(P(proj, 'questions.json'), [])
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
    e.update(env or {})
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
    import importlib.util
    try:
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
    ds = list((cfg or {}).get('font_dirs') or []) if isinstance(cfg, dict) else []
    if os.name == 'nt':
        ds += [os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts'),
               os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'Windows', 'Fonts')]
    elif sys.platform == 'darwin':
        ds += ['/Library/Fonts', '/System/Library/Fonts', os.path.expanduser('~/Library/Fonts')]
    else:
        ds += ['/usr/share/fonts', '/usr/local/share/fonts', os.path.expanduser('~/.fonts'), os.path.expanduser('~/.local/share/fonts')]
    return [_abs(d) for d in ds if d]


def _chromium_ok():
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
            return True
    return False


def _need_list():
    reg = rj(os.path.join(ROOT, 'registry.json'), {})
    skills = reg.get('skills', []) if isinstance(reg, dict) else []
    items = [(n, 'studio', None) for n in BASE_NEEDS]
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
        name, pipname = (n[3:].split('=', 1) + [None])[:2]
        pipname = pipname or name
        r.update(ok=_has_py(name), detail=name,
                 fix=[('pip 装 %s（华为云镜像）' % pipname, [_py(), '-m', 'pip', 'install', '-i', MIRROR_PIP, pipname], None, None)])
    elif n.startswith('npm:'):
        d = _abs(n[4:])
        r.update(ok=os.path.isdir(os.path.join(d, 'node_modules')), detail=d)
        if os.path.isfile(os.path.join(d, 'package.json')):
            r['fix'] = [('npm install（npmmirror）', ['npm', 'install', '--registry', MIRROR_NPM], d, None)]
        else:
            r['hint'] = '这个文件夹里没有 package.json：%s' % d
    elif n.startswith('chromium'):
        d = _abs(n.split(':', 1)[1]) if ':' in n else ROOT
        r.update(ok=_chromium_ok(), detail='Playwright Chromium',
                 fix=[('装 Chromium（npmmirror）', ['npx', '-y', 'playwright', 'install', 'chromium'],
                       d if os.path.isdir(d) else ROOT, {'PLAYWRIGHT_DOWNLOAD_HOST': MIRROR_PW, 'npm_config_registry': MIRROR_NPM})])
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


def cmd_doctor(fix=False, only=None):
    needs = _need_list()
    if only:
        needs = [x for x in needs if any(o in x['need'] for o in only)]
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
            print('      能自动装：python studio.py doctor --fix')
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
        wj(p, cfg)
        return 0
    if m is None:
        for k, name in MODULES:
            v = ch.get(k)
            if isinstance(v, dict):
                v = v.get('main', '') + ''.join(' + ' + a for a in v.get('addons') or [])
            print('%s %s：%s' % (k, name, v or '（还没确认，第一次要问）'))
        return 0
    if not skill:
        raise SystemExit('要写 skill 名：prefer <模块> <skill>')
    adds = [a.strip() for a in (addons or '').split(',') if a.strip()]
    ch[mod(m)] = {'main': skill, 'addons': adds} if adds else skill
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
    顺序：已经有配音 → 真人口播 / 音频原件 → 整理好的稿子 → 稿子原件。都没有就估不了。"""
    pj = load(proj)
    w = rj(P(proj, '03-voice', 'words.json'))
    if isinstance(w, dict) and isinstance(w.get('duration'), (int, float)) and w['duration'] > 0:
        return round(float(w['duration']), 1), '03-voice/words.json 的配音时长'
    for kind in ('host', 'audio'):
        ds = []
        for it in pj['input']:
            if it.get('kind') == kind and str(it.get('file', '')).lower().endswith(MEDIA_EXT):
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
    return None, '没有稿子、口播或音频，估不了'


def cmd_estimate(proj):
    sec, why = estimate(proj)
    if sec is None:
        print('估不了：%s' % why)
        return 1
    print('约 %d 秒（%d 分 %02d 秒）· %s' % (round(sec), int(sec) // 60, int(round(sec)) % 60, why))
    return 0


def cmd_format(proj, aspect=None, duration=None):
    with locked(proj):
        pj = load(proj)
        if aspect:
            pj['format']['aspect'] = aspect
        if duration:
            pj['format']['duration'] = float(duration)
        save(proj, pj)
        _refresh(proj)
    print(json.dumps(pj['format'], ensure_ascii=False))
    return 0


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog='studio.py', description='studio 的小工具')
    sp = ap.add_subparsers(dest='cmd')
    p = sp.add_parser('new'); p.add_argument('parent'); p.add_argument('title')
    p.add_argument('--goal', default='film,cover,publish'); p.add_argument('--aspect'); p.add_argument('--duration', type=float)
    p = sp.add_parser('add'); p.add_argument('proj'); p.add_argument('src')
    p.add_argument('--kind', required=True, choices=KINDS); p.add_argument('--note', default='')
    p = sp.add_parser('set'); p.add_argument('proj'); p.add_argument('module'); p.add_argument('status', choices=STATUS)
    p.add_argument('--skill'); p.add_argument('--addons'); p.add_argument('--note'); p.add_argument('--progress', type=float)
    p = sp.add_parser('log'); p.add_argument('proj'); p.add_argument('module'); p.add_argument('skill')
    p.add_argument('--in', dest='ins', nargs='*', default=[]); p.add_argument('--out', dest='outs', nargs='*', default=[])
    p.add_argument('--fail', action='store_true'); p.add_argument('--note', default=''); p.add_argument('--version')
    p = sp.add_parser('check'); p.add_argument('proj'); p.add_argument('modules', nargs='*'); p.add_argument('--deep', action='store_true')
    p = sp.add_parser('progress'); p.add_argument('proj')
    p = sp.add_parser('recipe'); p.add_argument('proj'); p.add_argument('name')
    p = sp.add_parser('ask'); p.add_argument('proj'); p.add_argument('module'); p.add_argument('question')
    p.add_argument('--options', nargs='*'); p.add_argument('--default')
    p = sp.add_parser('answer'); p.add_argument('proj'); p.add_argument('qid'); p.add_argument('answer')
    p = sp.add_parser('doctor'); p.add_argument('--fix', action='store_true'); p.add_argument('--only', nargs='*')
    p = sp.add_parser('prefer'); p.add_argument('module', nargs='?'); p.add_argument('skill', nargs='?')
    p.add_argument('--addons'); p.add_argument('--clear')
    p = sp.add_parser('estimate'); p.add_argument('proj')
    p = sp.add_parser('format'); p.add_argument('proj'); p.add_argument('--aspect'); p.add_argument('--duration', type=float)
    sp.add_parser('version')
    a = ap.parse_args(argv)
    if a.cmd == 'new':
        return cmd_new(a.parent, a.title, a.goal, a.aspect, a.duration)
    if a.cmd == 'add':
        return cmd_add(a.proj, a.src, a.kind, a.note)
    if a.cmd == 'set':
        return cmd_set(a.proj, a.module, a.status, a.skill, a.addons, a.note, a.progress)
    if a.cmd == 'log':
        return cmd_log(a.proj, a.module, a.skill, a.ins, a.outs, not a.fail, a.note, a.version)
    if a.cmd == 'check':
        return cmd_check(a.proj, a.modules, a.deep)
    if a.cmd == 'progress':
        return cmd_progress(a.proj)
    if a.cmd == 'recipe':
        return cmd_recipe(a.proj, a.name)
    if a.cmd == 'ask':
        return cmd_ask(a.proj, a.module, a.question, a.options, a.default)
    if a.cmd == 'answer':
        return cmd_answer(a.proj, a.qid, a.answer)
    if a.cmd == 'doctor':
        return cmd_doctor(a.fix, a.only)
    if a.cmd == 'prefer':
        return cmd_prefer(a.module, a.skill, a.addons, a.clear)
    if a.cmd == 'estimate':
        return cmd_estimate(a.proj)
    if a.cmd == 'format':
        return cmd_format(a.proj, a.aspect, a.duration)
    if a.cmd == 'version':
        print(VERSION)
        return 0
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
