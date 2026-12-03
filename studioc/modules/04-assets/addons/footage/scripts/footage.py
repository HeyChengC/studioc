# -*- coding: utf-8 -*-
"""实拍素材：搜 → 无下载预览定入点 → 下一小段 → 看联系表 → 找镜头切点 → 抽帧 → 查原声剪口。每一步看过再往下走。

  python footage.py search "<关键词>" [--site bili|yt] [-n 8]
  python footage.py preview <B站网址或BV号> --project <项目> --name <名字> [--max-frames 48] [--cols N]
  python footage.py get <链接> --project <项目> [--from 秒 --to 秒] [--audio] [--name 名字] [--for l03,l04] [--height 1080] [--cookies FILE] [--cookies-from-browser BROWSER] [--proxy URL]
  python footage.py sheet <视频> [--from 0 --to 60] [--step 2] [--cols N]
  python footage.py scenes <视频> [--from 0 --to 60] [--th 0.3]
  python footage.py extract <视频> <起秒> <时长> <输出文件夹> [--fps 原片]
  python footage.py wave <音频或视频> <起秒> <止秒>

preview 直接拉 B站公开 videoshot 雪碧图（仅百 KB，不下载全片）拼成带时间码的预览图；get 默认 1080p 且优先 H.264（avc），只下要用的那一段到 04-assets/video/（--audio 时 04-assets/audio/），并登记进 04-assets/sources.json。
默认搜 B站（国内直连不走代理）；--site yt 搜 YouTube，要能访问外网。依赖：yt-dlp、ffmpeg、ffprobe（preview 与无 Fontconfig 联系表推荐安装 Pillow）。
"""
import argparse, datetime, http.cookiejar, io, json, math, os, re, subprocess, sys, tempfile, time, urllib.parse, urllib.request

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'


def ytdlp():
    try:
        subprocess.run([sys.executable, '-m', 'yt_dlp', '--version'], capture_output=True, check=True)
        return [sys.executable, '-m', 'yt_dlp']
    except Exception:
        return ['yt-dlp']


def ffdur(f):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f]))


