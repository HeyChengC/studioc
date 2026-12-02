// studioc_io.mjs —— Studio C 原生读写桥接（无需外部 adapter）
// 直接识别 Studio C 项目目录（含 project.json），自动读取：
//   - project.json（画幅 format.aspect、目标时长）
//   - 02-script/script.json（台词正文）
//   - 03-voice/words.json + [03-voice/host.mp4]（逐字 [字, 起, 止] → 渲染器 timeline.json）
//   - 04-assets/sources.json + [04-assets/news/news.json]（素材清单 → sources_map.json）
// 也兼容独立片子目录（如 --demo / --demo2 / --demo-v 演示工程）。
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

export const SKILL_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const STUDIOC_ROOT = path.resolve(SKILL_DIR, '../../..');

export function readJson(p, fallback = null) {
  try {
    const raw = fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '');
    return JSON.parse(raw);
  } catch {
    return fallback;
  }
}

export function writeJson(p, obj) {
  fs.mkdirSync(path.dirname(p), {recursive: true});
  fs.writeFileSync(p, JSON.stringify(obj, null, 1) + '\n', 'utf8');
}

export function loadLocalConfig() {
  return readJson(path.join(SKILL_DIR, 'scripts', 'local.json'), {}) ?? {};
}

export function getFFmpeg() {
  const local = loadLocalConfig();
  return process.env.FFMPEG || local.ffmpeg || 'ffmpeg';
}

export function getFFprobe() {
  const local = loadLocalConfig();
  if (process.env.FFPROBE) return process.env.FFPROBE;
  if (local.ffprobe) return local.ffprobe;
  const ff = getFFmpeg();
  if (ff !== 'ffmpeg' && /ffmpeg(\.exe)?$/i.test(ff)) {
    const cand = ff.replace(/ffmpeg(\.exe)?$/i, 'ffprobe$1');
    if (fs.existsSync(cand)) return cand;
  }
  return 'ffprobe';
}

export function loadPlaywright() {
  const local = loadLocalConfig();
  const candidates = [
    process.env.PLAYWRIGHT_FROM,
    local.playwright_from,
    path.join(SKILL_DIR, 'package.json'),
    path.join(process.cwd(), 'package.json'),
    fileURLToPath(import.meta.url),
  ].filter(Boolean);
  for (const target of candidates) {
    try {
      return createRequire(target)('playwright');
    } catch {}
  }
  throw new Error(
    `找不到 playwright：请在 ${SKILL_DIR} 下运行 npm install && npx playwright install chromium，` +
    '或设置环境变量 PLAYWRIGHT_FROM 指向装了 playwright 的 package.json'
  );
}

export function isStudioProject(dir) {
  if (!dir) return false;
  return fs.existsSync(path.join(path.resolve(dir), 'project.json'));
}

export function resolveContext(targetDir) {
  const abs = path.resolve(targetDir || '.');
  if (isStudioProject(abs)) {
    const editDir = path.join(abs, '05-edit');
    const workDir = path.join(editDir, 'work');
    return {
      isProject: true,
      projDir: abs,
      editDir,
      workDir,
      projectJsonPath: path.join(abs, 'project.json'),
      scriptPath: path.join(abs, '02-script', 'script.json'),
      factsPath: path.join(abs, '02-script', 'facts.md'),
      wordsPath: path.join(abs, '03-voice', 'words.json'),
      sourcesPath: path.join(abs, '04-assets', 'sources.json'),
      newsJsonPath: path.join(abs, '04-assets', 'news', 'news.json'),
      shotsMdPath: path.join(editDir, 'shots.md'),
      filmOutPath: path.join(editDir, 'film.mp4'),
      reviewPath: path.join(editDir, 'review.json'),
    };
  }
  return {
    isProject: false,
    projDir: null,
    editDir: abs,
    workDir: abs,
    projectJsonPath: null,
    scriptPath: path.join(abs, 'script.json'),
    factsPath: null,
    wordsPath: null,
    sourcesPath: null,
    newsJsonPath: null,
    shotsMdPath: path.join(abs, 'shots.md'),
    filmOutPath: path.join(abs, 'out', 'film.mp4'),
    reviewPath: path.join(abs, 'out', 'review.json'),
  };
}

export function parseAspect(aspectStr) {
  const s = String(aspectStr || '').trim().replace(/[：x×]/g, ':');
  const m = s.match(/^(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)$/);
  if (!m) return {raw: s || null, w: 16, h: 9, vertical: false, supported: true};
  const w = Number(m[1]), h = Number(m[2]);
  const r = w / h;
  const is16x9 = Math.abs(r - 16 / 9) < 0.03;
  const is9x16 = Math.abs(r - 9 / 16) < 0.03;
  return {raw: `${m[1]}:${m[2]}`, w, h, vertical: h > w, supported: is16x9 || is9x16};
}

