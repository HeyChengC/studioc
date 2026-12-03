# Studio C TODO

- [ ] 进度页 assets/progress.html：现在是占位页，等 ChengC 设计（数据格式见 references/spec.md 最后一节）
- [x] 2026-12-02：wallstreet 拆为原生 05-edit 风格 skill（`modules/05-edit/wallstreet`，双画幅双模式验证通过）
- [ ] 用一条真口播从 00 跑到 08 完整串测 wallstreet 全链路
- [ ] 现有 skill 逐个接入（归属见 lab\studio-core\DESIGN.md 第十二节），needs 写全
- [x] 2026-12-03：06 封面·标题·标签接入原生主 skill `cover`（视频抽帧再处理 + Playwright 4 套母版/6 画幅 + 可选本地隔离生图 API + 五平台标题标签强校验）
- [x] 2026-12-01：08 待发布接入 publish（抖音/B站/视频号自动填、小红书手动交接、X 用户浏览器文字当先；不点发布、不抢前台）
- [x] 2026-12-01：check 规则来源（L01–L21、四平台、C1–C3）全部重新核实至 2026-12-01，下次复核 2027-01-01
- [ ] 每条片的审片记录怎么写回风格的验证记录（别人的风格不改它的文件，记在哪待定）
- [ ] 各家 agent 会不会扫到 modules/ 里的子 skill：装进 Claude Code、ZCode、WorkBuddy 试一下
- [ ] doctor --fix 在一台新 Windows 上实测：winget 国内速度、装完要不要重开
- [ ] projects_root 和 works\ 作品文件夹（brief.md / source / assets / renders / final）怎么对上
- [ ] studio-mode 的 shots-template 以后指向 references/shots-template.md，只留一份
- [x] 2026-12-01：02 写稿接入 script，07 合规审核接入 check（0.4.0）
- [x] 2026-11-27：文件锁、ask / answer、doctor、版本号；标识码工具 lab\studio-core\tools\stamp.py
