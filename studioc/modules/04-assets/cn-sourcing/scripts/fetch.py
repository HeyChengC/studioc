# -*- coding: utf-8 -*-
"""下载一张图片或一份 PDF，登记进 04-assets/sources.json。PDF 可以把某一页渲成图。

  python fetch.py <链接> --project <项目> --name <名字> --author <出处> [--license unknown] [--for l03] [--page 3] [--note 说明]

图片放 04-assets/img/，PDF 放 04-assets/docs/。--page 要有 PyMuPDF（import fitz），会渲成 2 倍清晰度的 PNG。不走代理，只用标准库。
"""
import argparse, datetime, json, os, re, sys, time, urllib.request
from urllib.parse import urlparse

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'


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


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('url'); ap.add_argument('--project', required=True); ap.add_argument('--name', required=True)
    ap.add_argument('--author', required=True); ap.add_argument('--license', default='unknown')
    ap.add_argument('--for', dest='for_', default=''); ap.add_argument('--page', type=int); ap.add_argument('--note', default='')
    a = ap.parse_args()
    proj = os.path.abspath(a.project)
    name = re.sub(r'[\\/:*?"<>|\s]+', '_', a.name)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    host = urlparse(a.url)
    op.addheaders = [('User-Agent', UA), ('Referer', '%s://%s/' % (host.scheme, host.netloc))]
    r = op.open(a.url, timeout=60)
    data, ctype = r.read(), r.headers.get('Content-Type', '')
    is_pdf = data[:5] == b'%PDF-' or 'pdf' in ctype
    ext = '.pdf' if is_pdf else '.png' if data[:4] == b'\x89PNG' else '.webp' if data[8:12] == b'WEBP' else '.jpg'
    if not is_pdf and 'image' not in ctype and data[:4] != b'\x89PNG' and data[:3] != b'\xff\xd8\xff' and data[8:12] != b'WEBP':
        sys.exit('下回来的不是图片也不是 PDF（%s），可能要在浏览器里打开' % ctype)
    if is_pdf and not a.page:
        sys.exit('PDF 要用 --page 指定渲哪一页（素材登记的是图片）')
    sub = 'docs' if is_pdf else 'img'
    os.makedirs(os.path.join(proj, '04-assets', sub), exist_ok=True)
    path = os.path.join(proj, '04-assets', sub, name + ext)
    open(path, 'wb').write(data)
    rel, note = '04-assets/%s/%s%s' % (sub, name, ext), a.note
    kind = 'image'
    if is_pdf and a.page:
        try:
            import fitz
            doc = fitz.open(path)
            png = os.path.join(proj, '04-assets', 'img', '%s_p%d.png' % (name, a.page))
            os.makedirs(os.path.dirname(png), exist_ok=True)
            doc[a.page - 1].get_pixmap(matrix=fitz.Matrix(2, 2)).save(png)
            rel, note = '04-assets/img/%s_p%d.png' % (name, a.page), (note + '；' if note else '') + 'PDF 第 %d 页' % a.page
        except ImportError:
            sys.exit('没有 PyMuPDF，渲不了 PDF 页面：pip install pymupdf，或者用 news-snap 截浏览器里打开的 PDF')
    register(proj, {'id': name, 'file': rel, 'kind': kind, 'for': [x for x in a.for_.split(',') if x], 'src_url': a.url,
                    'license': a.license, 'author': a.author,
                    'note': (note + '；' if note else '') + '%s 下载' % datetime.date.today().isoformat()})
    print('%s（%d KB）← %s，已登记进 sources.json（授权：%s）' % (rel, len(data) // 1024, a.author, a.license))


if __name__ == '__main__':
    main()
