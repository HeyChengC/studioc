// 05-edit/work/film.js —— 16:9 横屏（1920×1080）镜头表起点（Studio C 原生）。
// 先按 S/references/shots-template.md 写出 05-edit/shots.md，再一镜对一镜填这里：
//   scene  场景名（number / discs / person / host / line / chain …，全部见 kit/README.md）
//   until  这一镜到哪一刻结束：'@l02'（下一句开口）、'@l02:英伟达'（念到这个词）。最后一镜不写 = 到片尾
//   says   这一镜让观众多懂了什么（一句话，对应 shots.md 的「观众要懂」）
//   enter  可选，怎么接上一镜：'cut'（默认）/'push'/'through'/'blur'/'flat'/'whip'
// 素材路径可直接写 '04-assets/...'（render.mjs 自动挂载），或用 F.asset('<sources.json 里的 id>')。
// 写完：node scripts/render.mjs <项目> --check → --sheet → --preview → --film
window.ready=(async()=>{
const F=await FB.init({
 counts:['assets/clips/counts.json'],   // extract_clips.py 登记的口播/实拍帧数；无实拍时为空 {}
 cuts:[],                               // matte.py 抠的实拍人像序列名（手写镜头用 S25.cutP；模板档 person 用透明 PNG）
 fonts:KIT.FONTS,
});
const K=await KIT.use(F);
// 真人口播模式取消下行注释（先跑 python scripts/extract_clips.py host <项目>）：
// await KIT_HOST.use(K,{faceY:330});

const PH='assets/kit/ph/';              // 占位素材仅用于起点跑通，成片前必须全部换成 04-assets 真素材（R8）

await K.film([
 {scene:'number', until:'@l02', says:'先抛出最反常的那个数',
  value:'$7250亿', brow:'这个数是什么', en:'WHAT IT IS'},

 {scene:'discs', until:'@l03', says:'这个数是谁的',
  items:[
   {id:'a', name:'公司甲', color:'blue', at:'@l02:谁'},
   {id:'b', name:'公司乙', color:'green', at:'@l02:多大'},
  ]},

 {scene:'title', says:'回到问题，给一句判断',
  title:'这条片的问题', en:'THE QUESTION', items:[PH+'servers.jpg', PH+'site.jpg', PH+'city.jpg']},
]);
return K.go();
})();
