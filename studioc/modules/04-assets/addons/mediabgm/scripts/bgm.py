# -*- coding: utf-8 -*-
"""配乐：按稿子定需求，从授权写得清楚的公开曲库找曲子，体检与人声试听，存进 04-assets/audio/ 并登记，再截到片长。

  python bgm.py plan <项目>
  python bgm.py search <项目> --lib mixkit (--mood 情绪 | --tag 用途 | --genre 曲风) [--page 1] [--min-len 秒] [--exclude 词]
  python bgm.py search <项目> --lib incompetech [--feel Mysterious,Grooving] [--bpm 80-110] [--q 词] [--min-len 秒] [--exclude metal,comedy] [--allow-vocal] [--top 15]
  python bgm.py get <项目> <候选编号> [--for l01,l02] [--note 情绪和用法] [--preview]
  python bgm.py inspect <音频文件 ...> [--json] [--bpm] [--out 路径]
  python bgm.py audition <项目> <bgm文件 ...> [--dur 15] [--offset 0] [--duck -20] [--name 名] [--no-voice]
  python bgm.py add <项目> <本地文件> --src-url 链接 --license 授权 --author 作者 [--for ...] [--note ...]
  python bgm.py fit <项目> <04-assets/audio 里登记过的文件> --len 秒 [--start 秒] [--fade-in 0.5] [--fade-out 1.5]

- 只接两个曲库：Mixkit（Mixkit 免费授权，不用署名）和 incompetech（Kevin MacLeod，CC BY 4.0，要署名）。
  别的曲库由用户自己下好，放进 00-input/audio/，用 add 登记。
- Mixkit 的条款不许脚本整库抓取：search 一次只取一页列表，get 只下选中的那一首。
- incompetech 的目录缓存在本机，30 天更新一次；默认开启去人声（--no-vocal）并排除重金属/喜剧违和风（--exclude metal,comedy）。
- 网络请求都直连，不走代理，带 3 次指数退避重试。
"""
import argparse, http.client, json, math, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
MIXKIT = 'https://mixkit.co/free-stock-music/'
MIXKIT_LICENSE = 'Mixkit Stock Music Free License（https://mixkit.co/license/#musicFree）'
INC = 'https://incompetech.com/music/royalty-free/'
INC_LICENSE = 'CC BY 4.0（https://creativecommons.org/licenses/by/4.0/）'
CREDIT = ('"%s" Kevin MacLeod (incompetech.com)\n'
          'Licensed under Creative Commons: By Attribution 4.0 License\nhttp://creativecommons.org/licenses/by/4.0/')
BAD_LICENSE = re.compile(r'(\bNC\b|\bND\b|\bSA\b|非商|禁止演绎|相同方式共享|仅供学习|个人学习)', re.I)

RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}
VOCAL_RE = re.compile(
    r'\b(vocals?|vocalist|voices?|choirs?|choral|sings?|singing|singers?|sung|'
    r'chants?|chanting|raps?|rapping|rappers?|lyrics?|lyrical|opera|operatic|'
    r'a\s*capp?ella|acapella|vox|soprano|humming)\b',
    re.I,
)
INC_DEFAULT_EXCLUDE = ('metal', 'comedy')


