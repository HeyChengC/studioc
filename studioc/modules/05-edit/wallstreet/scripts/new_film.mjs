// new_film.mjs —— Studio C 05-edit/wallstreet 工程初始化与同步脚本
//
// Studio C 模式（默认，直接传 Studio C 项目目录，自动读 project.json / 02-script / 03-voice / 04-assets）：
//   node scripts/new_film.mjs <项目>                    # 自动按画幅（16:9/9:16）初始化 05-edit/work/ 并同步时间线与素材表
//   node scripts/new_film.mjs <项目> --sync             # 仅更新 lib/、assets/kit/、timeline.json、sources_map.json（不动 film.js）
//   node scripts/new_film.mjs <项目> --vertical         # 强制按 9:16 竖屏初始化
//   node scripts/new_film.mjs <项目> --horizontal       # 强制按 16:9 横屏初始化
//   node scripts/new_film.mjs <项目> --tail 0.8         # 末尾延长停顿（秒，默认不额外加）
//
// 演示模式（离线查看模板场景，不需要 Studio C 项目）：
//   node scripts/new_film.mjs <目录> --demo             # 横屏示例片（前 22 个场景）
//   node scripts/new_film.mjs <目录> --demo2            # 横屏示例片二（后 11 个场景）
//   node scripts/new_film.mjs <目录> --demo-v           # 竖屏示例片（23 个无口播竖屏场景）
import fs from 'node:fs';
import path from 'node:path';
import {
  SKILL_DIR,
  isStudioProject,
  syncStudioProject,
  linkOrCopyFonts,
  demoStubTimeline,
  writeJson,
} from './studioc_io.mjs';

const args = process.argv.slice(2);
const VAL_FLAGS = new Set(['--tail', '--fps']);
function argVal(flag) {
  const i = args.indexOf(flag);
  return i >= 0 ? args[i + 1] : null;
}
function positional() {
  for (let i = 0; i < args.length; i++) {
    if (VAL_FLAGS.has(args[i])) { i++; continue; }
    if (!args[i].startsWith('--')) return args[i];
  }
  return null;
}

const dst = positional();
const DEMO2 = args.includes('--demo2');
const DEMOV = args.includes('--demo-v');
const DEMO = DEMO2 || DEMOV || args.includes('--demo');
const FORCE_V = DEMOV || args.includes('--vertical');
const FORCE_H = args.includes('--horizontal');
const SYNC = args.includes('--sync');
const TAIL = argVal('--tail') != null ? Number(argVal('--tail')) : undefined;
const FPS = argVal('--fps') != null ? Number(argVal('--fps')) : undefined;

if (!dst) {
  console.log([
    '用法：',
    '  node scripts/new_film.mjs <Studio C 项目目录> [--sync] [--vertical|--horizontal] [--tail 0.8]',
    '  node scripts/new_film.mjs <演示目录> --demo | --demo2 | --demo-v',
  ].join('\n'));
  process.exit(1);
}

const LIB = [
  'scripts/stage25d.js', 'scripts/film_base.js', 'scripts/moves.js',
  'kit/kit.js', 'kit/scenes.js', 'kit/scenes_plus.js', 'kit/host.js',
  'kit/kit.css', 'kit/vert.js', 'kit/vert.css', 'kit/vpro.js', 'kit/vpro.css',
];

const cp = (a, b) => {
  fs.mkdirSync(path.dirname(b), {recursive: true});
  fs.copyFileSync(a, b);
};

function copyLib(workDir) {
  for (const f of LIB) cp(path.join(SKILL_DIR, f), path.join(workDir, 'lib', path.basename(f)));
  for (const f of ['fabric.jpg', 'grain.png', 'worldmap.png']) {
    cp(path.join(SKILL_DIR, 'kit/assets', f), path.join(workDir, 'assets/kit', f));
  }
  const phSrc = path.join(SKILL_DIR, 'kit/assets/ph');
  for (const f of fs.readdirSync(phSrc)) {
    cp(path.join(phSrc, f), path.join(workDir, 'assets/kit/ph', f));
  }
}

