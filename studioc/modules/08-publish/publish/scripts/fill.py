# -*- coding: utf-8 -*-
"""08 待发布：把成片、封面、标题、简介、话题和 AI 声明放进各平台的发布页，停在发布前，由用户自己点发布。

  python fill.py <项目> [--platforms douyin,xiaohongshu] [--account default] [--ai auto|yes|no] [--wait-login 180] [--open]
  python fill.py --login douyin,channels,bilibili,wechat_mp,x [--account default]

使用独立、持久的浏览器配置。已预填、已发布的平台默认跳过。
小红书只出文案，公众号在专用窗口交接。所有预填停在提交之前。
退出码 0 表示已填好或交接，3 表示需本人登录或验证，1 表示失败。
"""
import argparse, datetime, importlib, json, os, re, subprocess, sys, time
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DEFAULT_PLATFORMS = ('douyin', 'channels', 'bilibili', 'wechat_mp', 'x')
PLAT = {
    'douyin': {'name': '抖音', 'title_max': 30, 'ai': '自主声明 → 内容由AI生成', 'mod': 'douyin',
               'page': 'https://creator.douyin.com/creator-micro/content/upload'},
    'xiaohongshu': {'name': '小红书', 'title_max': 20, 'ai': '添加内容类型声明 → 笔记含AI合成内容', 'mod': None,
                    'page': 'https://creator.xiaohongshu.com/publish/publish'},
    'bilibili': {'name': 'B站', 'title_max': 80, 'ai': '创作声明 → 含AI生成内容', 'mod': 'bilibili',
                 'page': 'https://member.bilibili.com/platform/upload/video/frame'},
    'channels': {'name': '视频号', 'title_max': 16, 'ai': '声明 → 含AI生成内容（短标题最多 16 字）', 'mod': 'channels',
                 'page': 'https://channels.weixin.qq.com/platform/post/create'},
    'wechat_mp': {'name': '微信公众号', 'title_max': None, 'ai': None, 'mod': None,
                  'page': 'https://mp.weixin.qq.com/'},
    'x': {'name': 'X', 'title_max': None, 'ai': None, 'mod': 'x_post',
          'page': 'https://x.com/compose/post'},
}
ALIAS = {'dy': 'douyin', 'xhs': 'xiaohongshu', 'bili': 'bilibili', 'wechat_channels': 'channels', 'shipinhao': 'channels',
         'twitter': 'x', 'mp': 'wechat_mp', 'gongzhonghao': 'wechat_mp'}
X_MAX, X_LONG_MAX, X_VIDEO_MAX = 280, 25000, 140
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


def chosen_covers(proj, meta):
    chosen = meta.get('chosen') if isinstance(meta.get('chosen'), dict) else {}
    cmap = chosen.get('covers') if isinstance(chosen.get('covers'), dict) else {}
    result = {ratio: os.path.normpath(os.path.join(proj, path)) for ratio, path in cmap.items()
              if isinstance(path, str) and path and os.path.isfile(os.path.join(proj, path))}
    main = chosen.get('cover')
    if not result and isinstance(main, str) and main:
        # 老项目只保存主图时，只匹配同一方案的其他尺寸。
        for path in [main, *(meta.get('covers') or [])]:
            if not isinstance(path, str) or _cover_stem(path) != _cover_stem(main):
                continue
            match = re.search(r'[_-](9x16|3x4|4x3|16x9)\.', path.lower())
            if match and os.path.isfile(os.path.join(proj, path)):
                result.setdefault(match[1].replace('x', ':'), os.path.normpath(os.path.join(proj, path)))
    return result


