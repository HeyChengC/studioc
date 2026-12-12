// render.mjs —— Studio C 05-edit/wallstreet 逐帧渲染器（Headless Playwright + ffmpeg）
// 直接支持 Studio C 项目目录（自动读 02-script / 03-voice/words.json / 04-assets/sources.json，无需 adapter）：
//   node scripts/render.mjs <项目> --check                    # 模板档自检（几秒，不渲染）→ 05-edit/work/out/check.json
//   node scripts/render.mjs <项目> --sheet                    # 每镜开头/中间/末尾三帧拼图 → 05-edit/work/out/sheet.png
//   node scripts/render.mjs <项目> --stills 0,1.2,4.5         # 看静帧 → 05-edit/work/stills/still_*.png + frame_latest.jpg
//   node scripts/render.mjs <项目> --preview [--range 0:15]   # 720p 半分辨率带声音预览 → 05-edit/work/preview.mp4
//   node scripts/render.mjs <项目> --video --h 720|1080       # 仅渲无声画面 → 05-edit/work/out/visual_<H>.mp4
//   node scripts/render.mjs <项目> --film [--workers 2]       # 1080 成片画面 + 自动混音封装 → 05-edit/film.mp4
//   node scripts/render.mjs <项目> --moves [--prev 上一条]     # 手写档手法用量检查 → 05-edit/work/out/moves.json
//
// 也兼容旧式参数：--dir <目录>、--page index2.html、--out <输出目录>、--out-film <成片.mp4>、--no-audio、--threads 4。
// 硬约束：始终以 headless: true 运行，绝不弹可见窗口、绝不抢前台。
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import {spawn, spawnSync} from 'node:child_process';
import {once} from 'node:events';
import {fileURLToPath} from 'node:url';
import {
  SKILL_DIR,
  loadPlaywright,
  getFFmpeg,
  resolveContext,
  syncStudioProject,
  readJson,
} from './studioc_io.mjs';

const rawArgs = process.argv.slice(2);
const VAL_FLAGS = new Set([
  '--dir', '--work-dir', '--page', '--out', '--out-film', '--h', '--stills',
  '--range', '--workers', '--threads', '--worker', '--port', '--prev', '--audio', '--crf', '--preset',
]);

function arg(k) {
  const i = rawArgs.indexOf(k);
  return i >= 0 ? rawArgs[i + 1] : null;
}
function has(k) {
  return rawArgs.includes(k);
}
function positional() {
  for (let i = 0; i < rawArgs.length; i++) {
    if (VAL_FLAGS.has(rawArgs[i])) { i++; continue; }
    if (!rawArgs[i].startsWith('--')) return rawArgs[i];
  }
  return null;
}

const {chromium} = loadPlaywright();
const FF = getFFmpeg();

// ── 加速（2026-12-12）：浏览器优先用显卡画、视频优先用显卡压；哪一步用不了就自动退回 CPU，画面一样，只是慢 ──
// 环境变量：RENDER_GPU=0 浏览器不用显卡；RENDER_GPU=high 双显卡笔记本强制用独显（WebGL/3D 重的片子可能更快；普通页面集显截图反而快）
//           RENDER_ENC=libx264（或 h264_nvenc / h264_amf / h264_qsv / h264_videotoolbox）指定编码器，不自动试
const GPU_ARGS = process.env.RENDER_GPU === '0' ? [] : ['--ignore-gpu-blocklist', '--enable-gpu', '--enable-gpu-rasterization', '--enable-unsafe-swiftshader',
  ...(process.platform === 'win32' ? ['--use-angle=d3d11'] : process.platform === 'darwin' ? ['--use-angle=metal'] : []),
  ...(process.env.RENDER_GPU === 'high' ? ['--force_high_performance_gpu'] : [])];
