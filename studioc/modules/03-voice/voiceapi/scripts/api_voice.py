# -*- coding: utf-8 -*-
"""正式配音（voiceapi 2.0）：调语音合成接口，把 02-script/script.json 念成 03-voice/voice.wav + words.json。

  python api_voice.py <项目> [--mode take|lines] [--voice 音色] [--rate 语速] [--style 语气] [--tighten 句间,句内]
                      [--pause 句子id=秒 ...] [--chunk 字数] [--asr] [--no-norm] [--redo] [--allow-voice] [--yes]
  python api_voice.py --init      # 在本机配置目录（仓库外）写一份空白配置模板，不覆盖已有的
  python api_voice.py --check     # 只查配置和依赖，不调接口、不花钱

默认 --mode take（整篇合成）：
- 整篇一次合成，不按句拆开再拼、不加固定静音。稿子长时按句子边界分段（每段不超过 --chunk 字，默认 500），段间只留 0.12 秒。
- 合成后用接口的逐字时间；接口没给（2.0 音色常见），就整条用 faster-whisper 识别，逐字对到 script.json 的 text 上，
  落在静音里的字挪到声音回来的那一刻。
- 缓存按「这段念什么 + 音色参数」算：只改了几句时，只有这几句所在的段重新合成、重新计费。
- 句间停顿就是配音里自然的停顿。要更紧加 --tighten 句间,句内（只剪静音，不剪字、不变速）；
  某句后面要留长停顿，在 script.json 那句写 x_pause（秒），或者命令行 --pause l05=0.7。
--mode lines：一句合成一次再拼（句间固定 --gap 秒，单句可写 x_gap），只在整篇合成不合适时用。

调接口会用掉用户的额度。不加 --yes 只报这次要合成几段、多少字，退出码 2，不调接口。

配置（优先级从高到低）。密钥只放这些地方，绝不写进项目文件、对话或仓库：
  1. 命令行参数（不收密钥）
  2. 环境变量：STUDIOC_TTS_KEY（兼容 DOUBAO_API_KEY、VOLC_TTS_KEY）；旧版控制台 DOUBAO_APP_ID + DOUBAO_ACCESS_KEY；
     STUDIOC_TTS_VOICE（兼容 DOUBAO_VOICE）、STUDIOC_TTS_RESOURCE（兼容 DOUBAO_RESOURCE）、STUDIOC_TTS_RATE、
     STUDIOC_OWN_VOICES（逗号分隔）、STUDIOC_TTS_PROVIDER
  3. 本机配置文件（仓库外）：Windows %LOCALAPPDATA%\\studioc\\voice_api.json；macOS / Linux ~/.config/studioc/voice_api.json
  4. 同目录 scripts/local.json（已加入 .gitignore）
仓库里只放字段全空的 scripts/local.example.json。

音色只用用户本人的声音，或者拿到本人授权的声音：音色 ID 要先登记进 own_voices 才会合成。
"""
import argparse, array, base64, difflib, hashlib, json, math, os, re, subprocess, sys, time, uuid, wave
import urllib.error, urllib.request

VERSION = '2.0.0'
SR = 48000
HEAD = 0.1          # 整条配音开头留的空白（加上首字前本来的气口，约 0.15 秒）
TAIL = 0.5
CHUNK_GAP = 0.12    # 分段合成时段与段之间的间隔（paper 规矩：不超过 0.15 秒）
CHUNK_CHARS = 500
PUN = set('，。？！、；：,.?!;:“”"‘’「」『』（）()《》【】[]/~～…—- 　%‰$¥€£+％＄￥＋')
SOFT = set('，、；：,;:')
CN = dict(zip('0123456789', '零一二三四五六七八九'))
VAD_PARAMS = {'min_silence_duration_ms': 300, 'speech_pad_ms': 150}
DOUBAO_URL = 'https://openspeech.bytedance.com/api/v3/tts/unidirectional'
HERE = os.path.dirname(os.path.abspath(__file__))


class Stop(Exception):
    """接口拒绝了（鉴权、音色、额度、文本），重试也没用"""


def silence(sec):
    return b'\x00\x00' * int(round(sec * SR))


def cnt(s):
    return sum(1 for c in s if c not in PUN and not c.isspace())


def h12(obj):
    return hashlib.md5(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:12]


# ---------- 配置：命令行 > 环境变量 > 本机 voice_api.json > 同目录 local.json ----------
FIELDS = ('provider', 'api_key', 'app_id', 'access_key', 'voice', 'resource', 'rate', 'style', 'model', 'own_voices', 'chunk')
SECRET = ('api_key', 'app_id', 'access_key')
TEMPLATE = {
    'provider': 'doubao',
    'api_key': '',
    'app_id': '',
    'access_key': '',
    'voice': '',
    'resource': '',
    'rate': 0,
    'style': '',
    'own_voices': [],
}


def user_cfg_path():
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    else:
        base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    return os.path.join(base, 'studioc', 'voice_api.json')


def local_cfg_path():
    return os.path.join(HERE, 'local.json')


def _clean(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for k in FIELDS:
        v = raw.get(k)
        if k == 'own_voices':
            if isinstance(v, str):
                v = [x.strip() for x in v.split(',') if x.strip()]
            if isinstance(v, list):
                v = [str(x).strip() for x in v if str(x).strip()]
                if v:
                    out[k] = v
            continue
        if v is None or isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            out[k] = v
        elif isinstance(v, str) and v.strip():
            out[k] = v.strip()
    return out


def _read_file(path, label):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding='utf-8-sig') as f:
            raw = json.load(f)
    except (OSError, ValueError):
        sys.exit('配置文件读不了（%s：%s）：检查 JSON 格式和 UTF-8 编码。' % (label, path))
    if not isinstance(raw, dict):
        sys.exit('配置文件最外层要是 {}（%s：%s）' % (label, path))
    return raw


def _env():
    def e(*names):
        for n in names:
            v = (os.environ.get(n) or '').strip()
            if v:
                return v
        return ''
    raw = {'provider': e('STUDIOC_TTS_PROVIDER'),
           'api_key': e('STUDIOC_TTS_KEY', 'DOUBAO_API_KEY', 'VOLC_TTS_KEY'),
           'app_id': e('DOUBAO_APP_ID'), 'access_key': e('DOUBAO_ACCESS_KEY'),
           'voice': e('STUDIOC_TTS_VOICE', 'DOUBAO_VOICE'),
           'resource': e('STUDIOC_TTS_RESOURCE', 'DOUBAO_RESOURCE'),
           'rate': e('STUDIOC_TTS_RATE'), 'own_voices': e('STUDIOC_OWN_VOICES')}
    if raw['rate']:
        try:
            raw['rate'] = int(raw['rate'])
        except ValueError:
            sys.exit('环境变量 STUDIOC_TTS_RATE 要是整数（-50 到 100）')
    return raw


