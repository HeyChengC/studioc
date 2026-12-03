# -*- coding: utf-8 -*-
"""AI 动作感封面生成与手机缩略图联系表工具（三层本机隔离配置、防误扣费确认与 sources.json 原子登记）。

用法：
  # 1. 生成封面（不加 --yes 只打印脱敏报价预览并退出码 2，确认后加 --yes 执行）：
  python gen_cover.py --prompt "<动作感封面提示词>" --out <输出png> [--ref <身份原照> ...]
                      [--aspect 3:4] [--size 1080x1440]
                      [--provider volcengine|bailian|openai|fake] [--model <模型名>]
                      [--quality high|medium|low] [--fit]
                      [--project <项目>] [--for cover] [--sheet <sheet.jpg>] [--yes]

  # 2. 拼多张封面对比联系表（含 160px 手机缩略图真尺寸预览行）：
  python gen_cover.py sheet --images <图1> <图2> ... --out <sheet.jpg> [--labels A B C] [--thumb-width 160]

三层本机配置优先级（均只读本机，仓库仅保留空白模板 local.example.json）：
  1. 命令行参数（--provider / --model / --quality）> 环境变量：
     COVER_IMAGE_API_KEY（兼容 IMG_API_KEY / ARK_API_KEY / DASHSCOPE_API_KEY / OPENAI_API_KEY）、
     COVER_IMAGE_BASE_URL、COVER_IMAGE_MODEL、COVER_IMAGE_PROVIDER、COVER_IMAGE_QUALITY、COVER_IMAGE_HEADERS
  2. 仓库外本机私有文件（强烈推荐，彻底隔离仓库）：
     Windows: %LOCALAPPDATA%\\studioc\\image_api.json
     非 Windows: ~/.config/studioc/image_api.json
  3. 同目录 scripts/local.json（已加入 .gitignore，切勿提交到仓库）

安全闸门：
  - --provider fake：无需密钥、不发网络请求，直接生成纯标准库渐变占位 PNG 供零费用联调。
  - 非 fake 模式缺密钥：退出码 1，提示 3 种本机配置方式。
  - 非 fake 模式未加 --yes：绝不发网络请求，仅打印脱敏后的报价预览，退出码 2。
  - 加 --yes 实际调用并在成功落盘后（若传 --project）原子登记 04-assets/sources.json（src_url=generated）。
"""
import argparse
import base64
import hashlib
import io
import json
import math
import mimetypes
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
import zlib

VALID_PROVIDERS = ('volcengine', 'bailian', 'openai', 'fake')

PROVIDER_DEFAULTS = {
    'volcengine': {
        'base_url': 'https://ark.cn-beijing.volces.com/api/v3',
        'model': 'doubao-seedream-4-0-250828',
        'env_key': 'ARK_API_KEY',
        'price_hint': '约 ¥0.20–0.30/张（参考估算，实际以火山方舟控制台账单为准）',
        'direct_cn': True,
    },
    'bailian': {
        'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'model': 'qwen-image',
        'env_key': 'DASHSCOPE_API_KEY',
        'price_hint': '约 ¥0.20–0.30/张（参考估算，实际以阿里云百炼控制台账单为准）',
        'direct_cn': True,
    },
    'openai': {
        'base_url': 'https://api.openai.com/v1',
        'model': 'gpt-image-1',
        'env_key': 'OPENAI_API_KEY',
        'price_hint': '约 $0.04–0.17/张（参考估算，实际以 OpenAI 控制台账单为准）',
        'direct_cn': False,
    },
}

ASPECT_SIZES = {
    '3:4': (1080, 1440),
    '9:16': (1080, 1920),
    '4:3': (1440, 1080),
    '16:9': (1920, 1080),
    '1:1': (1080, 1080),
    '4:5': (1080, 1350),
}

AI_SOURCE_NOTE = 'AI生成动作封面，需按平台要求核对AI声明'


def _user_cfg_path():
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
        return os.path.join(base, 'studioc', 'image_api.json')
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    return os.path.join(base, 'studioc', 'image_api.json')


def _local_cfg_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'local.json')


def _read_json_cfg(path, label):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding='utf-8-sig') as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        sys.exit('配置文件无法解析（%s）：请检查 JSON 格式与 UTF-8 编码。' % label)
    if not isinstance(raw, dict):
        sys.exit('配置文件根节点必须是 JSON 对象（%s）。' % label)
    alias = {
        'base_url': ('base_url', 'img_api_base'),
        'api_key': ('api_key', 'img_api_key'),
        'model': ('model', 'img_model'),
        'provider': ('provider',),
        'price_hint': ('price_hint',),
        'quality': ('quality', 'img_quality'),
    }
    out = {}
    for k, keys in alias.items():
        for src_k in keys:
            v = raw.get(src_k)
            if isinstance(v, (str, int, float)):
                s = str(v).strip()
                if s:
                    out[k] = s
                    break
    hdrs = raw.get('headers') if isinstance(raw.get('headers'), dict) else raw.get('img_headers')
    if isinstance(hdrs, dict):
        clean_h = {str(hk).strip(): str(hv).strip() for hk, hv in hdrs.items() if str(hk).strip() and str(hv).strip()}
        if clean_h:
            out['headers'] = clean_h
    for bk in ('no_proxy', 'img_no_proxy'):
        if bk in raw and isinstance(raw[bk], bool):
            out['no_proxy'] = raw[bk]
            break
    return out


