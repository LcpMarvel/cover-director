# cover-director

一个**跨平台高点击率（CTR）视频与图文封面导演 Skill + 自动化模拟墙质检工具**（覆盖 **YouTube `16:9`**、**B 站 `16:9`**、**小红书 `3:4`**、**抖音 `9:16 / 3:4 宫格`** 与 **微信视频号 `4:3`**）。

大多数 AI 做出来的视频封面之所以点不下去，是因为模型默认把封面当成**全屏欣赏的 PPT 或杂志内页**（把视频标题整句抄上封面、堆 3–4 行等大小字、贴一整张缩成蚂蚁的网页截图）；而直接端到端 AI 生图，又常掉进**二阶封面 Slop**（崩坏中文字、廉价霓虹发光、油腻渐变、连续十期 100% 静态复刻同一张底图导致主页视觉疲劳）。

`cover-director` 将 0.5 秒滑屏点击心理学、封面×标题零复读互补、字体三轴与吸色系统、8 大无脸/露脸高转化范式、四平台像素级 UI 禁区、双引擎矢量排字工程、三段式频道记忆与单变量 A/B 测试沉淀为 **7 道硬闸门 + 4 份渐进式手册 + 1 个多平台亮暗信息流模拟墙质检脚本**。

---

## 核心解决什么问题？

| 常见翻车痛点 | `cover-director` 的硬解法 |
|---|---|
| **封面与标题 100% 复读** | Gate 1 强制执行 **6 种「零复读」封面×标题互补公式**（悖论判定×因果揭秘、痛点诊断×方法处方、真实证据屏×人物故事、0 字奇观×全悬念标题等） |
| **全屏好看、缩到手机 `180px` 看不清** | Gate 3 锁死 **字体三轴解剖 + `100% : 50% : 25%` 极端字号阶梯** + `cover_qc.py` 自动输出真实 `180px` 眯眼图与 `0.5s` 模糊测试 |
| **被平台角标、播放量、主页宫格切碎** | Gate 5 内置四大平台精确 UI 禁区（B 站底 `22%` 渐变播放/弹幕/时长条、YouTube 右下时长标、抖音中央 `3:4` 宫格 + 左上 `置顶/共创` + 左下 `♡`、小红书 `3:4` 缓冲），拒绝粗暴中心裁切 |
| **一图套 10 期导致主页视觉疲劳** | Gate 4 强制 **「锁壳换魂」主页节奏**（锁 30–40% 品牌识别壳，每期换 50–65% 独有主视觉），`cover_qc.py --grid-out` 自动量化检测静态模板疲劳 |
| **AI 直出中文字崩坏 + 精致广告感被秒划** | Gate 6 强制 **双引擎分离**（AI/实拍只生无字奇观/真实局部证据/参考图锚定 IP，HTML/CSS/SVG + Headless Chrome 确定性矢量排字与多画幅派生） |
| **A/B 测试瞎改一堆，赢了也不知道赢在哪** | 内置 **三段式频道记忆** + **单变量 A/B 对照矩阵**（每次只改钩子/主体/极性/版式中的 1 个维度） |

---

## 7 道封面导演闸门工作流

```text
选题 / 标题 / 平台目标
   │
   ├─▶ Gate 1 · 包装先于作图        6 种封面×标题零复读互补；真实局部证据替代广告海报感；全图 ≤3 组件
   ▼
Gate 2 · 反噪点配色与吸色系统       先看邻居定极性（Counter-Programming）；强明暗差 + 主体/IP 吸色单跳色
   ▼
Gate 3 · 字体三轴与极端阶梯         字重 × 衬线 × 末端精准匹配赛道；主标 100% : 副钩 38–50% : 角标 ≤25%
   ▼
Gate 4 · 八大范式与锁壳换魂         无脸 4 范式 + 露脸/IP 4 范式按题材选一；锁品牌壳、每期换视觉魂防疲劳
   ▼
Gate 5 · 四平台禁区与多画幅派生     像素级避让 B 站底 22% / YouTube 右下 / 抖音宫格左上左下；单源响应式重排
   ▼
Gate 6 · 双引擎出图与单变量 A/B     AI 只生主体（IP 绑定参考原图）+ HTML/SVG 确定性排字；三段记忆 + 单变量对照
   ▼
Gate 7 · 机器模拟墙 + 0.5 秒盲测    cover_qc.py 亮/暗 180px 模拟墙 + 6 项机器门控 → 独立 Critic 盲测 4 问返工
```

---

## 目录结构

