# StrongholdAssistant-milo · 卫戍协议 AlphaGo（愿景分支 / 对照实现）

> 来源：`Ayou05/StrongholdAssistant-fork`（上游：`LBEILC/StrongholdAssistant`，高效雅雅 GXYY）
> 对照基线：`StrongholdAssistant-fork` 的 `main` 分支，提交 `09edcc41`（2026-12-02）
>
> **本仓库不是原仓库的复制。** 它只含两样东西：`VISION.md`（开发纲领）
> 和 `prototype/`（一键状态快照 schema + 确定性决策引擎原型，离线可跑）。
> 原仓库一个字都没动，GPT 那边的进度不受影响。
> 周末对照时，两个实现按 `VISION.md §8` 的同一验收标准打分，取长补短。

## 愿景（一句话）

卫戍协议的 AlphaGo：先接管玩家的大脑（半自动），再接管玩家的手（全自动）。
详见 [VISION.md](VISION.md)。

## 目录

| 文件 | 内容 |
|---|---|
| `VISION.md` | 目标、两档定义、非目标、架构分层（含解耦原则）、引擎硬规则、数据与学习来源、验收标准、路线图、现状差距 |
| `STATUS.md` | **三分支完整盘点**：`main` / `codex/integration-20261202` / `concept/decision-workbench` 的识别层（稳 / 不稳如实写）、数据层、决策层、缺什么；依赖与解耦清单；PRTS 数值未裁决清单；交付节奏 |
| `CHANGELOG.md` | 版本更新日志（数据版本与引擎版本分开记） |
| `CONTRIBUTING.md` | 贡献说明：数据怎么补、测试怎么跑、参考层怎么接 |
| `VERSION` | 当前大版本号（0.10.1） |
| `docs/ux-spec.md` | 人机交互规范（T11）：一键自动读完、第一性原则、一屏一个问题、点按次数对照表 |
| `docs/brand-page.md` | 品牌页文案与结构（一页五段，可直接上页） |
| `docs/mascot.md` | 吉祥物“小朋友”占位与设计要求（名字与形象待定，不许编） |
| `docs/visual-spec.md` | 视觉规范与 GitHub 地址（仓库名、Apache-2.0、待建库） |
| `prototype/` | 离线决策引擎原型（Python 3，零依赖，零大模型调用） |
| `prototype/snapshot_schema.json` | 一键状态快照 schema（档 A 的定稿输入） |
| `prototype/data/covenants.json` | PRTS 核对过的盟约公式、成员、叠层人、阈值 |
| `prototype/data/operators.json` | 144 干员全量：特质原文、本家 / 户口、定位标签（v0.4.0，12 月 2 日更新落库） |
| `prototype/data/minors.json` | 16 小盟约全量：激活人数、公式、层数 / 在场条件阈值 |
| `prototype/data/strategies.json` | 61 条策略全量（发起人 / 指令名 / 初始生命值 / 盟约归属） |
| `prototype/data/economy.json` | 经济四张表（收入 / 升本 / 刷新 / 买入卖出，模板值标 `basis=template`） |
| `prototype/pool.py` | 共享卡池 + 摸卡概率（超几何不放回，禁令过滤按 PRTS 帮助 v2） |
| `prototype/pick_order.py` | 抓人顺序：收益增量排，每步重算；晋升三选一估算 |
| `prototype/upgrade.py` | 升本 vs 买人 vs 刷新三选一；免费刷新优先 |
| `prototype/placement.py` | 摆位：五类位置条件，8 位全枚举，最优 + 次优 + 换位损失 |
| `prototype/exhaustive.py` | 本回合动作序列穷举（买 / 卖 / 刷新 / 升本，深度 3） |
| `prototype/difficulty.py` | 用户实战观察建模（全标未验证假设）：难度曲线、前期对空、五本合成 |
| `prototype/plan.py` | 一局计划汇总入口：`python3 plan.py [快照 JSON]`，单局 < 0.1 秒 |
| `prototype/replay_cases.json` | 离线测试集 5 局（按已记录真实案例重建，视频帧提取待办） |
| `prototype/data/tuning.json` | 权重与阈值等可调参数（与 PRTS 事实分离） |
| `prototype/data/versions.json` | 数据版本登记表（来源、来源哈希、核对时间） |
| `prototype/data/prts_live_diff_20261204.md` | PRTS 实抓与核对报告的数值分歧清单（未裁决，不进引擎） |
| `prototype/learning.py` | 学习层最小闭环 T5：攻略结构化 → 引擎演算 → 四档裁决，只有前两档能进速查结论区 |
| `prototype/learning/guides.json` | 首批 3 篇结构化攻略（233乐园精迅谢 / TapTap 叙拉古高层运营 / VGTip 精灵迅混流） |
| `prototype/learning/verdicts.json` | 学习层裁决结果（L-G1 带修正可展示、L-G2 已验证、L-G3 待人工判断） |
| `prototype/sync_prts.py` | PRTS 自动同步管线：拉取 → 解析 → diff → 只报变化项（人工确认前不改数据）；抓取/解析失败也写失败报告 |
| `prototype/engine.py` | 确定性引擎：投影层数 → 按公式算收益 → 评分 → 判定 → 下一步动作 |
| `prototype/economy.py` | 经济模型：逐回合收支推演 + 最早升本回合 |
| `prototype/run.py` | 命令行入口 |
| `prototype/examples/snapshot_example.json` | 演示算例（用户 2026-11-29 给定的局面） |
| `prototype/tests/` | 143 个测试（标准库 unittest，全部通过） |
| `NEXT_TASKS.md` | 下一步给 Codex 的具体任务（按优先级排） |

