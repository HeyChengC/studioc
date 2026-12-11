# -*- coding: utf-8 -*-
"""临时配音（voicetemp 2.0）：02-script/script.json → 03-voice/voice.wav + words.json。

用 edge-tts 自带的通用音色，给画面排时间用；交片前换成正式配音。

  python temp_voice.py <项目文件夹> [--mode take|lines] [--voice zh-CN-YunxiNeural] [--rate +0%]
                       [--tighten 句间,句内] [--pause l05=0.7] [--gap 0.3] [--proxy URL] [--no-norm] [--redo]

默认 --mode take：和正式配音 voiceapi 一样整篇一次合成（长稿按句子边界分段，段间 0.12 秒），
停顿就是配音里自然的停顿；x_pause / --pause / --tighten 的用法和 voiceapi 一样。
这样临时配音的节奏跟正式配音接近，换正式配音时画面挪得少。
逐字时间直接取 edge-tts 的 WordBoundary，再用 voiceapi 同一份对齐代码（句首字挪出静音、句尾字延到静音开始）。
--mode lines：老做法，一句一句合成，句间固定 --gap 秒（单句可写 x_gap）。
音色、语速可以写 x_voice、x_rate（take 模式只认整篇的）。
"""
import argparse, asyncio, json, os, subprocess, sys, time, wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', 'voiceapi', 'scripts')))
import api_voice as V                                  # 对齐、停顿、响度：和正式配音共用一份

VERSION = '2.0.0'
SR = V.SR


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


def decode(mp3):
    return subprocess.run(['ffmpeg', '-v', 'error', '-i', mp3, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'],
                          capture_output=True, check=True).stdout


def synth_cached(work, key, say, voice, rate, proxy, redo):
    mp3, meta = os.path.join(work, key + '.mp3'), os.path.join(work, key + '.json')
    if not redo and os.path.exists(mp3) and os.path.exists(meta):
        with open(meta, encoding='utf-8-sig') as f:
            return decode(mp3), [tuple(w) for w in json.load(f)['words']], False
    for attempt in range(4):
        try:
            words = tts(say, voice, rate, mp3, proxy)
            break
        except Exception as e:
            if attempt == 3:
                sys.exit('edge-tts 合成失败：%s（要联网；连不上就加 --proxy）' % e)
            time.sleep(2 + 3 * attempt)                 # 服务偶尔不回音频，等一下再试
    with open(meta, 'w', encoding='utf-8') as f:
        json.dump({'say': say, 'voice': voice, 'rate': rate, 'words': words}, f, ensure_ascii=False, indent=1)
    return decode(mp3), [tuple(w) for w in words], True


class _Run:
    """把 edge-tts 包成 voiceapi 的接口形状，直接复用 run_take / run_lines"""
    def __init__(self, work, voice, rate, proxy, redo):
        self.work, self.voice, self.rate, self.proxy, self.redo = work, voice, rate, proxy, redo

    def synth(self, text, run, sid):
        key = V.h12(['edge', text, self.voice, self.rate])
        pcm, words, _ = synth_cached(self.work, key, text, self.voice, self.rate, self.proxy, self.redo)
        return pcm, words or None, None


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description='临时配音（voicetemp %s）' % VERSION)
    ap.add_argument('proj')
    ap.add_argument('--mode', choices=('take', 'lines'), default='take')
    ap.add_argument('--voice', default='zh-CN-YunxiNeural')
    ap.add_argument('--rate', default='+0%')
    ap.add_argument('--gap', type=float, default=0.3, help='lines 模式句间停顿（秒）')
    ap.add_argument('--tighten', help='take 模式：句间,句内 的静音收到多长（秒）')
    ap.add_argument('--pause', action='append', help='take 模式：某句后面停多久，比如 l05=0.7')
    ap.add_argument('--chunk', type=int, help='take 模式每段最多多少字（默认 %d）' % V.CHUNK_CHARS)
    ap.add_argument('--proxy')
    ap.add_argument('--no-norm', action='store_true', help='不做 -16 LUFS 响度规范化')
    ap.add_argument('--redo', action='store_true')
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    with open(os.path.join(proj, '02-script', 'script.json'), encoding='utf-8-sig') as f:
        S = json.load(f)
    if not S.get('lines'):
        sys.exit('script.json 里没有句子（lines 是空的）')
    work = os.path.join(proj, '03-voice', 'work', 'temp')
    os.makedirs(work, exist_ok=True)
    proxy = a.proxy or os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy') or None
    voice = S.get('x_voice') or a.voice
    rate = S.get('x_rate') or a.rate
    if a.mode == 'lines' and any(l.get('x_voice') or l.get('x_rate') for l in S['lines']):
        print('提醒：单句的 x_voice / x_rate 只在 --mode lines 里一句一句换；这次按整篇设置念')
    R = _Run(work, voice, rate, proxy, a.redo)
    a.yes, a.asr, a.chunk_eff = True, False, a.chunk
    pub = {'voice': voice, 'rate': rate}
    V.say_warnings(S['lines'])
    if a.mode == 'take':
        lines, y, x_mode, _, _ = V.run_take(a, proj, S, 'edge', R.synth, None, pub, work)
    else:
        lines, y, x_mode, _, _ = V.run_lines(a, proj, S, 'edge', R.synth, None, pub, work)
    import numpy as np
    out = os.path.join(proj, '03-voice', 'voice.wav')
    with wave.open(out, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    lufs = V.normalize_voice(out, do_norm=not a.no_norm)
    total = round(len(y) / SR, 3)
    for l in lines:
        print('%s %6.2f–%6.2f  %s' % (l['id'], l['start'], l['end'], l['text']))
    span = (lines[-1]['end'] - lines[0]['start']) or 1
    cps = round(sum(V.cnt(l['text']) for l in lines) / span, 2)
    wj = {'spec': 'studio/1', 'audio': '03-voice/voice.wav', 'duration': total,
          'x_tts': dict(engine='edge-tts', voice=voice, rate=rate, temp=True, version=VERSION, cps=cps, **x_mode),
          'lines': lines}
    if lufs is not None:
        wj['x_lufs'] = lufs
    with open(os.path.join(proj, '03-voice', 'words.json'), 'w', encoding='utf-8') as f:
        json.dump(wj, f, ensure_ascii=False, indent=1)
    lufs_note = '，响度 %.1f LUFS' % lufs if lufs is not None else ''
    print('共 %d 句，%.1f 秒%s，语速 %.1f 字/秒。写好了 03-voice/voice.wav 和 words.json（临时配音，交片前换正式配音）'
          % (len(lines), total, lufs_note, cps))
    return 0


if __name__ == '__main__':
    sys.exit(main())