def _env_str(name):
    return (os.environ.get(name) or '').strip()


def resolve_config(cli_provider, cli_model=None):
    user_cfg = _read_json_cfg(_user_cfg_path(), '本机 image_api.json')
    local_cfg = _read_json_cfg(_local_cfg_path(), '同目录 local.json')

    provider = (cli_provider or '').strip().lower()
    prov_src = '命令行参数' if provider else ''
    if not provider:
        if _env_str('COVER_IMAGE_PROVIDER'):
            provider = _env_str('COVER_IMAGE_PROVIDER').lower()
            prov_src = '环境变量'
        elif user_cfg.get('provider'):
            provider = user_cfg['provider'].lower()
            prov_src = '本机 image_api.json'
        elif local_cfg.get('provider'):
            provider = local_cfg['provider'].lower()
            prov_src = '同目录 local.json'
        elif _env_str('ARK_API_KEY'):
            provider, prov_src = 'volcengine', '环境变量'
        elif _env_str('DASHSCOPE_API_KEY'):
            provider, prov_src = 'bailian', '环境变量'
        elif _env_str('OPENAI_API_KEY'):
            provider, prov_src = 'openai', '环境变量'
        else:
            provider, prov_src = 'volcengine', '默认'
    if provider not in VALID_PROVIDERS:
        sys.exit('不支持的 provider：%s（可选：%s）' % (provider, ' / '.join(VALID_PROVIDERS)))

    if provider == 'fake':
        return {
            'provider': 'fake',
            'model': (cli_model or '').strip() or 'fake-gradient-png',
            'api_key': '',
            'base_url': '',
            'is_custom_base': False,
            'price_hint': '0 元（本地占位图，不调网络接口）',
            'quality': '',
            'headers': {},
            'no_proxy': True,
            'sources': ['零费用本地模式'],
        }

    defaults = PROVIDER_DEFAULTS[provider]
    env_hdrs = {}
    for h_env in ('COVER_IMAGE_HEADERS', 'IMG_HEADERS'):
        raw_h = _env_str(h_env)
        if raw_h:
            try:
                parsed_h = json.loads(raw_h)
                if isinstance(parsed_h, dict):
                    env_hdrs.update({str(k): str(v) for k, v in parsed_h.items()})
            except ValueError:
                pass
    env_layer = {
        'api_key': _env_str('COVER_IMAGE_API_KEY') or _env_str('IMG_API_KEY') or _env_str(defaults['env_key']),
        'base_url': _env_str('COVER_IMAGE_BASE_URL') or _env_str('IMG_API_BASE'),
        'model': _env_str('COVER_IMAGE_MODEL') or _env_str('IMG_MODEL'),
        'price_hint': _env_str('COVER_IMAGE_PRICE_HINT'),
        'quality': _env_str('COVER_IMAGE_QUALITY'),
        'headers': env_hdrs,
    }
    layers = [('环境变量', env_layer)]
    if not user_cfg.get('provider') or user_cfg['provider'].lower() == provider:
        layers.append(('本机 image_api.json', user_cfg))
    if not local_cfg.get('provider') or local_cfg['provider'].lower() == provider:
        layers.append(('同目录 local.json', local_cfg))

    picked = {}
    used_sources = []
    if prov_src in ('命令行参数', '环境变量', '本机 image_api.json', '同目录 local.json'):
        used_sources.append(prov_src)
    for field in ('api_key', 'base_url', 'model', 'price_hint', 'quality'):
        val = ''
        for label, layer in layers:
            if layer.get(field):
                val = layer[field]
                if label not in used_sources:
                    used_sources.append(label)
                break
        picked[field] = val

    if cli_model and cli_model.strip():
        picked['model'] = cli_model.strip()
        if '命令行参数' not in used_sources:
            used_sources.insert(0, '命令行参数')

    merged_headers = {}
    no_proxy = None
    for label, layer in reversed(layers):
        if isinstance(layer.get('headers'), dict) and layer['headers']:
            merged_headers.update(layer['headers'])
            if label not in used_sources:
                used_sources.append(label)
        if isinstance(layer.get('no_proxy'), bool):
            no_proxy = layer['no_proxy']

    is_custom_base = bool(picked['base_url'])
    return {
        'provider': provider,
        'api_key': picked['api_key'],
        'base_url': (picked['base_url'] or defaults['base_url']).rstrip('/'),
        'is_custom_base': is_custom_base,
        'model': picked['model'] or defaults['model'],
        'price_hint': picked['price_hint'] or defaults['price_hint'],
        'quality': picked['quality'],
        'headers': merged_headers,
        'no_proxy': no_proxy,
        'sources': used_sources or ['默认'],
    }


