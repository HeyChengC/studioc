# -*- coding: utf-8 -*-
"""成片抽帧：固定间隔 + 镜头切换处，拼成带时间的联系表给模型看；本机有 OCR、二维码识别就顺手做。

  python frames.py <项目文件夹> [--fps 1] [--grid 4x4] [--width 960] [--video 别的成片.mp4]

写到 07-compliance/work/frames/：f_*.jpg（按间隔）、s_*.jpg（镜头切换）、sheet_*.jpg（联系表）、index.json、ocr.json。
要 ffmpeg、ffprobe。可选：Pillow（联系表上标时间）、rapidocr_onnxruntime 或 rapidocr（读画面文字）、opencv（二维码）。
"""
import argparse, glob, json, os, re, shutil, subprocess, sys


def run(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')


def ocr_engine():
    for mod in ('rapidocr_onnxruntime', 'rapidocr'):
        try:
            m = __import__(mod)
            return mod, m.RapidOCR()
        except Exception:
            pass
    return None, None


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('proj'); ap.add_argument('--fps', type=float, default=1.0)
    ap.add_argument('--grid', default='4x4'); ap.add_argument('--width', type=int, default=960); ap.add_argument('--video')
    a = ap.parse_args()
    video = os.path.abspath(a.video or os.path.join(a.proj, '05-edit', 'film.mp4'))
    if not os.path.exists(video):
        sys.exit('找不到成片：%s' % video)
    out = os.path.abspath(os.path.join(a.proj, '07-compliance', 'work', 'frames'))
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    dur = float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', video]).stdout.strip() or 0)
    scale = 'scale=%d:-2' % a.width
    # 在 cwd=out 下输出相对模板 f_%05d.jpg / s_%05d.jpg，避免目录名含字面 '%'（如 "1%"）被 ffmpeg image2 误解析为 printf 占位符导致丢帧
    r_int = run(['ffmpeg', '-v', 'error', '-i', video, '-vf', 'fps=%g,%s' % (a.fps, scale), '-q:v', '3', 'f_%05d.jpg'], cwd=out)
    if r_int.returncode != 0 and r_int.stderr.strip():
        print('间隔抽帧警告：%s' % r_int.stderr.strip(), file=sys.stderr)
    out_glob = glob.escape(out)
    frames = [{'file': os.path.basename(f), 't': round(i / a.fps, 2), 'kind': '间隔'}
              for i, f in enumerate(sorted(glob.glob(os.path.join(out_glob, 'f_*.jpg'))))]
    r = run(['ffmpeg', '-v', 'info', '-i', video, '-vf', "select='gt(scene,0.3)',showinfo,%s" % scale,
             '-vsync', 'vfr', '-q:v', '3', 's_%05d.jpg'], cwd=out)
    times = [float(x) for x in re.findall(r'pts_time:([\d.]+)', r.stderr)]
    for f, t in zip(sorted(glob.glob(os.path.join(out_glob, 's_*.jpg'))), times):
        frames.append({'file': os.path.basename(f), 't': round(t, 2), 'kind': '切换'})
    frames.sort(key=lambda x: x['t'])
    cols, rows = (int(x) for x in a.grid.lower().split('x'))
    sheets, per = [], cols * rows
    try:
        from PIL import Image, ImageDraw, ImageFont
        for k in range(0, len(frames), per):
            group = frames[k:k + per]
            ims = [Image.open(os.path.join(out, f['file'])).convert('RGB') for f in group]
            w, h = ims[0].size
            try:
                font = ImageFont.load_default(size=max(14, w // 42))
            except TypeError:
                font = ImageFont.load_default()
            sheet = Image.new('RGB', (cols * w, rows * h), (20, 20, 20))
            d = ImageDraw.Draw(sheet)
            for j, (im, f) in enumerate(zip(ims, group)):
                x, y = (j % cols) * w, (j // cols) * h
                sheet.paste(im, (x, y))
                label = '%.1fs %s' % (f['t'], 'I' if f['kind'] == '间隔' else 'S')
                pad = max(4, w // 160)
                try:
                    bx0, by0, bx1, by1 = d.textbbox((x + pad, y + pad), label, font=font)
                    d.rectangle([x, y, bx1 + pad, by1 + pad], fill=(0, 0, 0))
                except Exception:
                    d.rectangle([x, y, x + max(84, len(label) * 12), y + max(20, w // 32)], fill=(0, 0, 0))
                d.text((x + pad, y + pad), label, fill=(255, 230, 0), font=font)
            name = 'sheet_%02d.jpg' % (k // per + 1)
            sheet.save(os.path.join(out, name), quality=85)
            sheets.append({'file': name, 'cells': [{'t': f['t'], 'file': f['file'], 'label': '%.1fs %s' % (f['t'], 'I' if f['kind'] == '间隔' else 'S')} for f in group]})
        sheet_note = '联系表每格左上角标了秒数（I=间隔，S=镜头切换）'
    except ImportError:
        sheet_note = '没有 Pillow，没拼联系表：直接看 f_*.jpg、s_*.jpg，时间见 index.json'
    eng_name, eng = ocr_engine()
    try:
        import cv2, numpy as np
        qr = cv2.QRCodeDetector()
    except Exception:
        cv2 = np = qr = None
    ocr = []
    for f in frames:
        p = os.path.join(out, f['file'])
        rec = {'file': '07-compliance/work/frames/' + f['file'], 't': f['t'], 'text': ''}
        # 路径里有中文时 cv2.imread 读不了，先读成字节再解码
        img = cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR) if cv2 is not None else None
        if eng:
            res = eng(img if img is not None else p)
            res = res[0] if isinstance(res, tuple) else getattr(res, 'txts', res)
            rec['text'] = ' '.join(x[1] if isinstance(x, (list, tuple)) else str(x) for x in (res or []))
        if qr is not None and img is not None:
            ok, pts = qr.detect(img)
            if ok:
                txt = qr.decode(img, pts)[0]
                rec['qr' if txt else 'qr_maybe'] = txt or True   # 解不出内容的多半是误检，看图确认
        ocr.append(rec)
    with open(os.path.join(out, 'index.json'), 'w', encoding='utf-8') as fh:
        json.dump({'video': video.replace('\\', '/'), 'duration': dur, 'fps': a.fps, 'width': a.width, 'frames': frames, 'sheets': sheets,
                   'ocr': eng_name or 'none', 'qr': 'opencv' if qr is not None else 'none'}, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(out, 'ocr.json'), 'w', encoding='utf-8') as fh:
        json.dump({'engine': eng_name, 'frames': ocr}, fh, ensure_ascii=False, indent=1)
    nq, nm = sum(1 for x in ocr if x.get('qr')), sum(1 for x in ocr if x.get('qr_maybe'))
    print('成片 %.1f 秒：按间隔 %d 帧，镜头切换 %d 帧，联系表 %d 张（%s）' % (
        dur, sum(1 for f in frames if f['kind'] == '间隔'), sum(1 for f in frames if f['kind'] == '切换'), len(sheets), sheet_note))
    print('画面文字：%s' % (eng_name if eng else '本机没有 OCR，画面文字靠看联系表，小字可能漏，报告里写明'))
    print('二维码：%s' % ('opencv，解出 %d 帧，疑似 %d 帧（解不出内容，看图确认）' % (nq, nm) if qr is not None else '本机没有 opencv，靠看图'))


if __name__ == '__main__':
    main()
