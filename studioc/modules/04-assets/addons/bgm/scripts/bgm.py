# -*- coding: utf-8 -*-
"""配乐：按稿子定需求，从授权写得清楚的公开曲库找曲子，存进 04-assets/audio/ 并登记，再截到片长。

  python bgm.py plan <项目>
  python bgm.py search <项目> --lib mixkit (--mood 情绪 | --tag 用途 | --genre 曲风) [--page 1] [--min-len 秒]
  python bgm.py search <项目> --lib incompetech [--feel Mysterious,Somber] [--bpm 70-100] [--q 词] [--min-len 秒] [--top 15]
  python bgm.py get <项目> <候选编号> [--for l01,l02] [--note 情绪和用法]
  python bgm.py add <项目> <本地文件> --src-url 链接 --license 授权 --author 作者 [--for ...] [--note ...]
  python bgm.py fit <项目> <04-assets/audio 里登记过的文件> --len 秒 [--start 秒] [--fade-in 0.5] [--fade-out 1.5]

- 只接两个曲库：Mixkit（Mixkit 免费授权，不用署名）和 incompetech（Kevin MacLeod，CC BY 4.0，要署名）。
  别的曲库由用户自己下好，放进 00-input/audio/，用 add 登记。
- Mixkit 的条款不许脚本整库抓取：search 一次只取一页列表，get 只下选中的那一首。
- incompetech 的目录缓存在本机，30 天更新一次。
- 网络请求都直连，不走代理。
"""
import argparse, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
MIXKIT = 'https://mixkit.co/free-stock-music/'
MIXKIT_LICENSE = 'Mixkit Stock Music Free License（https://mixkit.co/license/#musicFree）'
INC = 'https://incompetech.com/music/royalty-free/'
INC_LICENSE = 'CC BY 4.0（https://creativecommons.org/licenses/by/4.0/）'
CREDIT = ('"%s" Kevin MacLeod (incompetech.com)\n'
          'Licensed under Creative Commons: By Attribution 4.0 License\nhttp://creativecommons.org/licenses/by/4.0/')
BAD_LICENSE = re.compile(r'(\bNC\b|\bND\b|\bSA\b|非商|禁止演绎|相同方式共享|仅供学习|个人学习)', re.I)


def rj(p, default=None):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return default