def pick_covers(proj, meta, vertical, plat=None):
    if plat in ('x', 'wechat_mp'):
        return None, None
    def ab(path):
        if path and os.path.isfile(os.path.join(proj, path)):
            return os.path.normpath(os.path.join(proj, path))
    chosen = meta.get('chosen') if isinstance(meta.get('chosen'), dict) else {}
    cmap = chosen_covers(proj, meta)
    if cmap:
        port = cmap.get('3:4') or cmap.get('portrait') or cmap.get('9:16')
        land = cmap.get('4:3') or cmap.get('landscape') or cmap.get('16:9')
        if plat == 'bilibili' and land:
            return None, land
        if plat == 'xiaohongshu' or (plat == 'channels' and vertical):
            return port, None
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
    vertical = (pj.get('format') or {}).get('aspect', '9:16') in ('9:16', '3:4', '4:5', 'portrait')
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
    title = pp.get('title') or title
    desc = pp.get('desc', meta.get('desc')) or ''
    tags = pp.get('tags', meta.get('tags')) or []
    if plat == 'channels' and pp.get('short_title'):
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
    port, land = pick_covers(proj, meta, vertical, plat)
    slots = {'douyin': ('3:4', '4:3'), 'bilibili': ('4:3', '16:9'), 'xiaohongshu': ('3:4',),
             'channels': ('3:4',) if vertical else ('3:4', '4:3')}
    cmap = chosen_covers(proj, meta)
    selected = {k: cmap[k] for k in slots.get(plat, ()) if k in cmap}
    job = {'video': os.path.normpath(video), 'title': title.strip(), 'desc': desc.strip(), 'tags': [str(t).lstrip('#') for t in tags],
           'covers': selected, 'cover_portrait': port, 'cover_landscape': land, 'credits': credits, 'desc_credits': desc_credits}
    for k, v in pp.items():               # per_platform 里的其他键（B站的分区、视频号 short_title、X 的 long 等）原样交给平台模块
        job.setdefault(k, v)
    return job


def handoff(proj, plat, job, ai, why, open_=False, account='default'):
    info = PLAT[plat]
    work = os.path.join(proj, '08-publish', 'work')
    os.makedirs(work, exist_ok=True)
    md = os.path.join(work, '%s_文案.md' % plat)
    body = ['# ' + info['name'], '']
    if plat != 'x':
        body += [job.get('short_title') or job['title'], '']
    if job['desc']:
        body += [job['desc'], '']
    if job['tags']:
        body += [' '.join('#' + t for t in job['tags']), '']
    with open(md, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(body))
    if plat == 'xiaohongshu':
        return 'ready', ['自动上传可能触发风控，建议手动复制笔记发布'], md
    todo = ['在专用窗口核对稿件类型并手动填写，文案在 ' + rel(proj, md)]
    if open_:
        status = login([plat], account, 0)
        if status:
            return 'need_login' if status == 3 else 'error', ['请检查专用窗口中的' + info['name'] + '页面'], md
    if ai and info['ai']:
        todo.append(info['ai'])
    return 'ready', todo, md