def sanitize_text(text, cfg):
    s = str(text or '')
    key = cfg.get('api_key') or ''
    if key:
        s = s.replace(key, '<API_KEY_REDACTED>')
    for hv in (cfg.get('headers') or {}).values():
        hv_s = str(hv or '').strip()
        if len(hv_s) >= 6:
            s = s.replace(hv_s, '<HEADER_REDACTED>')
    base = cfg.get('base_url') or ''
    if base and cfg.get('is_custom_base'):
        s = s.replace(base, '<BASE_URL_REDACTED>')
        m = re.match(r'https?://([^/]+)', base, re.I)
        if m:
            s = s.replace(m.group(1), '<HOST_REDACTED>')
    return s


def exit_missing_key(cfg):
    prov = cfg['provider']
    env_fallback = PROVIDER_DEFAULTS[prov]['env_key']
    lines = [
        '缺少生图 API 密钥（当前 provider：%s），未发起任何网络请求。' % prov,
        '请任选以下 3 种本机配置方式之一（按读取优先级排列，强烈推荐放仓库外）：',
        '  1. 环境变量（推荐）：设置 COVER_IMAGE_API_KEY（或 %s），可选 COVER_IMAGE_PROVIDER / COVER_IMAGE_BASE_URL / COVER_IMAGE_MODEL' % env_fallback,
        '  2. 仓库外本机私有文件（强烈推荐，彻底隔离仓库）：',
        '     - Windows：%LOCALAPPDATA%\\studioc\\image_api.json',
        '     - macOS / Linux：~/.config/studioc/image_api.json',
        '  3. 同目录本地文件：scripts/local.json（已加入 .gitignore，切勿提交到仓库）',
        'JSON 字段结构可参考同目录空白模板 scripts/local.example.json。',
        '若仅需零费用端到端联调，可直接传 --provider fake。',
    ]
    print('\n'.join(lines), file=sys.stderr)
    sys.exit(1)


def parse_size(aspect_arg, size_arg):
    if size_arg:
        m = re.match(r'^\s*(\d+)\s*[xX×]\s*(\d+)\s*$', size_arg)
        if not m:
            sys.exit('无效的 --size 格式：%s（应为 宽x高，如 1080x1440）' % size_arg)
        w, h = int(m.group(1)), int(m.group(2))
        if not (64 <= w <= 8192 and 64 <= h <= 8192):
            sys.exit('--size 超出合理范围（64–8192）：%dx%d' % (w, h))
        if aspect_arg:
            aspect = aspect_arg.strip()
        else:
            g = math.gcd(w, h)
            aspect = '%d:%d' % (w // g, h // g)
        return aspect, w, h, '%dx%d' % (w, h)

    aspect = (aspect_arg or '3:4').strip()
    if aspect in ASPECT_SIZES:
        w, h = ASPECT_SIZES[aspect]
        return aspect, w, h, '%dx%d' % (w, h)
    m = re.match(r'^(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)$', aspect)
    if not m:
        sys.exit('无效的 --aspect 格式：%s（如 3:4、9:16、4:3、16:9、1:1、4:5）' % aspect)
    aw, ah = float(m.group(1)), float(m.group(2))
    if aw <= 0 or ah <= 0:
        sys.exit('无效的 --aspect 数值：%s' % aspect)
    scale = 1080.0 / min(aw, ah)
    w = max(256, min(4096, int(round(aw * scale / 16.0)) * 16))
    h = max(256, min(4096, int(round(ah * scale / 16.0)) * 16))
    return aspect, w, h, '%dx%d' % (w, h)


def resolve_api_size(provider, model, w, h):
    req = '%dx%d' % (w, h)
    if provider == 'openai':
        if model.startswith('gpt-image') and req not in ('1024x1024', '1024x1536', '1536x1024', 'auto'):
            return '1024x1536' if h > w else ('1536x1024' if w > h else '1024x1024')
        if model == 'dall-e-3' and req not in ('1024x1024', '1024x1792', '1792x1024'):
            return '1024x1792' if h > w else ('1792x1024' if w > h else '1024x1024')
    return req


def _png_chunk(tag, payload):
    return struct.pack('>I', len(payload)) + tag + payload + struct.pack('>I', zlib.crc32(tag + payload) & 0xFFFFFFFF)


def make_fake_png(w, h, prompt):
    """纯标准库 zlib/struct 生成带干净渐变构图的本地占位 PNG（零外部依赖）。"""
    palettes = (
        ((18, 28, 52), (34, 62, 102), (176, 98, 56), (18, 22, 32)),
        ((14, 34, 42), (24, 78, 86), (186, 108, 72), (16, 24, 28)),
        ((26, 22, 54), (62, 46, 98), (192, 146, 74), (20, 18, 30)),
        ((22, 26, 34), (44, 62, 82), (172, 92, 62), (16, 18, 24)),
    )
    idx = hashlib.md5((prompt or 'studioc').encode('utf-8')).digest()[0] % len(palettes)
    stops = palettes[idx]
    total = max(2, w + h)
    ramp = bytearray(total * 3)
    segs = len(stops) - 1
    for i in range(total):
        t = i / float(total - 1)
        u = t * segs
        s = min(segs - 1, int(u))
        f = u - s
        f = f * f * (3.0 - 2.0 * f)
        c0, c1 = stops[s], stops[s + 1]
        off = i * 3
        ramp[off] = int(round(c0[0] + (c1[0] - c0[0]) * f))
        ramp[off + 1] = int(round(c0[1] + (c1[1] - c0[1]) * f))
        ramp[off + 2] = int(round(c0[2] + (c1[2] - c0[2]) * f))

    horizon = int(h * 0.66)
    accent = stops[2]
    acc_row = b'\x00' + bytes((
        min(255, accent[0] + 24),
        min(255, accent[1] + 24),
        min(255, accent[2] + 20),
    )) * w
    rows = []
    for y in range(h):
        if horizon <= y < horizon + 2:
            rows.append(acc_row)
        else:
            off = y * 3
            rows.append(b'\x00' + bytes(ramp[off:off + w * 3]))
    raw = b''.join(rows)
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw, level=3)
    return b'\x89PNG\r\n\x1a\n' + _png_chunk(b'IHDR', ihdr) + _png_chunk(b'IDAT', idat) + _png_chunk(b'IEND', b'')


