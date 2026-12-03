# -*- coding: utf-8 -*-
"""08 待发布：把成片、封面、标题、简介、话题和 AI 声明放进各平台的发布页，停在发布前，由用户自己点发布。

  python fill.py <项目> [--platforms douyin,xiaohongshu] [--account default] [--ai auto|yes|no] [--wait-login 180] [--open]
  python fill.py --login douyin [--account default] [--wait-login 300]      # 第一次用：打开专用窗口让用户扫码登录

- 抖音、B站、视频号：自动填（scripts/ 里有这个平台的模块才自动，没有就手动交接）。用专用浏览器窗口，用户自己扫码登录。
- 小红书：手动交接。打开发布页，文案写进 08-publish/work/<平台>_文案.md，再打开素材所在的文件夹，由用户自己填。
- X：用用户自己的浏览器（已经登录的那个）交接。文字当先，正文写在 06-cover/meta.json 的 per_platform.x.text；
  打开的发帖框里已经带好正文，正文也复制到剪贴板，资源管理器里选中成片，用户拖进去、检查、自己点发帖。
不点发布，不存草稿，不定时。遇到验证码、短信、实名验证就停，交给用户。
不抢前台：手动交接默认只写文案，用户说现在就发，才加 --open 打开发布页和文件夹；自动填只在专用窗口里做，不把窗口切到前面。
退出码：0 全部填好或交接好；3 要用户登录或验证；1 有错误。
"""
import argparse, datetime, importlib, json, os, re, subprocess, sys, urllib.parse, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PLAT = {
    'douyin': {'name': '抖音', 'title_max': 30, 'ai': '自主声明 → 内容由AI生成', 'mod': 'douyin',
               'page': 'https://creator.douyin.com/creator-micro/content/upload'},
    'xiaohongshu': {'name': '小红书', 'title_max': 20, 'ai': '添加内容类型声明 → 笔记含AI合成内容', 'mod': None,
                    'page': 'https://creator.xiaohongshu.com/publish/publish'},
    'bilibili': {'name': 'B站', 'title_max': 80, 'ai': '创作声明 → 含AI生成内容', 'mod': 'bilibili',
                 'page': 'https://member.bilibili.com/platform/upload/video/frame'},
    'channels': {'name': '视频号', 'title_max': 16, 'ai': '声明 → 含AI生成内容（短标题最多 16 字）', 'mod': 'channels',
                 'page': 'https://channels.weixin.qq.com/platform/post/create'},
    'x': {'name': 'X', 'title_max': None, 'ai': None, 'mod': None,
          'page': 'https://x.com/compose/post'},
}
ALIAS = {'dy': 'douyin', 'xhs': 'xiaohongshu', 'bili': 'bilibili', 'wechat_channels': 'channels', 'shipinhao': 'channels',
         'twitter': 'x'}
X_MAX, X_LONG_MAX, X_VIDEO_MAX, X_URL_MAX = 280, 25000, 140, 1900
CHANNELS_SYM = set('《》“”：+？%℃ ')
CHANNELS_MIN, CHANNELS_MAX = 6, 16


def auto(plat):
    """这个平台有自动填的模块就自动填，没有就手动交接"""
    m = PLAT[plat].get('mod')
    return bool(m) and os.path.exists(os.path.join(HERE, m + '.py'))


def x_len(s):
    """X 的计数：网址算 23；常用拉丁字母和标点算 1，中日韩文字和表情算 2（twitter-text 第 3 版的规则）"""
    s = re.sub(r'https?://\S+', 'x' * 23, s)
    return sum(1 if (c <= 4351 or 8192 <= c <= 8205 or 8208 <= c <= 8223 or 8242 <= c <= 8247) else 2 for c in map(ord, s))


def x_open_url(job):
    """返回 (打开的 URL, 是否回退到 compose/post)。长帖或编码后 URL 超 1900 字符时回退靠剪贴板粘贴"""
    intent = 'https://x.com/intent/post?text=' + urllib.parse.quote(job.get('desc') or '')
    if job.get('long') or len(intent) > X_URL_MAX:
        return PLAT['x']['page'], True
    return intent, False