export function probeVideo(videoPath) {
  if (!videoPath || !fs.existsSync(videoPath)) return null;
  try {
    const r = spawnSync(
      getFFprobe(),
      ['-v', 'error', '-show_entries', 'stream=codec_type,width,height,avg_frame_rate,r_frame_rate:format=duration', '-of', 'json', videoPath],
      {encoding: 'utf8', timeout: 15000}
    );
    if (r.status !== 0 || !r.stdout) return null;
    const info = JSON.parse(r.stdout);
    const vs = (info.streams || []).find(s => s.codec_type === 'video');
    const parseFps = str => {
      if (!str || str === '0/0') return null;
      if (str.includes('/')) {
        const [a, b] = str.split('/').map(Number);
        if (!b) return null;
        const v = Math.round((a / b) * 1000) / 1000;
        return Math.abs(v - Math.round(v)) < 0.01 ? Math.round(v) : v;
      }
      const v = Number(str);
      return Number.isFinite(v) && v > 0 ? v : null;
    };
    const fps = vs ? (parseFps(vs.avg_frame_rate) ?? parseFps(vs.r_frame_rate) ?? 30) : null;
    return {
      width: vs?.width ?? null,
      height: vs?.height ?? null,
      fps,
      duration: Number(info.format?.duration || 0) || null,
    };
  } catch {
    return null;
  }
}

// 把 Studio C words.json 单句的 chars（[字, 起, 止] 或 [字, 起]）严格对齐到 text 的每个字符索引，
// 确保 film_base.js / kit.js 用 text.indexOf(word) 查 b.chars[k][1] 永不越界。
export function alignCharsToText(text, rawChars, start, end) {
  const str = String(text ?? '');
  const s0 = Number(start ?? 0);
  const s1 = Math.max(s0, Number(end ?? s0));
  if (!str.length) return [];

  // 展平可能出现的多字符 token（例如 ["10", 0.5, 0.7]）
  const flat = [];
  if (Array.isArray(rawChars)) {
    for (const entry of rawChars) {
      if (!Array.isArray(entry) || entry.length < 2) continue;
      const tok = String(entry[0] ?? '');
      const t0 = Number(entry[1]);
      const t1 = entry.length >= 3 && entry[2] != null ? Number(entry[2]) : t0;
      if (!Number.isFinite(t0)) continue;
      if (!tok.length) continue;
      const n = tok.length;
      const dt = Math.max(0, t1 - t0) / n;
      for (let i = 0; i < n; i++) {
        flat.push([tok[i], t0 + i * dt, t0 + (i + 1) * dt]);
      }
    }
  }

  // 如果展平后长度正好等于 str.length，直接返回标准 3 元组
  if (flat.length === str.length) {
    return flat.map(([ch, a, b]) => [ch, +a.toFixed(4), +b.toFixed(4)]);
  }

  // 否则按字符顺序贪心匹配，再对未匹配字符（如标点/空格）按前后插值
  const timesA = new Array(str.length).fill(null);
  const timesB = new Array(str.length).fill(null);
  let j = 0;
  for (let i = 0; i < str.length && j < flat.length; i++) {
    const ch = str[i];
    // 在前向窗口内找同字符
    let found = -1;
    const lim = Math.min(flat.length, j + 6);
    for (let k = j; k < lim; k++) {
      if (flat[k][0] === ch) {
        found = k;
        break;
      }
    }
    if (found >= 0) {
      timesA[i] = flat[found][1];
      timesB[i] = flat[found][2];
      j = found + 1;
    }
  }

  const known = [];
  for (let i = 0; i < str.length; i++) {
    if (timesA[i] != null) known.push(i);
  }
  if (!known.length) {
    const dt = (s1 - s0) / str.length;
    return Array.from({length: str.length}, (_, i) => [
      str[i],
      +(s0 + i * dt).toFixed(4),
      +(s0 + (i + 1) * dt).toFixed(4),
    ]);
  }
  for (let i = 0; i < str.length; i++) {
    if (timesA[i] != null) continue;
    let lo = -1, hi = -1;
    for (const k of known) {
      if (k < i) lo = k;
      else if (k > i && hi < 0) hi = k;
    }
    if (lo < 0) {
      const span = Math.max(0, timesA[hi] - s0);
      const step = span / (hi + 1);
      timesA[i] = s0 + i * step;
      timesB[i] = timesA[i] + step;
    } else if (hi < 0) {
      const rem = str.length - lo - 1;
      const span = Math.max(0, s1 - timesB[lo]);
      const step = rem > 0 ? span / rem : 0;
      timesA[i] = timesB[lo] + (i - lo - 1) * step;
      timesB[i] = timesA[i] + step;
    } else {
      const a0 = timesB[lo], a1 = timesA[hi];
      const step = (a1 - a0) / (hi - lo);
      timesA[i] = a0 + (i - lo - 0.5) * step;
      timesB[i] = timesA[i] + Math.max(0, step);
    }
  }
  // 保证单调不减
  for (let i = 1; i < str.length; i++) {
    if (timesA[i] < timesA[i - 1]) timesA[i] = timesA[i - 1];
    if (timesB[i] < timesA[i]) timesB[i] = timesA[i];
  }
  return Array.from({length: str.length}, (_, i) => [
    str[i],
    +Math.max(0, timesA[i]).toFixed(4),
    +Math.max(0, timesB[i]).toFixed(4),
  ]);
}