def _detect_mime(path, data):
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png'
    if data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    guessed, _ = mimetypes.guess_type(path)
    return guessed or 'image/png'


def _is_image_bytes(data):
    return (
        data[:8] == b'\x89PNG\r\n\x1a\n'
        or data[:3] == b'\xff\xd8\xff'
        or (data[:4] == b'RIFF' and data[8:12] == b'WEBP')
        or data[:4] == b'GIF8'
    )


def _endpoint(base_url, suffix):
    clean = base_url.rstrip('/')
    for known in ('/images/generations', '/images/edits'):
        if clean.endswith(known):
            clean = clean[:-len(known)]
            break
    return clean + suffix


def _build_multipart(fields, files, array_field=False):
    boundary = '----StudioCFormBoundary' + uuid.uuid4().hex
    parts = []
    for k, v in fields:
        parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n' % (boundary, k)).encode('utf-8'))
        parts.append(str(v).encode('utf-8') + b'\r\n')
    field_name = 'image[]' if (array_field or len(files) > 1) else 'image'
    for fname, mime, raw in files:
        safe_name = os.path.basename(fname).replace('"', '_')
        hdr = (
            '--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\n'
            'Content-Type: %s\r\n\r\n' % (boundary, field_name, safe_name, mime)
        )
        parts.append(hdr.encode('utf-8') + raw + b'\r\n')
    parts.append(('--%s--\r\n' % boundary).encode('utf-8'))
    return 'multipart/form-data; boundary=' + boundary, b''.join(parts)


