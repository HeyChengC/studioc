# -*- coding: utf-8 -*-
"""实拍素材：搜 → 下一小段 → 看联系表 → 找镜头切点 → 抽帧 → 查原声剪口。每一步看过再往下走。

  python footage.py search "<关键词>" [--site bili|yt] [-n 8]
  python footage.py get <链接> --project <项目> [--from 秒 --to 秒] [--audio] [--name 名字] [--for l03,l04] [--proxy URL]
  python footage.py sheet <视频> [--from 0 --to 60] [--step 2]
  python footage.py scenes <视频> [--from 0 --to 60] [--th 0.3]
  python footage.py extract <视频> <起秒> <时长> <输出文件夹> [--fps 原片]
  python footage.py wave <音频或视频> <起秒> <止秒>

get 只下要用的那一段，下到 04-assets/video/（--audio 时是 04-assets/audio/），并往 04-assets/sources.json 登记出处。
默认搜 B站（国内能直连）；--site yt 搜 YouTube，要能访问外网。依赖：yt-dlp、ffmpeg、ffprobe。
"""
import argparse, datetime, json, os, re, subprocess, sys, time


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


def safe(s):
    return re.sub(r'[\\/:*?"<>|\s]+', '_', s).strip('_')[:40] or 'clip'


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
            S = json.load(open(p, encoding='utf-8'))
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
    """B站搜索走它网页用的公开接口（yt-dlp 的 bilisearch 常被 412 拦）：先访问首页拿 cookie，再调搜索。"""
    import http.cookiejar, urllib.parse, urllib.request
    ua = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [('User-Agent', ua), ('Referer', 'https://search.bilibili.com/')]
    op.open('https://www.bilibili.com/', timeout=15).read()
    url = 'https://api.bilibili.com/x/web-interface/search/type?search_type=video&page=1&keyword=' + urllib.parse.quote(query)
    d = json.loads(op.open(url, timeout=15).read().decode('utf-8'))
    if d.get('code') != 0:
        sys.exit('B站搜索没成：%s' % d.get('message'))
    for x in (d.get('data') or {}).get('result', [])[:n]:
        if x.get('bvid'):
            print('https://www.bilibili.com/video/%s | %s | %s | %s' % (x['bvid'], x.get('duration'), x.get('author'),
                                                                         re.sub(r'<[^>]+>', '', x.get('title', ''))))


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


def cmd_get(a):
    proj = os.path.abspath(a.project)
    kind = 'audio' if a.audio else 'video'
    out_dir = os.path.join(proj, '04-assets', kind)
    os.makedirs(out_dir, exist_ok=True)
    c = ytdlp() + ['--no-warnings', '--no-playlist', '--print', 'after_move:filepath', '--print', '%(uploader)s', '--print', '%(title)s']
    c += ['-f', 'bestaudio[ext=m4a]/bestaudio' if a.audio else 'bv*[height<=%d]+ba/b[height<=%d]' % (a.height, a.height)]
    if not a.audio:
        c += ['--merge-output-format', 'mp4']
    if a.frm is not None or a.to is not None:
        c += ['--download-sections', '*%s-%s' % (hms(a.frm or 0), hms(a.to) if a.to is not None else 'inf'), '--force-keyframes-at-cuts']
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
    register(proj, {'id': safe(name), 'file': rel, 'kind': kind, 'for': [x for x in (a.for_ or '').split(',') if x],
                    'src_url': a.url, 'license': 'unknown', 'author': uploader,
                    'note': '《%s》，截取 %s，%s 下载' % (title, seg, datetime.date.today().isoformat())})
    print('%s（%.1f 秒）← %s｜%s' % (rel, ffdur(path), uploader, title))
    if not a.audio:
        try:
            wh = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                          '-show_entries', 'stream=width,height', '-of', 'csv=p=0', path], text=True).strip().split(',')
            if len(wh) == 2 and min(int(wh[0]), int(wh[1])) < 720:
                print('！分辨率只有 %sx%s（未登录 B站常只给低清），1080p 全屏用会糊，建议放小窗或换高清源' % (wh[0], wh[1]))
        except Exception:
            pass
    print('已登记进 04-assets/sources.json，授权写的是 unknown，07 会提醒')


def cmd_sheet(a):
    a0, b0 = a.frm, a.to if a.to is not None else ffdur(a.video)
    d = b0 - a0
    step = a.step or max(1.0, round(d / 48, 1))
    n = int(d / step) + 1
    cols = 8
    rows = (n + cols - 1) // cols
    out = os.path.splitext(a.video)[0] + '_sheet_%d.jpg' % int(a0)
    vf = ("fps=1/%g,scale=320:-2,drawtext=text='%%{pts\\:hms}':x=4:y=4:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.6,"
          "tile=%dx%d" % (step, cols, rows))
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(a0), '-t', str(d), '-i', a.video, '-vf', vf, '-frames:v', '1', out], check=True)
    print('%s（每格 %g 秒，时间码从 %g 秒起算）' % (out, step, a0))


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
    import array, math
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
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd')
    p = sp.add_parser('search'); p.add_argument('query'); p.add_argument('--site', choices=['bili', 'yt'], default='bili')
    p.add_argument('-n', type=int, default=8); p.add_argument('--proxy')
    p = sp.add_parser('get'); p.add_argument('url'); p.add_argument('--project', required=True)
    p.add_argument('--from', dest='frm', type=float); p.add_argument('--to', type=float); p.add_argument('--audio', action='store_true')
    p.add_argument('--name'); p.add_argument('--for', dest='for_'); p.add_argument('--height', type=int, default=720); p.add_argument('--proxy')
    p = sp.add_parser('sheet'); p.add_argument('video'); p.add_argument('--from', dest='frm', type=float, default=0.0)
    p.add_argument('--to', type=float); p.add_argument('--step', type=float)
    p = sp.add_parser('scenes'); p.add_argument('video'); p.add_argument('--from', dest='frm', type=float, default=0.0)
    p.add_argument('--to', type=float); p.add_argument('--th', type=float, default=0.3)
    p = sp.add_parser('extract'); p.add_argument('video'); p.add_argument('start', type=float); p.add_argument('dur', type=float)
    p.add_argument('out'); p.add_argument('--fps', type=float)
    p = sp.add_parser('wave'); p.add_argument('src'); p.add_argument('start', type=float); p.add_argument('end', type=float)
    a = ap.parse_args()
    fn = {'search': cmd_search, 'get': cmd_get, 'sheet': cmd_sheet, 'scenes': cmd_scenes, 'extract': cmd_extract, 'wave': cmd_wave}.get(a.cmd)
    if not fn:
        ap.print_help()
        return 2
    fn(a)


if __name__ == '__main__':
    sys.exit(main())