export function wordsToTimeline(words, opts = {}) {
  const meta = opts.meta ?? {};
  const lines = Array.isArray(words?.lines) ? words.lines : [];
  const beats = lines.map(l => {
    const start = Number(l.start ?? 0);
    const end = Number(l.end ?? start);
    return {
      id: l.id,
      text: String(l.text ?? ''),
      start: +start.toFixed(4),
      end: +end.toFixed(4),
      wav: null,
      chars: alignCharsToText(l.text, l.chars, start, end),
    };
  });
  const lastEnd = beats.length ? beats[beats.length - 1].end : 0;
  const tail = Number(opts.tail ?? meta.tail ?? 0);
  const rawDur = Number(words?.duration || 0);
  const duration = +Math.max(rawDur, lastEnd + tail).toFixed(4);
  const fps = opts.fps ?? meta.fps ?? opts.hostInfo?.fps ?? words?.fps ?? 30;

  const tl = {
    spec: 'studio/1',
    fps,
    duration,
    pre: meta.pre ?? 0,
    title: meta.title ?? null,
    beats,
    inserts: meta.inserts ?? [],
    audio: words?.audio ?? null,
    video: words?.video ?? null,
  };
  if (opts.hostRel) {
    tl.host = {
      src: opts.hostRel,
      offset: Number(meta.host_offset ?? 0),
      fps,
      w: opts.hostInfo?.width ?? null,
      h: opts.hostInfo?.height ?? null,
    };
  }
  return tl;
}

export function buildSourcesMap(sources, newsJson, projDir) {
  const items = Array.isArray(sources?.items) ? sources.items : [];
  const active = items.filter(it => it && typeof it === 'object' && !it.x_unused);
  const byId = {};
  const byKind = {image: [], video: [], audio: []};
  for (const it of active) {
    const entry = {
      id: it.id || path.basename(it.file || '', path.extname(it.file || '')),
      file: it.file,
      kind: it.kind,
      for: Array.isArray(it.for) ? it.for : [],
      src_url: it.src_url || '',
      license: it.license || 'unknown',
      author: it.author || '',
      note: it.note || '',
      exists: Boolean(it.file && fs.existsSync(path.join(projDir, it.file))),
    };
    byId[entry.id] = entry;
    if (byKind[entry.kind]) byKind[entry.kind].push(entry);
  }
  return {
    spec: 'studio/1',
    by_id: byId,
    by_kind: byKind,
    news: newsJson || {},
  };
}