def call_image_api(cfg, prompt, api_size, ref_paths, quality=None):
    prov = cfg['provider']
    no_proxy = cfg.get('no_proxy')
    if no_proxy is None:
        no_proxy = PROVIDER_DEFAULTS[prov]['direct_cn'] and not cfg['is_custom_base']
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if no_proxy else urllib.request.build_opener()
    headers = {
        'Authorization': 'Bearer ' + cfg['api_key'],
        'User-Agent': 'studioc-coverai/1.0',
    }
    headers.update(cfg.get('headers') or {})
    qval = quality or cfg.get('quality') or ''

    if ref_paths and prov == 'volcengine':
        url = _endpoint(cfg['base_url'], '/images/generations')
        imgs = []
        for rp in ref_paths:
            with open(rp, 'rb') as fh:
                raw = fh.read()
            mime = _detect_mime(rp, raw)
            imgs.append('data:%s;base64,%s' % (mime, base64.b64encode(raw).decode('ascii')))
        payload = {'model': cfg['model'], 'prompt': prompt, 'size': api_size, 'n': 1, 'image': imgs, 'response_format': 'b64_json'}
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    elif ref_paths:
        url = _endpoint(cfg['base_url'], '/images/edits')
        files = []
        for rp in ref_paths:
            with open(rp, 'rb') as fh:
                raw = fh.read()
            files.append((rp, _detect_mime(rp, raw), raw))
        fields = [('model', cfg['model']), ('prompt', prompt), ('size', api_size), ('n', '1')]
        if qval:
            fields.append(('quality', qval))
        use_arr = cfg['model'].startswith('gpt-image')
        ctype, body = _build_multipart(fields, files, array_field=use_arr)
        headers['Content-Type'] = ctype
    else:
        url = _endpoint(cfg['base_url'], '/images/generations')
        payload = {'model': cfg['model'], 'prompt': prompt, 'size': api_size, 'n': 1}
        if qval:
            payload['quality'] = qval
        if not (prov == 'openai' and cfg['model'].startswith('gpt-image')):
            payload['response_format'] = 'b64_json'
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'

    raw_resp = None
    last_err = ''
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, headers=headers, method='POST')
        try:
            with opener.open(req, timeout=300) as resp:
                raw_resp = resp.read()
            break
        except urllib.error.HTTPError as e:
            err_body = sanitize_text(e.read().decode('utf-8', 'replace')[:400], cfg)
            last_err = '生图接口返回 HTTP %d：%s' % (e.code, err_body)
            if e.code in (400, 401, 403, 404, 422) or attempt == 2:
                sys.exit(last_err)
        except (urllib.error.URLError, OSError) as e:
            last_err = '生图接口网络异常：%s' % sanitize_text(getattr(e, 'reason', e), cfg)
            if attempt == 2:
                sys.exit(last_err)
        time.sleep(3 * (attempt + 1))

    try:
        data = json.loads(raw_resp.decode('utf-8-sig'))
    except ValueError:
        sys.exit('生图接口返回的不是有效 JSON。')

    items = data.get('data')
    if not isinstance(items, list) or not items:
        items = (data.get('output') or {}).get('results')
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        sys.exit('生图接口未返回有效图片数据（缺少 data[0]）。')

    first = items[0]
    b64_val = first.get('b64_json')
    img_url = first.get('url')
    if isinstance(b64_val, str) and b64_val.strip():
        s = b64_val.strip()
        if ',' in s[:64] and s.startswith('data:'):
            s = s.split(',', 1)[1]
        try:
            img_bytes = base64.b64decode(s)
        except ValueError:
            sys.exit('生图接口返回的 b64_json 解码失败。')
    elif isinstance(img_url, str) and img_url.strip():
        dl_req = urllib.request.Request(img_url.strip(), headers={'User-Agent': 'studioc-coverai/1.0'})
        try:
            with opener.open(dl_req, timeout=120) as dl_resp:
                img_bytes = dl_resp.read()
        except Exception as e:
            sys.exit('下载生成图片失败：%s' % sanitize_text(e, cfg))
    else:
        sys.exit('生图接口返回中既无 b64_json 也无 url。')

    if not _is_image_bytes(img_bytes):
        sys.exit('返回内容不是有效图片格式（大小 %d 字节）。' % len(img_bytes))
    return img_bytes


def save_image_atomic(img_bytes, out_path, fit_size=None):
    out_abs = os.path.abspath(out_path)
    parent = os.path.dirname(out_abs)
    if parent:
        os.makedirs(parent, exist_ok=True)
    data = img_bytes
    if fit_size or (out_abs.lower().endswith('.png') and data[:8] != b'\x89PNG\r\n\x1a\n'):
        try:
            from PIL import Image, ImageOps
            resample = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', Image.BICUBIC)
            buf = io.BytesIO()
            with Image.open(io.BytesIO(data)) as im:
                if fit_size and im.size != fit_size:
                    im = ImageOps.fit(im.convert('RGB'), fit_size, method=resample, centering=(0.5, 0.35))
                fmt = 'JPEG' if out_abs.lower().endswith(('.jpg', '.jpeg')) else 'PNG'
                im.save(buf, format=fmt, **({'quality': 93, 'optimize': True} if fmt == 'JPEG' else {'optimize': True}))
            data = buf.getvalue()
        except Exception:
            pass
    tmp = '%s.%d.%x.tmp' % (out_abs, os.getpid(), int(time.time() * 1e6))
    try:
        with open(tmp, 'wb') as fh:
            fh.write(data)
        os.replace(tmp, out_abs)
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise
    return out_abs, len(data)


