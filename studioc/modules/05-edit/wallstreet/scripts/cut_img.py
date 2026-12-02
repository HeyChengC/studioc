# -*- coding: utf-8 -*-
"""把一张图里的人或道具抠出来，存成透明 PNG：
  python scripts/cut_img.py <输入图> <输出.png> [最长边，默认 1400]

使用的是本机 isnet-general-use 模型（~/.rembg/models/isnet-general-use/isnet-general-use.onnx），不联网。
"""
import os
import sys
import numpy as np
from PIL import Image, ImageFilter

sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    mx = int(sys.argv[3]) if len(sys.argv) > 3 else 1400
    try:
        import onnxruntime as ort
        if hasattr(ort, 'preload_dlls'):
            ort.preload_dlls()
    except ImportError:
        sys.exit('缺少 onnxruntime（有 N 卡装 onnxruntime-gpu，无独显装 onnxruntime）')

    model_path = os.environ.get(
        'ISNET_MODEL',
        os.path.join(os.path.expanduser('~'), '.rembg', 'models', 'isnet-general-use', 'isnet-general-use.onnx'),
    )
    if not os.path.exists(model_path):
        sys.exit(
            f'没找到抠像模型：{model_path}\n'
            '先跑一次下载模型：python -c "from rembg import new_session; new_session(\'isnet-general-use\')"'
            ' 或设置环境变量 ISNET_MODEL 指向模型文件。'
        )

    provs = [
        ('CUDAExecutionProvider', {'cudnn_conv_algo_search': 'HEURISTIC', 'arena_extend_strategy': 'kSameAsRequested'}),
        'CPUExecutionProvider',
    ]
    sess = ort.InferenceSession(model_path, providers=provs)
    inp = sess.get_inputs()[0]

    im = Image.open(src).convert('RGB')
    if max(im.size) > mx:
        k = mx / max(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)

    x = np.asarray(im.resize((1024, 1024), Image.BICUBIC), np.float32) / 255.0 - 0.5
    y = sess.run(None, {inp.name: x.transpose(2, 0, 1)[None]})[0][0, 0]
    y = (y - y.min()) / max(1e-6, y.max() - y.min())
    a = Image.fromarray((y * 255).astype(np.uint8)).resize(im.size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.8))

    out_dir = os.path.dirname(os.path.abspath(dst))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    out = im.convert('RGBA')
    out.putalpha(a)
    out.save(dst)
    al = np.asarray(a, np.float32) / 255.0
    print(
        dst,
        out.size,
        '主体占画面 %.0f%%' % (100 * (al > 0.5).mean()),
        '半透明边 %.1f%%' % (100 * ((al > 0.05) & (al < 0.95)).mean()),
    )


if __name__ == '__main__':
    main()