def rj(p, default=None):
    try:
        with open(p, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def wj(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = '%s.%d.%x.tmp' % (p, os.getpid(), int(time.time() * 1e6))
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def fetch(url, timeout=30, show=False, retries=3, backoff=1.5):
    """直连抓取，遇到网络抖动/截断/超时时做指数退避重试。"""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    op.addheaders = [('User-Agent', UA)]
    last_err = None
    for attempt in range(retries + 1):
        try:
            with op.open(url, timeout=timeout) as r:
                total = int(r.headers.get('Content-Length') or 0)
                if not show:
                    data = r.read()
                    if total > 0 and len(data) < total:
                        raise http.client.IncompleteRead(data, total - len(data))
                    return data
                buf, mark = bytearray(), 0
                while True:
                    b = r.read(65536)
                    if not b:
                        break
                    buf += b
                    if len(buf) - mark >= 1 << 20:
                        mark = len(buf)
                        print('  已下 %.1f MB%s' % (mark / 1048576, ' / %.1f MB' % (total / 1048576) if total else ''))
                if total > 0 and len(buf) < total:
                    raise http.client.IncompleteRead(bytes(buf), total - len(buf))
                return bytes(buf)
        except urllib.error.HTTPError as e:
            if e.code not in RETRYABLE_HTTP or attempt >= retries:
                raise
            last_err = e
        except (http.client.IncompleteRead, http.client.HTTPException,
                urllib.error.URLError, TimeoutError, socket.timeout,
                ConnectionError, OSError) as e:
            if attempt >= retries:
                raise
            last_err = e
        wait = backoff * (2 ** attempt)
        print('  网络波动（%s），%.1f 秒后第 %d/%d 次重试...' % (last_err, wait, attempt + 1, retries), file=sys.stderr)
        time.sleep(wait)
    raise last_err


def cache_dir():
    base = os.environ.get('STUDIOC_CACHE_DIR') or os.environ.get('STUDIO_CACHE_DIR')
    if not base:
        if os.name == 'nt':
            root = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
            old, new = os.path.join(root, 'studio', 'cache'), os.path.join(root, 'studioc', 'cache')
        elif sys.platform == 'darwin':
            old, new = os.path.expanduser('~/Library/Caches/studio'), os.path.expanduser('~/Library/Caches/studioc')
        else:
            old, new = os.path.expanduser('~/.cache/studio'), os.path.expanduser('~/.cache/studioc')
        base = old if os.path.isdir(old) and not os.path.isdir(new) else new
    d = os.path.join(base, 'bgm')
    os.makedirs(d, exist_ok=True)
    return d


def secs(s):
    """'PT1M36S' 或 '00:05:07' → 秒"""
    s = str(s or '')
    m = re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?', s)
    if m:
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0)
    try:
        return sum(float(v) * 60 ** i for i, v in enumerate(reversed(s.split(':'))))
    except ValueError:
        return 0.0


def mmss(x):
    return '%d:%02d' % (int(x) // 60, int(x) % 60)


def safe(name):
    return re.sub(r'[\\/:*?"<>|\s()（）]+', '_', name).strip('_')[:60] or 'bgm'


def rel(proj, p):
    return os.path.relpath(p, proj).replace('\\', '/')


def resolve_audio(proj, f):
    """支持绝对路径、当前目录相对路径、项目相对路径、04-assets/audio 或 work 下文件名。"""
    cands = [f]
    if proj and not os.path.isabs(f):
        cands += [
            os.path.join(proj, f),
            os.path.join(proj, '04-assets', 'audio', f),
            os.path.join(proj, '04-assets', 'work', f),
        ]
    for p in cands:
        if os.path.isfile(p):
            return os.path.abspath(p)
    sys.exit('找不到音频文件：%s' % f)


def register(proj, item):
    d = os.path.join(proj, '04-assets')
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, 'sources.json')
    lk = os.path.join(d, '.sources.lock')
    end = time.time() + 30
    while True:
        try:
            with open(lk, 'x', encoding='utf-8') as f:
                f.write(str(os.getpid()))
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lk) > 60:
                    os.remove(lk)
                    continue
            except OSError:
                continue
            if time.time() > end:
                sys.exit('sources.json 锁等待超时：%s' % lk)
            time.sleep(0.05)
    try:
        S = rj(p) or {'spec': 'studio/1', 'items': []}
        if not isinstance(S, dict):
            S = {'spec': 'studio/1', 'items': []}
        S.setdefault('spec', 'studio/1')
        S['items'] = [x for x in S.setdefault('items', []) if isinstance(x, dict) and x.get('id') != item['id']] + [item]
        wj(p, S)
    finally:
        try:
            os.remove(lk)
        except OSError:
            pass


def fors(s):
    return [x.strip() for x in re.split(r'[,，\s]+', s or '') if x.strip()]


def parse_excludes(raw, default_terms=(), keep_terms=()):
    """解析 --exclude；raw=None 用默认排除（自动跳过用户显式搜索的词），写 none/空 关闭。"""
    if raw is None:
        keep = {t.strip().lower() for t in keep_terms if t and t.strip()}
        terms = [t for t in default_terms if t.lower() not in keep]
    else:
        s = raw.strip()
        if not s or s.lower() in ('none', 'off', 'false', '-'):
            return [], []
        terms = [t.strip().lower() for t in re.split(r'[,，]+', s) if t.strip()]
    pats = [re.compile(r'(?<![A-Za-z0-9])' + re.escape(t) + r'(?![A-Za-z0-9])', re.I) for t in terms]
    return terms, pats


# ---------- plan ----------

def cmd_plan(a):
    proj = os.path.abspath(a.proj)
    S = rj(os.path.join(proj, '02-script', 'script.json')) or sys.exit('缺 02-script/script.json')
    W = rj(os.path.join(proj, '03-voice', 'words.json'))
    J = rj(os.path.join(proj, 'project.json'), {})
    times = {l['id']: (l['start'], l['end']) for l in (W or {}).get('lines', [])}
    if W:
        dur, src = W['duration'], '03-voice/words.json'
    else:
        dur, src = (J.get('format') or {}).get('duration'), 'project.json 的 format.duration；还没有配音，配音出来后再跑一次'
    host = os.path.exists(os.path.join(proj, '03-voice', 'host.mp4')) or any(i.get('kind') == 'host' for i in J.get('input', []))
    L = ['# 配乐需求', '',
         '- 片长：%s 秒（%s）' % (dur if dur else '未知', src)]
    if times:
        s0, e1 = min(s for s, _ in times.values()), max(e for _, e in times.values())
        talk = sum(e - s for s, e in times.values())
        L.append('- 人声：%.1f 秒起，%.1f 秒止，说话占 %d%%' % (s0, e1, round(100 * talk / dur) if dur else 0))
    L += ['- 有口播或配音：%s，所以要纯音乐，不要人声和歌词' % ('真人口播' if host else 'AI 或真人配音'),
          '- 风格：%s。先看风格 skill 对配乐有没有要求，有的风格自带配乐生成，就不用找' % ((J.get('recipe') or {}).get('05-edit') or '还没定'),
          '- 情绪：', '- BPM：', '- 曲库关键词：Mixkit（mood / tag / genre）：；incompetech（feel）：',
          '- 起：', '- 落：', '- 候选：', '',
          '| 句 | 时间（秒） | 文字 |', '|---|---|---|']
    for l in S['lines']:
        t = times.get(l['id'])
        L.append('| %s | %s | %s |' % (l['id'], '%.1f–%.1f' % t if t else '', l['text'].replace('|', '｜')))
    out = os.path.join(proj, '04-assets', 'work', 'bgm_plan.md')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(L) + '\n')
    print('写好了 %s。按 SKILL.md 填情绪、BPM、关键词、起落，再去 search。' % rel(proj, out))


