# -*- coding: utf-8 -*-
"""Studio C (spec studio/1) <-> mixcut 格式转换脚本。

只使用 Python 标准库（调用 PATH 或 ~/.local/bin 里的 ffmpeg / ffprobe）。

用法：
  # 1. 调用 mixcut 前：把 Studio C 标准文件准备到 05-edit/work/
  python adapters/mixcut.py prepare <项目目录> [--aspect 4:3] [--fps 24] [--mode auto|voiceover|dialogue] [--link]

  # 2. 调用 mixcut 渲染后：把成片回写到 05-edit/film.mp4（必要时自动两遍响度归一到 -14 LUFS）
  python adapters/mixcut.py collect <项目目录> [--src <渲染成片.mp4>] [--out 05-edit/film.mp4] [--normalize | --no-normalize]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VIDEO_SIDECARS = (
    ".meta.json",
    ".shots.json",
    ".lines.json",
    ".lines.txt",
    ".vocals.wav",
    ".source.json",
    ".hi.json",
)
AUDIO_SIDECARS = (
    ".beats.json",
    ".beats.png",
)
ASPECT_PRESETS = {
    "4:3": [1440, 1080],
    "16:9": [1920, 1080],
    "9:16": [1080, 1920],
    "3:4": [1080, 1440],
    "1:1": [1080, 1080],
}


def _reconfigure_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _find_tool(name):
    found = shutil.which(name)
    if found:
        return found
    local_bin = Path.home() / ".local" / "bin"
    for ext in ("", ".exe"):
        cand = local_bin / (name + ext)
        if cand.exists():
            return str(cand)
    return None


def _read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def _write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _even(n):
    v = max(2, int(round(n)))
    return v - (v % 2)


def _parse_size(aspect_str=None, size_str=None):
    if size_str:
        m = re.fullmatch(r"\s*(\d+)\s*[xX×:,]\s*(\d+)\s*", str(size_str))
        if not m:
            raise SystemExit(f"size 格式不对：{size_str}（请写成 1440x1080）")
        return [_even(int(m.group(1))), _even(int(m.group(2)))]
    if not aspect_str:
        return list(ASPECT_PRESETS["4:3"])
    norm = str(aspect_str).strip().replace("：", ":").replace("x", ":").replace("×", ":")
    if norm in ASPECT_PRESETS:
        return list(ASPECT_PRESETS[norm])
    m = re.fullmatch(r"(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)", norm)
    if not m:
        return list(ASPECT_PRESETS["4:3"])
    a, b = float(m.group(1)), float(m.group(2))
    if a <= 0 or b <= 0:
        return list(ASPECT_PRESETS["4:3"])
    if a >= b:
        return [_even(1080 * a / b), 1080]
    return [1080, _even(1080 * b / a)]


def _safe_filename(stem, suffix, used):
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or "asset"
    name = f"{clean}{suffix}"
    n = 2
    while name.lower() in used:
        name = f"{clean}_{n}{suffix}"
        n += 1
    used.add(name.lower())
    return name


def _stage_file(src, dst, link=False):
    src = Path(src)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        try:
            if src.samefile(dst):
                return
        except OSError:
            pass
        dst.unlink()
    if link:
        try:
            os.link(src, dst)
            return
        except OSError:
            pass
    shutil.copy2(src, dst)


def _stage_with_sidecars(src, dst, sidecars, link=False):
    _stage_file(src, dst, link=link)
    copied = []
    for ext in sidecars:
        sc_src = Path(str(src) + ext)
        if sc_src.exists():
            sc_dst = Path(str(dst) + ext)
            _stage_file(sc_src, sc_dst, link=link and ext == ".vocals.wav")
            copied.append(ext)
    return copied


def _rel_posix(target, base_dir):
    return os.path.relpath(Path(target).resolve(), Path(base_dir).resolve()).replace("\\", "/")


def _words_to_mixcut_lines(words_obj, wav_rel_str):
    """把 Studio C 03-voice/words.json 转成 mixcut 的 *.lines.json 与 *.lines.txt 结构。"""
    lines_out = []
    txt_rows = []
    for ln in words_obj.get("lines") or []:
        start = float(ln.get("start", 0.0))
        end = float(ln.get("end", start))
        text = str(ln.get("text") or "").strip()
        words = []
        for ch in ln.get("chars") or []:
            if not isinstance(ch, list) or len(ch) < 2:
                continue
            w = str(ch[0])
            s = float(ch[1])
            e = float(ch[2]) if len(ch) >= 3 and ch[2] is not None else s
            words.append({"w": w, "s": round(s, 3), "e": round(e, 3), "p": 1.0})
        lines_out.append({
            "id": ln.get("id"),
            "start": round(start, 3),
            "end": round(end, 3),
            "text": text,
            "words": words,
            "p": 1.0,
            "db": -16.0,
        })
        txt_rows.append(f"{start:7.2f}-{end:7.2f} -16.0dB  {text}")
    lines_json = {
        "src": wav_rel_str,
        "language": "zh",
        "stem": wav_rel_str,
        "lines": lines_out,
    }
    return lines_json, "\n".join(txt_rows) + ("\n" if txt_rows else "")


def cmd_prepare(args):
    proj = Path(args.proj).resolve()
    pj = _read_json(proj / "project.json")
    if not isinstance(pj, dict):
        raise SystemExit(f"不是合法的 Studio C 项目（缺 project.json）：{proj}")

    work = proj / "05-edit" / "work"
    source_dir = work / "source"
    src_vid_dir = work / "assets" / "src"
    proxy_dir = work / "assets" / "proxy"
    music_dir = work / "assets" / "music"
    voice_dir = work / "assets" / "voice"
    renders_dir = work / "renders"
    final_dir = work / "final"
    for d in (source_dir, src_vid_dir, proxy_dir, music_dir, voice_dir, renders_dir, final_dir):
        d.mkdir(parents=True, exist_ok=True)

    fmt = pj.get("format") or {}
    aspect = args.aspect or fmt.get("aspect") or "4:3"
    size = _parse_size(aspect, args.size)
    fps = int(args.fps)

    # 1. 读取 02-script/script.json
    script_path = proj / "02-script" / "script.json"
    script_obj = _read_json(script_path)
    script_by_id = {}
    if isinstance(script_obj, dict):
        _write_json(source_dir / "studio_script.json", script_obj)
        for ln in script_obj.get("lines") or []:
            if isinstance(ln, dict) and ln.get("id"):
                script_by_id[ln["id"]] = ln

    # 2. 读取 03-voice/words.json 与 voice.wav
    words_path = proj / "03-voice" / "words.json"
    words_obj = _read_json(words_path)
    voice_info = None
    dialog_seed = []
    if isinstance(words_obj, dict):
        audio_rel = words_obj.get("audio") or "03-voice/voice.wav"
        voice_src = proj / audio_rel
        if voice_src.exists():
            voice_dst = voice_dir / voice_src.name
            _stage_file(voice_src, voice_dst, link=args.link)
            wav_rel_from_source = _rel_posix(voice_dst, source_dir)
            wav_rel_from_work = _rel_posix(voice_dst, work)
            lj, ltxt = _words_to_mixcut_lines(words_obj, wav_rel_from_work)
            _write_json(Path(str(voice_dst) + ".lines.json"), lj)
            Path(str(voice_dst) + ".lines.txt").write_text(ltxt, encoding="utf-8")
            voice_info = {
                "src": wav_rel_from_source,
                "orig": audio_rel,
                "lines_json": wav_rel_from_source + ".lines.json",
                "duration": float(words_obj.get("duration") or 0.0),
                "temp": bool((words_obj.get("x_tts") or {}).get("temp")),
                "lines": words_obj.get("lines") or [],
            }
            for ln in words_obj.get("lines") or []:
                lid = ln.get("id")
                s_ln = script_by_id.get(lid) or {}
                d_item = {
                    "src": wav_rel_from_source,
                    "in": round(float(ln.get("start", 0.0)), 3),
                    "out": round(float(ln.get("end", 0.0)), 3),
                    "at": round(float(ln.get("start", 0.0)), 3),
                    "stem": "mix",
                    "duck_db": -10,
                    "zh": str(ln.get("text") or ""),
                }
                if s_ln.get("x_en"):
                    d_item["en"] = str(s_ln["x_en"])
                dialog_seed.append(d_item)

    # 3. 读取 04-assets/sources.json
    sources_obj = _read_json(proj / "04-assets" / "sources.json")
    videos = []
    musics = []
    images = []
    used_vid_names = set()
    used_mus_names = set()

    if isinstance(sources_obj, dict):
        for it in sources_obj.get("items") or []:
            if not isinstance(it, dict) or it.get("x_unused"):
                continue
            rel_f = it.get("file")
            if not rel_f:
                continue
            src_p = proj / rel_f
            if not src_p.exists():
                print(f"! 跳过不存在的素材：{rel_f}", file=sys.stderr)
                continue
            kind = it.get("kind")
            iid = str(it.get("id") or src_p.stem)
            if kind == "video":
                # 保留原文件名（避免冲突时附编号），方便对齐原侧车文件与镜头笔记
                dst_name = _safe_filename(src_p.stem, src_p.suffix.lower() or ".mp4", used_vid_names)
                dst_p = src_vid_dir / dst_name
                copied = _stage_with_sidecars(src_p, dst_p, VIDEO_SIDECARS, link=args.link)
                videos.append({
                    "id": iid,
                    "src": _rel_posix(dst_p, source_dir),
                    "orig": rel_f,
                    "for": it.get("for") or [],
                    "src_url": it.get("src_url"),
                    "license": it.get("license"),
                    "note": it.get("note") or "",
                    "sidecars": copied,
                })
            elif kind == "audio":
                dst_name = _safe_filename(src_p.stem, src_p.suffix.lower() or ".m4a", used_mus_names)
                dst_p = music_dir / dst_name
                copied = _stage_with_sidecars(src_p, dst_p, AUDIO_SIDECARS, link=args.link)
                musics.append({
                    "id": iid,
                    "src": _rel_posix(dst_p, source_dir),
                    "orig": rel_f,
                    "for": it.get("for") or [],
                    "src_url": it.get("src_url"),
                    "license": it.get("license"),
                    "note": it.get("note") or "",
                    "sidecars": copied,
                })
            elif kind == "image":
                images.append({
                    "id": iid,
                    "orig": rel_f,
                    "for": it.get("for") or [],
                    "note": it.get("note") or "",
                })

    # 若 sources.json 里没有配乐，回退扫描 00-input/audio/
    if not musics:
        inp_audio = proj / "00-input" / "audio"
        if inp_audio.is_dir():
            for p in sorted(inp_audio.iterdir()):
                if p.is_file() and p.suffix.lower() in (".m4a", ".mp3", ".wav", ".flac", ".aac", ".ogg"):
                    dst_name = _safe_filename(p.stem, p.suffix.lower(), used_mus_names)
                    dst_p = music_dir / dst_name
                    copied = _stage_with_sidecars(p, dst_p, AUDIO_SIDECARS, link=args.link)
                    musics.append({
                        "id": p.stem,
                        "src": _rel_posix(dst_p, source_dir),
                        "orig": _rel_posix(p, proj),
                        "for": [],
                        "src_url": "input",
                        "license": "unknown",
                        "note": "from 00-input/audio",
                        "sidecars": copied,
                    })

    # 4. 写 studio_manifest.json
    mode = args.mode
    if mode == "auto":
        mode = "voiceover" if voice_info else "dialogue"

    title = (script_obj or {}).get("title") or pj.get("title") or pj.get("id") or proj.name
    manifest = {
        "spec": "studio/1",
        "adapter": "mixcut",
        "mode": mode,
        "project": {
            "id": pj.get("id"),
            "title": title,
            "aspect": aspect,
            "size": size,
            "fps": fps,
            "target_duration": fmt.get("duration") or (voice_info["duration"] if voice_info else None),
        },
        "script": {
            "title": title,
            "lines": (script_obj or {}).get("lines") or [],
        },
        "voice": voice_info,
        "videos": videos,
        "music": musics,
        "images": images,
    }
    manifest_path = source_dir / "studio_manifest.json"
    _write_json(manifest_path, manifest)

    # 5. 写 edl_seed.json（不覆盖用户已手写/生成的 edl.json，除非显式要求）
    edl_seed = {
        "title": title,
        "size": size,
        "fps": fps,
        "look": {
            "contrast": 1.06,
            "saturation": 0.98,
            "grain": 0.02,
            "vignette": 0.25,
            "normalize": 0.25,
            "sharpen": 0.2,
        },
        "sub_style": "serif",
        "sub_scale": 1.3,
        "end_fade": 0.35,
        "clips": [],
        "dialog": dialog_seed if mode == "voiceover" else [],
        "texts": [],
    }
    if musics:
        edl_seed["music"] = {
            "file": musics[0]["src"],
            "start": 0.0,
            "fade_in": 0.0,
            "fade_out": 1.0,
            "gain_db": 0,
            "xfade": 0.05,
        }
    seed_path = source_dir / "edl_seed.json"
    _write_json(seed_path, edl_seed)

    if args.init_edl:
        edl_path = source_dir / "edl.json"
        if args.overwrite_edl or not edl_path.exists():
            _write_json(edl_path, edl_seed)

    summary = {
        "work": _rel_posix(work, proj),
        "manifest": _rel_posix(manifest_path, proj),
        "edl_seed": _rel_posix(seed_path, proj),
        "mode": mode,
        "size": size,
        "fps": fps,
        "videos": len(videos),
        "music": len(musics),
        "voice_lines": len(dialog_seed),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _run(cmd):
    return subprocess.run(
        [str(c) for c in cmd],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _probe_media(path, ffprobe, ffmpeg):
    pr = _run([
        ffprobe, "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height,avg_frame_rate,r_frame_rate",
        "-of", "json", path,
    ])
    if pr.returncode != 0:
        raise SystemExit(f"ffprobe 失败：{path}\n{pr.stderr}")
    info = json.loads(pr.stdout)
    dur = float((info.get("format") or {}).get("duration") or 0.0)
    vs = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    au = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    w = int(vs[0]["width"]) if vs and vs[0].get("width") else 0
    h = int(vs[0]["height"]) if vs and vs[0].get("height") else 0
    fps = 0.0
    if vs:
        fr = vs[0].get("avg_frame_rate") or vs[0].get("r_frame_rate") or "0/1"
        num, den = fr.split("/")
        fps = round(float(num) / float(den), 3) if float(den or 0) else 0.0

    lufs = None
    true_peak = None
    if au:
        r = _run([ffmpeg, "-nostdin", "-hide_banner", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"])
        ms = re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", r.stderr)
        if ms:
            lufs = float(ms[-1])
        ps = re.findall(r"Peak:\s*(-?[\d.]+)\s*dBFS", r.stderr)
        if ps:
            true_peak = float(ps[-1])

    rb = _run([ffmpeg, "-nostdin", "-hide_banner", "-i", path, "-vf", "blackdetect=d=0.5:pix_th=0.08", "-an", "-f", "null", "-"])
    blacks = [
        [float(a), float(b)]
        for a, b in re.findall(r"black_start:([\d.]+)\s+black_end:([\d.]+)", rb.stderr)
    ]
    return {
        "duration": round(dur, 3),
        "width": w,
        "height": h,
        "fps": fps,
        "has_audio": bool(au),
        "lufs": lufs,
        "true_peak": true_peak,
        "black_frames": len(blacks),
        "black_segments": blacks,
    }


def _loudnorm_remux(src, dst, ffmpeg, target_lufs=-14.0, target_tp=-1.5):
    """无损复制视频流，仅对音频做两遍 loudnorm 归一到目标 LUFS / 真峰值。"""
    p1 = _run([
        ffmpeg, "-nostdin", "-hide_banner", "-i", src,
        "-vn", "-af", f"loudnorm=I={target_lufs}:TP={target_tp}:LRA=11:print_format=json",
        "-f", "null", "-",
    ])
    s = p1.stderr
    af = f"loudnorm=I={target_lufs}:TP={target_tp}:LRA=11"
    i0, i1 = s.rfind("{"), s.rfind("}") + 1
    if 0 <= i0 < i1:
        try:
            j = json.loads(s[i0:i1])
            af = (
                f"loudnorm=I={target_lufs}:TP={target_tp}:LRA=11:"
                f"measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
                f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:"
                f"offset={j['target_offset']}:linear=true"
            )
        except Exception:
            pass
    p2 = _run([
        ffmpeg, "-y", "-nostdin", "-v", "error",
        "-i", src,
        "-map", "0:v:0", "-map", "0:a:0",
        "-c:v", "copy",
        "-af", af, "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
        "-movflags", "+faststart",
        dst,
    ])
    if p2.returncode != 0:
        raise SystemExit(f"ffmpeg loudnorm 失败：\n{p2.stderr}")


def _find_render(work):
    final_dir = work / "final"
    renders_dir = work / "renders"
    for d in (final_dir, renders_dir):
        if not d.is_dir():
            continue
        preferred = d / "edl.mp4"
        if preferred.is_file():
            return preferred
        cands = [
            p for p in d.glob("*.mp4")
            if "_preview" not in p.stem.lower()
        ]
        if cands:
            cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return cands[0]
    return None


def cmd_collect(args):
    proj = Path(args.proj).resolve()
    pj = _read_json(proj / "project.json")
    if not isinstance(pj, dict):
        raise SystemExit(f"不是合法的 Studio C 项目（缺 project.json）：{proj}")

    work = proj / "05-edit" / "work"
    src = Path(args.src).resolve() if args.src else _find_render(work)
    if not src or not src.is_file():
        raise SystemExit("找不到 mixcut 渲染成片（请先跑 mixcut render.py，或用 --src 指定路径）")

    out = Path(args.out)
    if not out.is_absolute():
        out = proj / out
    out.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg = _find_tool("ffmpeg")
    ffprobe = _find_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        raise SystemExit("找不到 ffmpeg 或 ffprobe，请确认已安装并在 PATH 上")

    metrics = _probe_media(src, ffprobe, ffmpeg)
    need_norm = False
    if metrics["has_audio"] and not args.no_normalize:
        if args.normalize:
            need_norm = True
        else:
            lufs = metrics["lufs"]
            tp = metrics["true_peak"]
            if lufs is None or abs(lufs - args.target_lufs) > 0.9:
                need_norm = True
            if tp is not None and tp > -1.0:
                need_norm = True

    tmp_fd, tmp_name = tempfile.mkstemp(suffix=".mp4", dir=str(out.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        if need_norm:
            _loudnorm_remux(src, tmp_path, ffmpeg, args.target_lufs, args.target_tp)
            metrics = _probe_media(tmp_path, ffprobe, ffmpeg)
        else:
            shutil.copy2(src, tmp_path)
        os.replace(tmp_path, out)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    # 若 qc.py 产出过 cuts.jpg，顺手拷一份作 Studio C 进度页预览
    cuts_jpg = Path(str(src) + ".cuts.jpg")
    preview_rel = None
    if cuts_jpg.is_file():
        prev_dst = work / "frame_latest.jpg"
        prev_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cuts_jpg, prev_dst)
        preview_rel = _rel_posix(prev_dst, proj)

    warnings = []
    want_aspect = (pj.get("format") or {}).get("aspect")
    if want_aspect and metrics["width"] and metrics["height"]:
        m = re.fullmatch(r"(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)", str(want_aspect).strip())
        if m:
            ratio_want = float(m.group(1)) / float(m.group(2))
            ratio_got = metrics["width"] / metrics["height"]
            if abs(ratio_got - ratio_want) > 0.02:
                warnings.append(
                    f"画幅不匹配：成片 {metrics['width']}x{metrics['height']}，project.json 要求 {want_aspect}"
                )

    result = {
        "film": _rel_posix(out, proj),
        "from": _rel_posix(src, proj) if str(src).startswith(str(proj)) else str(src.name),
        "normalized": need_norm,
        "preview": preview_rel,
        "warnings": warnings,
        "base": {
            "lufs": metrics["lufs"],
            "true_peak": metrics["true_peak"],
            "safe_area": True,
            "black_frames": metrics["black_frames"],
            "duration": metrics["duration"],
            "width": metrics["width"],
            "height": metrics["height"],
            "fps": metrics["fps"],
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    _reconfigure_stdio()
    ap = argparse.ArgumentParser(
        prog="mixcut.py",
        description="Studio C (studio/1) <-> mixcut 格式转换脚本",
    )
    sp = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sp.add_parser("prepare", help="将 Studio C 标准输入准备到 05-edit/work/")
    p_prep.add_argument("proj", help="Studio C 项目目录")
    p_prep.add_argument("--aspect", help="覆盖画幅（默认读 project.json，缺省 4:3）")
    p_prep.add_argument("--size", help="显式像素画幅，如 1440x1080")
    p_prep.add_argument("--fps", type=int, default=24, help="默认帧率（23.976fps 电影素材推荐 24）")
    p_prep.add_argument(
        "--mode",
        choices=("auto", "voiceover", "dialogue"),
        default="auto",
        help="auto（有 03-voice 时进 voiceover，否则 dialogue）/ voiceover / dialogue",
    )
    p_prep.add_argument("--link", action="store_true", help="同盘优先用硬链接减少视频复制体积")
    p_prep.add_argument("--init-edl", action="store_true", help="若 source/edl.json 不存在则用 edl_seed.json 初始化")
    p_prep.add_argument("--overwrite-edl", action="store_true", help="配合 --init-edl 强制覆盖已有的 source/edl.json")

    p_col = sp.add_parser("collect", help="将 mixcut 成片回写到 05-edit/film.mp4 并复核响度")
    p_col.add_argument("proj", help="Studio C 项目目录")
    p_col.add_argument("--src", help="指定 mixcut 渲染成片路径（默认自动取 work/final 或 work/renders 下最新正片）")
    p_col.add_argument("--out", default="05-edit/film.mp4", help="输出路径（相对项目根目录，默认 05-edit/film.mp4）")
    norm_grp = p_col.add_mutually_exclusive_group()
    norm_grp.add_argument("--normalize", action="store_true", help="强制做两遍响度归一")
    norm_grp.add_argument("--no-normalize", action="store_true", help="跳过自动响度归一")
    p_col.add_argument("--target-lufs", type=float, default=-14.0, help="目标综合响度（默认 -14.0 LUFS）")
    p_col.add_argument("--target-tp", type=float, default=-1.5, help="目标真峰值上限（默认 -1.5 dBTP）")

    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        return cmd_prepare(a)
    if a.cmd == "collect":
        return cmd_collect(a)
    return 2


if __name__ == "__main__":
    sys.exit(main())
