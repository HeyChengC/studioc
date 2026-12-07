# -*- coding: utf-8 -*-
"""Studio C 的 sound 转换。

Converts a Freesound clip downloaded by modules/05-edit/addons/sound/scripts/sfx.py
into a clean 48 kHz / 16-bit stereo PCM WAV (leading silence trimmed, optional max-dur
with smooth fade-out, peak <= -1.2 dBTP) inside <proj>/04-assets/audio/sfx/<id>.wav,
and registers full provenance (src_url, license, author, optional x_credit) in
<proj>/04-assets/sources.json per studio/1 spec.

Usage:
  python -X utf8 studioc/adapters/sound.py ingest <proj> <input_audio> --id <sfx_id>
         [--key fs:<id>] [--start 0] [--max-dur 0.5] [--for l06,l08] [--note "..."]
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def _find_credit_row(credits_path: Path, key: str, sid: str, src_name: str) -> dict:
    if not credits_path.exists():
        return {}
    try:
        data = json.loads(credits_path.read_text("utf-8"))
    except Exception:
        return {}
    candidates = [c for c in (key, sid, f"fs:{sid}" if sid else "") if c]
    if isinstance(data, dict):
        for c in candidates + [src_name]:
            if c in data and isinstance(data[c], dict):
                return data[c]
        items = data.get("items")
        if isinstance(items, list):
            data = items
        else:
            return {}
    if isinstance(data, list):
        matched = {}
        for item in data:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id") or "").strip()
            item_file = Path(str(item.get("file") or "")).name if item.get("file") else ""
            if (item_id and item_id in candidates) or (item_file and item_file == src_name):
                matched = item
        return matched
    return {}


def _normalize_license(lic_raw: str) -> str:
    raw = (lic_raw or "unknown").strip()
    upper = raw.upper()
    if "NC" in upper:
        return raw
    if "CC0" in upper or "CREATIVE COMMONS 0" in upper or "ZERO" in upper:
        return "CC0"
    if upper == "BY" or upper.startswith("CC BY") or upper.startswith("CC-BY") or "ATTRIBUTION" in upper:
        return "CC BY" if upper in ("BY", "CC-BY", "CC BY") else raw
    return raw


def load_meta(key: str, src_path: Path):
    if not key:
        m = re.search(r"fs[_:-]?(\d+)", src_path.stem)
        if m:
            key = f"fs:{m.group(1)}"
    sid = key.split(":", 1)[1] if key and ":" in key else (key if key.isdigit() else "")
    row = _find_credit_row(src_path.parent / "credits.json", key, sid, src_path.name)
    lic = _normalize_license(str(row.get("license") or "unknown"))
    author = str(row.get("author") or "").strip()
    title = str(row.get("name") or row.get("title") or src_path.stem).strip()
    url = str(row.get("url") or "").strip() or (f"https://freesound.org/s/{sid}/" if sid else "unknown")
    credit = f'"{title}" by {author} ({url}), {lic}' if lic not in ("CC0", "unknown") and author else None
    return {"key": key, "sid": sid, "title": title, "author": author, "license": lic, "url": url, "credit": credit}


def probe_dur(wav_path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav_path)],
        text=True,
    ).strip()
    return round(float(out or 0), 3)


def transcode(src: Path, dst: Path, start: float, max_dur: float | None):
    dst.parent.mkdir(parents=True, exist_ok=True)
    # Trim leading silence gently, normalize peak safely to -1.2 dBFS, output 48k stereo 16-bit PCM WAV
    af = [
        "silenceremove=start_periods=1:start_duration=0:start_threshold=-42dB",
        "highpass=f=30",
    ]
    if max_dur and max_dur > 0.05:
        fd = min(0.06, max_dur * 0.22)
        af.append(f"atrim=0:{max_dur:.3f}")
        af.append(f"afade=t=in:st=0:d=0.004")
        af.append(f"afade=t=out:st={max(0.0, max_dur - fd):.3f}:d={fd:.3f}")
    else:
        af.append("afade=t=in:st=0:d=0.004")
    af.append("alimiter=limit=0.87:attack=2:release=40")

    cmd = ["ffmpeg", "-v", "error", "-y"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src), "-af", ",".join(af), "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dst)]
    subprocess.run(cmd, check=True)


def register_source(proj: Path, item: dict):
    sp = proj / "04-assets" / "sources.json"
    sp.parent.mkdir(parents=True, exist_ok=True)
    data = {"spec": "studio/1", "items": []}
    if sp.exists():
        try:
            data = json.loads(sp.read_text("utf-8"))
        except Exception:
            pass
    items = [x for x in data.get("items", []) if x.get("id") != item["id"]]
    items.append(item)
    data["spec"] = data.get("spec") or "studio/1"
    data["items"] = items
    sp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Studio C 的 sound 转换：将下载的音效转 48k WAV 并登记到项目")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest", help="Transcode to 48k WAV and register in 04-assets/sources.json")
    p.add_argument("proj", help="Studio C project directory")
    p.add_argument("src", help="Downloaded mp3/wav file path")
    p.add_argument("--id", required=True, help="Asset ID (e.g. pen_write)")
    p.add_argument("--key", default="", help="Freesound cache key (e.g. fs:565206)")
    p.add_argument("--start", type=float, default=0.0, help="Start offset seconds")
    p.add_argument("--max-dur", type=float, default=None, help="Max duration seconds (with smooth fade-out)")
    p.add_argument("--for", dest="for_lines", default="", help="Comma-separated script line IDs (e.g. l06,l08)")
    p.add_argument("--note", default="", help="Short description")
    args = ap.parse_args()

    proj = Path(args.proj).resolve()
    src = Path(args.src).resolve()
    if not src.exists():
        sys.exit(f"找不到输入音频：{src}")

    meta = load_meta(args.key, src)
    if "NC" in meta["license"].upper():
        sys.exit(f"拒绝入库：{meta['key']} 许可为 {meta['license']}（含非商用限制），请改选 CC0 或 CC BY")

    rel = f"04-assets/audio/sfx/{args.id}.wav"
    dst = proj / rel
    transcode(src, dst, args.start, args.max_dur)
    dur = probe_dur(dst)

    entry = {
        "id": args.id,
        "file": rel,
        "kind": "audio",
        "for": [x.strip() for x in args.for_lines.split(",") if x.strip()],
        "src_url": meta["url"],
        "license": meta["license"],
        "author": meta["author"] or "unknown",
        "note": args.note or f"Freesound 实录拟音：{meta['title']}（{dur}s）",
        "x_dur": dur,
    }
    if meta["credit"]:
        entry["x_credit"] = meta["credit"]
    register_source(proj, entry)
    print(f"OK → {rel} ({dur}s, {meta['license']}, {meta['url']})")


if __name__ == "__main__":
    main()