def load_cfg(a):
    """返回 (合并后的配置, 每个字段来自哪一层)。配置文件里可以按接口名分小节（"doubao": {...}），会合进来。"""
    layers = [('同目录 local.json', _read_file(local_cfg_path(), 'local.json')),
              ('本机 voice_api.json', _read_file(user_cfg_path(), 'voice_api.json')),
              ('环境变量', _env()),
              ('命令行', {'provider': a.provider, 'voice': a.voice, 'resource': a.resource, 'rate': a.rate,
                         'style': a.style, 'model': a.model, 'chunk': a.chunk})]
    cfg, src = {'provider': 'doubao'}, {'provider': '默认'}
    for label, raw in layers:
        c = _clean(raw)
        if c.get('provider'):
            cfg['provider'], src['provider'] = c['provider'], label
    prov = cfg['provider']
    for label, raw in layers:
        merged = dict(raw)
        if isinstance(merged.get(prov), dict):
            merged.update(merged[prov])
        for k, v in _clean(merged).items():
            if k != 'provider':
                cfg[k], src[k] = v, label
    if 'rate' in cfg:
        try:
            cfg['rate'] = int(cfg['rate'])
        except (TypeError, ValueError):
            sys.exit('rate（语速）要是整数，-50 到 100（来自%s）' % src['rate'])
        if not -50 <= cfg['rate'] <= 100:
            sys.exit('rate（语速）要在 -50 到 100 之间，现在是 %d（来自%s）' % (cfg['rate'], src['rate']))
    return cfg, src


def mask(v):
    v = str(v)
    return '***' if len(v) <= 8 else v[:3] + '…' + v[-2:]


def need_cfg_msg(miss):
    return ('配音接口还缺：\n  - ' + '\n  - '.join(miss) +
            '\n\n放到下面任一处（密钥不要贴进对话，也不要写进项目文件或仓库）：\n'
            '  1. 本机配置文件（推荐，在仓库外）：%s\n'
            '     先跑 python api_voice.py --init 生成空白模板，再用记事本填\n'
            '  2. 环境变量：STUDIOC_TTS_KEY、STUDIOC_TTS_VOICE、STUDIOC_OWN_VOICES（旧名 DOUBAO_API_KEY、DOUBAO_VOICE 也认）\n'
            '  3. 同目录 scripts/local.json（已被 .gitignore 忽略）\n'
            '填完跑 python api_voice.py --check 看齐没齐。' % user_cfg_path())


# ---------- 接口：一家一个 setup 加一个合成函数 ----------
# setup(cfg) → (运行参数, 缺的配置列表)；下划线开头的键是密钥，不进缓存键，也不写进文件。
# 合成函数 (text, run, sid) → (16 位单声道 48k PCM, [(字或词, 起秒, 止秒)] 或 None, 计费字数或 None)

def doubao_setup(cfg):
    voice, key = cfg.get('voice'), cfg.get('api_key')
    app, ak = cfg.get('app_id'), cfg.get('access_key')
    miss = []
    if not voice:
        miss.append('音色 voice：火山引擎控制台里的音色 ID（用本人声音复刻的音色以 S_ 开头）')
    if not key and not (app and ak):
        miss.append('密钥 api_key：火山引擎新版控制台的 API Key（旧版控制台改填 app_id 和 access_key）')
    if miss:
        return None, miss
    res = cfg.get('resource') or ('seed-icl-2.0' if voice.startswith('S_') else 'seed-tts-2.0')
    auth = {'X-Api-Key': key} if key else {'X-Api-App-Id': app, 'X-Api-Access-Key': ak}
    return {'voice': voice, 'resource': res, 'rate': int(cfg.get('rate') or 0), 'style': cfg.get('style'),
            'model': cfg.get('model'), '_auth': auth}, []


def doubao(text, run, sid):
    """火山引擎豆包语音合成 V3，HTTP 单向流式：https://www.volcengine.com/docs/6561/1598757
    开 enable_subtitle 要逐字时间；不是每个音色都给（2.0 音色常常不给），没给的交给语音识别。"""
    p = {'text': text, 'speaker': run['voice'],
         'audio_params': {'format': 'pcm', 'sample_rate': SR, 'speech_rate': run['rate'], 'enable_subtitle': True}}
    if run.get('model'):
        p['model'] = run['model']
    if run.get('style'):
        p['additions'] = json.dumps({'context_texts': [run['style']]}, ensure_ascii=False)
    h = dict(run['_auth'])
    h.update({'X-Api-Resource-Id': run['resource'], 'X-Api-Request-Id': str(uuid.uuid4()),
              'X-Control-Require-Usage-Tokens-Return': 'text_words', 'Content-Type': 'application/json'})
    req = urllib.request.Request(DOUBAO_URL, json.dumps({'user': {'uid': 'studioc'}, 'req_params': p}).encode('utf-8'), h)
    try:
        r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=300)   # 国内接口，直连
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace')[:300]
        if e.code in (400, 401, 403):
            raise Stop('HTTP %d：%s（检查密钥、资源 ID 和音色）' % (e.code, body))
        raise RuntimeError('HTTP %d：%s' % (e.code, body))
    pcm, words, used = bytearray(), [], None
    with r:
        for line in r:
            line = line.strip()
            if not line:
                continue
            j = json.loads(line)
            code = j.get('code')
            if code == 20000000:                     # 合成结束；字幕可能比结束包晚到，接着读到流结束
                used = (j.get('usage') or {}).get('text_words')
                continue
            if code not in (0, None):
                msg = '%s %s' % (code, j.get('message'))
                if code == 45000000:
                    raise Stop('音色鉴权失败（%s）：音色 ID 和资源 ID 对不上（本人声音复刻的 2.0 音色用 seed-icl-2.0），或者音色没开通' % msg)
                if 40000000 <= code < 50000000:
                    raise Stop('接口拒绝了：%s' % msg)
                raise RuntimeError(msg)
            if j.get('data'):
                pcm += base64.b64decode(j['data'])
            for w in (j.get('sentence') or {}).get('words') or []:
                words.append((w.get('word', ''), float(w['startTime']), float(w['endTime'])))
    if not pcm:
        raise RuntimeError('接口没返回音频')
    words.sort(key=lambda w: w[1])
    dur = len(pcm) / 2 / SR
    if words and words[-1][2] > dur * 3 + 1:        # 万一单位是毫秒
        words = [(w, s / 1000, e / 1000) for w, s, e in words]
    return bytes(pcm), words or None, used


