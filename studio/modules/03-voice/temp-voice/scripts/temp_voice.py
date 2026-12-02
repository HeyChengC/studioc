# -*- coding: utf-8 -*-
"""临时配音：02-script/script.json → 03-voice/voice.wav + words.json。

用 edge-tts 自带的通用音色，给画面排时间用；交片前换成正式配音。

  python temp_voice.py <项目文件夹> [--voice zh-CN-YunxiNeural] [--rate +0%] [--gap 0.3] [--proxy URL] [--redo]

- 逐字时间直接取 edge-tts 的 WordBoundary，不用语音识别。
- 每句按第一个词和最后一个词的时刻裁掉首尾空白，保持原速。
- 句间停顿默认 0.3 秒，单句可以在 script.json 里写 x_gap。
- 音色、语速可以写 x_voice、x_rate，整篇或单句都行。
- 除标准库外只依赖 edge-tts。
"""
import argparse, asyncio, difflib, hashlib, json, os, subprocess, sys, time, wave

SR = 48000
TAIL = 0.5
PUN = set('，。？！、；：,.?!;:“”"‘’「」『』（）()《》【】…—- 　')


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
    sm = difflib.SequenceMatcher(None, [text[i] for i in idx], [s[0] for s in spoken], autojunk=False)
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
    ap.add_argument('--gap', type=float, default=0.3); ap.add_argument('--proxy'); ap.add_argument('--redo', action='store_true')
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    S = json.load(open(os.path.join(proj, '02-script', 'script.json'), encoding='utf-8'))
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
        m = json.load(open(meta, encoding='utf-8')) if os.path.exists(meta) else {}
        if a.redo or m.get('key') != key or not os.path.exists(mp3):
            for attempt in range(4):
                try:
                    m = {'key': key, 'say': say, 'voice': voice, 'rate': rate, 'words': tts(say, voice, rate, mp3, proxy)}
                    break
                except Exception as e:
                    if attempt == 3:
                        sys.exit('edge-tts 合成 %s 失败：%s（要联网；连不上就加 --proxy）' % (lid, e))
                    time.sleep(2 + 3 * attempt)   # 服务偶尔不回音频，等一下再试
            json.dump(m, open(meta, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        words = m['words']
        a0, b0 = (max(0.0, words[0][1] - 0.03), words[-1][2] + 0.08) if words else (0.0, probe(mp3))
        seg = cut(mp3, os.path.join(work, lid + '.wav'), a0, b0)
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
    total = round(len(pcm) / 2 / SR, 3)
    eff_voice = S.get('x_voice') or a.voice
    eff_rate = S.get('x_rate') or a.rate
    json.dump({'spec': 'studio/1', 'audio': '03-voice/voice.wav', 'duration': total,
               'x_tts': {'engine': 'edge-tts', 'voice': eff_voice, 'rate': eff_rate, 'temp': True}, 'lines': lines},
              open(os.path.join(proj, '03-voice', 'words.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('共 %d 句，%.1f 秒。写好了 03-voice/voice.wav 和 words.json（临时配音，交片前换正式配音）' % (len(lines), total))


if __name__ == '__main__':
    main()
