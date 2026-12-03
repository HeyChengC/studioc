# Studio C TODO

- [x] 2026-12-03：进度页 assets/progress.html 重设计为实时可视化制片预览看板（支持离线 file:// 自动刷新、成片/音频内嵌播放、封面与多平台文案一键复制、小白大白话与专业明细双视图）
- [x] 2026-12-03：上线 `references/talk.md` 小白大白话交互规范并同步升级总包 `SKILL.md`（去黑话、多段极简同步进度、带傻瓜回复示例的停顿确认，开做即交付实时进度页）
- [x] 2026-12-03：05-edit 9:16 财经无人口播全链路 01→07 实测串通与 v0.8.9 修复（目录名 `%` 转全角与 URL 特殊字符清理、`doctor` Playwright 实路径校验与 npmmirror 404 回退、`_font_dirs` 扩展、`frames.py` `%` 转义、`medianews` 默认东八区、`wallstreet` 标准 `yuv420p`+`faststart` 编码与自制道具登记/财经 OCR 规范）
- [x] 2026-12-03：06 封面·标题·标签新增并列主 skill `coverai`（`modules/06-cover/coverai`，锁脸 + 动作道具互动生图 + 三层本机隔离 API + 去模板化实拍规范 + 160px 缩略图联系表与五平台标题标签强校验）
- [x] 2026-12-03：06 封面·标题·标签接入原生主 skill `cover`（视频抽帧再处理 + Playwright 4 套母版/6 画幅 + 可选本地隔离生图 API + 五平台标题标签强校验）
- [x] 2026-12-02：wallstreet 拆为原生 05-edit 风格 skill（`modules/05-edit/wallstreet`，双画幅双模式验证通过）
- [x] 2026-12-02：05-edit 接入法律简报风主风格 `lawbrief`（`modules/05-edit/lawbrief`，9:16 粗宋网格与视觉语义大片）与外接真录音效 `sound`（`modules/05-edit/addons/sound` + `adapters/sound.md`，Freesound CC0/BY 实录拟音）
- [ ] 用一条真口播从 00 跑到 08 完整串测 wallstreet 全链路（含发布页填表）
- [ ] 补齐 01-topic 默认选题主 skill（其余 02–08 共 15 个内置/外接 skill 已接入，归属见 lab\studio-core\DESIGN.md 第十二节，needs 已写全）
- [x] 2026-12-01：08 待发布接入 publish（抖音/B站/视频号自动填、小红书手动交接、X 用户浏览器文字当先；不点发布、不抢前台）
- [x] 2026-12-01：check 规则来源（L01–L21、四平台、C1–C3）全部重新核实至 2026-12-01，下次复核 2027-01-01
- [ ] 每条片的审片记录怎么写回风格的验证记录（别人的风格不改它的文件，记在哪待定）
- [ ] 各家 agent 会不会扫到 modules/ 里的子 skill：装进 Claude Code、ZCode、WorkBuddy 试一下
- [ ] doctor --fix 在一台新 Windows 上实测：winget 国内速度、装完要不要重开
- [ ] projects_root 和 works\ 作品文件夹（brief.md / source / assets / renders / final）怎么对上
- [ ] studio-mode 的 shots-template 以后指向 references/shots-template.md，只留一份
- [x] 2026-12-01：02 写稿接入 script，07 合规审核接入 check（0.4.0）
- [x] 2026-11-27：文件锁、ask / answer、doctor、版本号；标识码工具 lab\studio-core\tools\stamp.py