# ---------- search ----------

def ld_items(html):
    """页面里 JSON-LD 的 ItemList"""
    out = []
    for blk in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            d = json.loads(blk)
        except ValueError:
            continue
        for g in (d.get('@graph') or [d]) if isinstance(d, dict) else []:
            if isinstance(g, dict) and g.get('@type') == 'ItemList':
                out += g.get('itemListElement') or []
    return out


def search_mixkit(a):
    kind = [(k, getattr(a, k)) for k in ('mood', 'tag', 'genre') if getattr(a, k)]
    if len(kind) != 1:
        sys.exit('Mixkit 一次按一个分类找：--mood、--tag、--genre 选一个')
    k, v = kind[0]
    v = v.strip().lower().replace(' ', '-')
    url = MIXKIT + (v + '/' if k == 'genre' else '%s/%s/' % (k, v)) + ('?page=%d' % a.page if a.page > 1 else '')
    try:
        html = fetch(url, timeout=25, retries=3).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        sys.exit('Mixkit 打不开 %s（HTTP %d）。分类名不对的话，看 SKILL.md 里的表' % (url, e.code))
    except Exception as e:
        sys.exit('Mixkit 请求失败 %s（已重试 3 次）：%s' % (url, e))
    ex_terms, ex_pats = parse_excludes(a.exclude, default_terms=(), keep_terms=(v,))
    out = []
    for x in ld_items(html):
        if x.get('@type') != 'MusicRecording' or not str(x.get('url', '')).endswith('.mp3'):
            continue
        by = x.get('byArtist')
        title = x.get('name') or ''
        genre = x.get('genre') or ''
        author = (by.get('name') if isinstance(by, dict) else by) or 'unknown'
        blob = '%s %s' % (title, genre)
        if a.no_vocal and VOCAL_RE.search(blob):
            continue
        if ex_pats and any(p.search(blob) for p in ex_pats):
            continue
        out.append({'lib': 'mixkit', 'title': title, 'author': author,
                    'len': secs(x.get('duration')), 'bpm': None, 'feel': '%s=%s' % (k, v), 'genre': genre,
                    'url': x['url'], 'page': url, 'license': MIXKIT_LICENSE, 'credit': ''})
    if not out:
        sys.exit('这一页没有曲子（%s）。换个分类，或者页码太大了' % url)
    return out, ex_terms


def inc_catalog():
    p = os.path.join(cache_dir(), 'incompetech_pieces.json')
    if not os.path.exists(p) or time.time() - os.path.getmtime(p) > 30 * 86400:
        print('取 incompetech 的目录（约 1 MB，服务器慢，要一两分钟）')
        data = fetch(INC + 'pieces.json', timeout=180, retries=3)
        json.loads(data.decode('utf-8-sig'))          # 坏的不存
        tmp = '%s.%d.tmp' % (p, os.getpid())
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, p)
    with open(p, encoding='utf-8-sig') as f:
        return json.load(f)


def search_inc(a):
    want = [f.strip().lower() for f in (a.feel or '').split(',') if f.strip()]
    lo = hi = 0
    if a.bpm:
        p = [int(x) for x in a.bpm.split('-')]
        lo, hi = p[0], p[-1]
    keep = list(want) + ([w.lower() for w in re.findall(r'[A-Za-z0-9]+', a.q)] if a.q else [])
    ex_terms, ex_pats = parse_excludes(a.exclude, default_terms=INC_DEFAULT_EXCLUDE, keep_terms=keep)
    hits = []
    for x in inc_catalog():
        feels = [f.strip().lower() for f in re.split(r'[,;]', x.get('feel') or '') if f.strip()]
        n = sum(1 for f in want if f in feels)
        if want and not n:
            continue
        bpm = int(x['bpm']) if str(x.get('bpm') or '').isdigit() else None
        if a.bpm and (bpm is None or not lo <= bpm <= hi):
            continue
        blob = ' '.join(str(x.get(k) or '') for k in ('title', 'instruments', 'description', 'feel'))
        if a.q and a.q.lower() not in blob.lower():
            continue
        if a.no_vocal and VOCAL_RE.search(blob):
            continue
        if ex_pats and any(p.search(blob) for p in ex_pats):
            continue
        hits.append((-n, {'lib': 'incompetech', 'title': x['title'], 'author': 'Kevin MacLeod', 'len': secs(x.get('length')),
                          'bpm': bpm, 'feel': x.get('feel') or '', 'genre': x.get('instruments') or '', 'desc': x.get('description') or '',
                          'url': INC + 'mp3-royaltyfree/' + urllib.parse.quote(x['filename']),
                          'page': INC + 'index.html?isrc=' + (x.get('isrc') or ''), 'license': INC_LICENSE,
                          'credit': CREDIT % x['title']}))
    hits.sort(key=lambda h: h[0])                     # 对上的情绪多的排前面，其余照目录顺序（新的在前）
    return [h[1] for h in hits], ex_terms


