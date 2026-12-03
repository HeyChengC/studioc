# -*- coding: utf-8 -*-
"""正式配音：调语音合成接口，把 02-script/script.json 念成 03-voice/voice.wav + words.json。

  python api_voice.py <项目> [--provider doubao] [--voice 音色] [--resource 资源] [--rate 0] [--gap 0.3]
                      [--style 语气] [--model 模型] [--asr] [--no-norm] [--redo] [--yes]

- 调接口会用掉用户的额度。不加 --yes 只算这次要合成几句、多少字，不调接口。
- 一句合成一次，按第一个字和最后一个字的时刻切掉首尾空白，保持原速，首尾做 8ms 微淡入淡出防爆音。合成过、参数没变的句子不重做，加 --redo 才重做。
- 最终 voice.wav 默认统一到 -16 LUFS / -1.5 dBTP（48kHz 单声道），实测响度写进 words.json 的 x_lufs；加 --no-norm 关闭规范化。
- 逐字时间优先用接口返回的字幕时间；接口没返回，或者加了 --asr，就用 faster-whisper 识别再对齐
  （模型名读环境变量 WHISPER_MODEL，默认 large-v3）。
- 句间停顿默认 0.3 秒，单句可以在 script.json 里写 x_gap。
- 密钥、音色、资源 ID 只从环境变量或参数读，不写进任何文件。中间文件放 03-voice/work/api/。

音色只用用户本人的声音，或者拿到本人授权的声音。
"""
import argparse, array, base64, difflib, hashlib, json, math, os, re, subprocess, sys, time, uuid, wave
import urllib.error, urllib.request

SR = 48000
TAIL = 0.5
PUN = set('，。？！、；：,.?!;:“”"‘’「」『』（）()《》【】[]/~～…—- 　%‰$¥€£+％＄￥＋')
VAD_PARAMS = {'min_silence_duration_ms': 300, 'speech_pad_ms': 150}
DOUBAO_URL = 'https://openspeech.bytedance.com/api/v3/tts/unidirectional'


class Stop(Exception):
    """接口拒绝了（鉴权、音色、额度、文本），重试也没用"""


def silence(sec):
    return b'\x00\x00' * int(round(sec * SR))


# ---------- 接口：一家一个 setup 加一个合成函数 ----------
# setup(a) 读配置，缺了就退出并说清要设什么；下划线开头的键是密钥，不进缓存键，也不写进文件。
# 合成函数 (text, cfg, lid) → (16 位单声道 48k PCM, [(字或词, 起秒, 止秒)] 或 None, 计费字数或 None)

def doubao_setup(a):
    voice = a.voice or os.environ.get('DOUBAO_VOICE')
    key = os.environ.get('DOUBAO_API_KEY')
    app, ak = os.environ.get('DOUBAO_APP_ID'), os.environ.get('DOUBAO_ACCESS_KEY')
    miss = []
    if not voice:
        miss.append('音色：--voice 或环境变量 DOUBAO_VOICE（控制台里的音色 ID，用本人声音做的音色以 S_ 开头）')
    if not key and not (app and ak):
        miss.append('密钥：环境变量 DOUBAO_API_KEY（新版控制台的 API Key）；旧版控制台设 DOUBAO_APP_ID 和 DOUBAO_ACCESS_KEY')
    if miss:
        sys.exit('豆包语音合成还缺：\n  ' + '\n  '.join(miss) + '\n设好再跑。密钥不要写进 script.json 或别的项目文件。')
    res = a.resource or os.environ.get('DOUBAO_RESOURCE') or ('seed-icl-2.0' if voice.startswith('S_') else 'seed-tts-2.0')
    auth = {'X-Api-Key': key} if key else {'X-Api-App-Id': app, 'X-Api-Access-Key': ak}
    return {'voice': voice, 'resource': res, 'rate': a.rate, 'style': a.style, 'model': a.model, '_auth': auth}


