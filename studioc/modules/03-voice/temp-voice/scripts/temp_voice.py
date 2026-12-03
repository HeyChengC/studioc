# -*- coding: utf-8 -*-
"""临时配音：02-script/script.json → 03-voice/voice.wav + words.json。

用 edge-tts 自带的通用音色，给画面排时间用；交片前换成正式配音。

  python temp_voice.py <项目文件夹> [--voice zh-CN-YunxiNeural] [--rate +0%] [--gap 0.3] [--proxy URL] [--no-norm] [--redo]

- 逐字时间直接取 edge-tts 的 WordBoundary，不用语音识别。
- 每句按第一个词和最后一个词的时刻裁掉首尾空白，保持原速，首尾做 8ms 微淡入淡出防爆音。
- 最终 voice.wav 默认统一到 -16 LUFS / -1.5 dBTP（48kHz 单声道），实测响度写进 words.json 的 x_lufs；加 --no-norm 关闭规范化。
- 句间停顿默认 0.3 秒，单句可以在 script.json 里写 x_gap。
- 音色、语速可以写 x_voice、x_rate，整篇或单句都行。
- 除标准库外只依赖 edge-tts。
"""
import argparse, array, asyncio, difflib, hashlib, json, math, os, re, subprocess, sys, time, wave

SR = 48000
TAIL = 0.5
PUN = set('，。？！、；：,.?!;:“”"‘’「」『』（）()《》【】[]/~～…—- 　%‰$¥€£+％＄￥＋')


def tts(text, voice, rate, mp3, proxy):
    import edge_tts

    async def go():
        words = []
        com = edge_tts.Communicate(text, voice, rate=rate, boundary='WordBoundary', proxy=proxy)
        with open(mp3, 'wb') as f:
            async for ch in com.stream():
                if ch['type'] == 'audio':
                    f.write(ch['data'])
                elif ch['type'] == 'WordBoundary':
                    words.append([ch['text'], ch['offset'] / 1e7, (ch['offset'] + ch['duration']) / 1e7])
        return words
    return asyncio.run(go())


def probe(f):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f]))


def cut(mp3, wav, a, b):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', mp3, '-ss', '%.3f' % a, '-to', '%.3f' % b,
                    '-ac', '1', '-ar', str(SR), '-sample_fmt', 's16', wav], check=True)
    with wave.open(wav, 'rb') as w:
        return w.readframes(w.getnframes())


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
    """WordBoundary 的词摊成一个字一个时刻"""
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
    ap = argparse.ArgumentParser()
    ap.add_argument('proj'); ap.add_argument('--voice', default='zh-CN-YunxiNeural'); ap.add_argument('--rate', default='+0%')
    ap.add_argument('--gap', type=float, default=0.3); ap.add_argument('--proxy')
    ap.add_argument('--no-norm', action='store_true', help='不做 -16 LUFS 响度规范化')
    ap.add_argument('--redo', action='store_true')
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    with open(os.path.join(proj, '02-script', 'script.json'), encoding='utf-8-sig') as f:
        S = json.load(f)
    work = os.path.join(proj, '03-voice', 'work', 'temp')
    os.makedirs(work, exist_ok=True)
    proxy = a.proxy or os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy') or None
    pcm, lines, t = bytearray(), [], 0.0
    for n, l in enumerate(S['lines']):
        lid, text = l['id'], l['text']
        say = l.get('say') or text
        voice = l.get('x_voice') or S.get('x_voice') or a.voice
        rate = l.get('x_rate') or S.get('x_rate') or a.rate
        if n:
            gap = float(l.get('x_gap', S.get('x_gap', a.gap)))
            pcm += b'\x00\x00' * int(round(gap * SR))
            t += gap
        key = hashlib.md5(('%s|%s|%s' % (say, voice, rate)).encode('utf-8')).hexdigest()[:12]
        mp3, meta = os.path.join(work, lid + '.mp3'), os.path.join(work, lid + '.json')
        m = {}
        if os.path.exists(meta):
            with open(meta, encoding='utf-8-sig') as f:
                m = json.load(f)
        if a.redo or m.get('key') != key or not os.path.exists(mp3):
            for attempt in range(4):
                try:
                    m = {'key': key, 'say': say, 'voice': voice, 'rate': rate, 'words': tts(say, voice, rate, mp3, proxy)}
                    break
                except Exception as e:
                    if attempt == 3:
                        sys.exit('edge-tts 合成 %s 失败：%s（要联网；连不上就加 --proxy）' % (lid, e))
                    time.sleep(2 + 3 * attempt)   # 服务偶尔不回音频，等一下再试
            with open(meta, 'w', encoding='utf-8') as f:
                json.dump(m, f, ensure_ascii=False, indent=1)
        words = m['words']
        a0, b0 = (max(0.0, words[0][1] - 0.03), words[-1][2] + 0.10) if words else (0.0, probe(mp3))
        seg = micro_fade(cut(mp3, os.path.join(work, lid + '.wav'), a0, b0), ms=8, sr=SR)
        d = len(seg) / 2 / SR
        spoken = [(c, s - a0 + t, e - a0 + t) for c, s, e in spread(words)]
        lines.append({'id': lid, 'text': text, 'start': round(t, 3), 'end': round(t + d, 3), 'chars': align(text, spoken, t, t + d)})
        pcm += seg
        t += d
        print('%s %6.2f–%6.2f  %s' % (lid, lines[-1]['start'], lines[-1]['end'], text))
    pcm += b'\x00\x00' * int(TAIL * SR)
    out = os.path.join(proj, '03-voice', 'voice.wav')
    with wave.open(out, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(bytes(pcm))
    lufs = normalize_voice(out, do_norm=not a.no_norm)
    total = round(len(pcm) / 2 / SR, 3)
    eff_voice = S.get('x_voice') or a.voice
    eff_rate = S.get('x_rate') or a.rate
    wj = {'spec': 'studio/1', 'audio': '03-voice/voice.wav', 'duration': total,
          'x_tts': {'engine': 'edge-tts', 'voice': eff_voice, 'rate': eff_rate, 'temp': True}, 'lines': lines}
    if lufs is not None:
        wj['x_lufs'] = lufs
    with open(os.path.join(proj, '03-voice', 'words.json'), 'w', encoding='utf-8') as f:
        json.dump(wj, f, ensure_ascii=False, indent=1)
    lufs_note = '，响度 %.1f LUFS' % lufs if lufs is not None else ''
    print('共 %d 句，%.1f 秒%s。写好了 03-voice/voice.wav 和 words.json（临时配音，交片前换正式配音）' % (len(lines), total, lufs_note))


if __name__ == '__main__':
    main()