def cmd_search(a):
    proj = os.path.abspath(a.proj)
    out, ex_terms = search_mixkit(a) if a.lib == 'mixkit' else search_inc(a)
    out = [c for c in out if not a.min_len or c['len'] >= a.min_len][:a.top]
    if not out:
        sys.exit('没有合适的。放宽条件再找（少写几个情绪、放宽 BPM、调小 --min-len，或加 --allow-vocal / --exclude none）')
    wj(os.path.join(proj, '04-assets', 'work', 'bgm_candidates.json'), {'lib': a.lib, 'at': time.strftime('%Y-%m-%dT%H:%M'), 'items': out})
    for i, c in enumerate(out, 1):
        extra = '｜%d BPM' % c['bpm'] if c.get('bpm') else ''
        print('%2d. %s — %s｜%s｜%s%s｜%s' % (i, c['title'], c['author'], mmss(c['len']), c['genre'][:40], extra, c['feel'][:40]))
        if c.get('desc'):
            print('    %s' % c['desc'].replace('\r', ' ').replace('\n', ' ')[:100])
        print('    试听 %s' % c['url'])
    flt = []
    if a.no_vocal:
        flt.append('去人声')
    if ex_terms:
        flt.append('排除 %s' % ','.join(ex_terms))
    if flt:
        print('过滤：%s（关闭可加 --allow-vocal / --exclude none）' % '；'.join(flt))
    print('授权：%s。%s' % (out[0]['license'], '要在简介里署名。' if out[0]['credit'] else '不用署名。'))
    print('可先 get <项目> <编号> --preview 下到 work/ 做 inspect 体检与 audition 混音试听；定好后再 get 正式登记。')


# ---------- get / add ----------

def cmd_get(a):
    proj = os.path.abspath(a.proj)
    C = rj(os.path.join(proj, '04-assets', 'work', 'bgm_candidates.json')) or sys.exit('先跑 search')
    try:
        c = C['items'][int(a.pick) - 1]
    except (ValueError, IndexError):
        sys.exit('候选里没有第 %s 个' % a.pick)
    name = safe('%s_%s' % (c['lib'], c['title']))
    work_dst = os.path.join(proj, '04-assets', 'work', name + '.mp3')
    dst = work_dst if a.preview else os.path.join(proj, '04-assets', 'audio', name + '.mp3')
    if not os.path.exists(dst):
        if not a.preview and os.path.exists(work_dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(work_dst, dst)
        else:
            print('下载 %s' % c['url'])
            data = fetch(c['url'], timeout=120, show=True, retries=3)
            if not (data[:3] == b'ID3' or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)):
                sys.exit('下回来的不是 mp3，没存')
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst + '.part', 'wb') as f:
                f.write(data)
            os.replace(dst + '.part', dst)
    if a.preview:
        print('试听候选已存到 %s（未写入 sources.json）。可用 inspect 体检或 audition 混音试听。' % rel(proj, dst))
        return
    item = {'id': name, 'file': rel(proj, dst), 'kind': 'audio', 'for': fors(a.for_), 'src_url': c['url'],
            'license': c['license'], 'author': c['author'],
            'note': a.note or '配乐：%s，%s' % (c['title'], c['feel']), 'x_page': c['page']}
    if c['credit']:
        item['x_credit'] = c['credit']
    register(proj, item)
    print('存到 %s，登记进 sources.json（id %s）' % (item['file'], name))
    if c['credit']:
        print('这首要署名，发布时简介里写：\n' + c['credit'])