// 同一个画质档（crf）在各编码器上的参数。实测（1080×1920，SSIM/PSNR）：nvenc -cq N 画质 ≥ libx264 -crf N；amf 要 qp = N-2 才追平
function encArgs(enc, crf, preset = 'medium') {
  const q = Number(crf);
  if (enc === 'h264_nvenc') return ['-c:v', enc, '-preset', 'p5', '-tune', 'hq', '-rc', 'vbr', '-cq', String(q), '-b:v', '0', '-maxrate', '200M', '-bufsize', '400M', '-bf', '3', '-profile:v', 'high'];
  if (enc === 'h264_amf') return ['-c:v', enc, '-quality', 'quality', '-rc', 'cqp', '-qp_i', String(q - 2), '-qp_p', String(q - 2), '-qp_b', String(q - 2)];
  if (enc === 'h264_qsv') return ['-c:v', enc, '-preset', 'veryslow', '-global_quality', String(q - 2)];
  if (enc === 'h264_videotoolbox') return ['-c:v', enc, '-q:v', String(Math.round(100 - 2 * q)), '-allow_sw', '0'];
  return ['-c:v', 'libx264', '-preset', preset, '-crf', String(q)];
}
// 按 N卡 → A卡 → Intel核显 → Mac → CPU 的顺序，真的拿每个编码器压 8 帧试，压得出来才用（只看 ffmpeg -encoders 不可靠：没 N 卡的电脑也会列出 nvenc）。
// 主进程试一次写进环境变量，各路子进程继承：每段编码器一样，才能无损拼接
function pickEncoder(ff) {
  if (process.env.RENDER_ENC) return process.env.RENDER_ENC;
  const order = ['h264_nvenc', 'h264_amf', 'h264_qsv', ...(process.platform === 'darwin' ? ['h264_videotoolbox'] : [])];
  const ok = e => spawnSync(ff, ['-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=640x360:r=30', '-frames:v', '8', ...encArgs(e, 18), '-pix_fmt', 'yuv420p', '-f', 'null', '-'], {stdio: 'ignore', timeout: 20000}).status === 0;
  return (process.env.RENDER_ENC = order.find(ok) ?? 'libx264');
}
// 截帧直接走 CDP（同样的 JPEG 质量，少一层包装，实测快 10–25%）；拿不到 CDP 就退回 page.screenshot
async function grabber(p) {
  try {
    const s = await p.context().newCDPSession(p);
    // CDP 截图不认 Playwright 的 deviceScaleFactor（实测 1.5 倍只截出 1280×720），在这条截图通道上再设一次
    const d = await p.evaluate(() => devicePixelRatio), v = p.viewportSize();
    if (d !== 1 && v) await s.send('Emulation.setDeviceMetricsOverride', {width: v.width, height: v.height, deviceScaleFactor: d, mobile: false});
    return async ({type = 'jpeg', quality = 90} = {}) => Buffer.from((await s.send('Page.captureScreenshot', type === 'png' ? {format: 'png', optimizeForSpeed: true} : {format: 'jpeg', quality})).data, 'base64');
  } catch { return o => p.screenshot(o); }
}
const worker = arg('--worker');

const targetArg = arg('--dir') ?? positional() ?? '.';
const ctx = resolveContext(targetArg);
const here = arg('--work-dir') ? path.resolve(arg('--work-dir')) : ctx.workDir;
const PAGE = arg('--page') ?? 'index.html';

// Studio C 项目模式下，主进程自动把 03-voice/words.json 和 04-assets/sources.json 同步到 05-edit/work/
let syncInfo = null;
if (!worker && ctx.isProject) {
  syncInfo = syncStudioProject(ctx.projDir);
  for (const w of syncInfo.warnings) console.log(`注意：${w}`);
  if (!fsSync.existsSync(path.join(here, PAGE))) {
    console.error(`找不到 ${path.join(here, PAGE)}：请先运行 node scripts/new_film.mjs "${ctx.projDir}" 初始化 05-edit/work/`);
    process.exit(1);
  }
}