def register_source(proj, out_abs, for_raw, cfg):
    """按 Studio C 规范用 .sources.lock 原子登记 04-assets/sources.json（绝不写入 api_key/base_url）。"""
    proj_abs = os.path.abspath(proj)
    d = os.path.join(proj_abs, '04-assets')
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, 'sources.json')
    lk = os.path.join(d, '.sources.lock')
    stem = os.path.splitext(os.path.basename(out_abs))[0]
    item_id = re.sub(r'[\\/:*?"<>|\s]+', '_', stem).strip('_') or 'cover_ai'
    try:
        rel = os.path.relpath(out_abs, proj_abs).replace('\\', '/')
        if rel.startswith('../') or rel == '..':
            rel = out_abs.replace('\\', '/')
    except ValueError:
        rel = out_abs.replace('\\', '/')
    for_list = [x.strip() for x in (for_raw or '').split(',') if x.strip()]
    author = 'fake' if cfg['provider'] == 'fake' else ('%s/%s' % (cfg['provider'], cfg['model']))
    item = {
        'id': item_id,
        'file': rel,
        'kind': 'image',
        'for': for_list,
        'src_url': 'generated',
        'license': 'generated',
        'author': author,
        'note': AI_SOURCE_NOTE,
    }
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
    return p, item


def print_preview(cfg, aspect, size_str, api_size, ref_paths, quality=None):
    if ref_paths and cfg['provider'] == 'volcengine':
        endpoint_mode = 'JSON /images/generations（含 %d 张 base64 参考图）' % len(ref_paths)
    elif ref_paths:
        endpoint_mode = 'multipart /images/edits（含 %d 张参考图）' % len(ref_paths)
    else:
        endpoint_mode = 'JSON /images/generations（文生图）'
    size_line = '%s / %s' % (aspect, size_str)
    if api_size != size_str:
        size_line += '（接口请求尺寸：%s）' % api_size
    ref_line = '是（%d 张：%s）' % (len(ref_paths), '、'.join(os.path.basename(r) for r in ref_paths)) if ref_paths else '否'
    base_state = '自定义端点（已脱敏）' if cfg['is_custom_base'] else '默认官方端点'
    qval = quality or cfg.get('quality') or '默认'
    hdr_cnt = len(cfg.get('headers') or {})
    hdr_note = '，附 %d 项自定义请求头（已脱敏）' % hdr_cnt if hdr_cnt else ''
    print('=== AI 动作封面生成预览（未扣费、未发起网络请求）===')
    print('供应商：%s' % cfg['provider'])
    print('模型：%s | 画质：%s' % (cfg['model'], qval))
    print('画幅 / 尺寸：%s' % size_line)
    print('调用方式：%s | 接口地址：%s%s' % (endpoint_mode, base_state, hdr_note))
    print('身份 / 参考图：%s' % ref_line)
    print('生成张数：1 张')
    print('参考估价：%s' % cfg['price_hint'])
    print('配置来源：%s（密钥已脱敏）' % ' + '.join(cfg['sources']))
    print('未加 --yes，本次未发起网络请求、未产生费用。确认后请追加 --yes 重跑。')


def _infer_aspect_tag(w, h):
    if h <= 0:
        return '%dx%d' % (w, h)
    ratio = w / float(h)
    for name, (aw, ah) in ASPECT_SIZES.items():
        if abs(ratio - (aw / float(ah))) < 0.03:
            return name
    return '%dx%d' % (w, h)


def _ascii_only(text):
    cleaned = ''.join(ch if 32 <= ord(ch) < 127 else ' ' for ch in str(text or ''))
    return re.sub(r'\s+', ' ', cleaned).strip() or 'ITEM'


