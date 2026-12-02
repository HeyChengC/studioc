// 05-edit/work/film.js —— 9:16 竖屏（1080×1920）镜头表起点（Studio C 原生）。
// 新片默认优先用精装组件 vp-*（20 个）+ 道具 props，其余场景见 kit/VERTICAL.md。
// 先按 S/references/shots-template.md 写出 05-edit/shots.md，再一镜对一镜填这里：
//   scene  场景名（vp-words / vp-newspile / vp-person / vp-paper / vp-verdict / vp-bars …）
//   until  这一镜到哪一刻结束：'@l02' 或 '@l02:关键词'。最后一镜不写 = 到片尾
//   says   这一镜让观众多懂了什么（对应 shots.md 的「观众要懂」）
// 竖屏接法只有硬切：不写 enter。素材可直接写 '04-assets/...' 或 F.asset('<id>')。
// 写完：node scripts/render.mjs <项目> --check → --sheet → --preview → --film
window.ready=(async()=>{
const F=await FB.init({
 counts:['assets/clips/counts.json'],   // extract_clips.py 登记的口播/实拍帧数；无实拍时为空 {}
 fonts:KIT.FONTS,
 subMax:12,                             // 竖屏字幕一行 12 字以内，超了按逗号拆
});
const K=await KIT.use(F);
await KIT_VERT.use(K,{
 skin:'dark',                           // 'dark' 深色底纹 / 'paper' 灰紫纸感底
 brand:'',                              // 接缝上的栏目小标，不要就留空
 // 有真人口播（03-voice/host.mp4）时打开下行（先跑 python scripts/extract_clips.py host <项目>）：
 // host:{name:'host'},                 // fps/w/h 自动读 timeline.json；可按需补 faceY:330, bright:1.15
});
// 强调色：python scripts/pick_accent.py <口播帧或主图> 挑；bg 是无口播镜头默认垫图
KIT_VPRO.theme({accent:'#8a86ee', bg:'assets/kit/ph/city.jpg'});
const PH='assets/kit/ph/';              // 占位素材仅用于起点跑通，成片前必须全部换成 04-assets 真素材（R8）

await K.film([
 {scene:'vp-words', until:'@l02', says:'先抛出最反常的那件事',
  words:[{text:'这条片的', at:'@l01:第'},{text:'问题', at:'@l01:抛', fx:'flip'}]},

 {scene:'v-clip', until:'@l03', says:'这件事长什么样',
  img:PH+'city.jpg', title:'先看<em>现场</em>', tags:[{text:'第一个事实', at:'@l02:谁'},{text:'第二个事实', at:'@l02:多大'}]},

 {scene:'vp-verdict', hero:true, says:'回到问题，给一句判断',
  lines:['一句话结论'], bg:PH+'city.jpg'},
]);
return K.go();
})();