// 舞台尺寸写在入口页里：window.STAGE={w:1080,h:1920} 是竖屏，没写就是 1920×1080。
// --h 一律是短边：横屏 1080 → 1920×1080；竖屏 1080 → 1080×1920。
let SW = 1920, SH = 1080;
try {
  const m = fsSync.readFileSync(path.join(here, PAGE), 'utf8').match(/STAGE\s*=\s*\{\s*w\s*:\s*(\d+)\s*,\s*h\s*:\s*(\d+)/);
  if (m) { SW = +m[1]; SH = +m[2]; }
} catch {}

const VERT = SH > SW;
if (!worker && syncInfo && syncInfo.aspectInfo.raw) {
  if (syncInfo.vertical !== VERT) {
    console.log(
      `注意：project.json 画幅为 ${syncInfo.aspectInfo.raw}（${syncInfo.vertical ? '竖屏' : '横屏'}），` +
      `但 ${PAGE} 舞台是 ${SW}×${SH}（${VERT ? '竖屏' : '横屏'}）。如要改画幅，重跑 new_film.mjs --${syncInfo.vertical ? 'vertical' : 'horizontal'}。`
    );
  }
}

const IS_FILM = has('--film');
const IS_PREVIEW = has('--preview');
const H = Number(arg('--h') ?? (IS_FILM ? 1080 : 720));
const VW = VERT ? H : Math.round(H * SW / SH / 2) * 2;
const VH = VERT ? Math.round(H * SH / SW / 2) * 2 : H;
const out = arg('--out') ? path.resolve(arg('--out')) : path.join(here, 'out');
await fs.mkdir(out, {recursive: true});

const tlPath = path.join(here, 'timeline.json');
if (!fsSync.existsSync(tlPath)) {
  console.error(`找不到时间线 ${tlPath}（Studio C 项目需先完成 03-voice/words.json 并运行 new_film.mjs）`);
  process.exit(1);
}
const T = JSON.parse(await fs.readFile(tlPath, 'utf8'));

// 非 Studio C 独立目录时，顺手检查 script.json 与 timeline.json 一致性
if (!worker && !ctx.isProject) {
  const sp = path.join(here, 'script.json');
  if (fsSync.existsSync(sp)) {
    const S = readJson(sp);
    if (S?.lines && T?.beats) {
      const a = S.lines.map(l => `${l.id}|${l.text}`).join('\n');
      const b = T.beats.map(x => `${x.id}|${x.text}`).join('\n');
      if (a !== b) console.log('注意：script.json 的句子和 timeline.json 对不上，请检查时间线。');
    }
  }
}

const mime = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.mjs': 'text/javascript',
  '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
  '.webp': 'image/webp', '.svg': 'image/svg+xml', '.ttf': 'font/ttf', '.TTF': 'font/ttf',
  '.otf': 'font/otf', '.woff2': 'font/woff2', '.wav': 'audio/wav', '.mp3': 'audio/mpeg',
};

function safeResolveUnder(rootDir, relPath) {
  const root = path.resolve(rootDir);
  const full = path.resolve(root, relPath);
  if (full === root || full.startsWith(root + path.sep)) return full;
  return null;
}