def write(proj, plat, job, status, todo, ai, why, page=None, shot=None, md=None, error=None):
    out = {'spec': 'studio/1', 'platform': plat, 'video': rel(proj, job['video']),
           'cover': rel(proj, job['cover_portrait'] or job['cover_landscape']), 'title': job['title'], 'desc': job['desc'],
           'tags': job['tags'], 'status': status, 'url': None, 'x_page': page, 'x_todo': todo, 'x_ai': ai, 'x_ai_why': why,
           'x_shot': rel(proj, shot), 'x_handoff': rel(proj, md), 'x_at': datetime.datetime.now().isoformat(timespec='seconds')}
    for key in ('short_title', 'zone', 'source', 'mark', 'author', 'summary'):
        if job.get(key):
            out[key] = job[key]
    out['x_covers'] = {k: rel(proj, path) for k, path in job.get('covers', {}).items()}
    if error:
        out['x_error'] = error
    engine_dir = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..', 'engine'))
    if os.path.isfile(os.path.join(engine_dir, 'studioc.py')):
        if engine_dir not in sys.path:
            sys.path.insert(0, engine_dir)
        import studioc
        studioc.record_publish(proj, out)
        return
    # 独立安装发布模块时仍可写入单个平台文件。
    path = os.path.join(proj, '08-publish', '%s.json' % plat)
    temp = path + '.%d.tmp' % os.getpid()
    with open(temp, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    os.replace(temp, path)


def connect(pw, account, plat=None):
    import browser
    port, d, new = browser.ensure(account)
    url = 'http://127.0.0.1:%d' % port
    try:
        b = pw.chromium.connect_over_cdp(url, is_local=True)   # 浏览器在本机：传视频直接给文件路径，不经内存转一遍
    except TypeError:
        b = pw.chromium.connect_over_cdp(url)                  # Playwright 1.58 以前没有 is_local
    if not b.contexts:
        raise RuntimeError('专用浏览器配置没有加载，请检查窗口状态')
    ctx = b.contexts[0]
    return ctx, d


def platform_ids(names):
    keys = [str(name).strip().lower() for name in names if str(name).strip()]
    ids = list(dict.fromkeys(ALIAS.get(key, key) for key in keys))
    unknown = [key for key in ids if key not in PLAT]
    if unknown or not ids:
        sys.exit('请指定平台，可用 ' + '、'.join(PLAT))
    return ids


def login_page(ctx, plat):
    target = urlsplit(PLAT[plat]['page'])
    for page in ctx.pages:
        url = urlsplit(page.url)
        if plat == 'bilibili' and url.hostname == 'passport.bilibili.com' and 'login' in url.path:
            return page
        if url.hostname != target.hostname:
            continue
        if (url.path == target.path or 'login' in url.path or plat == 'wechat_mp'
                or (plat == 'x' and url.path in ('/', '/home'))
                or (plat == 'douyin' and '/content/publish' in url.path)):
            return page
    page = ctx.new_page()
    page.goto(PLAT[plat]['page'], wait_until='domcontentloaded', timeout=60000)
    return page


def login_state(plat, page):
    if plat == 'wechat_mp':
        if page.get_by_text(re.compile('^(内容管理|退出登录|发表记录|草稿箱)$')).first.is_visible():
            return 'ok'
    else:
        mod = importlib.import_module(PLAT[plat]['mod'])
        if mod.blocked(page):
            return 'verify'
        if mod.logged_in(page):
            return 'ok'
    if ('login' in urlsplit(page.url).path or
            page.get_by_text(re.compile('扫码登录|扫描二维码|手机登录|登录公众号|登录后|使用手机继续|电子邮箱或用户名|Sign in|Log in')).first.is_visible()):
        return 'login'
    return 'unknown'


def login(platforms, account, seconds):
    from playwright.sync_api import sync_playwright
    code = 0
    with sync_playwright() as pw:
        pages = {}
        for plat in platforms:
            if plat == 'xiaohongshu':
                print('小红书仅准备文案，自动上传可能触发风控，建议手动发布')
                continue
            try:
                if not pages:
                    ctx, _ = connect(pw, account)
                pages[plat] = login_page(ctx, plat)
            except Exception as exc:
                print('%s 页面打开失败（%s）' % (PLAT[plat]['name'], type(exc).__name__))
                code = 1
        # 所有平台同时打开，共享一次等待时间。未加载完成的页面不报成登录失效。
        start = time.monotonic()
        shown = {}
        while pages:
            elapsed = time.monotonic() - start
            for plat, page in list(pages.items()):
                try:
                    state = login_state(plat, page) if not page.is_closed() else 'closed'
                except Exception:
                    state = 'unknown'
                if state == 'unknown' and elapsed < 8:
                    continue
                if state != shown.get(plat):
                    message = {'ok': '已登录', 'verify': '请在专用窗口完成验证', 'login': '请在专用窗口登录',
                               'unknown': '暂时无法确认，请检查页面加载情况', 'closed': '页面已关闭'}
                    print(PLAT[plat]['name'] + ' ' + message[state], flush=True)
                    shown[plat] = state
                if state == 'ok' or state in ('closed', 'unknown') or elapsed >= seconds:
                    if state != 'ok':
                        code = max(code, 3 if state in ('login', 'verify') else 1)
                    del pages[plat]
            if pages:
                time.sleep(1)
    return code


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('proj', nargs='?'); ap.add_argument('--platforms'); ap.add_argument('--account', default='default')
    ap.add_argument('--ai', choices=['auto', 'yes', 'no'], default='auto'); ap.add_argument('--wait-login', type=int, default=180)
    ap.add_argument('--refill', action='store_true', help='明确指定平台并重新预填已填稿件')
    ap.add_argument('--open', action='store_true', help='在专用窗口打开手动交接页')
    ap.add_argument('--no-open', action='store_true', help='手动交接只写文案'); ap.add_argument('--login')
    a = ap.parse_args()
    if a.login:
        return login(platform_ids(a.login.split(',')), a.account, a.wait_login)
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
        want = DEFAULT_PLATFORMS
    if a.refill and not a.platforms:
        ap.error('--refill 需指定 --platforms')
    plats = []
    for p in platform_ids(want):
        previous = rj(os.path.join(proj, '08-publish', p + '.json')) or {}
        status = previous.get('status')
        if status == 'published' or (status == 'filled' and not a.refill):
            print(PLAT[p]['name'] + (' 已发布，跳过' if status == 'published' else ' 已预填，跳过'))
        else:
            plats.append(p)
    if not plats:
        return 0
    iss = gate(proj)
    ai, why = ai_needed(proj, iss, a.ai)
    jobs = {p: job_for(proj, p, pj) for p in plats}
    long_ = []
    for p, j in jobs.items():
        if p == 'bilibili' and (len(j['desc']) > 2000 or len(j['tags']) > 10):
            long_.append('B站简介限 2000 字，标签最多 10 个')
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
            st, todo, md = handoff(proj, p, job, ai, why, not a.no_open and (a.open or p == 'wechat_mp'), a.account)
            write(proj, p, job, st, todo, ai, why, page=info['page'], md=md)
            print('%s %s' % (info['name'], '；'.join(todo)))
            if st != 'ready':
                code = max(code, 3 if st == 'need_login' else 1)
            continue
        from playwright.sync_api import sync_playwright
        mod = importlib.import_module(info['mod'])
        err_msg = None
        with sync_playwright() as pw:
            ctx, _ = connect(pw, a.account, p)
            page = ctx.new_page()  # 独立标签，避免覆盖别的未提交稿件
            try:
                st, todo = mod.fill(page, job, a.wait_login, lambda m: print('%s：%s' % (info['name'], m)))
            except Exception as e:
                err_msg = re.sub(r'https?://\S+', '[页面]', str(e).splitlines()[0][:200]) if str(e) else type(e).__name__
                st, todo = 'error', ['自动填到一半出错（%s）：页面留着，剩下的自己填' % err_msg[:80]]
            todo += ['素材要署名，正文里放不下：发出后在帖子下面回复一条：%s' % c.replace('\n', ' ') for c in job.get('credits') or []]
            shot = os.path.join(proj, '08-publish', 'work', '%s.png' % p) if st in ('filled', 'error') else None
            try:
                if shot:
                    page.screenshot(path=shot, full_page=True, timeout=15000)   # 标签页在后台时可能截不了，截不了就算了
            except Exception:
                shot = None
            url = info['page']
        if st in ('need_login', 'need_verify'):
            write(proj, p, job, st, todo, ai, why, page=url)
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
        print('发完告诉 Studio C，把 08-publish/<平台>.json 改成 published、填上链接。提交前请保留投稿页。')
    else:
        print('有平台未完成，按上面提示处理后重跑。提交前请保留投稿页。')
    return code


if __name__ == '__main__':
    sys.exit(main())