function ensureDirs(workDir) {
  for (const d of ['assets/img', 'assets/clips', 'assets/cut', 'sfx', 'stills', 'out']) {
    fs.mkdirSync(path.join(workDir, d), {recursive: true});
  }
  const countsPath = path.join(workDir, 'assets/clips/counts.json');
  if (!fs.existsSync(countsPath)) fs.writeFileSync(countsPath, '{}\n', 'utf8');
}

function reportFonts(res) {
  if (res.ok && (!res.missing || !res.missing.length)) {
    console.log(`字体：已就绪（${res.mode}${res.path ? ' ← ' + res.path : ''}）`);
  } else if (res.ok && res.missing?.length) {
    console.warn(
      `字体：部分就绪（${res.mode}），仍缺：${res.missing.join('、')}（缺的会退回系统字体）。` +
      '可下载 4 套商业免费字体放入 wallstreet/fonts/、环境变量 WALLSTREET_FONTS_DIR 或 studioc/config.json 的 font_dirs。'
    );
  } else {
    console.warn(
      '字体：未找到本风格所需的 4 套字体（BebasNeue-Regular.ttf / AlimamaShuHeiTi-Bold.ttf / MiSans-*.ttf / Montserrat-VF.ttf），' +
      '会退回系统字体。请下载后放入 wallstreet/fonts/ 或系统字体目录，或在 studioc/config.json 的 font_dirs 配置路径。'
    );
  }
}

// ---------- Studio C 项目模式 ----------
if (isStudioProject(dst) && !DEMO) {
  const info = syncStudioProject(dst, {
    forceVertical: FORCE_V,
    forceHorizontal: FORCE_H,
    tail: TAIL,
    fps: FPS,
  });
  const W = info.ctx.workDir;
  const ST = info.vertical ? 'starter-v' : 'starter';

  copyLib(W);
  ensureDirs(W);

  const idxPath = path.join(W, 'index.html');
  const cssPath = path.join(W, 'film.css');
  const jsPath = path.join(W, 'film.js');
  const sfxPath = path.join(W, 'sfx.json');

  const switchOrient = FORCE_V || FORCE_H;
  if (!fs.existsSync(idxPath) || switchOrient) cp(path.join(SKILL_DIR, ST, 'index.html'), idxPath);
  if (!fs.existsSync(cssPath) || switchOrient) cp(path.join(SKILL_DIR, ST, 'film.css'), cssPath);
  if (!fs.existsSync(jsPath) && !SYNC) cp(path.join(SKILL_DIR, ST, 'film.js'), jsPath);

  if (!fs.existsSync(sfxPath)) {
    const audios = info.sourcesMap.by_kind.audio || [];
    const bgm = audios.find(a => /_fit\.wav$/i.test(a.file)) || audios[0] || null;
    const sfxStarter = {
      dir: 'sfx',
      bed: bgm ? {file: bgm.file, gain: -15, from_pre: false, fade_in: 0.5} : null,
      events: [],
    };
    writeJson(sfxPath, sfxStarter);
  }

  const fontRes = linkOrCopyFonts(W);

  console.log(`Studio C 05-edit/work 已${SYNC ? '同步' : '初始化'}：${W}`);
  console.log(`画幅：${info.vertical ? '9:16 竖屏（1080×1920）' : '16:9 横屏（1920×1080）'}（project.json: ${info.aspectInfo.raw || '未指定，默认 16:9'}）`);
  if (!info.aspectInfo.supported && info.aspectInfo.raw) {
    console.warn(
      `注意：project.json 画幅为 ${info.aspectInfo.raw}，wallstreet 支持 16:9 和 9:16。请用 studioc.py ask 询问用户：` +
      `python S/engine/studioc.py ask "${info.ctx.projDir}" 05-edit "wallstreet 支持 16:9 和 9:16，当前画幅为 ${info.aspectInfo.raw}，改用推荐画幅还是换风格？" --skill wallstreet --options "按 ${info.vertical ? '9:16' : '16:9'} 出" "换风格" --default 0`
    );
  }
  if (info.hasHost) {
    const h = info.hostInfo;
    console.log(`模式：真人口播（${info.hostFileRel}${h ? `，${h.width}×${h.height} @ ${h.fps}fps` : ''}）`);
  } else {
    console.log('模式：无人动效包装（未检测到 03-voice/host.mp4）');
  }
  if (info.timeline) {
    console.log(`时间线：${info.timeline.beats.length} 句，总长 ${info.timeline.duration} 秒，${info.timeline.fps} fps`);
  }
  const bk = info.sourcesMap.by_kind;
  const newsCount = Object.keys(info.sourcesMap.news || {}).length;
  console.log(`04-assets 素材：图 ${bk.image.length} · 视频 ${bk.video.length} · 音频 ${bk.audio.length}${newsCount ? ` · 新闻高亮坐标 ${newsCount} 篇` : ''}`);
  reportFonts(fontRes);
  for (const w of info.warnings) console.warn(`! ${w}`);

  console.log('\n下一步：');
  let step = 1;
  if (info.hasHost) {
    console.log(`  ${step++}. 抽口播帧：python scripts/extract_clips.py host "${info.ctx.projDir}"`);
  }
  console.log(`  ${step++}. 写导演表：05-edit/shots.md（严格按 S/references/shots-template.md 格式）`);
  console.log(`  ${step++}. 写镜头表：05-edit/work/film.js（${info.vertical ? '竖屏优先 vp-* 组件，见 kit/VERTICAL.md' : '横屏模板见 kit/README.md'}）`);
  console.log(`  ${step++}. 查表与看帧：node scripts/render.mjs "${info.ctx.projDir}" --check && node scripts/render.mjs "${info.ctx.projDir}" --sheet`);
  console.log(`  ${step++}. 合成音效与混音：python scripts/sfx_synth.py "${info.ctx.projDir}" && python scripts/mix.py "${info.ctx.projDir}" --check`);
  console.log(`  ${step++}. 出成片与自检：node scripts/render.mjs "${info.ctx.projDir}" --film && python scripts/check.py "${info.ctx.projDir}" --write-review`);
  process.exit(0);
}