let server, port = Number(arg('--port'));
if (!worker) {
  server = http.createServer(async (q, r) => {
    try {
      const pathname = decodeURIComponent(new URL(q.url, 'http://127.0.0.1').pathname).replace(/^\/+/, '');
      let p = null;
      // Studio C 虚拟只读挂载：让 film.js 直接引用 04-assets/... 和 03-voice/...，免拷贝大素材
      if (ctx.isProject && pathname.startsWith('04-assets/')) {
        p = safeResolveUnder(path.join(ctx.projDir, '04-assets'), pathname.slice('04-assets/'.length));
      } else if (ctx.isProject && pathname.startsWith('03-voice/')) {
        p = safeResolveUnder(path.join(ctx.projDir, '03-voice'), pathname.slice('03-voice/'.length));
      } else {
        p = safeResolveUnder(here, pathname);
      }
      if (!p) { r.writeHead(403).end(); return; }
      const b = await fs.readFile(p);
      r.writeHead(200, {'Content-Type': mime[path.extname(p)] ?? 'application/octet-stream'}).end(b);
    } catch {
      r.writeHead(404).end();
    }
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  port = server.address().port;
}

async function openPage() {
  const opt = {headless: true, args: ['--force-color-profile=srgb', '--disable-lcd-text', ...GPU_ARGS]};
  let b;
  try { b = await chromium.launch(opt); }
  catch (e) { b = await chromium.launch({...opt, channel: 'msedge'}).catch(() => { throw e; }); }
  const p = await b.newPage({viewport: {width: VW, height: VH}});
  const errs = [], warns = [];
  const fontMissing = [];
  const isOptionalProbe = u => /\/(assets\/cut\/[^/]+\/box\.json|sources_map\.json)(\?|$)/i.test(u);
  p.on('pageerror', e => errs.push(e.message));
  p.on('console', m => {
    if (m.type() === 'error') {
      if (!/Failed to load resource:.*404/.test(m.text())) errs.push(m.text());
    } else if (m.type() === 'warning' && /^\[(moves|kit|host)\]/.test(m.text())) warns.push(m.text());
  });
  p.on('requestfailed', q => {
    const u = q.url();
    if (/\/fonts\/[^/]+\.(ttf|otf|woff2?)$/i.test(u)) fontMissing.push(path.basename(u));
    else if (!isOptionalProbe(u)) errs.push('请求失败 ' + u);
  });
  p.on('response', s => {
    if (s.status() >= 400) {
      const u = s.url();
      if (s.status() === 404 && /\/fonts\/[^/]+\.(ttf|otf|woff2?)$/i.test(u)) fontMissing.push(path.basename(u));
      else if (s.status() === 404 && isOptionalProbe(u)) { /* 可选抠像 box.json 或 sources_map.json 缺失不是报错 */ }
      else errs.push(s.status() + ' ' + u);
    }
  });
  await p.goto(`http://127.0.0.1:${port}/${PAGE}`);
  try {
    await p.evaluate(() => window.ready);
  } catch (e) {
    const msg = e.message
      .replace(/^page\.evaluate:\s*/, '')
      .replace(/^(Uncaught\s+)?(Type|Reference|Syntax|Range)?Error:\s*/, '')
      .split('\n').filter(l => !/^\s+at /.test(l)).slice(0, 30).join('\n');
    const more = [...new Set(errs)]
      .map(m => m.replace(/^(Uncaught\s+)?Error:\s*/, ''))
      .filter(m => !msg.includes(m.split('\n')[0]));
    console.error('页面没跑起来，先改这里：\n' + msg + (more.length ? '\n另外页面还报了：\n- ' + more.slice(0, 8).join('\n- ') : ''));
    await b.close();
    if (server) server.close();
    process.exit(3);
  }
  if (fontMissing.length) {
    warns.push(`[font] 缺字体文件（已回退系统字体）：${[...new Set(fontMissing)].join('、')}`);
  }
  return {b, p, errs, warns};
}

function checkShotsMdAgainstReport(shotsMdPath, reportShots) {
  if (!shotsMdPath || !fsSync.existsSync(shotsMdPath)) return [];
  const raw = fsSync.readFileSync(shotsMdPath, 'utf8').replace(/<!--[\s\S]*?-->/g, '');
  const re = /^##\s*镜\s*(\d+)\s*[｜|]\s*([^–\-—~\s]+)\s*[–\-—~]\s*([^\s秒]+)\s*秒?/gm;
  const toSec = s => {
    if (s.includes(':')) { const [m, sec] = s.split(':'); return Number(m) * 60 + Number(sec); }
    return Number(s);
  };
  const md = [];
  let m;
  while ((m = re.exec(raw))) md.push({n: m[1], a: toSec(m[2]), b: toSec(m[3])});
  const notes = [];
  if (md.length !== reportShots.length) {
    notes.push(`shots.md 有 ${md.length} 镜，film.js 有 ${reportShots.length} 镜：请保持一镜对一镜`);
  }
  const lim = Math.min(md.length, reportShots.length);
  for (let i = 0; i < lim; i++) {
    if (Math.abs(md[i].a - reportShots[i].t0) > 0.15 || Math.abs(md[i].b - reportShots[i].t1) > 0.15) {
      notes.push(`镜 ${md[i].n}：shots.md 为 ${md[i].a.toFixed(1)}–${md[i].b.toFixed(1)}s，film.js 为 ${reportShots[i].t0.toFixed(2)}–${reportShots[i].t1.toFixed(2)}s`);
    }
  }
  return notes;
}

// ---------- --stills ----------
if (arg('--stills')) {
  const {b, p, errs, warns} = await openPage();
  const stillsDir = ctx.isProject && !arg('--out') ? path.join(here, 'stills') : out;
  await fs.mkdir(stillsDir, {recursive: true});
  const ts = arg('--stills').split(',').map(Number).filter(Number.isFinite);
  let lastJpg = null;
  for (const t of ts) {
    await p.evaluate(x => window.seek(x), t);
    await p.screenshot({path: path.join(stillsDir, `still_${t.toFixed(2)}.png`)});
    lastJpg = await p.screenshot({type: 'jpeg', quality: 82});
  }
  if (lastJpg && ctx.isProject) {
    await fs.writeFile(path.join(here, 'frame_latest.jpg'), lastJpg);
  }
  await b.close(); server.close();
  if (errs.length) console.log('页面报错（先修再看帧）：', [...new Set(errs)].slice(0, 8));
  if (warns.length) console.log([...new Set(warns)].join('\n'));
  console.log(`stills ${ts.length} 张 → ${stillsDir}`);
  process.exit(errs.length ? 2 : 0);
}

// ---------- --check ----------
if (has('--check')) {
  const {b, p, errs} = await openPage();
  const r = await p.evaluate(() => window.KIT_REPORT ?? null);
  await b.close(); server.close();
  if (errs.length) console.log('页面报错（先修）：\n- ' + [...new Set(errs)].slice(0, 8).join('\n- '));
  if (!r) {
    console.log('页面里没有镜头表：film.js 没用 K.film（手写档请用 --moves 查手法）');
    process.exit(errs.length ? 2 : 0);
  }
  const mdNotes = ctx.isProject ? checkShotsMdAgainstReport(ctx.shotsMdPath, r.shots) : [];
  const reportObj = {
    spec: 'studio/1',
    stage: {w: SW, h: SH, vertical: VERT},
    duration: T.duration,
    fps: T.fps ?? 30,
    shots: r.shots,
    warns: r.warns,
    shots_md_notes: mdNotes,
    page_errors: [...new Set(errs)],
  };
  fsSync.writeFileSync(path.join(out, 'check.json'), JSON.stringify(reportObj, null, 1) + '\n');
  console.log('镜  时间            时长   场景        接法       says');
  for (const s of r.shots) {
    console.log(`${String(s.i + 1).padStart(2)}  ${s.t0.toFixed(1).padStart(5)}–${s.t1.toFixed(1).padEnd(6)} ${(s.t1 - s.t0).toFixed(1).padStart(4)}s  ${s.scene.padEnd(10)} ${s.enter.padEnd(10)} ${s.says || '（没写）'}`);
  }
  console.log(r.warns.length ? `\n要看一眼（${r.warns.length} 条）：\n- ` + r.warns.join('\n- ') : '\n没有要提醒的。');
  if (mdNotes.length) console.log(`\n与 05-edit/shots.md 对照（${mdNotes.length} 条）：\n- ` + mdNotes.join('\n- '));
  console.log('过了不等于好看：再跑 --sheet 看图。');
  process.exit(errs.length ? 2 : 0);
}

// ---------- --sheet ----------
if (has('--sheet')) {
  const {b, p, errs, warns} = await openPage();
  const shots = await p.evaluate(() => window.KIT_REPORT?.shots ?? (window.FB?.shots ?? []).map((s, i) => ({i, t0: s.t0, t1: s.t1, scene: '', says: ''})));
  const cells = [];
  let previewBuf = null;
  for (const s of shots) {
    for (const [k, t] of [['开头', Math.min(s.t1 - 0.05, s.t0 + 0.35)], ['中间', (s.t0 + s.t1) / 2], ['末尾', Math.max(s.t0, s.t1 - 0.12)]]) {
      await p.evaluate(x => window.seek(x), t);
      const buf = await p.screenshot({type: 'jpeg', quality: 80});
      if (!previewBuf && k === '中间') previewBuf = buf;
      cells.push({i: s.i, k, t, src: 'data:image/jpeg;base64,' + buf.toString('base64')});
    }
  }
  if (previewBuf && ctx.isProject) {
    await fs.writeFile(path.join(here, 'frame_latest.jpg'), previewBuf);
  }
  const esc = x => String(x ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const rows = shots.map(s =>
    `<div style="display:flex;align-items:center;gap:8px;padding:6px 8px;border-bottom:1px solid #333">` +
    `<div style="width:230px;font-size:15px;line-height:1.45"><b style="font-size:20px;color:#fff">${s.i + 1} ${esc(s.scene)}</b><br>${s.t0.toFixed(1)}–${s.t1.toFixed(1)} 秒<br>${esc(s.says)}</div>` +
    cells.filter(c => c.i === s.i).map(c =>
      `<div style="position:relative"><img src="${c.src}" style="width:${VERT ? 240 : 480}px;height:${VERT ? 427 : 270}px;display:block"><span style="position:absolute;left:6px;top:4px;font-size:13px;background:#000a;padding:1px 6px">${c.k} ${c.t.toFixed(2)}</span></div>`
    ).join('') + '</div>'
  ).join('');
  const sp = await b.newPage({viewport: {width: VERT ? 990 : 1720, height: 600}});
  await sp.setContent(`<html><body style="margin:0;background:#111;color:#ccc;font-family:'Microsoft YaHei',sans-serif">${rows}</body></html>`, {waitUntil: 'load'});
  await sp.screenshot({path: path.join(out, 'sheet.png'), fullPage: true});
  await b.close(); server.close();
  if (errs.length) console.log('页面报错（先修再看图）：\n- ' + [...new Set(errs)].slice(0, 8).join('\n- '));
  if (warns.length) console.log([...new Set(warns)].join('\n'));
  console.log(`${shots.length} 镜 → ${path.join(out, 'sheet.png')}`);
  process.exit(errs.length ? 2 : 0);
}

// ---------- --moves ----------
const TRANS = new Set(['pushSwap', 'pushThrough', 'blurToBase', 'frameFill']);
function lcs(a, b) {
  const d = Array.from({length: a.length + 1}, () => new Array(b.length + 1).fill(0));
  for (let i = 1; i <= a.length; i++) for (let j = 1; j <= b.length; j++)
    d[i][j] = a[i - 1] === b[j - 1] ? d[i - 1][j - 1] + 1 : Math.max(d[i - 1][j], d[i][j - 1]);
  return d[a.length][b.length];
}
function movesReport({log, shots}) {
  const order = [...shots.keys()].sort((a, b) => shots[a][0] - shots[b][0]), by = new Map();
  for (const e of log) { if (!by.has(e.shot)) by.set(e.shot, []); by.get(e.shot).push(e); }
  for (const es of by.values()) es.sort((a, b) => a.t - b.t);
  const uses = k => by.get(k) ?? [];
  console.log('镜   时间            用了哪些手法（why）');
  order.forEach((k, i) => console.log(`${String(i + 1).padStart(2)}  ${shots[k][0].toFixed(1).padStart(5)}–${shots[k][1].toFixed(1).padEnd(6)}  ${uses(k).length ? uses(k).map(e => `${e.move}（${e.why || '没写 why'}）`).join('；') : '手写'}`));
  const flags = [];
  for (let i = 1; i < order.length; i++) {
    const a = uses(order[i - 1]).map(e => e.move);
    for (const e of uses(order[i])) if (TRANS.has(e.move) && a.includes(e.move))
      flags.push(`第 ${i}、${i + 1} 镜连着用 ${e.move} 进场：同一种接法连用，观众会看出套路`);
  }
  for (const m of new Set(log.map(e => e.move))) {
    let r = 0, prev = false;
    for (const k of order) { const on = uses(k).some(e => e.move === m); if (on && !prev) r++; prev = on; }
    if (r >= 3) flags.push(`${m} 用了 ${r} 段：每一处的意思都对得上吗？对不上的改成手写`);
  }
  const nowhy = log.filter(e => !e.why);
  if (nowhy.length) flags.push(`${nowhy.length} 处没写 why（${[...new Set(nowhy.map(e => e.move))].join('、')}）：说不出这一下在说什么，就别用`);
  const lib = order.filter(k => by.has(k)).length;
  console.log(`\n${order.length} 镜：${lib} 镜用了手法库，${order.length - lib} 镜全手写`);
  if (order.length >= 8 && lib === order.length) flags.push('没有一镜是手写的：检查有没有为了套手法去改画面');
  const seq = order.flatMap(k => uses(k).map(e => e.move));
  if (arg('--prev')) {
    const pv = JSON.parse(fsSync.readFileSync(arg('--prev'), 'utf8')).seq ?? [], m = Math.min(seq.length, pv.length), r = m ? lcs(seq, pv) / m : 0;
    console.log(`和上一条片的手法顺序重合 ${(r * 100).toFixed(0)}%`);
    if (m >= 5 && r >= 0.6) flags.push(`手法顺序和上一条片重合 ${(r * 100).toFixed(0)}%：镜头是不是照着上一条排的？`);
  }
  fsSync.writeFileSync(path.join(out, 'moves.json'), JSON.stringify({seq, log, shots}, null, 1) + '\n');
  console.log(flags.length ? '\n要看一眼：\n- ' + flags.join('\n- ') : '\n没有要提醒的。');
}
if (has('--moves')) {
  const {b, p, errs} = await openPage();
  const r = await p.evaluate(async () => {
    const T0 = window.timeline, fps0 = T0.fps ?? 30, n = Math.ceil(T0.duration * fps0);
    for (let f = 0; f < n; f++) await window.seek(f / fps0, true);
    return {log: window.MV?.LOG ?? null, shots: (window.FB?.shots ?? []).map(s => [s.t0, s.t1])};
  });
  await b.close(); server.close();
  if (errs.length) console.log('页面报错（先修）：', [...new Set(errs)].slice(0, 8));
  if (!r.log) console.log('页面里没有载入 moves.js，没有可查的手法'); else movesReport(r);
  process.exit(errs.length ? 2 : 0);
}

// ---------- Worker 进程（逐帧截图 + 管道编码） ----------
const fps = T.fps ?? 30, N = Math.ceil(T.duration * fps);
if (worker) {
  const [a, z] = worker.split(':').map(Number);
  const {b, p, errs} = await openPage();
  const grab = await grabber(p);
  const crf = arg('--crf') ?? (H >= 1080 ? '19' : '21');
  const preset = arg('--preset') ?? 'medium';
  const enc = spawn(FF, [
    '-nostdin', '-v', 'error', '-y', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-framerate', String(fps), '-i', 'pipe:0',
    '-vf', 'scale=in_range=full:in_color_matrix=bt601:out_range=tv:out_color_matrix=bt709,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709',
    ...encArgs(pickEncoder(FF), crf, preset), '-threads', String(arg('--threads') ?? 4),
    '-pix_fmt', 'yuv420p',
    '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
    '-r', String(fps), '-movflags', '+faststart', path.join(out, `seg_${H}_${a}.mp4`),
  ], {stdio: ['pipe', 'ignore', 'inherit']});
  for (let f = a; f < z; f++) {
    await p.evaluate(t => window.seek(t), f / fps);
    const buf = await grab({type: 'jpeg', quality: H >= 1080 ? 96 : 92});
    if (!enc.stdin.write(buf)) await once(enc.stdin, 'drain');
  }
  enc.stdin.end();
  const [encCode] = await once(enc, 'exit');
  await b.close();
  if (encCode !== 0) { console.error(`ffmpeg 编码分段失败（exit=${encCode}）`); process.exit(encCode || 1); }
  if (errs.length) { console.error([...new Set(errs)].slice(0, 5)); process.exit(2); }
  process.exit(0);
}

if (!has('--video') && !IS_FILM && !IS_PREVIEW) {
  console.log('用法：--check | --sheet | --stills 0,1.2 | --preview | --video --h 720|1080 | --film | --moves');
  server.close();
  process.exit(1);
}

// ---------- 渲染画面 ----------
const RG = arg('--range');
const rStart = RG ? Number(RG.split(':')[0]) : 0;
const rEnd = RG ? Number(RG.split(':')[1]) : T.duration;
const F0 = RG ? Math.round(rStart * fps) : 0;
const F1 = RG ? Math.min(N, Math.round(rEnd * fps)) : N;
const K = Math.max(1, Number(arg('--workers') ?? 2));
const size = Math.ceil((F1 - F0) / K);
const starts = [];
const t0 = Date.now();
const crfPass = arg('--crf') ? ['--crf', arg('--crf')] : [];
const presetPass = arg('--preset') ? ['--preset', arg('--preset')] : [];
const thrPass = arg('--threads') ? ['--threads', arg('--threads')] : [];
console.log(`编码器 ${pickEncoder(FF)}｜浏览器显卡 ${GPU_ARGS.length ? '开' : '关（RENDER_GPU=0）'}`);

await Promise.all(Array.from({length: K}, (_, i) => {
  const a = F0 + i * size, z = Math.min(F1, a + size);
  if (a >= z) return null;
  starts.push(a);
  return new Promise((res, rej) => {
    const c = spawn(process.execPath, [
      fileURLToPath(import.meta.url),
      '--dir', targetArg, '--work-dir', here, '--page', PAGE, '--out', out,
      '--worker', `${a}:${z}`, '--port', String(port), '--h', String(H),
      ...crfPass, ...presetPass, ...thrPass,
    ], {stdio: 'inherit'});
    c.on('exit', x => x === 0 ? res() : rej(new Error('worker ' + a)));
  });
}));

starts.sort((a, b) => a - b);
await fs.writeFile(path.join(out, `list_${H}.txt`), starts.map(s => `file 'seg_${H}_${s}.mp4'`).join('\n'));
const vout = path.join(out, RG ? `visual_${H}_range.mp4` : `visual_${H}.mp4`);
await new Promise((res, rej) => {
  const c = spawn(FF, ['-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', path.join(out, `list_${H}.txt`), '-c', 'copy', '-movflags', '+faststart', vout], {stdio: 'inherit'});
  c.on('exit', x => x === 0 ? res() : rej(new Error('ffmpeg concat 失败')));
});
server.close();
console.log(`rendered ${F1 - F0} frames (${VW}×${VH} @ ${fps}fps) in ${((Date.now() - t0) / 1000).toFixed(1)}s → ${vout}`);

// 空画面检查（几乎纯色超过 0.3 秒则告警）
await new Promise(res => {
  const c = spawn(FF, ['-nostdin', '-v', 'error', '-i', vout, '-vf', 'scale=64:36', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], {stdio: ['ignore', 'pipe', 'inherit']});
  const bufs = [];
  c.stdout.on('data', d => bufs.push(d));
  c.on('exit', () => {
    const all = Buffer.concat(bufs), n = 64 * 36, runs = [];
    let s = -1, f = 0;
    for (; (f + 1) * n <= all.length; f++) {
      let m = 0, q = 0;
      for (let i = f * n; i < (f + 1) * n; i++) { m += all[i]; q += all[i] * all[i]; }
      m /= n;
      const blank = Math.sqrt(Math.max(0, q / n - m * m)) < 3;
      if (blank && s < 0) s = f;
      else if (!blank && s >= 0) { runs.push([s, f]); s = -1; }
    }
    if (s >= 0) runs.push([s, f]);
    const bad = runs.filter(([a, z]) => z - a >= fps * 0.3).map(([a, z]) => `${((F0 + a) / fps).toFixed(2)}–${((F0 + z) / fps).toFixed(2)} 秒`);
    if (bad.length) console.log(`注意：画面几乎纯色（可能空画面/404/标签未闭合）：${bad.join('、')}`);
    res();
  });
});

// 更新进度页缩略图 frame_latest.jpg
if (ctx.isProject) {
  const thumb = path.join(here, 'frame_latest.jpg');
  const midSec = Math.max(0, (F1 - F0) / fps / 2);
  spawnSync(FF, ['-nostdin', '-v', 'error', '-y', '-ss', midSec.toFixed(2), '-i', vout, '-vf', 'scale=720:-2', '-frames:v', '1', '-q:v', '4', thumb]);
}

// ---------- 自动混音与封装（--film / --preview / --mux） ----------
const WANT_MUX = (IS_FILM || IS_PREVIEW || has('--mux')) && !has('--no-audio');
if (WANT_MUX) {
  let audioPath = arg('--audio') ? path.resolve(arg('--audio')) : path.join(here, 'mix_master.wav');
  if (!arg('--audio')) {
    // 若还没有 mix_master.wav，或 sfx.json / words.json 比它新，自动调 mix.py 生成 -14 LUFS 音轨
    const sfxPath = path.join(here, 'sfx.json');
    const needMix = !fsSync.existsSync(audioPath) ||
      (fsSync.existsSync(sfxPath) && fsSync.statSync(sfxPath).mtimeMs > fsSync.statSync(audioPath).mtimeMs) ||
      (ctx.wordsPath && fsSync.existsSync(ctx.wordsPath) && fsSync.statSync(ctx.wordsPath).mtimeMs > fsSync.statSync(audioPath).mtimeMs);
    if (needMix) {
      const py = process.env.PYTHON || 'python';
      const mixScript = path.join(SKILL_DIR, 'scripts', 'mix.py');
      const r = spawnSync(py, [mixScript, targetArg], {stdio: 'inherit'});
      if (r.status !== 0) {
        console.error('自动混音失败（请先检查 03-voice/voice.wav 与 scripts/mix.py）');
        process.exit(r.status || 1);
      }
    }
  }
  const filmOut = arg('--out-film')
    ? path.resolve(arg('--out-film'))
    : IS_PREVIEW
      ? path.join(here, 'preview.mp4')
      : ctx.filmOutPath;
  await fs.mkdir(path.dirname(filmOut), {recursive: true});

  const audioInputArgs = RG
    ? ['-ss', String(rStart), '-t', String(Math.max(0.1, rEnd - rStart)), '-i', audioPath]
    : ['-i', audioPath];

  const mr = spawnSync(FF, [
    '-nostdin', '-v', 'error', '-y',
    '-i', vout, ...audioInputArgs,
    '-map', '0:v:0', '-map', '1:a:0',
    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
    '-shortest', '-movflags', '+faststart', filmOut,
  ], {stdio: 'inherit'});
  if (mr.status !== 0) process.exit(mr.status || 1);
  console.log(`${IS_PREVIEW ? '预览' : '成片'}已输出 → ${filmOut}`);
}