def fake_setup(cfg):
    d = os.environ.get('STUDIOC_FAKE_TTS_DIR') or os.environ.get('STUDIO_FAKE_TTS_DIR')
    run = {'voice': 'fake', 'rate': int(cfg.get('rate') or 0)}
    if d:
        run['dir'] = os.path.abspath(d)          # 进缓存键：换了测试音频目录就重做
    return run, []


def fake(text, run, sid):
    """只用来测流程，不花钱：每个字 0.2 秒的音，字幕时间照着给。
    设了环境变量 STUDIOC_FAKE_TTS_DIR（兼容 STUDIO_FAKE_TTS_DIR），就改读那个文件夹里的 <段或句子 id>.*，
    不给字幕时间，走语音识别（可以放一条 edge-tts 念的真人声来测对齐）。"""
    d = os.environ.get('STUDIOC_FAKE_TTS_DIR') or os.environ.get('STUDIO_FAKE_TTS_DIR')
    if d:
        f = next((os.path.join(d, n) for n in sorted(os.listdir(d))
                  if os.path.splitext(n)[0] == sid and os.path.splitext(n)[1].lower() in ('.wav', '.mp3', '.m4a', '.flac')), None)
        if not f:
            raise Stop('%s 里没有 %s 的音频' % (d, sid))
        return subprocess.run(['ffmpeg', '-v', 'error', '-i', f, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'],
                              capture_output=True, check=True).stdout, None, None
    tone = array.array('h', (int(6000 * math.sin(2 * math.pi * 220 * i / SR)) for i in range(int(0.2 * SR)))).tobytes()
    pcm, words, t = bytearray(silence(0.4)), [], 0.4
    for c in text:
        if c in PUN:
            gap = 0.35 if c in '。？！?!.' else 0.15
            pcm += silence(gap)
            t += gap
        else:
            pcm += tone
            words.append((c, t, t + 0.2))
            t += 0.2
    pcm += silence(0.4)
    return bytes(pcm), words, cnt(text)


PROVIDERS = {'doubao': (doubao_setup, doubao), 'fake': (fake_setup, fake)}


def guard_voice(prov, cfg, run, allow):
    """paper 规矩：每次都核对音色，不是登记过的本人（或已授权）音色就停下"""
    if prov == 'fake':
        return
    v, own = run['voice'], cfg.get('own_voices') or []
    if v in own:
        print('音色 %s（已登记为本人或已授权的音色），资源 %s' % (v, run.get('resource', '-')))
        return
    if allow:
        print('注意：音色 %s 没登记在 own_voices 里，这次按 --allow-voice 照常合成。务必确认它是本人声音，或已拿到书面授权。' % v)
        return
    sys.exit('音色 %s 还没登记成本人（或已授权）的音色，先停下。\n'
             '先问用户：这个音色是不是用他本人的声音复刻的，或者拿到了声音主人的书面授权。\n'
             '确认后把它加进 %s 的 own_voices（或环境变量 STUDIOC_OWN_VOICES），再跑。' % (v, user_cfg_path()))


# ---------- 识别、音量 ----------
_M = {}


def asr(pcm):
    """faster-whisper 逐词识别，返回 [(词, 起, 止)]。有显卡用显卡，跑不了改用 CPU。"""
    import numpy as np
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit('接口没给逐字时间，要用 faster-whisper 对齐：pip install faster-whisper')
    x = np.frombuffer(pcm[:len(pcm) // 6 * 6], np.int16).astype(np.float32) / 32768
    x = x.reshape(-1, 3).mean(1)                    # 48k 降到 16k，识别够用
    for dev, ct in (('cuda', 'float16'), ('cpu', 'int8')):
        if _M.get('bad') == dev:
            continue
        try:
            if _M.get('dev') != dev:
                _M.update(m=WhisperModel(os.environ.get('WHISPER_MODEL', 'large-v3'), device=dev, compute_type=ct), dev=dev)
            # 不能把稿子当 initial_prompt：whisper 会以为那些话已经说过，整段跳过
            segs, _ = _M['m'].transcribe(x, language='zh', word_timestamps=True, beam_size=5,
                                         condition_on_previous_text=False, initial_prompt='以下是普通话的句子。',
                                         vad_filter=True, vad_parameters=VAD_PARAMS)
            return [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in s.words if w.word.strip()]
        except Exception as e:
            if dev == 'cpu':
                raise
            _M['bad'] = dev
            _M.pop('dev', None)
            print('显卡跑不了（%s），改用 CPU' % str(e).splitlines()[0][:100])


def snap(words, pcm):
    """whisper 常把词前的停顿算进这个词里；按音量把词的起点挪到真正出声的地方"""
    import numpy as np
    hop = SR // 100                                   # 10 毫秒一帧
    n = len(pcm) // 2 // hop
    if not n:
        return words
    x = np.frombuffer(pcm[:n * hop * 2], np.int16).astype(np.float32).reshape(n, hop)
    rms = np.sqrt((x ** 2).mean(1))
    voiced = rms > max(rms.max() * 0.03, 30)          # 比最响处低 30 dB 左右算没出声
    out = []
    for w, s, e in words:
        i, j = int(s * 100), min(int(e * 100), n)
        k = i
        while k < j - 5 and not voiced[k]:
            k += 1
        out.append((w, round(max(s, k / 100 - 0.02), 3) if k - i >= 8 else s, e))
    return out


def pcm_np(pcm):
    import numpy as np
    return np.frombuffer(bytes(pcm[:len(pcm) // 2 * 2]), np.int16).astype(np.float64) / 32768


def energy_db(y, win=0.03):
    """滑动能量（dB），用累加和算，长音频也快"""
    import numpy as np
    w = max(1, int(win * SR))
    if len(y) <= w:
        return np.full(len(y), -120.0)
    c = np.concatenate(([0.0], np.cumsum(y * y)))
    ms = (c[w:] - c[:-w]) / w
    pad_l = w // 2
    ms = np.concatenate((np.full(pad_l, ms[0]), ms, np.full(len(y) - len(ms) - pad_l, ms[-1])))
    return 10 * np.log10(np.maximum(ms, 0) + 1e-18)


def quiet_runs(y, min_len):
    """比说话时 p95 能量低 25dB 的地方算静音；返回长度 ≥ min_len 秒的静音段 [(起, 止)]"""
    import numpy as np
    e = energy_db(y)
    loud = e[e > -60]
    if not len(loud):
        return []
    q = e < np.percentile(loud, 95) - 25
    d = np.diff(np.concatenate(([0], q.astype(np.int8), [0])))
    st, en = np.where(d == 1)[0], np.where(d == -1)[0]
    return [(s / SR, t / SR) for s, t in zip(st, en) if (t - s) / SR >= min_len]


def trim_edges(pcm):
    """切掉一段合成音频首尾的空白（首字前留 0.05 秒、尾字后留 0.12 秒），中间一点不动"""
    y = pcm_np(pcm)
    dur = len(y) / SR
    runs = quiet_runs(y, 0.05)
    a0, b0 = 0.0, dur
    if runs and runs[0][0] <= 0.01:
        a0 = max(0.0, runs[0][1] - 0.05)
    if runs and runs[-1][1] >= dur - 0.01:
        b0 = min(dur, runs[-1][0] + 0.12)
    if b0 - a0 < 0.1:
        a0, b0 = 0.0, dur
    return a0, b0


def micro_fade(pcm_bytes, ms=8, sr=SR):
    """首尾做线性微淡入淡出（默认 8ms），消除硬切爆音。"""
    n_samples = len(pcm_bytes) // 2
    if n_samples < 2:
        return pcm_bytes
    fade = min(int(round(sr * ms / 1000.0)), n_samples // 2)
    if fade <= 0:
        return pcm_bytes
    samples = array.array('h')
    samples.frombytes(pcm_bytes[:n_samples * 2])
    for i in range(fade):
        g = i / fade
        samples[i] = int(round(samples[i] * g))
        samples[n_samples - 1 - i] = int(round(samples[n_samples - 1 - i] * g))
    return samples.tobytes()


def measure_lufs(wav_path):
    """用 ffmpeg ebur128 测积分响度（LUFS），缺 ffmpeg 或静音时返回 None。"""
    try:
        r = subprocess.run(
            ['ffmpeg', '-hide_banner', '-nostats', '-i', wav_path, '-af', 'ebur128=peak=true', '-f', 'null', '-'],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
        )
    except FileNotFoundError:
        return None
    if r.returncode != 0:
        return None
    vals = re.findall(r'I:\s+(-?[\d.]+)\s+LUFS', r.stderr)
    return round(float(vals[-1]), 1) if vals else None


def normalize_voice(wav_path, target_i=-16.0, target_tp=-1.5, do_norm=True):
    """两遍 loudnorm 统一到标准人声响度（-16 LUFS / -1.5 dBTP，48kHz 单声道），返回实测 LUFS。线性增益，时间不变。"""
    if not do_norm:
        return measure_lufs(wav_path)
    try:
        p1 = subprocess.run(
            ['ffmpeg', '-hide_banner', '-i', wav_path,
             '-af', 'loudnorm=I=%.1f:TP=%.1f:LRA=11:print_format=json' % (target_i, target_tp),
             '-f', 'null', '-'],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
        )
    except FileNotFoundError:
        return None
    if p1.returncode != 0:
        return measure_lufs(wav_path)
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', p1.stderr, re.S)
    if not m:
        return measure_lufs(wav_path)
    try:
        j = json.loads(m.group(0))
        keys = ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset')
        if not all(math.isfinite(float(j[k])) for k in keys):
            return measure_lufs(wav_path)
    except (ValueError, KeyError, TypeError):
        return measure_lufs(wav_path)
    af = (
        'loudnorm=I=%.1f:TP=%.1f:LRA=11:measured_I=%s:measured_TP=%s:'
        'measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true'
        % (target_i, target_tp, j['input_i'], j['input_tp'],
           j['input_lra'], j['input_thresh'], j['target_offset'])
    )
    tmp = wav_path + '.norm.wav'
    p2 = subprocess.run(
        ['ffmpeg', '-v', 'error', '-y', '-i', wav_path, '-af', af,
         '-ac', '1', '-ar', str(SR), '-c:a', 'pcm_s16le', tmp],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    if p2.returncode == 0 and os.path.exists(tmp):
        os.replace(tmp, wav_path)
    elif os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
    return measure_lufs(wav_path)


# ---------- 对齐 ----------
def norm(c):
    return CN.get(c, c).lower()


def spread(words):
    """词摊成一个字一个时刻，标点不算"""
    out = []
    for w, a, b in words:
        cs = [c for c in w if c not in PUN and not c.isspace()]
        d = (b - a) / len(cs) if cs else 0
        out += [(c, a + i * d, a + (i + 1) * d) for i, c in enumerate(cs)]
    return out


def align(text, spoken, t0, t1):
    """念出来的字对到字幕 text 的每个字上（念法和写法不同时，比如 7% 和 百分之七；阿拉伯数字按中文读法比）。
    对不上的按前后平分。返回 ([[字, 起, 止], ...], 插值的字的位置)。"""
    idx = [i for i, c in enumerate(text) if c not in PUN and not c.isspace()]
    T = [None] * len(text)
    sm = difflib.SequenceMatcher(None, [norm(text[i]) for i in idx], [norm(s[0]) for s in spoken], autojunk=False)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            T[idx[blk.a + k]] = spoken[blk.b + k][1:]
    missed = [i for i in idx if T[i] is None]
    k = 0
    while k < len(idx):
        if T[idx[k]] is not None:
            k += 1
            continue
        j = k
        while j < len(idx) and T[idx[j]] is None:
            j += 1
        lo = T[idx[k - 1]][1] if k > 0 else t0
        hi = T[idx[j]][0] if j < len(idx) else t1
        d = max(hi - lo, 0.0) / (j - k)
        for m in range(j - k):
            T[idx[k + m]] = (lo + m * d, lo + (m + 1) * d)
        k = j
    out, prev = [], t0
    for c, tt in zip(text, T):
        if tt is None:                       # 标点：落在前一个字说完的时刻
            out.append([c, round(prev, 3), round(prev, 3)])
        else:
            out.append([c, round(tt[0], 3), round(tt[1], 3)])
            prev = tt[1]
    return out, missed


def align_take(lines, words, y, dur):
    """整条配音的逐字时间 → 每句 {id, text, start, end, chars}。照 paper 的 voice_timeline：
    落在静音里的字（识别常把停顿后第一个字放早 0.13–0.58 秒）挪到声音回来的那一刻；字的结束时刻不越过下一个字和静音。"""
    full = ''.join(l['text'] for l in lines)
    chars, missed = align(full, spread(words), 0.0, dur)
    isp = [c in PUN or c.isspace() for c in full]
    nonp = [i for i in range(len(full)) if not isp[i]]
    st = [c[1] for c in chars]
    en = [c[2] for c in chars]
    runs = quiet_runs(y, 0.08)
    heads, k = set(), 0
    for l in lines:
        first = True
        for i in range(k, k + len(l['text'])):
            if isp[i]:
                first = first or full[i] in SOFT
                continue
            if first:
                heads.add(i)
                first = False
        k += len(l['text'])
    moved = 0
    for p, i in enumerate(nonp):
        x = st[i]
        nx = st[nonp[p + 1]] if p + 1 < len(nonp) else x + 1
        for a0, a1 in runs:
            if a0 > x + .4:
                break
            if (a0 + .02 < x < a1) or (i in heads and x - .03 <= a0 <= x + .4 and a0 <= nx + .02):
                if a1 > x:
                    st[i] = a1
                    moved += 1
                break
    for p in range(1, len(nonp)):                     # 不倒序；挤在一起的字至少隔 0.04 秒
        i, j = nonp[p], nonp[p - 1]
        if st[i] < st[j] + .04:
            st[i] = st[j] + .04
    for p, i in enumerate(nonp):
        st[i] = min(max(st[i], 0.0), dur)
        nxt = st[nonp[p + 1]] if p + 1 < len(nonp) else dur
        e = max(en[i], st[i] + .05)
        for a0, a1 in runs:
            if st[i] + .05 < a0 < e:
                e = a0
                break
        en[i] = max(st[i], min(e, nxt, dur))
    prev = None
    k = 0
    for li, l in enumerate(lines):                    # 句尾字：识别常把念法长的词（「7%」念「百分之七」）给短，延到后面第一段静音开始
        n = len(l['text'])
        ids = [i for i in range(k, k + n) if not isp[i]]
        k += n
        if not ids:
            continue
        last = ids[-1]
        nxt = st[next((i for i in range(k, len(full)) if not isp[i]), len(full) - 1)] if k < len(full) else dur
        for a0, a1 in runs:
            if a0 > st[last] + .05:
                if a0 <= nxt and a0 - en[last] < 1.5:
                    en[last] = max(en[last], a0)
                break
    for i in range(len(full)):                        # 标点落在前一个字说完的时刻
        if not isp[i]:
            prev = en[i]
        else:
            t = prev if prev is not None else (st[nonp[0]] if nonp else 0.0)
            st[i] = en[i] = t
    out, k = [], 0
    for l in lines:
        n = len(l['text'])
        rng = range(k, k + n)
        ids = [i for i in rng if not isp[i]]
        ch = [[full[i], round(st[i], 3), round(en[i], 3)] for i in rng]
        if ids:
            s0, e0 = st[ids[0]], max(en[i] for i in ids)
        else:
            s0 = e0 = out[-1]['end'] if out else 0.0
        out.append({'id': l['id'], 'text': l['text'], 'start': round(s0, 3), 'end': round(e0, 3), 'chars': ch})
        k += n
    for a, b in zip(out, out[1:]):
        if a['end'] > b['start']:
            a['end'] = b['start']
            for c in a['chars']:
                c[1], c[2] = min(c[1], b['start']), min(c[2], b['start'])
    return out, ''.join(full[i] for i in missed), moved


# ---------- 停顿：只剪静音，不剪字、不变速 ----------
def _bounds(lines):
    """每个句界：(前一句 id, 前一句最后一个字的开始时刻, 下一句开始)"""
    out = []
    for a, b in zip(lines, lines[1:]):
        cs = [c[1] for c in a['chars'] if c[0] not in PUN and not c[0].isspace()]
        out.append((a['id'], max(cs) if cs else a['start'], b['start']))
    return out


def plan_pauses(lines, y, fix, tight):
    """返回 ([(静音起, 静音止, 目标秒)], 报告)。fix：{句子 id: 这句后面停多久}；tight：(句间, 句内) 其余 ≥0.15s 的静音收到多长"""
    import numpy as np
    B = _bounds(lines)
    edits, used, rep = [], set(), []
    for s0, s1 in quiet_runs(y, 0.15):
        if s0 < 0.05 or s1 > len(y) / SR - 0.05:
            continue
        owner = next((bid for bid, lo, hi in B if s0 >= lo - .05 and s1 <= hi + .15), None)
        L = s1 - s0
        if owner in fix and owner not in used:
            tgt = fix[owner]
            used.add(owner)
        elif tight:
            tgt = min(L, tight[0] if owner else tight[1])
        else:
            continue
        if abs(tgt - L) > 0.005:
            edits.append((s0, s1, tgt))
            rep.append((owner or '句内', L, tgt))
    e = energy_db(y, 0.01)
    for bid, lo, hi in B:                             # 要停的地方一口气连着读、没有静音：在最安静的 10ms 处切开插一段
        if bid not in fix or bid in used:
            continue
        i0 = int((lo + .12) * SR)
        i1 = max(i0 + 480, int((hi + .05) * SR))
        c = i0 + int(np.argmin(e[i0:i1])) if 0 <= i0 < i1 <= len(e) else i0
        edits.append((c / SR, c / SR, fix[bid]))
        rep.append((bid, 0.0, fix[bid]))
        print('%s 之后没有静音：在 %.2f 秒（最安静处）切开插入停顿' % (bid, c / SR))
    return sorted(edits), rep


def apply_pauses(y, edits):
    """按计划剪/加静音：收紧时留住静音头尾各一半（字的收尾和起音不动），加长时中间垫极轻的底噪。返回 (新音频, 时间映射)"""
    import numpy as np
    rng = np.random.default_rng(1)
    out, maps, last = [], [], 0
    for s0, s1, tgt in edits:
        i0, i1 = int(s0 * SR), int(s1 * SR)
        L = (i1 - i0) / SR
        out.append(y[last:i0])
        if tgt <= L:
            h = int(tgt * SR / 2)
            out += [y[i0:i0 + h], y[i1 - h:i1]]
            maps.append(((i0 + h) / SR, (i1 - h) / SR, (i1 - i0 - 2 * h) / SR))
        else:
            m = (i0 + i1) // 2
            extra = int((tgt - L) * SR)
            out += [y[i0:m], rng.standard_normal(extra) * 10 ** (-72 / 20), y[m:i1]]
            maps.append((m / SR, m / SR, -extra / SR))
        last = i1
    out.append(y[last:])
    return np.concatenate(out), maps


def remap(t, maps):
    acc = 0.0
    for a, b, r in maps:
        if t <= a:
            break
        if t < b:
            return round(a - acc, 3)
        acc += r
    return round(t - acc, 3)


# ---------- 两种做法 ----------
def synth_retry(synth, text, run, sid):
    for attempt in range(3):
        try:
            return synth(text, run, sid)
        except Stop as e:
            sys.exit('%s 没合成：%s' % (sid, e))
        except Exception as e:
            if attempt == 2:
                sys.exit('%s 合成失败：%s' % (sid, e))
            time.sleep(2 + 3 * attempt)


def say_warnings(lines):
    """paper 的 say.py：屏上写法和念法字数差太多时，这句的字时刻要靠插值，提醒画面别挂在这几个字上"""
    for l in lines:
        if l.get('say'):
            a, b = cnt(l['text']), cnt(l['say'])
            if abs(a - b) > 2:
                print('提醒 %s：屏上 %d 字、念的 %d 字，这句的字时刻部分靠插值（画面动作别卡在这几个字上）' % (l['id'], a, b))


def make_chunks(lines, limit):
    chunks, cur, n = [], [], 0
    for l in lines:
        c = cnt(l.get('say') or l['text'])
        if cur and (n + c > limit or l.get('x_break')):
            chunks.append(cur)
            cur, n = [], 0
        cur.append(l)
        n += c
    if cur:
        chunks.append(cur)
    return chunks


def gate(a, prov, todo, n_chars, pub, unit):
    if todo and prov != 'fake' and not a.yes:
        print('要调 %s 合成 %d %s，约 %d 字：%s' % (prov, len(todo), unit, n_chars, '、'.join(todo)))
        print('音色 %s，资源 %s，语速 %s。这会用掉你的额度，实际计费以接口返回和控制台为准。确认后加 --yes 再跑。'
              % (pub.get('voice'), pub.get('resource', '-'), pub.get('rate', 0)))
        sys.exit(2)


def run_take(a, proj, S, prov, synth, run, pub, work):
    lines = S['lines']
    tdir = os.path.join(work, 'take')
    os.makedirs(tdir, exist_ok=True)
    limit = int(a.chunk_eff or CHUNK_CHARS)
    plan = []
    for i, ch in enumerate(make_chunks(lines, limit), 1):
        say = ''.join((l.get('say') or l['text']).strip() for l in ch)
        key = h12([prov, say, pub])
        f_pcm, f_meta = os.path.join(tdir, key + '.pcm'), os.path.join(tdir, key + '.json')
        have = not a.redo and os.path.exists(f_pcm) and os.path.exists(f_meta)
        plan.append({'sid': 'c%02d' % i, 'lines': ch, 'say': say, 'key': key, 'pcm_f': f_pcm, 'meta_f': f_meta, 'have': have})
    todo = [p for p in plan if not p['have']]
    gate(a, prov, ['%s（%s–%s）' % (p['sid'], p['lines'][0]['id'], p['lines'][-1]['id']) for p in todo],
         sum(cnt(p['say']) for p in todo), pub, '段')
    called, billed = 0, 0
    for p in plan:
        if not p['have']:
            seg, words, used = synth_retry(synth, p['say'], run, p['sid'])
            with open(p['pcm_f'], 'wb') as f:
                f.write(seg)
            with open(p['meta_f'], 'w', encoding='utf-8') as f:
                json.dump({'key': p['key'], 'say': p['say'], 'ids': [l['id'] for l in p['lines']],
                           'words': words, 'usage': used}, f, ensure_ascii=False, indent=1)
            called += 1
            billed += used or 0
        else:
            with open(p['pcm_f'], 'rb') as f:
                seg = f.read()
            with open(p['meta_f'], encoding='utf-8-sig') as f:
                words = json.load(f).get('words')
        a0, b0 = trim_edges(seg)
        p['pcm'] = micro_fade(seg[int(a0 * SR) * 2:int(b0 * SR) * 2])
        dur0 = len(seg) / 2 / SR
        if words and words[-1][2] > dur0 + 0.3:
            print('%s 接口给的时间比音频还长，改用语音识别' % p['sid'])
            words = None
        p['words'] = [(w, s - a0, e - a0) for w, s, e in words] if words else None

    pcm, t, api_words, all_api = bytearray(silence(HEAD)), HEAD, [], True
    for k, p in enumerate(plan):
        if k:
            pcm += silence(CHUNK_GAP)
            t += CHUNK_GAP
        if p['words']:
            api_words += [(w, s + t, e + t) for w, s, e in p['words']]
        else:
            all_api = False
        pcm += p['pcm']
        t += len(p['pcm']) / 2 / SR
    pcm += silence(TAIL)
    pcm = bytes(pcm)
    y = pcm_np(pcm)
    dur = len(y) / SR

    if a.asr or not all_api:
        ak = h12([[p['key'] for p in plan], os.environ.get('WHISPER_MODEL', 'large-v3'), HEAD, CHUNK_GAP])
        af = os.path.join(tdir, 'asr_%s.json' % ak)
        if os.path.exists(af):
            with open(af, encoding='utf-8-sig') as f:
                words = [tuple(w) for w in json.load(f)]
        else:
            print('整条识别逐字时间（faster-whisper）……')
            sys.stdout.flush()
            words = snap(asr(pcm), pcm)
            with open(af, 'w', encoding='utf-8') as f:
                json.dump(words, f, ensure_ascii=False)
        via = 'asr'
    else:
        words, via = api_words, 'api'
    out, miss, moved = align_take(lines, words, y, dur)
    print('对不上的字：%s' % (miss or '无') + ('（这些字按前后插值，不影响别的字；常见原因是识别听成了别的字）' if miss else ''))
    if moved:
        print('落在静音里、挪到声音回来那一刻的字：%d 个' % moved)

    fix = {l['id']: float(l['x_pause']) for l in lines if isinstance(l.get('x_pause'), (int, float))}
    for kv in a.pause or []:
        lid, _, v = kv.partition('=')
        try:
            fix[lid.strip()] = float(v)
        except ValueError:
            sys.exit('--pause 写成 句子id=秒，比如 l05=0.7')
    ids = {l['id'] for l in lines}
    bad = [k for k in fix if k not in ids or k == lines[-1]['id']]
    if bad:
        print('提醒：这些停顿没用上（句子 id 不存在，或者是最后一句）：%s' % '、'.join(bad))
    tight = None
    if a.tighten:
        try:
            tight = tuple(float(x) for x in a.tighten.split(','))
            tight = (tight[0], tight[1] if len(tight) > 1 else tight[0])
        except (ValueError, IndexError):
            sys.exit('--tighten 写成 句间,句内 的秒数，比如 0.12,0.08')
    if fix or tight:
        edits, rep = plan_pauses(out, y, fix, tight)
        if edits:
            y, maps = apply_pauses(y, edits)
            for l in out:
                l['start'], l['end'] = remap(l['start'], maps), remap(l['end'], maps)
                for c in l['chars']:
                    c[1], c[2] = remap(c[1], maps), remap(c[2], maps)
            bet = sum(1 for b, _, _ in rep if b != '句内')
            print('停顿调整 %d 处（句间 %d、句内 %d）：%.2f 秒 → %.2f 秒'
                  % (len(rep), bet, len(rep) - bet, dur, len(y) / SR))
            for b, L, tg in rep:
                if b in fix:
                    print('  %s 之后：%.2f 秒 → %.2f 秒' % (b, L, tg))
    return out, y, {'mode': 'take', 'align': via, 'chunks': len(plan),
                    'tighten': list(tight) if tight else None}, called, billed


def run_lines(a, proj, S, prov, synth, run, pub, work):
    """老做法：一句合成一次再拼，句间固定停顿"""
    pcm, lines, t, called, billed, via = bytearray(), [], 0.0, 0, 0, set()
    jobs, todo = [], []
    for l in S['lines']:
        say = l.get('say') or l['text']
        key = h12([prov, say, pub])
        meta = os.path.join(work, l['id'] + '.json')
        m = {}
        if os.path.exists(meta):
            with open(meta, encoding='utf-8-sig') as f:
                m = json.load(f)
        if a.redo or m.get('key') != key or not os.path.exists(os.path.join(work, l['id'] + '.pcm')):
            m = None
            todo.append((l['id'], say))
        jobs.append((l, say, key, meta, m))
    gate(a, prov, [i for i, _ in todo], sum(cnt(s) for _, s in todo), pub, '句')
    for n, (l, say, key, meta, m) in enumerate(jobs):
        lid, text = l['id'], l['text']
        raw = os.path.join(work, lid + '.pcm')
        if m is None:
            seg, words, used = synth_retry(synth, say, run, lid)
            with open(raw, 'wb') as f:
                f.write(seg)
            m = {'key': key, 'say': say, 'words': words, 'usage': used}
            with open(meta, 'w', encoding='utf-8') as f:
                json.dump(m, f, ensure_ascii=False, indent=1)
            called += 1
            billed += used or 0
        else:
            with open(raw, 'rb') as f:
                seg = f.read()
        dur0 = len(seg) / 2 / SR
        words = m.get('words')
        if words and words[-1][2] > dur0 + 0.3:
            print('%s 接口给的时间比音频还长，改用语音识别' % lid)
            words = None
        if a.asr or not words:
            if m.get('asr') is None:
                m['asr'] = snap(asr(seg), seg)
                with open(meta, 'w', encoding='utf-8') as f:
                    json.dump(m, f, ensure_ascii=False, indent=1)
            words = m['asr']
            via.add('asr')
        else:
            via.add('api')
        if words:
            a0, b0 = max(0.0, words[0][1] - 0.03), min(dur0, words[-1][2] + 0.10)
        else:
            a0, b0 = 0.0, dur0
            print('%s 没拿到逐字时间，整句按字平分' % lid)
        if n:
            gap = float(l.get('x_gap', S.get('x_gap', a.gap)))
            pcm += silence(gap)
            t += gap
        cut = micro_fade(seg[int(a0 * SR) * 2:int(b0 * SR) * 2])
        d = len(cut) / 2 / SR
        spoken = [(c, s - a0 + t, e - a0 + t) for c, s, e in spread(words or [])]
        chars, _ = align(text, spoken, t, t + d)
        lines.append({'id': lid, 'text': text, 'start': round(t, 3), 'end': round(t + d, 3), 'chars': chars})
        pcm += cut
        t += d
    pcm += silence(TAIL)
    return lines, pcm_np(bytes(pcm)), {'mode': 'lines', 'align': '+'.join(sorted(via))}, called, billed


# ---------- --init / --check ----------
def cmd_init():
    p = user_cfg_path()
    if os.path.exists(p):
        print('本机配置文件已经有了，没动它：%s' % p)
        return 0
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(TEMPLATE, f, ensure_ascii=False, indent=2)
    print('写好了空白模板：%s' % p)
    print('用记事本打开，填 api_key（火山引擎控制台的 API Key）和 voice（音色 ID）；'
          '跟用户确认过是本人声音或已授权后，把音色 ID 写进 own_voices。这个文件在仓库外，不会被提交。')
    return 0


def _has_mod(name):
    try:
        __import__(name)
        return True
    except Exception:
        return False


def _which(n):
    from shutil import which
    return which(n)


def cmd_check(a):
    cfg, src = load_cfg(a)
    prov = cfg['provider']
    if prov not in PROVIDERS:
        print('[缺] provider：%s 还没接入，现在支持 %s' % (prov, '、'.join(sorted(PROVIDERS))))
        return 1
    run, miss = PROVIDERS[prov][0](cfg)
    print('配音接口：%s（来自%s）' % (prov, src.get('provider')))
    print('本机配置文件：%s %s' % (user_cfg_path(), '（有）' if os.path.exists(user_cfg_path()) else '（没有，可用 --init 生成）'))
    print('同目录配置：%s %s' % (local_cfg_path(), '（有）' if os.path.exists(local_cfg_path()) else '（没有）'))
    ok = True
    for k in ('api_key', 'app_id', 'access_key', 'voice', 'resource', 'rate', 'style', 'model'):
        if k in cfg:
            v = mask(cfg[k]) if k in SECRET else cfg[k]
            print('[好] %s = %s（来自%s）' % (k, v, src[k]))
    if run and 'resource' not in cfg and run.get('resource'):
        print('[好] resource = %s（按音色自动定）' % run['resource'])
    for m in miss:
        ok = False
        print('[缺] ' + m)
    if run and prov != 'fake':
        if run['voice'] in (cfg.get('own_voices') or []):
            print('[好] 音色 %s 已登记为本人或已授权的音色' % run['voice'])
        else:
            ok = False
            print('[缺] 音色 %s 没登记在 own_voices：跟用户确认是本人声音或已授权后，加进 own_voices' % run['voice'])
    for name, have in (('ffmpeg', bool(_which('ffmpeg'))), ('numpy', _has_mod('numpy')),
                       ('faster-whisper（接口不给逐字时间时对齐用）', _has_mod('faster_whisper'))):
        print('[%s] %s' % ('好' if have else '缺', name))
        ok = ok and have
    if miss:
        print()
        print(need_cfg_msg(miss))
    print('结果：' + ('可以出正式配音（这一步没调接口，没花钱）' if ok else '还没齐'))
    return 0 if ok else 1


# ---------- 主流程 ----------
def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description='正式配音：调语音合成接口出 voice.wav 和 words.json（voiceapi %s）' % VERSION)
    ap.add_argument('proj', nargs='?')
    ap.add_argument('--init', action='store_true', help='在本机配置目录写空白配置模板')
    ap.add_argument('--check', action='store_true', help='只查配置和依赖，不调接口')
    ap.add_argument('--provider', choices=sorted(PROVIDERS))
    ap.add_argument('--mode', choices=('take', 'lines'), default='take', help='take：整篇合成（默认）；lines：一句一句合成再拼')
    ap.add_argument('--voice', help='音色 ID，不写读配置')
    ap.add_argument('--resource', help='资源 ID，不写读配置；再没有就按音色定')
    ap.add_argument('--rate', type=int, help='语速，-50 到 100，0 是原速；不写读配置')
    ap.add_argument('--style', help='语气指令，比如「用轻松一点的语气」；只对支持的音色和模型有效')
    ap.add_argument('--model', help='接口的 model 参数，比如 seed-tts-2.0-expressive')
    ap.add_argument('--chunk', type=int, help='take 模式每段最多多少字（默认 %d）' % CHUNK_CHARS)
    ap.add_argument('--tighten', help='take 模式：句间,句内 的静音收到多长（秒），比如 0.12,0.08')
    ap.add_argument('--pause', action='append', help='take 模式：某句后面停多久，比如 l05=0.7（可写多次）')
    ap.add_argument('--gap', type=float, default=0.3, help='lines 模式句间停顿（秒）')
    ap.add_argument('--asr', action='store_true', help='不用接口的字幕时间，全部用语音识别对齐')
    ap.add_argument('--no-norm', action='store_true', help='不做 -16 LUFS 响度规范化')
    ap.add_argument('--redo', action='store_true', help='不用缓存，全部重新合成')
    ap.add_argument('--allow-voice', action='store_true', help='音色没登记在 own_voices 也合成（确认是本人或已授权）')
    ap.add_argument('--yes', action='store_true', help='确认花额度，真的调接口')
    a = ap.parse_args()
    if a.init:
        return cmd_init()
    if a.check:
        return cmd_check(a)
    if not a.proj:
        ap.error('要写项目目录（或者用 --check / --init）')

    proj = os.path.abspath(a.proj)
    sp = os.path.join(proj, '02-script', 'script.json')
    if not os.path.isfile(sp):
        sys.exit('没找到 %s，先把 02 写稿做完' % sp)
    with open(sp, encoding='utf-8-sig') as f:
        S = json.load(f)
    if not S.get('lines'):
        sys.exit('script.json 里没有句子（lines 是空的）')
    cfg, _ = load_cfg(a)
    prov = cfg['provider']
    if prov not in PROVIDERS:
        sys.exit('配音接口 %s 还没接入，现在支持：%s' % (prov, '、'.join(sorted(PROVIDERS))))
    setup, synth = PROVIDERS[prov]
    run, miss = setup(cfg)
    if miss:
        sys.exit(need_cfg_msg(miss))
    guard_voice(prov, cfg, run, a.allow_voice)
    a.chunk_eff = cfg.get('chunk')
    pub = {k: v for k, v in run.items() if not k.startswith('_') and v not in (None, '')}
    work = os.path.join(proj, '03-voice', 'work', 'api')
    os.makedirs(work, exist_ok=True)
    say_warnings(S['lines'])

    if a.mode == 'take':
        lines, y, x_mode, called, billed = run_take(a, proj, S, prov, synth, run, pub, work)
    else:
        lines, y, x_mode, called, billed = run_lines(a, proj, S, prov, synth, run, pub, work)

    import numpy as np
    out = os.path.join(proj, '03-voice', 'voice.wav')
    with wave.open(out, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    lufs = normalize_voice(out, do_norm=not a.no_norm)
    total = round(len(y) / SR, 3)

    runs = quiet_runs(y, 0.08)
    B = _bounds(lines)
    for i, l in enumerate(lines):
        g = 0.0
        if i < len(B):
            _, lo, hi = B[i]
            g = max([min(r1, hi) - max(r0, lo) for r0, r1 in runs if r1 > lo and r0 < hi] or [0.0])
        print('%s %6.2f–%6.2f  停%4.2f  %s' % (l['id'], l['start'], l['end'], g, l['text']))
    n_ch = sum(cnt(l['text']) for l in lines)
    span = (lines[-1]['end'] - lines[0]['start']) or 1
    cps = round(n_ch / span, 2)
    x = dict(pub, engine=prov, temp=prov == 'fake', version=VERSION, cps=cps, **x_mode)
    wj = {'spec': 'studio/1', 'audio': '03-voice/voice.wav', 'duration': total, 'x_tts': x, 'lines': lines}
    if lufs is not None:
        wj['x_lufs'] = lufs
    with open(os.path.join(proj, '03-voice', 'words.json'), 'w', encoding='utf-8') as f:
        json.dump(wj, f, ensure_ascii=False, indent=1)
    bill_note = '（模拟接口，未产生费用）' if prov == 'fake' else ('，计费 %d 字' % billed if billed else '')
    lufs_note = '，响度 %.1f LUFS' % lufs if lufs is not None else ''
    print('共 %d 句，%.1f 秒%s，语速 %.1f 字/秒（口播常见 4.5–6）。这次调了接口 %d 次%s。写好了 03-voice/voice.wav 和 words.json'
          % (len(lines), total, lufs_note, cps, called, bill_note))
    return 0


if __name__ == '__main__':
    sys.exit(main())