def cmd_add(a):
    proj = os.path.abspath(a.proj)
    src = os.path.abspath(a.file)
    if not os.path.isfile(src):
        sys.exit('找不到 %s' % a.file)
    if BAD_LICENSE.search(a.license) and not a.force:
        sys.exit('授权"%s"带非商用、禁止改编、相同方式共享或仅供学习的限制，发出去的片子一般不能用（见 SKILL.md）。'
                 '用户确认另有授权的，加 --force。' % a.license)
    dst = os.path.join(proj, '04-assets', 'audio', os.path.basename(src))
    name = safe(os.path.splitext(os.path.basename(dst))[0])
    old = next((x for x in (rj(os.path.join(proj, '04-assets', 'sources.json')) or {}).get('items', []) if x.get('id') == name), None)
    if old and not a.force:
        sys.exit('sources.json 里已经登记过 %s（%s，%s）。确实要改它的出处和授权，加 --force' % (name, old.get('license'), old.get('src_url')))
    if os.path.normcase(src) != os.path.normcase(dst):
        if os.path.exists(dst) and not a.force:
            sys.exit('04-assets/audio 里已经有同名文件 %s，先给要登记的文件改个名' % os.path.basename(dst))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)                        # 复制，不动用户的原文件
    item = {'id': name, 'file': rel(proj, dst), 'kind': 'audio', 'for': fors(a.for_), 'src_url': a.src_url,
            'license': a.license, 'author': a.author, 'note': a.note or '配乐，用户提供'}
    register(proj, item)
    print('登记好了：%s（%s，%s）' % (item['file'], a.license, a.author))


# ---------- ffmpeg helpers / inspect / audition / fit ----------

def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    except FileNotFoundError:
        sys.exit('找不到 %s，请先安装并加入 PATH' % cmd[0])
    if r.returncode:
        sys.exit('%s 出错：%s' % (cmd[0], r.stderr[-600:]))
    return r.stdout + r.stderr


def probe_duration(path):
    s = run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path]).strip()
    try:
        return float(s)
    except ValueError:
        sys.exit('读不出音频时长：%s' % path)


def measure_ebur128(path, start=None, limit_sec=None):
    """用 ffmpeg ebur128 测全局/片段 I (LUFS)、LRA (LU)、TP (dBFS)。"""
    cmd = ['ffmpeg', '-hide_banner', '-nostats']
    if start is not None and start > 0:
        cmd += ['-ss', '%.3f' % start]
    if limit_sec is not None and limit_sec > 0:
        cmd += ['-t', '%.3f' % limit_sec]
    cmd += ['-i', path, '-af', 'ebur128=peak=true', '-f', 'null', '-']
    log = run(cmd)
    idx = log.rfind('Summary:')
    summ = log[idx:] if idx >= 0 else log

    def _num(pat):
        m = re.search(pat, summ, re.S)
        if not m:
            return None
        try:
            v = float(m.group(1))
            return None if (math.isnan(v) or math.isinf(v)) else round(v, 2)
        except ValueError:
            return None

    return {
        'I': _num(r'Integrated loudness:.*?I:\s*(-?[\d.]+)\s*LUFS'),
        'LRA': _num(r'Loudness range:.*?LRA:\s*(-?[\d.]+)\s*LU'),
        'TP': _num(r'True peak:.*?Peak:\s*(-?[\d.]+)\s*dBFS'),
    }


def measure_rms_db(path, af_prefix=''):
    """用 ffmpeg astats 测整体或指定频段 RMS (dB)，静音返回 None。"""
    af = (af_prefix + ',' if af_prefix else '') + 'astats=metadata=0:reset=0'
    log = run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af', af, '-f', 'null', '-'])
    idx = log.rfind('Overall')
    blk = log[idx:] if idx >= 0 else log
    m = re.search(r'RMS level dB:\s*(-?[\d.]+)', blk)
    if not m:
        return None
    try:
        v = float(m.group(1))
        return None if (math.isnan(v) or math.isinf(v)) else v
    except ValueError:
        return None


def estimate_bpm(path, duration=30.0):
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            import librosa                            # 可选：装了才估节拍
            import numpy as np
            kw = {'sr': 22050, 'mono': True}
            if duration:
                kw['duration'] = duration
            y, sr = librosa.load(path, **kw)
            return round(float(np.ravel(librosa.beat.beat_track(y=y, sr=sr)[0])[0]), 1)
    except Exception:
        return None