def doubao(text, cfg, lid):
    """火山引擎豆包语音合成 V3，HTTP 单向流式：https://www.volcengine.com/docs/6561/1598757
    开 enable_subtitle 拿逐字时间。只有 2.0 的音色（seed-tts-2.0、seed-icl-2.0）会返回，1.0 的交给语音识别。"""
    p = {'text': text, 'speaker': cfg['voice'],
         'audio_params': {'format': 'pcm', 'sample_rate': SR, 'speech_rate': cfg['rate'], 'enable_subtitle': True}}
    if cfg.get('model'):
        p['model'] = cfg['model']
    if cfg.get('style'):
        p['additions'] = json.dumps({'context_texts': [cfg['style']]}, ensure_ascii=False)
    h = dict(cfg['_auth'])
    h.update({'X-Api-Resource-Id': cfg['resource'], 'X-Api-Request-Id': str(uuid.uuid4()),
              'X-Control-Require-Usage-Tokens-Return': 'text_words', 'Content-Type': 'application/json'})
    req = urllib.request.Request(DOUBAO_URL, json.dumps({'user': {'uid': 'studioc'}, 'req_params': p}).encode('utf-8'), h)
    try:
        r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=120)   # 国内接口，直连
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
                    raise Stop('音色鉴权失败（%s）：音色 ID 和资源 ID 对不上（本人声音做的 2.0 音色用 seed-icl-2.0），或者音色没开通' % msg)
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


def fake_setup(a):
    return {'voice': 'fake', 'rate': a.rate}