def _is_channels_char(c):
    return ('\u4e00' <= c <= '\u9fff' or '\u3400' <= c <= '\u4dbf'
            or ('A' <= c <= 'Z') or ('a' <= c <= 'z') or ('0' <= c <= '9')
            or c in CHANNELS_SYM)


def channels_title_weight(s):
    """视频号短标题加权字数：中文/全角允许符号=1，英文/数字/空格/半角允许符号=0.5"""
    return sum(0.5 if ord(c) < 128 else 1.0 for c in s)


def check_channels_short_title(s):
    """按视频号短标题真实规则校验，返回错误说明列表；空列表表示合规"""
    s = (s or '').strip()
    if not s:
        return ['视频号短标题为空（须 6–16 加权字数）']
    errs = []
    bad = list(dict.fromkeys(c for c in s if not _is_channels_char(c)))
    if bad:
        errs.append('视频号短标题含不支持的符号「%s」（仅允许中英文、数字、空格及 《》“”：+？%%℃）' % ''.join(bad))
    w = channels_title_weight(s)
    if w < CHANNELS_MIN or w > CHANNELS_MAX:
        errs.append('视频号短标题加权 %g 字，须在 %d–%d 字之间（中文=1，英文/数字/空格=0.5）' % (w, CHANNELS_MIN, CHANNELS_MAX))
    return errs