```text
cover-director/
├── SKILL.md                               # 主技能入口（四平台模式路由 + 7 道硬闸门 + 按需加载）
├── references/
│   ├── click-psychology-packaging.md      # 0.5 秒点击心理学、6 种封面×标题互补、真实证据法则、反噪点配色、封面 AI Slop 黑名单
│   ├── typography-color-layout.md         # 字体三轴、极端字号阶梯、三步吸色法、8 大无脸/露脸范式、锁壳换魂主页节奏
│   ├── platform-geometry-memory.md        # YouTube/B 站/小红书/抖音/视频号像素级禁区、单源多画幅派生、三段记忆与单变量 A/B
│   └── dual-engine-and-qc.md              # AI 主体+代码排字双引擎工程红线、cover_qc.py 机器门控与 0.5 秒独立冷眼盲测
├── scripts/
│   └── cover_qc.py                        # 亮/暗双模式多平台模拟墙 + UI 禁区红线 + 180px 眯眼 + 频道九宫格疲劳检测工具
├── LICENSE
└── README.md
```

---

## 安装

### 方式 1：通过 `skills` CLI 安装（推荐）

```bash
npx skills add LcpMarvel/cover-director
```

### 方式 2：克隆并软链到全局 Agent 目录

```bash
git clone https://github.com/LcpMarvel/cover-director.git
ln -sfn "$(pwd)/cover-director" ~/.agents/skills/cover-director
# 若同时使用 Claude Code：
ln -sfn ../../.agents/skills/cover-director ~/.claude/skills/cover-director
```

### 前置依赖（仅运行质检脚本时需要）

- **Python 3.10+**
- **Pillow**：`pip install pillow`（零其他第三方依赖，自动探测 macOS / Linux / Windows 系统 CJK 字体）

---

## 使用方式

### 1. 从零策划并产出全平台封面套件

> 按 `cover-director` 技能，为《XXX》这期视频设计封面。先过 Gate 1–4，给出 3 组「零复读」封面×标题互补方案、选定的视觉范式与三步吸色方案；确认后按双引擎流程生成无损 PNG（同步派生 `16:9` / `3:4` / `9:16` / `4:3`），并用 `scripts/cover_qc.py` 跑亮暗模拟墙与独立 Critic 0.5 秒盲测。

### 2. 体检现有封面或整面频道主页封面墙

```bash
# 单张封面体检（自动输出安全区红线 + 180px 眯眼 + 亮/暗真实信息流模拟墙 + 6 项机器门控）
python3 scripts/cover_qc.py out/cover_16x9.png \
  --platform bilibili \
  --title "你的真实视频标题" \
  --duration "11:42" \
  --out qc/cover_qc.jpg \
  --json qc/cover_qc.json

# 多期封面 3 列主页墙体检（自动检测是否陷入「死壳」静态模板疲劳）
python3 scripts/cover_qc.py ep01.png ep02.png ep03.png ep04.png ep05.png ep06.png \
  --platform xiaohongshu \
  --grid-out qc/profile_grid.jpg \
  --json qc/grid_qc.json
```

### `cover_qc.py` 自动计算的 6 项硬门控

| 门控 | 检测内容 | 防止什么翻车 |
|---|---|---|
| `C0_spec_and_ratio` | 分辨率下限、画幅比例偏差、无损 PNG 提示、YouTube `2 MB` 体积硬限 | 错比例被平台强裁、小图拉伸发糊、YouTube 上传超限被拒 |
| `C1_light_dark_edge_bleed` | 四周外缘 `3%` 边框带在 `#FFFFFF` 浅色流与 `#0F0F0F` 深色流下的融边风险 | 纯白底在浅色流消失、纯黑底在深色流融边 |
| `C2_ui_hazard_activity` | 扫描平台专属遮挡禁区（B 站底 `22%`/右上、YouTube 右下、抖音宫格左上/左下）的高频笔画密度 | 关键大字或数字被播放量、时长标、`置顶/合作` 徽章拦腰挡死 |
| `C3_squint_clarity_and_clutter` | 缩至 `180px` 宽后测明暗动态范围（`p95 - p05`）与高频杂乱度 | 画面发灰发闷、底图过碎或贴了整页微缩截图 |
| `C4_focal_dominance` | 计算 `180px` 下 `3×3` 视觉能量集中度 | 均分版面的传单/PPT 感、找不到第一落眼点 |
| `C5_grid_family_rhythm` | 多图模式下计算跨期主视觉区域的结构相关性与像素差 | 连续多期 100% 静态复刻导致的主页视觉疲劳，或完全杂乱无品牌识别 |

---

## 与其他视频 Skill 搭配使用

`cover-director` 专注**点击前的静态包装与 CTR 质检**，可与代码动效总导演 [motion-director](https://github.com/LcpMarvel/motion-director) 无缝互补：一个管「0.5 秒停下点进来」，一个管「点进来之后不划走」。

---

## License

[MIT](./LICENSE) © 2026 LcpMarvel