export function syncStudioProject(projDir, opts = {}) {
  const ctx = resolveContext(projDir);
  if (!ctx.isProject) throw new Error(`不是 Studio C 项目（缺 project.json）：${projDir}`);

  const pj = readJson(ctx.projectJsonPath, {});
  const script = readJson(ctx.scriptPath, null);
  const words = readJson(ctx.wordsPath, null);
  const sources = readJson(ctx.sourcesPath, {spec: 'studio/1', items: []});
  const newsJson = readJson(ctx.newsJsonPath, null);
  const meta = readJson(path.join(ctx.workDir, 'film_meta.json'), {}) ?? {};

  const warnings = [];
  if (!script || !Array.isArray(script.lines) || !script.lines.length) {
    warnings.push('缺 02-script/script.json 或 lines 为空');
  }
  if (!words || !Array.isArray(words.lines) || !words.lines.length) {
    warnings.push('缺 03-voice/words.json 或 lines 为空（05-edit 依赖 03-voice 先产出逐字时间轴）');
  }
  if (script?.lines && words?.lines) {
    const a = script.lines.map(l => `${l.id}|${l.text}`).join('\n');
    const b = words.lines.map(l => `${l.id}|${l.text}`).join('\n');
    if (a !== b) {
      warnings.push('02-script/script.json 与 03-voice/words.json 的句子 id 或正文不一致：若是改过稿子，请先退回 03-voice 重出 words.json');
    }
  }
  if (words?.x_tts?.temp) {
    warnings.push('03-voice/words.json 当前是临时占位配音（temp: true），正式交片和发布前需退回 03-voice 换成正式配音并重渲');
  }

  // 检测真人口播视频
  let hostFileRel = words?.video || null;
  if (!hostFileRel && fs.existsSync(path.join(ctx.projDir, '03-voice', 'host.mp4'))) {
    hostFileRel = '03-voice/host.mp4';
  }
  const hostAbs = hostFileRel ? path.join(ctx.projDir, hostFileRel) : null;
  const hasHost = Boolean(hostAbs && fs.existsSync(hostAbs));
  const hostInfo = hasHost ? probeVideo(hostAbs) : null;

  fs.mkdirSync(ctx.workDir, {recursive: true});

  if (script) {
    writeJson(path.join(ctx.workDir, 'script.json'), script);
  }

  let timeline = null;
  if (words) {
    timeline = wordsToTimeline(words, {
      meta,
      tail: opts.tail,
      fps: opts.fps,
      hostRel: hasHost ? hostFileRel : null,
      hostInfo,
    });
    writeJson(path.join(ctx.workDir, 'timeline.json'), timeline);
  }

  const sourcesMap = buildSourcesMap(sources, newsJson, ctx.projDir);
  writeJson(path.join(ctx.workDir, 'sources_map.json'), sourcesMap);

  const aspectInfo = parseAspect(pj?.format?.aspect);
  const vertical = opts.forceVertical ? true : opts.forceHorizontal ? false : aspectInfo.vertical;

  return {
    ctx,
    project: pj,
    aspectInfo,
    vertical,
    hasHost,
    hostFileRel,
    hostInfo,
    timeline,
    sourcesMap,
    warnings,
  };
}

// 字体目录查找（不硬编码个人路径）：
// 1. 环境变量 WALLSTREET_FONTS_DIR
// 2. 可选本机 scripts/local.json 的 fonts_dir（不进仓库）
// 3. <skill>/fonts/
// 4. studioc/config.json 的 font_dirs
// 5. 系统字体目录中精确匹配本风格所需 4 套字体
const FONT_KEYS = ['bebasneue', 'alimamashuheiti', 'misans', 'montserrat'];
const FONT_EXT = /\.(ttf|otf|woff2?)$/i;

function scanDirFonts(dir, filterWallstreetOnly = false) {
  const found = [];
  if (!dir || !fs.existsSync(dir)) return found;
  const walk = cur => {
    let entries;
    try {
      entries = fs.readdirSync(cur, {withFileTypes: true});
    } catch {
      return;
    }
    for (const e of entries) {
      const full = path.join(cur, e.name);
      if (e.isDirectory()) {
        walk(full);
      } else if (FONT_EXT.test(e.name)) {
        const low = e.name.toLowerCase();
        if (!filterWallstreetOnly || FONT_KEYS.some(k => low.includes(k))) {
          found.push(full);
        }
      }
    }
  };
  walk(dir);
  return found;
}