def _load_pil_font(ImageFont, size):
    bases = [os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts'), '/usr/share/fonts', '/System/Library/Fonts']
    for name in ('arialbd.ttf', 'consolab.ttf', 'DejaVuSans-Bold.ttf', 'segoeui.ttf', 'Helvetica.ttc'):
        for base in bases:
            fp = os.path.join(base, name)
            if os.path.isfile(fp):
                try:
                    return ImageFont.truetype(fp, size)
                except Exception:
                    pass
    return ImageFont.load_default()


def build_contact_sheet(image_paths, out_path, labels=None, thumb_w=160):
    """拼出含放大预览区 + 160px 手机缩略图真尺寸预览行的对比联系表（原子写盘）。"""
    if not image_paths:
        sys.exit('联系表至少需要 1 张图片')
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        sys.exit('拼联系表需要 Pillow，请先运行：pip install pillow')

    resample = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', Image.BICUBIC)
    max_w, pad, gap = 988, 20, 16
    thumb_w = max(80, min(320, int(thumb_w or 160)))
    imgs = []
    for idx, p in enumerate(image_paths):
        ap = os.path.abspath(p)
        if not os.path.isfile(ap):
            sys.exit('找不到待拼表图片：%s' % ap)
        with Image.open(ap) as raw_im:
            im = raw_im.convert('RGB')
        base_lbl = labels[idx] if (labels and idx < len(labels)) else chr(ord('A') + (idx % 26))
        tag = _ascii_only('%s %s (%dx%d)' % (base_lbl, _infer_aspect_tag(im.width, im.height), im.width, im.height))
        short_tag = _ascii_only('%s %s' % (base_lbl, _infer_aspect_tag(im.width, im.height)))
        imgs.append((tag, short_tag, im))

    cols = min(len(imgs), 3)
    card_w = (max_w - 2 * pad - (cols - 1) * gap) // cols
    lbl_h = 26
    top_rows = []
    for i in range(0, len(imgs), cols):
        chunk = imgs[i:i + cols]
        resized = [
            (tag, im.resize((card_w, max(1, int(round(im.height * card_w / float(im.width))))), resample))
            for tag, _, im in chunk
        ]
        row_h = max(im.height for _, im in resized) + lbl_h
        top_rows.append((row_h, resized))

    thumbs_per_row = max(1, (max_w - 2 * pad + gap) // (thumb_w + gap))
    thumb_rows = []
    for i in range(0, len(imgs), thumbs_per_row):
        chunk = imgs[i:i + thumbs_per_row]
        resized = [
            (stag, im.resize((thumb_w, max(1, int(round(im.height * thumb_w / float(im.width))))), resample))
            for _, stag, im in chunk
        ]
        row_h = max(im.height for _, im in resized) + 22
        thumb_rows.append((row_h, resized))

    header_h, div_h = 34, 42
    total_h = (
        pad + header_h + sum(rh for rh, _ in top_rows) + gap * max(0, len(top_rows) - 1)
        + div_h + sum(rh for rh, _ in thumb_rows) + gap * max(0, len(thumb_rows) - 1) + pad
    )
    sheet = Image.new('RGB', (max_w, total_h), (18, 21, 28))
    draw = ImageDraw.Draw(sheet)
    f_hdr, f_lbl = _load_pil_font(ImageFont, 16), _load_pil_font(ImageFont, 14)

    draw.text((pad, pad), 'COVER COMPARISON SHEET (FULL PREVIEW)', fill=(235, 240, 248), font=f_hdr)
    y = pad + header_h
    for row_h, items in top_rows:
        x = pad
        for tag, im in items:
            draw.rectangle([x, y, x + card_w, y + lbl_h - 4], fill=(34, 40, 52))
            draw.text((x + 8, y + 4), tag, fill=(255, 224, 102), font=f_lbl)
            sheet.paste(im, (x, y + lbl_h))
            x += card_w + gap
        y += row_h + gap

    y += 6
    draw.line([(pad, y), (max_w - pad, y)], fill=(60, 68, 84), width=1)
    draw.text((pad, y + 10), 'MOBILE THUMBNAIL PREVIEW (%dpx TRUE WIDTH)' % thumb_w, fill=(168, 182, 204), font=f_hdr)
    y += div_h - 6
    for row_h, items in thumb_rows:
        x = pad
        for stag, im in items:
            sheet.paste(im, (x, y))
            draw.text((x + 2, y + im.height + 4), stag, fill=(210, 220, 236), font=f_lbl)
            x += thumb_w + gap
        y += row_h + gap

    out_abs = os.path.abspath(out_path)
    parent = os.path.dirname(out_abs)
    if parent:
        os.makedirs(parent, exist_ok=True)
    buf = io.BytesIO()
    fmt = 'JPEG' if out_abs.lower().endswith(('.jpg', '.jpeg')) else 'PNG'
    sheet.save(buf, format=fmt, **({'quality': 92, 'optimize': True} if fmt == 'JPEG' else {'optimize': True}))
    tmp = '%s.%d.%x.tmp' % (out_abs, os.getpid(), int(time.time() * 1e6))
    try:
        with open(tmp, 'wb') as fh:
            fh.write(buf.getvalue())
        os.replace(tmp, out_abs)
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise
    return {'out': out_abs.replace('\\', '/'), 'size': [sheet.width, sheet.height], 'count': len(imgs), 'thumb_width': thumb_w}


def cmd_sheet(argv):
    ap = argparse.ArgumentParser(
        prog='gen_cover.py sheet',
        description='将多张封面拼成含 160px 手机缩略图真尺寸预览行的对比联系表（宽 <= 988px）',
    )
    ap.add_argument('--images', nargs='+', required=True, help='待对比的封面图片路径列表')
    ap.add_argument('--out', required=True, help='输出联系表路径（如 sheet.jpg）')
    ap.add_argument('--labels', nargs='+', default=None, help='自定义纯 ASCII 标签（默认 A B C ...）')
    ap.add_argument('--thumb-width', type=int, default=160, help='手机缩略图预览行真像素宽度（默认 160）')
    ap.add_argument('--json', action='store_true', help='以 JSON 格式输出联系表元信息')
    a = ap.parse_args(argv)

    info = build_contact_sheet(a.images, a.out, labels=a.labels, thumb_w=a.thumb_width)
    if a.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print('已生成对比联系表：%s（%dx%d，共 %d 张，手机缩略图行宽 %dpx）'
              % (info['out'], info['size'][0], info['size'][1], info['count'], info['thumb_width']))


def cmd_generate(argv):
    ap = argparse.ArgumentParser(
        description='生成 AI 动作感视频封面（支持防误扣费预览、三层本机配置、--model 覆盖、sources.json 原子登记与联系表）；'
                    '多图拼表请运行：python gen_cover.py sheet --images <图1> <图2> --out <sheet.jpg>',
    )
    ap.add_argument('--prompt', required=True, help='动作感封面提示词（含画幅、身份分工、动作接触点、服装场景与逐字文字/无字要求）')
    ap.add_argument('--out', required=True, help='输出 PNG/JPG 路径')
    ap.add_argument('--ref', action='extend', nargs='+', default=[], help='身份原照 / 修改底图 / 参考图路径，可传多张')
    ap.add_argument('--aspect', default=None, help='画幅比例，默认 3:4（支持 3:4/9:16/4:3/16:9/1:1/4:5 等）')
    ap.add_argument('--size', default=None, help='像素尺寸，如 1080x1440（不填按 --aspect 自动映射）')
    ap.add_argument('--provider', choices=VALID_PROVIDERS, default=None, help='供应商：volcengine / bailian / openai / fake')
    ap.add_argument('--model', default=None, help='临时覆盖模型名（如 gpt-image-2.6，优先级高于环境变量与配置文件）')
    ap.add_argument('--quality', default=None, help='画质档位（如 high / medium / low，可选）')
    ap.add_argument('--fit', action='store_true', help='生成后按目标 --aspect/--size 居中偏上智能裁成精确像素尺寸')
    ap.add_argument('--project', default=None, help='Studio C 项目目录；传入后成功落盘自动原子登记 04-assets/sources.json')
    ap.add_argument('--for', dest='for_', default='cover', help='登记到 sources.json 的 for 字段，默认 cover')
    ap.add_argument('--sheet', default=None, help='生成后顺手输出一张含 160px 手机缩略图行的预览联系表路径（如 sheet.jpg）')
    ap.add_argument('--yes', action='store_true', help='确认费用并实际调用远程生图接口')
    a = ap.parse_args(argv)

    prompt = a.prompt.strip()
    if not prompt:
        sys.exit('--prompt 不能为空')
    ref_paths = [os.path.abspath(p) for p in a.ref]
    for rp in ref_paths:
        if not os.path.isfile(rp):
            sys.exit('找不到参考图：%s' % rp)

    aspect, w, h, size_str = parse_size(a.aspect, a.size)
    cfg = resolve_config(a.provider, cli_model=a.model)

    if cfg['provider'] == 'fake':
        png_bytes = make_fake_png(w, h, prompt)
        out_abs, nbytes = save_image_atomic(png_bytes, a.out, fit_size=(w, h) if a.fit else None)
        reg_note = ''
        if a.project:
            register_source(a.project, out_abs, a.for_, cfg)
            reg_note = '，已原子登记进 04-assets/sources.json（src_url=generated）'
        sheet_note = ''
        if a.sheet:
            sinfo = build_contact_sheet([out_abs], a.sheet)
            sheet_note = '，已输出缩略图预览表：%s' % sinfo['out']
        print('已生成本地占位封面（fake 模式，0 元、未联网）：%s（%dx%d，%d KB）%s%s'
              % (out_abs.replace('\\', '/'), w, h, max(1, nbytes // 1024), reg_note, sheet_note))
        return

    if not cfg['api_key']:
        exit_missing_key(cfg)

    api_size = resolve_api_size(cfg['provider'], cfg['model'], w, h)
    if not a.yes:
        print_preview(cfg, aspect, size_str, api_size, ref_paths, quality=a.quality)
        sys.exit(2)

    img_bytes = call_image_api(cfg, prompt, api_size, ref_paths, quality=a.quality)
    out_abs, nbytes = save_image_atomic(img_bytes, a.out, fit_size=(w, h) if a.fit else None)
    reg_note = ''
    if a.project:
        register_source(a.project, out_abs, a.for_, cfg)
        reg_note = '，已原子登记进 04-assets/sources.json（src_url=generated）'
    sheet_note = ''
    if a.sheet:
        sinfo = build_contact_sheet([out_abs], a.sheet)
        sheet_note = '，已输出缩略图预览表：%s' % sinfo['out']
    print('已生成动作封面：%s（%d KB，%s / %s）%s%s'
          % (out_abs.replace('\\', '/'), max(1, nbytes // 1024), cfg['provider'], cfg['model'], reg_note, sheet_note))


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')

    args = sys.argv[1:] if argv is None else list(argv)
    if args and args[0] == 'sheet':
        cmd_sheet(args[1:])
        return
    cmd_generate(args)


if __name__ == '__main__':
    main()