def inspect_one(path, with_bpm=False):
    dur = round(probe_duration(path), 2)
    full = measure_ebur128(path)
    intro = measure_ebur128(path, limit_sec=min(3.0, dur))
    lufs_i, lra, tp = full['I'], full['LRA'], full['TP']
    intro_i = intro['I']
    ref_i = lufs_i
    if dur >= 6.0:
        body = measure_ebur128(path, start=3.0)
        if body['I'] is not None and body['I'] > -60.0:
            ref_i = body['I']
    intro_delta = round(intro_i - ref_i, 2) if (intro_i is not None and ref_i is not None) else None

    rms_all = measure_rms_db(path)
    rms_vocal = measure_rms_db(path, 'highpass=f=300:p=2,lowpass=f=3400:p=2')
    rms_high = measure_rms_db(path, 'highpass=f=4000:p=2')

    def _ratio(band_db):
        if rms_all is None:
            return None
        if band_db is None:
            return 0.0
        return round(min(1.0, max(0.0, 10.0 ** ((band_db - rms_all) / 10.0))), 3)

    vocal_ratio = _ratio(rms_vocal)
    high_ratio = _ratio(rms_high)

    if lra is None:
        lra_level = '未知'
    elif lra <= 5.0:
        lra_level = '偏稳'
    elif lra <= 8.0:
        lra_level = '适中'
    else:
        lra_level = '偏起伏'

    if intro_delta is None:
        intro_level = '未知'
    elif intro_delta >= 2.0:
        intro_level = '偏冲'
    elif intro_delta <= -6.0:
        intro_level = '偏轻'
    else:
        intro_level = '平稳'

    issues = []
    if intro_delta is not None and intro_delta >= 2.0:
        issues.append('开头偏冲建议截掉前奏')
    if lra is not None and lra > 8.0:
        issues.append('动态过大慎用')
    if vocal_ratio is not None and vocal_ratio >= 0.65:
        issues.append('中频过满疑似含强人声建议试听或更换')
    elif vocal_ratio is not None and vocal_ratio >= 0.50:
        issues.append('中频偏满注意降噪或压低')
    if high_ratio is not None and high_ratio >= 0.25:
        issues.append('高频偏刺耳慎用')

    if not issues:
        tags = ['适合口播垫底']
        if intro_delta is not None and intro_delta <= -6.0:
            tags.append('前奏偏轻可按需用--start跳过')
    else:
        tags = issues

    res = {
        'file': path,
        'name': os.path.basename(path),
        'duration': dur,
        'I': lufs_i,
        'LRA': lra,
        'lra_level': lra_level,
        'TP': tp,
        'intro_I': intro_i,
        'intro_delta_db': intro_delta,
        'intro_level': intro_level,
        'vocal_band_ratio': vocal_ratio,
        'high_band_ratio': high_ratio,
        'tags': tags,
        'verdict': '；'.join(tags),
    }
    if with_bpm:
        res['bpm'] = estimate_bpm(path, duration=30.0)
    return res


def cmd_inspect(a):
    paths = []
    for f in a.files:
        p = os.path.abspath(f)
        if not os.path.isfile(p):
            sys.exit('找不到音频文件：%s' % f)
        paths.append(p)
    results = [inspect_one(p, with_bpm=a.bpm) for p in paths]
    if a.out:
        wj(os.path.abspath(a.out), results)
    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    for r in results:
        bpm_s = ' | BPM %s' % r['bpm'] if r.get('bpm') else ''
        v_s = '%.1f%%' % (r['vocal_band_ratio'] * 100) if r['vocal_band_ratio'] is not None else '?'
        h_s = '%.1f%%' % (r['high_band_ratio'] * 100) if r['high_band_ratio'] is not None else '?'
        id_s = '%+.1f dB' % r['intro_delta_db'] if r['intro_delta_db'] is not None else '?'
        print('[%s] 时长 %.1fs | I %s LUFS | LRA %s LU（%s）| TP %s dBFS%s' % (
            r['name'], r['duration'],
            r['I'] if r['I'] is not None else '?',
            r['LRA'] if r['LRA'] is not None else '?', r['lra_level'],
            r['TP'] if r['TP'] is not None else '?', bpm_s))
        print('  前3秒差值 %s（%s）| 人声频段(300-3400Hz)占比 %s | 高频(>4kHz)占比 %s' % (
            id_s, r['intro_level'], v_s, h_s))
        print('  结论：%s' % r['verdict'])
    print('--- JSON ---')
    print(json.dumps(results, ensure_ascii=False, indent=2))


def find_voice(proj):
    p = os.path.join(proj, '03-voice', 'voice.wav')
    if os.path.isfile(p):
        return p
    W = rj(os.path.join(proj, '03-voice', 'words.json'))
    if isinstance(W, dict) and W.get('audio'):
        alt = os.path.join(proj, W['audio'])
        if os.path.isfile(alt):
            return alt
    return None