def wj(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = '%s.%d.%x.tmp' % (p, os.getpid(), int(time.time() * 1e6))
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def fetch(url, timeout=60, show=False):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    op.addheaders = [('User-Agent', UA)]
    with op.open(url, timeout=timeout) as r:
        if not show:
            return r.read()
        buf, total, mark = bytearray(), int(r.headers.get('Content-Length') or 0), 0
        while True:
            b = r.read(65536)
            if not b:
                return bytes(buf)
            buf += b
            if len(buf) - mark >= 1 << 20:
                mark = len(buf)
                print('  已下 %.1f MB%s' % (mark / 1048576, ' / %.1f MB' % (total / 1048576) if total else ''))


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
    open(out, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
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
        html = fetch(url).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        sys.exit('Mixkit 打不开 %s（HTTP %d）。分类名不对的话，看 SKILL.md 里的表' % (url, e.code))
    out = []
    for x in ld_items(html):
        if x.get('@type') != 'MusicRecording' or not str(x.get('url', '')).endswith('.mp3'):
            continue
        by = x.get('byArtist')
        out.append({'lib': 'mixkit', 'title': x.get('name') or '', 'author': (by.get('name') if isinstance(by, dict) else by) or 'unknown',
                    'len': secs(x.get('duration')), 'bpm': None, 'feel': '%s=%s' % (k, v), 'genre': x.get('genre') or '',
                    'url': x['url'], 'page': url, 'license': MIXKIT_LICENSE, 'credit': ''})
    if not out:
        sys.exit('这一页没有曲子（%s）。换个分类，或者页码太大了' % url)
    return out


def inc_catalog():
    p = os.path.join(cache_dir(), 'incompetech_pieces.json')
    if not os.path.exists(p) or time.time() - os.path.getmtime(p) > 30 * 86400:
        print('取 incompetech 的目录（约 1 MB，服务器慢，要一两分钟）')
        data = fetch(INC + 'pieces.json', timeout=180)
        json.loads(data)                              # 坏的不存
        open(p, 'wb').write(data)
    return json.load(open(p, encoding='utf-8'))


def search_inc(a):
    want = [f.strip().lower() for f in (a.feel or '').split(',') if f.strip()]
    lo = hi = 0
    if a.bpm:
        p = [int(x) for x in a.bpm.split('-')]
        lo, hi = p[0], p[-1]
    hits = []
    for x in inc_catalog():
        feels = [f.strip().lower() for f in re.split(r'[,;]', x.get('feel') or '') if f.strip()]
        n = sum(1 for f in want if f in feels)
        if want and not n:
            continue
        bpm = int(x['bpm']) if str(x.get('bpm') or '').isdigit() else None
        if a.bpm and (bpm is None or not lo <= bpm <= hi):
            continue
        if a.q and a.q.lower() not in ' '.join(str(x.get(k) or '') for k in ('title', 'description', 'instruments')).lower():
            continue
        hits.append((-n, {'lib': 'incompetech', 'title': x['title'], 'author': 'Kevin MacLeod', 'len': secs(x.get('length')),
                          'bpm': bpm, 'feel': x.get('feel') or '', 'genre': x.get('instruments') or '', 'desc': x.get('description') or '',
                          'url': INC + 'mp3-royaltyfree/' + urllib.parse.quote(x['filename']),
                          'page': INC + 'index.html?isrc=' + (x.get('isrc') or ''), 'license': INC_LICENSE,
                          'credit': CREDIT % x['title']}))
    hits.sort(key=lambda h: h[0])                     # 对上的情绪多的排前面，其余照目录顺序（新的在前）
    return [h[1] for h in hits]


def cmd_search(a):
    proj = os.path.abspath(a.proj)
    out = search_mixkit(a) if a.lib == 'mixkit' else search_inc(a)
    out = [c for c in out if not a.min_len or c['len'] >= a.min_len][:a.top]
    if not out:
        sys.exit('没有合适的。放宽条件再找（少写几个情绪、放宽 BPM、调小 --min-len）')
    wj(os.path.join(proj, '04-assets', 'work', 'bgm_candidates.json'), {'lib': a.lib, 'at': time.strftime('%Y-%m-%dT%H:%M'), 'items': out})
    for i, c in enumerate(out, 1):
        extra = '｜%d BPM' % c['bpm'] if c.get('bpm') else ''
        print('%2d. %s — %s｜%s｜%s%s｜%s' % (i, c['title'], c['author'], mmss(c['len']), c['genre'][:40], extra, c['feel'][:40]))
        if c.get('desc'):
            print('    %s' % c['desc'][:100])
        print('    试听 %s' % c['url'])
    print('授权：%s。%s' % (out[0]['license'], '要在简介里署名。' if out[0]['credit'] else '不用署名。'))
    print('选好了用 get <项目> <编号> 下载并登记。')


# ---------- get / add ----------

def cmd_get(a):
    proj = os.path.abspath(a.proj)
    C = rj(os.path.join(proj, '04-assets', 'work', 'bgm_candidates.json')) or sys.exit('先跑 search')
    try:
        c = C['items'][int(a.pick) - 1]
    except (ValueError, IndexError):
        sys.exit('候选里没有第 %s 个' % a.pick)
    name = safe('%s_%s' % (c['lib'], c['title']))
    dst = os.path.join(proj, '04-assets', 'audio', name + '.mp3')
    if not os.path.exists(dst):
        print('下载 %s' % c['url'])
        data = fetch(c['url'], timeout=120, show=True)
        if not (data[:3] == b'ID3' or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)):
            sys.exit('下回来的不是 mp3，没存')
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst + '.part', 'wb').write(data)
        os.replace(dst + '.part', dst)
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


# ---------- fit ----------

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        sys.exit('ffmpeg 出错：%s' % r.stderr[-600:])
    return r.stdout + r.stderr