def rj(p):
    try:
        with open(p, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def rel(proj, p):
    return os.path.relpath(p, proj).replace('\\', '/') if p else None


def gate(proj):
    """07 发布前那次检查要做过、没有没改完的 block，且 03 不能还是临时占位配音"""
    w = rj(os.path.join(proj, '03-voice', 'words.json')) or {}
    if isinstance(w.get('x_tts'), dict) and w['x_tts'].get('temp'):
        sys.exit('03-voice 还是临时占位配音（x_tts.temp=true），不能发布（铁规矩 9）：先回 03 换正式配音并重出成片')
    iss = rj(os.path.join(proj, '07-compliance', 'issues.json'))
    if not isinstance(iss, dict) or iss.get('stage') != 'final':
        sys.exit('先跑 07 发布前那次检查（issues.json 的 stage 要是 final）')
    blocks = [it for it in iss.get('items') or [] if isinstance(it, dict) and it.get('level') == 'block']
    if blocks:
        sys.exit('07 还有 %d 处会发不出去的问题没改完，先按 back_to 改掉' % len(blocks))
    return iss


def ai_needed(proj, iss, mode):
    if mode in ('yes', 'no'):
        return mode == 'yes', '这次指定的'
    if 'x_ai_declare' in iss:
        return bool(iss['x_ai_declare']), '07 判断的（x_ai_declare）'
    why = []
    w = rj(os.path.join(proj, '03-voice', 'words.json')) or {}
    if w.get('x_tts'):
        why.append('配音是 AI 合成的（包括用本人声音做的音色）')
    for it in (rj(os.path.join(proj, '04-assets', 'sources.json')) or {}).get('items') or []:
        if isinstance(it, dict) and not it.get('x_unused') and it.get('src_url') == 'generated':
            why.append('素材 %s 是 AI 生成的' % it.get('id'))
    return bool(why), '；'.join(why) or '没发现 AI 生成的内容'


def _cover_orient(c):
    low = os.path.basename(c).lower()
    if re.search(r'(^|[_-])(9x16|3x4|vertical|portrait)([_.-]|$)', low):
        return 'portrait'
    if re.search(r'(^|[_-])(16x9|4x3|landscape|horiz)([_.-]|$)', low):
        return 'landscape'
    return None


def _cover_stem(c):
    base = os.path.splitext(os.path.basename(c))[0]
    return re.sub(r'[_-](9x16|3x4|16x9|4x3|vertical|portrait|landscape|horiz)$', '', base, flags=re.I)


def pick_covers(proj, meta, vertical):
    ab = lambda c: os.path.normpath(os.path.join(proj, c)) if isinstance(c, str) and c and os.path.exists(os.path.join(proj, c)) else None
    chosen = meta.get('chosen') if isinstance(meta.get('chosen'), dict) else {}
    cmap = chosen.get('covers') if isinstance(chosen.get('covers'), dict) else {}
    if cmap:
        port = ab(cmap.get('9:16') or cmap.get('3:4') or cmap.get('portrait'))
        land = ab(cmap.get('16:9') or cmap.get('4:3') or cmap.get('landscape'))
        return port, land
    all_covers = [c for c in (meta.get('covers') or []) if isinstance(c, str) and c]
    cc = chosen.get('cover') if isinstance(chosen.get('cover'), str) else None
    if cc:
        stem = _cover_stem(cc)
        pool = [cc] + [c for c in all_covers if c != cc and _cover_stem(c) == stem]
    else:
        pool = all_covers
    port = next((c for c in pool if _cover_orient(c) == 'portrait'), None)
    land = next((c for c in pool if _cover_orient(c) == 'landscape'), None)
    untyped = [c for c in pool if _cover_orient(c) is None]
    if untyped:
        if vertical and not port:
            port = untyped[0]
        elif not vertical and not land:
            land = untyped[0]
        elif not port:
            port = untyped[0]
        elif not land:
            land = untyped[0]
    return ab(port), ab(land)


def job_for(proj, plat, pj):
    meta = rj(os.path.join(proj, '06-cover', 'meta.json')) or {}
    vertical = (pj.get('format') or {}).get('aspect') == '9:16'
    video = next((os.path.join(proj, '05-edit', f) for f in (['film_9x16.mp4'] if vertical else []) + ['film.mp4']
                  if os.path.exists(os.path.join(proj, '05-edit', f))), None)
    if not video:
        sys.exit('缺成片 05-edit/film.mp4')
    titles, chosen = meta.get('titles') or [], meta.get('chosen') or {}
    ti = chosen.get('title', 0) if isinstance(chosen, dict) else 0
    if isinstance(ti, int):
        if titles and not (0 <= ti < len(titles)):
            sys.exit('06-cover/meta.json 的 chosen.title 下标 %d 越界（共 %d 个标题）' % (ti, len(titles)))
        title = titles[ti] if titles else ''
    elif isinstance(ti, str):
        title = ti
    else:
        title = titles[0] if titles else ''
    pp = (meta.get('per_platform') or {}).get(plat) or {}
    title, desc, tags = pp.get('title') or title, pp.get('desc') or meta.get('desc') or '', pp.get('tags') or meta.get('tags') or []
    if plat == 'channels' and not title and pp.get('short_title'):
        title = pp['short_title']
    all_credits = [c.strip() for c in dict.fromkeys(
        x.get('x_credit') for x in (rj(os.path.join(proj, '04-assets', 'sources.json')) or {}).get('items', [])
        if isinstance(x, dict) and not x.get('x_unused')
    ) if isinstance(c, str) and c.strip()]
    if plat == 'x':                      # 文字当先：正文就是帖子，不另拼标题和话题
        desc = (pp.get('text') or '').strip()
        if not desc:
            sys.exit('X 文字当先：先写推文正文，放进 06-cover/meta.json 的 per_platform.x.text（写法见 references/x-text.md），'
                     '给用户确认过再跑')
        title, tags = desc.splitlines()[0][:40], []
        credits = [c for c in all_credits if c not in desc]
        desc_credits = []
    else:
        for c in all_credits:
            if c not in desc:                # 要署名的素材（CC BY 配乐等），署名加到简介末尾
                desc = (desc.rstrip() + '\n\n' if desc.strip() else '') + c
        credits = []
        desc_credits = list(all_credits)
    if not title:
        sys.exit('06-cover/meta.json 里没有标题')
    port, land = pick_covers(proj, meta, vertical)
    job = {'video': os.path.normpath(video), 'title': title.strip(), 'desc': desc.strip(), 'tags': [str(t).lstrip('#') for t in tags],
           'cover_portrait': port, 'cover_landscape': land, 'credits': credits, 'desc_credits': desc_credits}
    for k, v in pp.items():               # per_platform 里的其他键（B站的分区、视频号 short_title、X 的 long 等）原样交给平台模块
        job.setdefault(k, v)
    return job


def open_path(p):
    if os.name == 'nt':
        os.startfile(p)
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', p])
    else:
        subprocess.Popen(['xdg-open', p])


def reveal(f):
    """在文件管理器里选中这个文件，方便拖进发布页"""
    try:
        if os.name == 'nt':
            subprocess.Popen(['explorer', '/select,' + os.path.normpath(f)])
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', '-R', f])
        else:
            open_path(os.path.dirname(f))
    except OSError:
        open_path(os.path.dirname(f))


def copy_text(path):
    """把文本文件的内容放进剪贴板；做不到就算了，文件还在"""
    try:
        if os.name == 'nt':
            subprocess.run(['powershell', '-NoProfile', '-Command',
                            'Set-Clipboard -Value ([IO.File]::ReadAllText($env:STUDIOC_CLIP, [Text.Encoding]::UTF8))'],
                           env=dict(os.environ, STUDIOC_CLIP=path), timeout=20, check=True, capture_output=True)
        elif sys.platform == 'darwin':
            subprocess.run(['pbcopy'], input=open(path, 'rb').read(), timeout=20, check=True)
        else:
            subprocess.run(['xclip', '-selection', 'clipboard'], input=open(path, 'rb').read(), timeout=20, check=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def handoff(proj, plat, job, ai, why, open_):
    info, work = PLAT[plat], os.path.join(proj, '08-publish', 'work')
    os.makedirs(work, exist_ok=True)
    md = os.path.join(work, '%s_文案.md' % plat)
    body = (['## 正文（文字当先，视频附在帖子里）', job['desc']] if plat == 'x' else
            ['## 标题', job['title'], '', '## 简介', job['desc'] or '（无）', '', '## 话题', ' '.join('#' + t for t in job['tags']) or '（无）'])
    files = ['- 视频：%s' % job['video']]
    if plat != 'x':                       # X 的视频不能自己选封面
        files += ['- 竖封面：%s' % job['cover_portrait']] * bool(job['cover_portrait']) + ['- 横封面：%s' % job['cover_landscape']] * bool(job['cover_landscape'])
    if info['ai'] is None:
        decl = '%s 的发布页没有 AI 声明选项。用了 AI 配音或 AI 画面、想说明的，写进正文。' % info['name']
    else:
        decl = ('要勾：%s（%s）' % (info['ai'], why)) if ai else '不用勾 AI 声明（%s）' % why
    credit = ['', '## 署名（正文放不下，发出后在帖子下面回复一条）'] + job['credits'] if job.get('credits') else []
    lines = ['# %s 发布：自己填，填完自己点发布' % info['name'], '', '发布页：%s' % info['page'], ''] + body + \
            ['', '## 文件'] + files + ['', '## 声明', decl] + credit
    with open(md, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    todo = ['打开发布页自己填，文案在 %s' % rel(proj, md)]
    if plat == 'x':
        txt = os.path.join(work, 'x_正文.txt')
        with open(txt, 'w', encoding='utf-8') as fh:
            fh.write(job['desc'])
        _, fallback = x_open_url(job)
        todo = [('在你自己的浏览器里检查发帖框里的正文（%s 里也有一份）' if open_ else
                 ('正文在 %s。要发的时候加 --open，会打开发帖框并把完整正文复制到剪贴板（直接粘贴即可）' if fallback else
                  '正文在 %s。要发的时候加 --open，会在你自己的浏览器里打开带好正文的发帖框')) % rel(proj, txt),
                '把成片拖进发帖框，等视频处理完']
    if open_:
        page = info['page']
        if plat == 'x':                   # X 的发帖链接能直接带上正文；长帖或编码后超 1900 字符则回退 compose/post + 剪贴板粘贴
            page, fallback = x_open_url(job)
            copied = copy_text(txt)
            if fallback:
                todo[0] = (('长帖正文已复制到剪贴板，请在已打开的 X 发帖框里直接粘贴（%s 里也有完整正文）' if copied else
                            '正文过长未通过链接带入，请从 %s 复制完整正文粘贴进 X 发帖框') % rel(proj, txt))
            elif copied:
                todo[0] += '，正文也复制到了剪贴板'
        webbrowser.open(page)
        reveal(job['video'])
    todo += (['勾上 AI 声明：%s' % info['ai']] if ai and info['ai'] else []) + \
            ['发出后在帖子下面回复署名（文案里有）'] * bool(job.get('credits'))
    return 'ready', todo, md


def write(proj, plat, job, status, todo, ai, why, page=None, shot=None, md=None, error=None):
    out = {'spec': 'studio/1', 'platform': plat, 'video': rel(proj, job['video']),
           'cover': rel(proj, job['cover_portrait'] or job['cover_landscape']), 'title': job['title'], 'desc': job['desc'],
           'tags': job['tags'], 'status': status, 'url': None, 'x_page': page, 'x_todo': todo, 'x_ai': ai, 'x_ai_why': why,
           'x_shot': rel(proj, shot), 'x_handoff': rel(proj, md), 'x_at': datetime.datetime.now().isoformat(timespec='seconds')}
    if error:
        out['x_error'] = error
    with open(os.path.join(proj, '08-publish', '%s.json' % plat), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


def connect(pw, account, plat=None):
    import browser
    port, d, new = browser.ensure(account)
    url = 'http://127.0.0.1:%d' % port
    try:
        b = pw.chromium.connect_over_cdp(url, is_local=True)   # 浏览器在本机：传视频直接给文件路径，不经内存转一遍
    except TypeError:
        b = pw.chromium.connect_over_cdp(url)                  # Playwright 1.58 以前没有 is_local
    ctx = b.contexts[0] if b.contexts else b.new_context()
    return ctx, d


def login(plat, account, seconds):
    if plat not in PLAT:
        sys.exit('不认识的平台：%s（可用：%s）' % (plat, '、'.join(PLAT)))
    if not auto(plat):
        sys.exit('%s 用手动交接，不用在专用窗口登录' % PLAT[plat]['name'])
    from playwright.sync_api import sync_playwright
    mod = importlib.import_module(PLAT[plat]['mod'])
    with sync_playwright() as pw:
        ctx, d = connect(pw, account, plat)
        page = next((p for p in ctx.pages if mod.HOST in p.url), None)   # 已经开着的就接着用，不换新二维码
        if page is None:
            page = ctx.new_page()
            page.goto(mod.UPLOAD, wait_until='domcontentloaded', timeout=90000)
            page.wait_for_timeout(2500)
        ok = mod.wait_login(page, seconds, print)
    print('%s已登录（登录状态在 %s）' % (PLAT[plat]['name'], d) if ok else '还没登录：在窗口里登录，登好了再跑一次')
    return 0 if ok else 3


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('proj', nargs='?'); ap.add_argument('--platforms'); ap.add_argument('--account', default='default')
    ap.add_argument('--ai', choices=['auto', 'yes', 'no'], default='auto'); ap.add_argument('--wait-login', type=int, default=180)
    ap.add_argument('--open', action='store_true', help='手动交接时打开发布页和文件夹（会弹到前台）')
    ap.add_argument('--no-open', action='store_true', help='旧参数，现在默认就不打开'); ap.add_argument('--login')
    a = ap.parse_args()
    if a.login:
        return login(ALIAS.get(a.login, a.login), a.account, a.wait_login)
    if not a.proj:
        ap.error('要写项目文件夹')
    proj = os.path.abspath(a.proj)
    pj = rj(os.path.join(proj, 'project.json')) or {}
    rec = (pj.get('recipe') or {}).get('08-publish')
    if a.platforms:
        want = [x for x in a.platforms.split(',') if x.strip()]
    elif isinstance(pj.get('platforms'), list) and pj['platforms']:
        want = pj['platforms']
    elif isinstance(rec, list) and rec and all(ALIAS.get(str(x).strip(), str(x).strip()) in PLAT for x in rec):
        want = rec
    elif isinstance(rec, dict) and isinstance(rec.get('platforms'), list) and rec['platforms']:
        want = rec['platforms']
    else:
        sys.exit('没指定要发哪些平台：请加 --platforms douyin,bilibili，或先用 studioc.py format <项目> --platforms … 写进 project.json')
    plats = [ALIAS.get(p.strip(), p.strip()) for p in want]
    bad = [p for p in plats if p not in PLAT]
    if bad:
        sys.exit('不认识的平台：%s（可用：%s）' % ('、'.join(bad), '、'.join(PLAT)))
    iss = gate(proj)
    ai, why = ai_needed(proj, iss, a.ai)
    jobs = {p: job_for(proj, p, pj) for p in plats}
    long_ = []
    for p, j in jobs.items():
        if p == 'channels':
            st_val = (j.get('short_title') or j['title'] or '').strip()
            long_.extend(check_channels_short_title(st_val))
        elif PLAT[p]['title_max'] and len(j['title']) > PLAT[p]['title_max']:
            long_.append('%s 的标题 %d 字，超过上限 %d 字' % (PLAT[p]['name'], len(j['title']), PLAT[p]['title_max']))
    if 'x' in jobs:
        j = jobs['x']
        n, cap = x_len(j['desc']), X_LONG_MAX if j.get('long') else X_MAX
        if n > cap:
            long_.append('X 的正文按 X 的算法 %d 字，超过 %d（中文一个字算 2；是 Premium 就在 per_platform.x 写 "long": true）' % (n, cap))
        dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', j['video']],
                                   capture_output=True, text=True).stdout.strip() or 0)
        if dur > X_VIDEO_MAX and not j.get('long'):
            long_.append('X 普通账号的视频最长 %d 秒，这条 %.0f 秒（是 Premium 就写 "long": true）' % (X_VIDEO_MAX, dur))
    if long_:
        sys.exit('；'.join(long_) + '。退回 06 在 per_platform 里改，这里不自己截断')
    os.makedirs(os.path.join(proj, '08-publish', 'work'), exist_ok=True)
    code = 0
    for p in plats:
        job, info = dict(jobs[p], ai=ai), PLAT[p]
        if not auto(p):
            st, todo, md = handoff(proj, p, job, ai, why, a.open and not a.no_open)
            write(proj, p, job, st, todo, ai, why, page=info['page'], md=md)
            print('%s：手动交接，文案在 08-publish/work/%s_文案.md。%s' % (info['name'], p, '；'.join(todo[1:]) if p == 'x' else ''))
            continue
        from playwright.sync_api import sync_playwright
        mod = importlib.import_module(info['mod'])
        err_msg = None
        with sync_playwright() as pw:
            ctx, _ = connect(pw, a.account, p)
            page = next((pg for pg in ctx.pages if mod.HOST in pg.url), None) or ctx.new_page()   # 接着用开着的标签页
            try:
                st, todo = mod.fill(page, job, a.wait_login, lambda m: print('%s：%s' % (info['name'], m)))
            except Exception as e:
                err_msg = str(e).splitlines()[0][:200] or type(e).__name__
                st, todo = 'error', ['自动填到一半出错（%s）：页面留着，剩下的自己填' % err_msg[:80]]
            todo += ['素材要署名，正文里放不下：发出后在帖子下面回复一条：%s' % c.replace('\n', ' ') for c in job.get('credits') or []]
            shot = os.path.join(proj, '08-publish', 'work', '%s.png' % p) if st in ('filled', 'error') else None
            try:
                if shot:
                    page.screenshot(path=shot, full_page=True, timeout=15000)   # 标签页在后台时可能截不了，截不了就算了
            except Exception:
                shot = None
            try:
                url = page.url
            except Exception:
                url = info['page']
        if st in ('need_login', 'need_verify'):
            print('%s：%s' % (info['name'], todo[0]))
            code = max(code, 3)
            continue
        if st == 'error':
            err_msg = err_msg or (todo[0] if todo else '自动填写失败')
            write(proj, p, job, 'error', todo, ai, why, page=url, shot=shot, error=err_msg)
            print('%s：自动填写失败（%s）。已记录为 status=error，处理后请重跑或人工补全' % (info['name'], err_msg))
            code = max(code, 1)
            continue
        write(proj, p, job, 'filled', todo, ai, why, page=url, shot=shot)
        print('%s：填好了，停在发布前，没点发布。%s' % (info['name'], '还要你补：' + '；'.join(todo) if todo else '每项都核对过'))
    print('AI 声明：%s（%s）' % ('要勾' if ai else '不用勾', why))
    if code == 0:
        print('发完告诉 Studio C，把 08-publish/<平台>.json 改成 published、填上链接。专用浏览器窗口用完可以关掉。')
    else:
        print('有平台未完成，按上面提示处理后重跑。专用浏览器窗口用完可以关掉。')
    return code


if __name__ == '__main__':
    sys.exit(main())