def cmd_audition(a):
    proj = os.path.abspath(a.proj)
    if a.dur <= 0.5:
        sys.exit('--dur 至少要大于 0.5 秒')
    if a.offset < 0:
        sys.exit('--offset 不能为负数')
    srcs = [resolve_audio(proj, f) for f in a.files]
    duck_db = -abs(float(a.duck))

    voice_path = None if a.no_voice else find_voice(proj)
    voice_gain_db = 0.0
    eff_voice_i = None
    if voice_path:
        veb = measure_ebur128(voice_path, limit_sec=a.dur)
        if veb['I'] is not None and veb['I'] > -60.0:
            want = max(-6.0, min(12.0, -16.0 - veb['I']))
            if veb['TP'] is not None:
                want = min(want, -1.0 - veb['TP'])
            voice_gain_db = round(want, 2)
            eff_voice_i = veb['I'] + voice_gain_db

    if a.name:
        tag = safe(re.sub(r'^audition_', '', a.name))
    elif len(srcs) == 1:
        tag = safe(os.path.splitext(os.path.basename(srcs[0]))[0])
    else:
        stems = [os.path.splitext(os.path.basename(p))[0][:18] for p in srcs[:3]]
        tag = safe('_vs_'.join(stems) + ('_n%d' % len(srcs) if len(srcs) > 3 else ''))

    work_dir = os.path.join(proj, '04-assets', 'work')
    os.makedirs(work_dir, exist_ok=True)
    out = os.path.join(work_dir, 'audition_%s.mp3' % tag)
    tmp_out = out[:-4] + '.%d.tmp.mp3' % os.getpid()

    timeline = []
    cur_t = 0.0
    gap_sec = 1.0

    with tempfile.TemporaryDirectory() as td:
        clips = []
        for idx, src in enumerate(srcs):
            total = probe_duration(src)
            if a.offset >= total - 0.1:
                sys.exit('%s 总长 %.1f 秒，--offset %.1f 超出长度' % (os.path.basename(src), total, a.offset))
            cdur = min(a.dur, total - a.offset)
            fi = min(0.3, cdur / 4.0)
            fo = min(0.8, cdur / 3.0)
            clip_wav = os.path.join(td, 'clip_%02d.wav' % idx)
            if voice_path:
                beb = measure_ebur128(src, start=a.offset, limit_sec=cdur)
                if eff_voice_i is not None and beb['I'] is not None and beb['I'] > -60.0:
                    bgm_gain = round(max(-50.0, min(10.0, (eff_voice_i + duck_db) - beb['I'])), 2)
                else:
                    bgm_gain = duck_db
                fc = (
                    '[0:a]aformat=sample_rates=48000:channel_layouts=stereo,'
                    'volume=%.2fdB,afade=t=in:st=0:d=%.3f,afade=t=out:st=%.3f:d=%.3f[b];'
                    '[1:a]aformat=sample_rates=48000:channel_layouts=stereo,'
                    'volume=%.2fdB[v];'
                    '[b][v]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,'
                    'alimiter=limit=0.95[out]'
                ) % (bgm_gain, fi, cdur - fo, fo, voice_gain_db)
                run(['ffmpeg', '-v', 'error', '-y',
                     '-ss', '%.3f' % a.offset, '-t', '%.3f' % cdur, '-i', src,
                     '-t', '%.3f' % cdur, '-i', voice_path,
                     '-filter_complex', fc, '-map', '[out]',
                     '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', clip_wav])
            else:
                af = 'aformat=sample_rates=48000:channel_layouts=stereo,afade=t=in:st=0:d=%.3f,afade=t=out:st=%.3f:d=%.3f' % (
                    fi, cdur - fo, fo)
                run(['ffmpeg', '-v', 'error', '-y',
                     '-ss', '%.3f' % a.offset, '-t', '%.3f' % cdur, '-i', src,
                     '-af', af, '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', clip_wav])
            clips.append(clip_wav)
            timeline.append((cur_t, cur_t + cdur, os.path.basename(src)))
            cur_t += cdur + gap_sec

        if len(clips) == 1:
            run(['ffmpeg', '-v', 'error', '-y', '-i', clips[0], '-c:a', 'libmp3lame', '-q:a', '2', tmp_out])
        else:
            gap_wav = os.path.join(td, 'gap.wav')
            run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo',
                 '-t', '%.3f' % gap_sec, '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', gap_wav])
            lst = os.path.join(td, 'concat.txt')
            with open(lst, 'w', encoding='utf-8') as f:
                for i, c in enumerate(clips):
                    if i > 0:
                        f.write("file '%s'\n" % gap_wav.replace('\\', '/').replace("'", "'\\''"))
                    f.write("file '%s'\n" % c.replace('\\', '/').replace("'", "'\\''"))
            run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst,
                 '-c:a', 'libmp3lame', '-q:a', '2', tmp_out])
        os.replace(tmp_out, out)

    total_dur = probe_duration(out)
    mode = '已混入 %s（配乐相对人声压低 %.1f dB）' % (rel(proj, voice_path), duck_db) if voice_path else '无配音，纯曲试听片段'
    print('试听文件：%s（总长 %.1f 秒，%s）' % (rel(proj, out), total_dur, mode))
    for i, (s0, s1, nm) in enumerate(timeline, 1):
        print('  %d. %s–%s  %s（offset %.1fs）' % (i, mmss(s0), mmss(s1), nm, a.offset))
    print('注：试听文件仅存放在 04-assets/work/，未写入 sources.json。')