def cmd_fit(a):
    proj = os.path.abspath(a.proj)
    src = os.path.abspath(a.file if os.path.isabs(a.file) or os.path.exists(a.file) else os.path.join(proj, a.file))
    S = rj(os.path.join(proj, '04-assets', 'sources.json'), {})
    it = next((x for x in S.get('items', []) if x.get('file') == rel(proj, src)), None)
    if not it:
        sys.exit('%s 还没登记进 sources.json，先用 get 或 add' % rel(proj, src))
    total = float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', src]).strip())
    if a.start + a.len > total + 0.01:
        sys.exit('这首从 %.1f 秒起只剩 %.1f 秒，不够 %.1f 秒。换一首长的，或者把 --start 往前挪' % (a.start, total - a.start, a.len))
    out = os.path.join(os.path.dirname(src), os.path.splitext(os.path.basename(src))[0] + '_fit.wav')
    fo = min(a.fade_out, a.len / 2)
    af = 'afade=t=in:st=0:d=%.3f,afade=t=out:st=%.3f:d=%.3f' % (min(a.fade_in, a.len / 2), a.len - fo, fo)
    run(['ffmpeg', '-v', 'error', '-y', '-ss', '%.3f' % a.start, '-t', '%.3f' % a.len, '-i', src,
         '-af', af, '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', out])
    log = run(['ffmpeg', '-hide_banner', '-nostats', '-i', out, '-af', 'ebur128=peak=true', '-f', 'null', '-'])
    lufs = re.findall(r'I:\s+(-?[\d.]+) LUFS', log)
    peak = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', log)
    bpm = None
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            import librosa                            # 可选：装了才估节拍
            import numpy as np
            y, sr = librosa.load(out, sr=22050, mono=True)
            bpm = round(float(np.ravel(librosa.beat.beat_track(y=y, sr=sr)[0])[0]), 1)
    except Exception:
        pass
    d = dict(it, id=it['id'] + '_fit', file=rel(proj, out), x_from=it['file'],
             x_cut=[round(a.start, 3), round(a.start + a.len, 3)],
             note='%s；截 %.1f–%.1f 秒，淡入 %.1f 秒、淡出 %.1f 秒' % (it.get('note', ''), a.start, a.start + a.len, a.fade_in, fo))
    if lufs:
        d['x_lufs'] = float(lufs[-1])
    if bpm:
        d['x_bpm'] = bpm
    register(proj, d)
    print('写好了 %s：%.1f 秒，响度 %s LUFS，峰值 %s dBFS%s。已登记（id %s）'
          % (d['file'], a.len, lufs[-1] if lufs else '?', peak[-1] if peak else '?', '，约 %s BPM' % bpm if bpm else '', d['id']))
    print('混音（压到人声以下、整体响度）交给 05 的风格 skill。')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='配乐：定需求、找曲子、登记、截到片长')
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('plan'); p.add_argument('proj')
    p = sp.add_parser('search'); p.add_argument('proj'); p.add_argument('--lib', choices=['mixkit', 'incompetech'], required=True)
    p.add_argument('--mood'); p.add_argument('--tag'); p.add_argument('--genre'); p.add_argument('--page', type=int, default=1)
    p.add_argument('--feel'); p.add_argument('--bpm'); p.add_argument('--q'); p.add_argument('--min-len', type=float, default=0)
    p.add_argument('--top', type=int, default=15)
    p = sp.add_parser('get'); p.add_argument('proj'); p.add_argument('pick')
    p.add_argument('--for', dest='for_', default=''); p.add_argument('--note', default='')
    p = sp.add_parser('add'); p.add_argument('proj'); p.add_argument('file'); p.add_argument('--src-url', required=True)
    p.add_argument('--license', required=True); p.add_argument('--author', required=True)
    p.add_argument('--for', dest='for_', default=''); p.add_argument('--note', default=''); p.add_argument('--force', action='store_true')
    p = sp.add_parser('fit'); p.add_argument('proj'); p.add_argument('file'); p.add_argument('--len', type=float, required=True)
    p.add_argument('--start', type=float, default=0.0); p.add_argument('--fade-in', type=float, default=0.5)
    p.add_argument('--fade-out', type=float, default=1.5)
    a = ap.parse_args()
    {'plan': cmd_plan, 'search': cmd_search, 'get': cmd_get, 'add': cmd_add, 'fit': cmd_fit}[a.cmd](a)


if __name__ == '__main__':
    main()