## 怎么跑（离线，不用游戏，不用联网）

```bash
cd prototype
python3 run.py examples/snapshot_example.json
# 输出：10 家大盟约排名、每家投影层数与收益、判定（值得打/勉强能打/别碰）、
#      下一步最优动作 + 理由 + 置信度

python3 -m unittest discover -s tests -v
# 应为 143 个测试全部通过

python3 learning.py
# 学习层：3 篇攻略的裁决（L-G1 带修正、L-G2 已验证、L-G3 待人工判断）

python3 build_data.py
# 从 build_data.py 里的 PRTS 核对数据重新生成 data/*.json（改数据只改这里，不改引擎）
```

演示算例的结论：主打莱塔尼亚（投影 3 回合后 24 层，攻击力 +54%，78 分，值得打），
叙拉古只当挂件；被禁的阿戈尔、伊比利亚、炎、谢拉格、乌萨斯全部判“别碰”。

## 交付节奏

不要一两个小版本就发一次让用户测。每次交付要是一个能称之为大版本号的东西
（含一组完整能力 + 可复现的验收证据）；需要测试时，一次性测够下一个大版本
所需的数据 / 录屏（B站对局录像作离线测试素材，不用用户录）。当前版本 0.10.1，
下一交付目标是 v1.0.0（T1 识别实机部分 + T7 执行闭环，见 `NEXT_TASKS.md`）。

## 解耦（架构硬要求）

PRTS 是唯一权威数据源，自有数据层独立版本化；GXYY、MAA 与其他开源项目
只进"参考 / 对照层"，通过适配器接入，不进核心引擎依赖；数据更新走自己的
PRTS 自动同步管线，不等上游。依赖清单（哪些是核心、哪些只是参考、停更了怎么办）
见 `STATUS.md §7`，原则见 `VISION.md §5 解耦原则`。

## 对照方法（周末两个实现怎么比）

1. 用同一份快照（`prototype/examples/` 里再加新局面）喂两个实现；
2. 按 `VISION.md §8` 的 A1–A7 逐条打分，不按“谁写得多”打分；
3. 分歧点写进 `STATUS.md`，标清是数据问题、规则问题还是实现问题；
4. 赢的一方合并进另一方，输的一方不删历史，只标“已对照、已吸收”。

## 建库说明（本仓库目前只在本地）

GitHub App 集成（Meta Muse）建这个仓库时被挡住了：
`create_repository` 返回 `403 Resource not accessible by integration`，
`fork_repository` 同样是 403（仓库本来就是 Ayou05 自己的，集成也 fork 不了）。
所以本仓库目前只在本地 workspace，未推到 GitHub。

**手动建库（约 2 分钟，手机上也能做）：**

1. 打开 https://github.com/new ，仓库名填 `StrongholdAssistant-milo`，
   描述填：`StrongholdAssistant-fork 的愿景分支/对照实现：卫戍协议 AlphaGo（半自动决策辅助 → 全自动），基于 main 09edcc41；只含 VISION 与离线决策引擎原型，不复制原仓库。`
   选 **Private**，不要勾 Initialize（保持空仓库），点 Create。
2. 有电脑后，在本目录执行：
   ```bash
   cd ~/workspace/stronghold-vision/StrongholdAssistant-milo
   git init && git add -A && git commit -m "VISION + 离线决策引擎原型 v0.1.0"
   git remote add origin https://github.com/Ayou05/StrongholdAssistant-milo.git
   git branch -M main && git push -u origin main
   ```
3. 建好后告诉 Milo，我来核对远程内容与本地一致。

## 红线

- 不做外挂：不读内存、不改内存、不注入、不封包、不碰账号密码。
- 不调大模型：运行期只跑确定性引擎，断网也能算。
- PRTS 是唯一数据权威；PRTS 没写死的地方标 `unknown`，不编数。