// ---------- 离线演示目录模式（--demo / --demo2 / --demo-v 或 standalone 目录） ----------
const D = path.resolve(dst);
if (SYNC) {
  if (!fs.existsSync(path.join(D, 'index.html'))) {
    console.error(`${D} 不是片子目录（没有 index.html）`);
    process.exit(1);
  }
  copyLib(D);
  reportFonts(linkOrCopyFonts(D));
  console.log(`已更新 ${D}\\lib 和 assets\\kit 到最新版。`);
  process.exit(0);
}

if (fs.existsSync(D) && fs.readdirSync(D).length) {
  console.error(`目标已存在且非空：${D}`);
  process.exit(1);
}
fs.mkdirSync(D, {recursive: true});
const VERT = FORCE_V;
const srcDir = path.join(SKILL_DIR, DEMOV ? 'kit/demo-v' : VERT ? 'starter-v' : DEMO2 ? 'kit/demo2' : DEMO ? 'kit/demo' : 'starter');
const ST = VERT ? 'starter-v' : 'starter';
cp(path.join(SKILL_DIR, ST, 'index.html'), path.join(D, 'index.html'));
cp(path.join(SKILL_DIR, ST, 'film.css'), path.join(D, 'film.css'));
cp(path.join(srcDir, 'film.js'), path.join(D, 'film.js'));
cp(path.join(srcDir, 'script.json'), path.join(D, 'script.json'));
copyLib(D);
ensureDirs(D);
const fontRes = linkOrCopyFonts(D);
const tl = demoStubTimeline(JSON.parse(fs.readFileSync(path.join(D, 'script.json'), 'utf8')));
writeJson(path.join(D, 'timeline.json'), tl);
console.log(`已建立演示工程：${D}（估算时间线 ${tl.duration} 秒）`);
reportFonts(fontRes);
console.log(`检查：node scripts/render.mjs "${D}" --check`);
console.log(`联系表：node scripts/render.mjs "${D}" --sheet`);