def hms(s):
    s = float(s)
    return '%02d:%02d:%06.3f' % (s // 3600, s % 3600 // 60, s % 60)


def fmt_tc(sec):
    s = max(0.0, float(sec))
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    rem = s % 60
    if h > 0:
        return '%d:%02d:%02d' % (h, m, int(rem))
    return '%02d:%02d' % (m, int(rem))


def safe(s):
    return re.sub(r'[\\/:*?"<>|\s]+', '_', s).strip('_')[:40] or 'clip'


def bili_opener(referer='https://www.bilibili.com/'):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [('User-Agent', UA), ('Accept-Language', 'zh-CN,zh;q=0.9'), ('Referer', referer)]
    return op


def adaptive_cols(n):
    if n <= 1:
        return 1
    if n <= 4:
        return n
    if n <= 6:
        return 3
    if n <= 12:
        return 4
    if n <= 25:
        return 5
    if n <= 36:
        return 6
    return 8


def _find_ttf():
    candidates = [
        r'C:\Windows\Fonts\consola.ttf',
        r'C:\Windows\Fonts\arial.ttf',
        r'C:\Windows\Fonts\segoeui.ttf',
        r'C:\Windows\Fonts\msyh.ttc',
        '/System/Library/Fonts/Helvetica.ttc',
        '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    ]
    return next((p for p in candidates if os.path.exists(p)), None)


def _load_pil_font(size=18):
    from PIL import ImageFont
    ttf = _find_ttf()
    if ttf:
        try:
            return ImageFont.truetype(ttf, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def build_contact_sheet(frames_with_ts, out_path, cols=None, tile_w=320):
    """用 Pillow 拼联系表并画绝对时间码（无 Windows Fontconfig 刷屏、自适应列数）。"""
    from PIL import Image, ImageDraw
    n = len(frames_with_ts)
    if not n:
        sys.exit('没有可用帧，生成不了联系表')
    c = max(1, min(n, cols or adaptive_cols(n)))
    rows = (n + c - 1) // c
    w0, h0 = frames_with_ts[0][0].size
    tile_h = max(2, int(round(h0 * tile_w / max(1, w0))) // 2 * 2)
    sheet = Image.new('RGB', (c * tile_w, rows * tile_h), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    font = _load_pil_font(max(14, int(tile_w * 0.056)))
    for i, (im, ts) in enumerate(frames_with_ts):
        r, col_i = divmod(i, c)
        x0, y0 = col_i * tile_w, r * tile_h
        tile = im.resize((tile_w, tile_h), Image.Resampling.LANCZOS) if im.size != (tile_w, tile_h) else im
        sheet.paste(tile, (x0, y0))
        label = fmt_tc(ts)
        bb = draw.textbbox((0, 0), label, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        draw.rectangle([x0 + 4, y0 + 4, x0 + 12 + tw, y0 + 10 + th], fill=(0, 0, 0))
        draw.text((x0 + 8, y0 + 6), label, fill=(255, 232, 64), font=font)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    sheet.save(out_path, quality=90)
    return c, rows, (c * tile_w, rows * tile_h)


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
        try:
            with open(p, encoding='utf-8-sig') as f:
                S = json.load(f)
        except (OSError, ValueError):
            S = {'spec': 'studio/1', 'items': []}
        if not isinstance(S, dict):
            S = {'spec': 'studio/1', 'items': []}
        S.setdefault('spec', 'studio/1')
        S['items'] = [x for x in S.setdefault('items', []) if isinstance(x, dict) and x.get('id') != item['id']] + [item]
        tmp = '%s.%d.%x.tmp' % (p, os.getpid(), int(time.time() * 1e6))
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(S, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    finally:
        try:
            os.remove(lk)
        except OSError:
            pass


def bili_search(query, n):
    """B站搜索走它网页用的公开接口（不走代理，与 cn-sourcing 一致）：先访问首页拿 cookie，再调搜索。"""
    op = bili_opener('https://search.bilibili.com/')
    op.open('https://www.bilibili.com/', timeout=15).read()
    url = 'https://api.bilibili.com/x/web-interface/search/type?search_type=video&page=1&keyword=' + urllib.parse.quote(query)
    d = json.loads(op.open(url, timeout=15).read().decode('utf-8'))
    if d.get('code') != 0:
        sys.exit('B站搜索没成：%s' % d.get('message'))
    for x in (d.get('data') or {}).get('result', [])[:n]:
        if x.get('bvid'):
            print('https://www.bilibili.com/video/%s | %s | %s | %s' % (
                x['bvid'], x.get('duration'), x.get('author'), re.sub(r'<[^>]+>', '', x.get('title', ''))))


def cmd_search(a):
    if a.site == 'bili':
        return bili_search(a.query, a.n)
    c = ytdlp() + ['--flat-playlist', '--no-warnings', '--print', '%(webpage_url)s | %(duration_string)s | %(uploader)s | %(title)s',
                   'ytsearch%d:%s' % (a.n, a.query)]
    if a.proxy:
        c += ['--proxy', a.proxy]
    r = subprocess.run(c, capture_output=True, text=True, encoding='utf-8', errors='replace')
    print(r.stdout.strip() or '没搜到：%s' % (r.stderr.strip().splitlines() or ['?'])[-1])
    print('（YouTube 要能访问外网；国内用户优先用 B站和官方网站的素材）')


def _parse_bvid_and_p(src):
    m = re.search(r'(BV[0-9A-Za-z]{10})', str(src or ''))
    if not m:
        sys.exit('preview 目前支持 B站 BV 号或含 BV 号的网址（例如 BV1NQ1izVE1F 或 https://www.bilibili.com/video/BV...）')
    bvid = m.group(1)
    pm = re.search(r'[?&]p=(\d+)', str(src or ''))
    page_idx = int(pm.group(1)) if pm else 1
    return bvid, page_idx


def cmd_preview(a):
    """直接拉取 B站公开 /x/player/videoshot 雪碧图（百 KB，免下全片）拼成带时间码的预览图。"""
    try:
        from PIL import Image
    except ImportError:
        sys.exit('preview 需要 Pillow（pip install pillow）')
    bvid, page_idx = _parse_bvid_and_p(a.url)
    op = bili_opener('https://www.bilibili.com/video/%s/' % bvid)
    vresp = json.loads(op.open('https://api.bilibili.com/x/web-interface/view?bvid=' + bvid, timeout=15).read().decode('utf-8'))
    if vresp.get('code') != 0:
        sys.exit('获取 B站视频信息失败：%s' % vresp.get('message'))
    vd = vresp.get('data') or {}
    title = vd.get('title', bvid)
    author = (vd.get('owner') or {}).get('name', '')
    pages = vd.get('pages') or []
    part = pages[page_idx - 1] if 1 <= page_idx <= len(pages) else (pages[0] if pages else {})
    cid = part.get('cid') or vd.get('cid')
    dur = int(part.get('duration') or vd.get('duration') or 0)

    shot_url = 'https://api.bilibili.com/x/player/videoshot?bvid=%s&index=1%s' % (bvid, ('&cid=%s' % cid) if cid else '')
    sresp = json.loads(op.open(shot_url, timeout=15).read().decode('utf-8'))
    if sresp.get('code') != 0:
        sys.exit('获取 B站 videoshot 预览图失败：%s' % sresp.get('message'))
    sd = sresp.get('data') or {}
    img_urls = sd.get('image') or []
    if not img_urls:
        sys.exit('该视频暂无 B站公开 videoshot 雪碧图（可能过短或刚上传）')

    nx = int(sd.get('img_x_len') or 10)
    ny = int(sd.get('img_y_len') or 10)
    cw = int(sd.get('img_x_size') or 160)
    ch = int(sd.get('img_y_size') or 90)
    raw_idx = sd.get('index') or []
    # B站 index 开头常有一个 [0, 0, ...] 头部占位，去掉重复首 0 以对齐画格
    times = list(raw_idx[1:]) if (len(raw_idx) >= 2 and raw_idx[0] == 0 and raw_idx[1] == 0) else list(raw_idx)

    # 下载雪碧图并切出非黑帧（长片只下所需页数，默认最多取 6 张雪碧图防超大下载）
    total_bytes = 0
    cells = []
    for u in img_urls[:6]:
        full_u = ('https:' + u) if u.startswith('//') else u
        raw = op.open(full_u, timeout=20).read()
        total_bytes += len(raw)
        sp = Image.open(io.BytesIO(raw)).convert('RGB')
        # 按实际图尺寸校正格宽高
        eff_cw = sp.width // nx if sp.width >= nx else cw
        eff_ch = sp.height // ny if sp.height >= ny else ch
        for idx_in_sheet in range(nx * ny):
            r, c = divmod(idx_in_sheet, nx)
            cell = sp.crop((c * eff_cw, r * eff_ch, (c + 1) * eff_cw, (r + 1) * eff_ch))
            cells.append(cell)

    # 剥离尾部全黑空位
    while cells and max(cells[-1].convert('L').getextrema()) <= 5:
        cells.pop()
    if not cells:
        sys.exit('雪碧图全部为空白帧')

    if times:
        m = min(len(cells), len(times))
        pairs = [(cells[i], float(times[i])) for i in range(m)]
    else:
        m = len(cells)
        pairs = [(cells[i], (i * dur / max(1, m - 1)) if dur > 0 else i * 5.0) for i in range(m)]

    # 超出 max_frames 时均匀抽稀，保持联系表紧凑清晰
    max_f = max(4, int(a.max_frames or 48))
    if len(pairs) > max_f:
        step = (len(pairs) - 1) / (max_f - 1)
        pairs = [pairs[int(round(i * step))] for i in range(max_f)]

    proj = os.path.abspath(a.project)
    out_dir = os.path.join(proj, '04-assets', 'work')
    os.makedirs(out_dir, exist_ok=True)
    name = safe(a.name or bvid)
    out_path = os.path.join(out_dir, name + '_preview.jpg')
    cols, rows, sz = build_contact_sheet(pairs, out_path, cols=a.cols, tile_w=320)
    rel = os.path.relpath(out_path, proj).replace('\\', '/')
    print('%s（%d 帧，%dx%d 格，%dx%dpx，仅下载 %d KB 雪碧图）' % (rel, len(pairs), cols, rows, sz[0], sz[1], total_bytes // 1024))
    print('片源：%s｜%s｜总时长 %s（%d 秒）｜https://www.bilibili.com/video/%s' % (author, title, fmt_tc(dur), dur, bvid))
    print('看完预览图定好入出点后，用 footage.py get https://www.bilibili.com/video/%s --project "%s" --from <起秒> --to <止秒> --name %s 下载所需片段' % (bvid, proj, name))


def cmd_get(a):
    proj = os.path.abspath(a.project)
    kind = 'audio' if a.audio else 'video'
    out_dir = os.path.join(proj, '04-assets', kind)
    os.makedirs(out_dir, exist_ok=True)
    c = ytdlp() + ['--no-warnings', '--no-playlist', '--print', 'after_move:filepath', '--print', '%(uploader)s', '--print', '%(title)s']
    if a.audio:
        fmt = 'bestaudio[ext=m4a]/bestaudio'
    else:
        h = a.height
        # 优先 H.264（avc）防 av01 剪辑/解码兼容坑，其次其他非 av01 流，最后兜底任意流
        fmt = ('bv*[height<=%(h)d][vcodec^=avc]+ba[ext=m4a]/'
               'bv*[height<=%(h)d][vcodec^=avc]+ba/'
               'bv*[height<=%(h)d][vcodec!^=av01]+ba/'
               'bv*[height<=%(h)d]+ba/b[height<=%(h)d]/b') % {'h': h}
    c += ['-f', fmt]
    if not a.audio:
        c += ['--merge-output-format', 'mp4']
    if a.frm is not None or a.to is not None:
        c += ['--download-sections', '*%s-%s' % (hms(a.frm or 0), hms(a.to) if a.to is not None else 'inf'), '--force-keyframes-at-cuts']
    if a.cookies:
        c += ['--cookies', a.cookies]
    if a.cookies_from_browser:
        c += ['--cookies-from-browser', a.cookies_from_browser]
    if a.proxy:
        c += ['--proxy', a.proxy]
    name = a.name or 'clip_%s' % datetime.datetime.now().strftime('%H%M%S')
    c += ['-o', os.path.join(out_dir, safe(name) + '.%(ext)s'), a.url]
    r = subprocess.run(c, capture_output=True, text=True, encoding='utf-8', errors='replace')
    lines = [x for x in r.stdout.strip().splitlines() if x.strip()]
    if r.returncode or len(lines) < 3:
        sys.exit('下载失败：%s' % (r.stderr.strip().splitlines() or ['?'])[-1])
    uploader, title, path = lines[0], lines[1], lines[-1]
    rel = os.path.relpath(path, proj).replace('\\', '/')
    seg = '全片' if a.frm is None and a.to is None else '%s–%s 秒' % (a.frm or 0, a.to if a.to is not None else '末尾')
    register(proj, {
        'id': safe(name), 'file': rel, 'kind': kind, 'for': [x for x in (a.for_ or '').split(',') if x],
        'src_url': a.url, 'license': 'unknown', 'author': uploader,
        'note': '《%s》，截取 %s，%s 下载' % (title, seg, datetime.date.today().isoformat()),
    })
    codec_info = ''
    if not a.audio:
        try:
            probe = subprocess.check_output(
                ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                 '-show_entries', 'stream=codec_name,width,height', '-of', 'csv=p=0', path],
                text=True,
            ).strip().split(',')
            if len(probe) == 3:
                vcodec, vw, vh = probe[0], int(probe[1]), int(probe[2])
                codec_info = '｜%s %dx%d' % (vcodec, vw, vh)
                if min(vw, vh) < 720:
                    print('！分辨率只有 %dx%d（未登录或被风控时 B站可能限 360p/480p），1080p 全屏会糊；如已获用户授权可加 --cookies-from-browser edge / --cookies cookies.txt，或换官方高清源' % (vw, vh))
        except Exception:
            pass
    print('%s（%.1f 秒%s）← %s｜%s' % (rel, ffdur(path), codec_info, uploader, title))
    print('已登记进 04-assets/sources.json，授权写的是 unknown，07 会提醒')


def cmd_sheet(a):
    a0 = float(a.frm)
    b0 = float(a.to) if a.to is not None else ffdur(a.video)
    d = max(0.1, b0 - a0)
    step = a.step or max(1.0, round(d / 48, 1))
    out = os.path.splitext(a.video)[0] + '_sheet_%d.jpg' % int(a0)

    # 优先用 ffmpeg 抽缩略图 + Pillow 拼接：自适应列数、绝对时间码（叠加 --from）、彻底消除 Windows Fontconfig 刷屏
    try:
        from PIL import Image
        has_pil = True
    except ImportError:
        has_pil = False

    if has_pil:
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run(
                ['ffmpeg', '-hide_banner', '-y', '-ss', str(a0), '-t', str(d), '-i', a.video,
                 '-vf', 'fps=1/%g,scale=320:-2,showinfo' % step, '-q:v', '3', os.path.join(td, '%04d.jpg')],
                capture_output=True, text=True, encoding='utf-8', errors='replace',
            )
            if r.returncode != 0:
                sys.exit('生成联系表抽帧失败：%s' % (r.stderr.strip().splitlines() or ['?'])[-1])
            pts_list = [float(x) for x in re.findall(r'pts_time:([\d.]+)', r.stderr)]
            jpgs = sorted(f for f in os.listdir(td) if f.endswith('.jpg'))
            if not jpgs:
                sys.exit('该时间段未抽到视频帧，请检查 --from / --to')
            pairs = []
            for i, fn in enumerate(jpgs):
                ts = a0 + (pts_list[i] if i < len(pts_list) else i * step)
                with Image.open(os.path.join(td, fn)) as im:
                    pairs.append((im.convert('RGB'), ts))
            cols, rows, sz = build_contact_sheet(pairs, out, cols=a.cols, tile_w=320)
        print('%s（%d 帧，%dx%d 格，%dx%dpx，每格约 %g 秒，绝对时间码从 %s 起算）' % (
            out, len(pairs), cols, rows, sz[0], sz[1], step, fmt_tc(a0)))
        return

    # 无 Pillow 兜底：显式 fontfile 避开 Fontconfig，drawtext 叠加起始偏移显示绝对时间码
    n = max(1, int(math.ceil(d / step)))
    cols = max(1, min(n, a.cols or adaptive_cols(n)))
    rows = (n + cols - 1) // cols
    ttf = _find_ttf()
    font_opt = ("fontfile='%s':" % ttf.replace('\\', '/').replace(':', '\\:')) if ttf else ''
    vf = ("fps=1/%g,scale=320:-2,drawtext=%stext='%%{pts\\:hms\\:%g}':x=4:y=4:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.6,"
          "tile=%dx%d" % (step, font_opt, a0, cols, rows))
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(a0), '-t', str(d), '-i', a.video, '-vf', vf, '-frames:v', '1', out], check=True)
    print('%s（%dx%d 格，每格 %g 秒，绝对时间码从 %s 起算）' % (out, cols, rows, step, fmt_tc(a0)))


def cmd_scenes(a):
    c = ['ffmpeg', '-hide_banner', '-ss', str(a.frm)] + (['-t', str(a.to - a.frm)] if a.to else []) + \
        ['-i', a.video, '-vf', "scale=320:-2,select='gt(scene,%g)',showinfo" % a.th, '-an', '-f', 'null', '-']
    err = subprocess.run(c, capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
    ts = [a.frm + float(x) for x in re.findall(r'pts_time:([\d.]+)', err)]
    print('切点：' + (' '.join('%.2f' % t for t in ts) or '这段里没有切点，是一整个镜头'))
    print('入点和出点要落在同一个镜头里；出点别压在切点上，最后一帧会露出下一个镜头')


def cmd_extract(a):
    os.makedirs(a.out, exist_ok=True)
    for f in os.listdir(a.out):
        if f.endswith('.jpg'):
            os.remove(os.path.join(a.out, f))
    r = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate', '-of', 'csv=p=0', a.video],
                                text=True).strip()
    num, den = (r.split('/') + ['1'])[:2]
    fps = a.fps or round(float(num) / float(den or 1), 3)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '%.3f' % a.start, '-i', a.video, '-t', '%.3f' % a.dur,
                    '-vf', 'fps=%g' % fps, '-q:v', '3', os.path.join(a.out, '%04d.jpg')], check=True)
    print('%d 帧，%g fps → %s（按原片帧率抽，硬抽成 30 帧人一动就卡）' % (len([f for f in os.listdir(a.out) if f.endswith('.jpg')]), fps, a.out))


def cmd_wave(a):
    import array
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(a.start), '-t', str(a.end - a.start), '-i', a.src,
                          '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True).stdout
    x, w = array.array('h', raw), 800
    for i in range(0, len(x) - w, w):
        s = x[i:i + w]
        rms = 20 * math.log10(math.sqrt(sum(v * v for v in s) / w) / 32768 + 1e-9)
        pk = 20 * math.log10(max(abs(v) for v in s) / 32768 + 1e-9)
        tag = '  数字静音' if rms < -75 else '  爆音?' if pk > -3 else ''
        print('%7.2f  rms %6.1f  pk %6.1f  %s%s' % (a.start + i / 16000, rms, pk, '#' * max(0, int((rms + 60) / 2)), tag))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd')
    p = sp.add_parser('search')
    p.add_argument('query'); p.add_argument('--site', choices=['bili', 'yt'], default='bili')
    p.add_argument('-n', type=int, default=8); p.add_argument('--proxy')

    p = sp.add_parser('preview')
    p.add_argument('url', help='B站 BV 号或网址')
    p.add_argument('--project', required=True)
    p.add_argument('--name', required=True)
    p.add_argument('--max-frames', type=int, default=48)
    p.add_argument('--cols', type=int, default=None)

    p = sp.add_parser('get')
    p.add_argument('url'); p.add_argument('--project', required=True)
    p.add_argument('--from', dest='frm', type=float); p.add_argument('--to', type=float); p.add_argument('--audio', action='store_true')
    p.add_argument('--name'); p.add_argument('--for', dest='for_')
    p.add_argument('--height', type=int, default=1080)
    p.add_argument('--cookies', default=None, help='可选 Netscape cookies.txt（仅用户明确授权突破限流时传入）')
    p.add_argument('--cookies-from-browser', default=None, help='可选浏览器名如 edge/chrome（仅用户明确授权时传入，默认不读浏览器）')
    p.add_argument('--proxy')

    p = sp.add_parser('sheet')
    p.add_argument('video'); p.add_argument('--from', dest='frm', type=float, default=0.0)
    p.add_argument('--to', type=float); p.add_argument('--step', type=float); p.add_argument('--cols', type=int, default=None)

    p = sp.add_parser('scenes')
    p.add_argument('video'); p.add_argument('--from', dest='frm', type=float, default=0.0)
    p.add_argument('--to', type=float); p.add_argument('--th', type=float, default=0.3)

    p = sp.add_parser('extract')
    p.add_argument('video'); p.add_argument('start', type=float); p.add_argument('dur', type=float)
    p.add_argument('out'); p.add_argument('--fps', type=float)

    p = sp.add_parser('wave')
    p.add_argument('src'); p.add_argument('start', type=float); p.add_argument('end', type=float)

    a = ap.parse_args()
    fn = {
        'search': cmd_search, 'preview': cmd_preview, 'get': cmd_get,
        'sheet': cmd_sheet, 'scenes': cmd_scenes, 'extract': cmd_extract, 'wave': cmd_wave,
    }.get(a.cmd)
    if not fn:
        ap.print_help()
        return 2
    fn(a)


if __name__ == '__main__':
    sys.exit(main())