def fake(text, cfg, lid):
    """只用来测流程，不花钱：每个字 0.2 秒的音，首尾各留 0.4 秒空白，字幕时间照着给。
    设了环境变量 STUDIOC_FAKE_TTS_DIR（兼容 STUDIO_FAKE_TTS_DIR），就改读那个文件夹里的 <句子 id>.*，不给字幕时间，走语音识别。"""
    d = os.environ.get('STUDIOC_FAKE_TTS_DIR') or os.environ.get('STUDIO_FAKE_TTS_DIR')
    if d:
        f = next((os.path.join(d, n) for n in sorted(os.listdir(d))
                  if os.path.splitext(n)[0] == lid and os.path.splitext(n)[1].lower() in ('.wav', '.mp3', '.m4a', '.flac')), None)
        if not f:
            raise Stop('%s 里没有 %s 的音频' % (d, lid))
        return subprocess.run(['ffmpeg', '-v', 'error', '-i', f, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'],
                              capture_output=True, check=True).stdout, None, None
    tone = array.array('h', (int(6000 * math.sin(2 * math.pi * 220 * i / SR)) for i in range(int(0.2 * SR)))).tobytes()
    pcm, words, t = bytearray(silence(0.4)), [], 0.4
    for c in text:
        if c in PUN:
            pcm += silence(0.15)
            t += 0.15
        else:
            pcm += tone
            words.append((c, t, t + 0.2))
            t += 0.2
    pcm += silence(0.4)
    return bytes(pcm), words, len(text)


PROVIDERS = {'doubao': (doubao_setup, doubao), 'fake': (fake_setup, fake)}


_M = {}


def asr(pcm):
    """faster-whisper 逐词识别一句，返回 [(词, 起, 止)]。有显卡用显卡，跑不了改用 CPU。"""
    import numpy as np
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit('这句接口没给逐字时间，要用 faster-whisper 对齐：pip install faster-whisper')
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
            return [(w.word.strip(), w.start, w.end) for s in segs for w in s.words if w.word.strip()]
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


def micro_fade(pcm_bytes, ms=8, sr=SR):
    """单句首尾做线性微淡入淡出（默认 8ms），消除硬切爆音。"""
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
    """两遍 loudnorm 统一到标准人声响度（-16 LUFS / -1.5 dBTP，48kHz 单声道），返回实测 LUFS。"""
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


def spread(words):
    """词摊成一个字一个时刻，标点不算"""
    out = []
    for w, a, b in words:
        cs = [c for c in w if c not in PUN]
        d = (b - a) / len(cs) if cs else 0
        out += [(c, a + i * d, a + (i + 1) * d) for i, c in enumerate(cs)]
    return out


def align(text, spoken, t0, t1):
    """念出来的字对到字幕 text 的每个字上（念法和写法不同时，比如 7% 和 百分之七）。对不上的按前后平分。"""
    idx = [i for i, c in enumerate(text) if c not in PUN]
    T = [None] * len(text)
    sm = difflib.SequenceMatcher(None, [text[i].lower() for i in idx], [s[0].lower() for s in spoken], autojunk=False)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            T[idx[blk.a + k]] = spoken[blk.b + k][1:]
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
    return out


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='正式配音：调语音合成接口出 voice.wav 和 words.json')
    ap.add_argument('proj')
    ap.add_argument('--provider', default='doubao', choices=sorted(PROVIDERS))
    ap.add_argument('--voice', help='音色 ID，不写读环境变量')
    ap.add_argument('--resource', help='资源 ID，不写读环境变量；再没有就按音色定')
    ap.add_argument('--rate', type=int, default=0, help='语速，-50 到 100，0 是原速')
    ap.add_argument('--gap', type=float, default=0.3)
    ap.add_argument('--style', help='语气指令，只对支持的音色和模型有效')
    ap.add_argument('--model', help='接口的 model 参数，比如 seed-tts-2.0-expressive')
    ap.add_argument('--asr', action='store_true', help='不用接口的字幕时间，全部用语音识别对齐')
    ap.add_argument('--no-norm', action='store_true', help='不做 -16 LUFS 响度规范化')
    ap.add_argument('--redo', action='store_true')
    ap.add_argument('--yes', action='store_true', help='确认花额度，真的调接口')
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    with open(os.path.join(proj, '02-script', 'script.json'), encoding='utf-8-sig') as f:
        S = json.load(f)
    setup, synth = PROVIDERS[a.provider]
    cfg = setup(a)
    pub = {k: v for k, v in cfg.items() if not k.startswith('_') and v not in (None, '')}
    work = os.path.join(proj, '03-voice', 'work', 'api')
    os.makedirs(work, exist_ok=True)

    jobs, todo = [], []
    for l in S['lines']:
        say = l.get('say') or l['text']
        key = hashlib.md5(json.dumps([a.provider, say, pub], ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:12]
        meta = os.path.join(work, l['id'] + '.json')
        m = {}
        if os.path.exists(meta):
            with open(meta, encoding='utf-8-sig') as f:
                m = json.load(f)
        if a.redo or m.get('key') != key or not os.path.exists(os.path.join(work, l['id'] + '.pcm')):
            m = None
            todo.append((l['id'], say))
        jobs.append((l, say, key, meta, m))
    if todo and a.provider != 'fake' and not a.yes:
        n = sum(1 for _, s in todo for c in s if not c.isspace())
        print('要调 %s 合成 %d 句，约 %d 字：%s' % (a.provider, len(todo), n, '、'.join(i for i, _ in todo)))
        print('音色 %s，资源 %s。这会用掉你的额度，实际计费以接口返回和控制台为准。确认后加 --yes 再跑。'
              % (pub.get('voice'), pub.get('resource', '-')))
        sys.exit(2)

    pcm, lines, t, called, billed, via = bytearray(), [], 0.0, 0, 0, set()
    for n, (l, say, key, meta, m) in enumerate(jobs):
        lid, text = l['id'], l['text']
        raw = os.path.join(work, lid + '.pcm')
        if m is None:
            for attempt in range(3):
                try:
                    seg, words, used = synth(say, cfg, lid)
                    break
                except Stop as e:
                    sys.exit('%s 没合成：%s' % (lid, e))
                except Exception as e:
                    if attempt == 2:
                        sys.exit('%s 合成失败：%s' % (lid, e))
                    time.sleep(2 + 3 * attempt)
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
        cut = micro_fade(seg[int(a0 * SR) * 2:int(b0 * SR) * 2], ms=8, sr=SR)
        d = len(cut) / 2 / SR
        spoken = [(c, s - a0 + t, e - a0 + t) for c, s, e in spread(words or [])]
        lines.append({'id': lid, 'text': text, 'start': round(t, 3), 'end': round(t + d, 3),
                      'chars': align(text, spoken, t, t + d)})
        pcm += cut
        t += d
        print('%s %6.2f–%6.2f  %s' % (lid, lines[-1]['start'], lines[-1]['end'], text))

    pcm += silence(TAIL)
    out = os.path.join(proj, '03-voice', 'voice.wav')
    with wave.open(out, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(bytes(pcm))
    lufs = normalize_voice(out, do_norm=not a.no_norm)
    total = round(len(pcm) / 2 / SR, 3)
    x = dict(pub, engine=a.provider, align='+'.join(sorted(via)), temp=a.provider == 'fake')
    wj = {'spec': 'studio/1', 'audio': '03-voice/voice.wav', 'duration': total, 'x_tts': x, 'lines': lines}
    if lufs is not None:
        wj['x_lufs'] = lufs
    with open(os.path.join(proj, '03-voice', 'words.json'), 'w', encoding='utf-8') as f:
        json.dump(wj, f, ensure_ascii=False, indent=1)
    bill_note = '（模拟接口，未产生费用）' if a.provider == 'fake' else ('，计费 %d 字' % billed if billed else '')
    lufs_note = '，响度 %.1f LUFS' % lufs if lufs is not None else ''
    print('共 %d 句，%.1f 秒%s。这次调了接口 %d 次%s。写好了 03-voice/voice.wav 和 words.json'
          % (len(lines), total, lufs_note, called, bill_note))


if __name__ == '__main__':
    main()