export function linkOrCopyFonts(targetWorkDir) {
  const dst = path.join(targetWorkDir, 'fonts');
  const missingFamilies = files => {
    const lows = files.map(f => path.basename(f).toLowerCase());
    return FONT_KEYS.filter(k => !lows.some(l => l.includes(k)));
  };

  const local = loadLocalConfig();
  const cfg = readJson(path.join(STUDIOC_ROOT, 'config.json'), {}) ?? {};
  const cfgDirs = (Array.isArray(cfg.font_dirs) ? cfg.font_dirs : []).map(d =>
    path.isAbsolute(d) ? d : path.resolve(STUDIOC_ROOT, d)
  );
  const dedicatedDirs = [
    process.env.WALLSTREET_FONTS_DIR,
    local.fonts_dir,
    path.join(SKILL_DIR, 'fonts'),
    ...cfgDirs,
  ].filter(Boolean).map(d => path.resolve(d));

  for (const dir of dedicatedDirs) {
    if (!fs.existsSync(dir)) continue;
    const matched = scanDirFonts(dir, true);
    if (!matched.length) continue;
    const directFiles = fs.readdirSync(dir).filter(f => FONT_EXT.test(f));
    if (directFiles.length) {
      try {
        if (fs.existsSync(dst)) {
          const st = fs.lstatSync(dst);
          if (st.isSymbolicLink()) fs.unlinkSync(dst);
          else fs.rmSync(dst, {recursive: true, force: true});
        }
        fs.symlinkSync(dir, dst, 'junction');
        return {ok: true, mode: 'junction', path: dir, missing: missingFamilies(matched)};
      } catch {}
    }
    fs.mkdirSync(dst, {recursive: true});
    for (const f of matched) {
      fs.copyFileSync(f, path.join(dst, path.basename(f)));
    }
    return {ok: true, mode: 'copy', path: dir, count: matched.length, missing: missingFamilies(matched)};
  }

  if (fs.existsSync(dst)) {
    const cur = fs.readdirSync(dst).filter(f => FONT_EXT.test(f));
    if (cur.length) return {ok: true, mode: 'existing', path: dst, missing: missingFamilies(cur)};
  }

  // 回退查系统字体目录（仅拷贝匹配本风格 4 套字体的文件）
  const sysDirs = process.platform === 'win32'
    ? [
        path.join(process.env.WINDIR || 'C:\\Windows', 'Fonts'),
        path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'Windows', 'Fonts'),
      ]
    : process.platform === 'darwin'
      ? ['/Library/Fonts', '/System/Library/Fonts', path.join(process.env.HOME || '', 'Library/Fonts')]
      : ['/usr/share/fonts', '/usr/local/share/fonts', path.join(process.env.HOME || '', '.local/share/fonts')];

  const sysMatched = [];
  for (const d of sysDirs) {
    sysMatched.push(...scanDirFonts(d, true));
  }
  if (sysMatched.length) {
    fs.mkdirSync(dst, {recursive: true});
    for (const f of sysMatched) {
      const target = path.join(dst, path.basename(f));
      if (!fs.existsSync(target)) fs.copyFileSync(f, target);
    }
    return {ok: true, mode: 'system-copy', count: sysMatched.length, missing: missingFamilies(sysMatched)};
  }
  return {ok: false, mode: 'missing', missing: [...FONT_KEYS]};
}

// 仅用于 --demo / --demo2 / --demo-v 离线演示工程的估算时间线（Studio C 正式片一律读 03-voice/words.json）
const charDur = ch =>
  /[㐀-鿿〇]/.test(ch) ? 0.235
  : /[0-9]/.test(ch) ? 0.17
  : /[A-Za-z]/.test(ch) ? 0.075
  : /[，、：；,:;]/.test(ch) ? 0.2
  : /[。！？!?…]/.test(ch) ? 0.28
  : /\s/.test(ch) ? 0.06 : 0.1;

export function demoStubTimeline(S) {
  let t = 0.15 + (S.pre ?? 0);
  const beats = [], inserts = [];
  let title = null;
  for (const ln of S.lines ?? []) {
    if (!ln.id || !ln.text) throw Error(`script.json 的每一句都要有 id 和 text：${JSON.stringify(ln)}`);
    const chars = [];
    let x = 0;
    for (const ch of ln.text) {
      const d = charDur(ch);
      chars.push([ch, +(t + x).toFixed(4), +(t + x + d).toFixed(4)]);
      x += d;
    }
    beats.push({id: ln.id, text: ln.text, start: +t.toFixed(4), end: +(t + x).toFixed(4), wav: null, chars});
    t += x + (ln.gap ?? 0.35);
    if (ln.bite) {
      const bt = ln.bite;
      t += (bt.pre ?? 0.15) - (ln.gap ?? 0.35);
      const t0 = t, parts = [];
      for (const [src, a, l, sub, g] of bt.parts) {
        parts.push({src, in: a, dur: l, gain_db: g, start: +t.toFixed(4), end: +(t + l).toFixed(4), sub});
        t += l;
      }
      inserts.push({id: `bite_${ln.id}`, after: ln.id, start: +t0.toFixed(4), end: +t.toFixed(4), parts});
      t += bt.post ?? 0.4;
    }
    if (S.title?.after === ln.id) {
      title = {start: +t.toFixed(4), end: +(t + S.title.len).toFixed(4)};
      t += S.title.len;
    }
  }
  return {fps: 30, duration: +(t + 0.95).toFixed(4), pre: S.pre ?? 0, title, beats, inserts, stub: true};
}