def cmd_fit(a):
    proj = os.path.abspath(a.proj)
    src = resolve_audio(proj, a.file)
    S = rj(os.path.join(proj, '04-assets', 'sources.json'), {})
    it = next((x for x in S.get('items', []) if x.get('file') == rel(proj, src)), None)
    if not it:
        sys.exit('%s 还没登记进 sources.json，先用 get 或 add' % rel(proj, src))
    total = probe_duration(src)
    if a.start + a.len > total + 0.01:
        sys.exit('这首从 %.1f 秒起只剩 %.1f 秒，不够 %.1f 秒。换一首长的，或者把 --start 往前挪' % (a.start, total - a.start, a.len))
    out = os.path.join(os.path.dirname(src), os.path.splitext(os.path.basename(src))[0] + '_fit.wav')
    fo = min(a.fade_out, a.len / 2)
    af = 'afade=t=in:st=0:d=%.3f,afade=t=out:st=%.3f:d=%.3f' % (min(a.fade_in, a.len / 2), a.len - fo, fo)
    run(['ffmpeg', '-v', 'error', '-y', '-ss', '%.3f' % a.start, '-t', '%.3f' % a.len, '-i', src,
         '-af', af, '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', out])
    eb = measure_ebur128(out)
    bpm = estimate_bpm(out, duration=None)
    d = dict(it, id=it['id'] + '_fit', file=rel(proj, out), x_from=it['file'],
             x_cut=[round(a.start, 3), round(a.start + a.len, 3)],
             note='%s；截 %.1f–%.1f 秒，淡入 %.1f 秒、淡出 %.1f 秒' % (it.get('note', ''), a.start, a.start + a.len, a.fade_in, fo))
    if eb['I'] is not None:
        d['x_lufs'] = eb['I']
    if bpm:
        d['x_bpm'] = bpm
    register(proj, d)
    print('写好了 %s：%.1f 秒，响度 %s LUFS，峰值 %s dBFS%s。已登记（id %s）'
          % (d['file'], a.len,
             eb['I'] if eb['I'] is not None else '?',
             eb['TP'] if eb['TP'] is not None else '?',
             '，约 %s BPM' % bpm if bpm else '', d['id']))
    print('混音（压到人声以下、整体响度）交给 05 的风格 skill。')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='配乐：定需求、找曲子、体检、试听、登记、截到片长')
    sp = ap.add_subparsers(dest='cmd', required=True)

    p = sp.add_parser('plan')
    p.add_argument('proj')

    p = sp.add_parser('search')
    p.add_argument('proj')
    p.add_argument('--lib', choices=['mixkit', 'incompetech'], required=True)
    p.add_argument('--mood'); p.add_argument('--tag'); p.add_argument('--genre')
    p.add_argument('--page', type=int, default=1)
    p.add_argument('--feel'); p.add_argument('--bpm'); p.add_argument('--q')
    p.add_argument('--min-len', type=float, default=0)
    p.add_argument('--top', type=int, default=15)
    p.add_argument('--exclude', default=None, help='排除违和风格/词（逗号分隔；incompetech 默认排除 metal,comedy，写 none 关闭）')
    vg = p.add_mutually_exclusive_group()
    vg.add_argument('--no-vocal', dest='no_vocal', action='store_true', default=True, help='过滤含人声/合唱/说唱曲目（默认开启）')
    vg.add_argument('--allow-vocal', dest='no_vocal', action='store_false', help='关闭去人声过滤')

    p = sp.add_parser('get')
    p.add_argument('proj'); p.add_argument('pick')
    p.add_argument('--for', dest='for_', default=''); p.add_argument('--note', default='')
    p.add_argument('--preview', action='store_true', help='仅下载到 04-assets/work/ 供 inspect/audition，不写入 sources.json')

    p = sp.add_parser('inspect')
    p.add_argument('files', nargs='+', help='待体检的音频文件路径')
    p.add_argument('--json', action='store_true', help='只输出纯 JSON')
    p.add_argument('--bpm', action='store_true', help='附加估算 BPM（需已装 librosa）')
    p.add_argument('--out', default='', help='将体检 JSON 另存到文件')

    p = sp.add_parser('audition')
    p.add_argument('proj')
    p.add_argument('files', nargs='+', help='候选 BGM 文件（1 首或多首）')
    p.add_argument('--dur', type=float, default=15.0, help='每首截取时长（秒，默认 15）')
    p.add_argument('--offset', type=float, default=0.0, help='每首截取起点（秒，默认 0）')
    p.add_argument('--duck', type=float, default=-20.0, help='相对人声压低分贝数（默认 -20）')
    p.add_argument('--name', default='', help='自定义试听文件名后缀')
    p.add_argument('--no-voice', action='store_true', help='不混入人声，只输出纯曲片段')

    p = sp.add_parser('add')
    p.add_argument('proj'); p.add_argument('file')
    p.add_argument('--src-url', required=True); p.add_argument('--license', required=True); p.add_argument('--author', required=True)
    p.add_argument('--for', dest='for_', default=''); p.add_argument('--note', default=''); p.add_argument('--force', action='store_true')

    p = sp.add_parser('fit')
    p.add_argument('proj'); p.add_argument('file')
    p.add_argument('--len', type=float, required=True)
    p.add_argument('--start', type=float, default=0.0); p.add_argument('--fade-in', type=float, default=0.5)
    p.add_argument('--fade-out', type=float, default=1.5)

    a = ap.parse_args()
    {
        'plan': cmd_plan, 'search': cmd_search, 'get': cmd_get,
        'inspect': cmd_inspect, 'audition': cmd_audition,
        'add': cmd_add, 'fit': cmd_fit,
    }[a.cmd](a)


if __name__ == '__main__':
    main()
