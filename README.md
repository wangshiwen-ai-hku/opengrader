# 🎓 OpenGrader: 通用多模态 AI 极速作业批改工作台 & PDF 自动盖章系统

<p align="center">
  <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/"><img src="https://img.shields.io/badge/License-CC%20BY--NC--SA%204.0-lightgrey.svg" alt="License: CC BY-NC-SA 4.0"></a>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-blue.svg" alt="Platform">
  <img src="https://img.shields.io/badge/Python-3.9%2B-green.svg" alt="Python">
</p>

<p align="center">
  <b>面向高校教师与助教的高性能、多模态、跨平台作业评阅与分发利器</b><br>
  <span>支持 Google Gemini (AI Studio / Vertex AI) • OpenAI GPT-4o • Anthropic Claude • 智谱 GLM-4V • 月之暗面 Kimi • DeepSeek • 任意 OpenAI 兼容聚合接口</span>
</p>

> 仓库地址：[https://github.com/wangshiwen-ai-hku/opengrader](https://github.com/wangshiwen-ai-hku/opengrader)

<p align="center">
  <img src="docs/assets/full.png" alt="OpenGrader 主工作台界面预览（A- 有对有错批改示例，已隐私脱敏）" width="100%">
</p>

---

## 🌟 核心特性

- 🚀 **跨平台零配置启动**：原生支持 **Windows**、**macOS** 和 **Linux**。自动探测作业目录下的 Excel 成绩表、题卷 PDF 与答案 PDF，并支持一键将 Moodle 扁平下载包整理为标准学生子目录结构。
- 🤖 **多 API 多模态 AI 智能判卷与仲裁**：
  - 全面兼容 **Google Gemini**（AI Studio API Key、Vertex AI Service Account、Vertex AI Express Mode）、**OpenAI** (`gpt-4o` / `gpt-4o-mini`)、**Anthropic Claude**、**智谱 GLM-4V**、**月之暗面 Kimi**、**DeepSeek** 及任意 **OpenAI-Compatible** 中转/本地模型（OneAPI、OpenRouter、Ollama、vLLM）。
  - 端到端比对标准题卷与手写卷面，自动定位错题至学生卷面具体页码，并支持 **AutoPilot 巡航代批** 与二次数学仲裁校验。
- 📦 **Moodle `<100MB` 一键流式打包与瘦身清理**：
  - 内置高保真流式压缩打包算法，将数百份已批改盖章的 PDF 稳定压缩至 **100MB 以内**（单 ZIP 直传 Moodle），并支持归档备份与冗余原件清理。
- 💰 **极致成本控制 & 实时定价估算**：
  - 内置各厂商多模态图像 Token 与成本核算引擎，支持在 Web 端与 CLI 实时测算全班批改费用。
- 📜 **连续平铺流式卷面阅览 & 单键极速打分**：
  - 告别翻页，支持长图流式滚动、90°/180° 一键旋转；键盘 `1`~`9`、`0`、`X` 单键评级并 0.25 秒自动加盖矢量印章与评语、自动进位。
- 📊 **Excel 安全回写 & 隐私保护**：
  - 基于学号与行号双重校验回写指定成绩列，每次同步前自动创建带时间戳的备份文件；内置隐私打码演示模式。

---

## 🚀 跨平台极速上手 (Windows / macOS / Linux)

### 第一步：克隆仓库与配置环境

```bash
git clone https://github.com/wangshiwen-ai-hku/opengrader.git
cd opengrader
cp .env.example .env
```

打开 `.env` 文件，**任选一种**你拥有的大模型 API 填入即可（详见 [多 API 配置指南](docs/MULTI_MODEL_SETUP.md)）：

```ini
# 示例 1：Google AI Studio (最简单)
GEMINI_API_KEY=AIzaSy...
DEFAULT_AI_MODEL=gemini-2.5-flash

# 示例 2：OpenAI / 中转代理
# OPENAI_API_KEY=sk-...
# OPENAI_BASE_URL=https://api.openai.com/v1
# DEFAULT_AI_MODEL=gpt-4o-mini

# 示例 3：Google Cloud Vertex AI (服务账号 JSON)
# GOOGLE_APPLICATION_CREDENTIALS=/path/to/credentials.json
# GOOGLE_CLOUD_PROJECT=your-gcp-project-id
# GOOGLE_CLOUD_LOCATION=global
```

### 第二步：一键启动工作台

#### 方式 A：使用 `uv`（跨平台推荐，最快）
```bash
uv run grade.py start
```

#### 方式 B：Windows 原生启动
双击或直接在 CMD / PowerShell 运行：
```cmd
grade.bat
```
（或 `python grade.py start`，首次运行会自动检测并安装 `requirements.txt` 依赖。）

#### 方式 C：macOS / Linux 原生启动
```bash
chmod +x grade
./grade
```
（或 `python3 grade.py start`。）

启动后浏览器会自动打开本地打分工作台：`http://127.0.0.1:8765`。

---

## 💻 命令行常用指令 (CLI)

```bash
# 启动 Web 打分工作台
python grade.py start

# 查看实时批改进度与等级分布直方图
python grade.py status

# 查看各大模型算力成本与计费测算表
python grade.py pricing

# 命令行单独调用 AI 评阅指定学生（可自由切换模型）
python grade.py ai-grade "张三" -m "gpt-4o-mini" --apply

# 后台批量调用 AI 进行作业预判
python grade.py batch-ai --limit 50 -m "gemini-2.5-flash"

# 一键将所有未提交作业的学生标记为 0 分（缺交）
python grade.py auto-zero

# 成绩安全同步回写至 Excel 表格
python grade.py sync
```

---

## 🖥️ 界面基本操作指南 & 功能图解

1. **顶部工具栏（全局控制）**：
   - **进度条与 `名单(L)`**：实时查看已确认/AI 预判进度，按快捷键 `L` 或点击按钮快速筛选「未打分 / 存疑 / 缺交」学生。
   - **`登记列` 下拉框**：一键切换回写到 Excel 的目标作业列（如 `A1 Score`、`A5 Score` 等）。
   - **`标准答案`**：随时弹出或对照本次作业的题卷与官方解答 PDF。
   - **`⚡ 批量预判` / `🤖 巡航代批`**：后台并发调用 AI 完成批改与二次数学仲裁。
   - **`💾 同步Excel` / `📦 一键打包` / `🧹 归档瘦身`**：将已批改成绩备份后写入 Excel，导出 `<100MB` 可直接上传 Moodle 的 ZIP，并清理冗余原件。
2. **左侧卷面阅览区 & 实时公式批注**：
   - 支持 **单列长图 / 双列并排** 切换、缩放与 **旋转 90°**（适配手机横拍）。
   - 点击题号标签或卷面任意位置，即可打开 **Markdown + `$...$` LaTeX 实时渲染编辑器**，将错因批注精准放置到学生手写对应位置：
   <p align="center">
     <img src="docs/assets/comment.png" alt="Markdown 与 LaTeX 实时公式批注" width="90%">
   </p>
3. **右侧 AI 判卷、批量预判与 AutoPilot 巡航仲裁**：
   - **批量 AI 预判**：在后台静默评阅全班手写答卷，提取每题正误（如 `Q1 ✓`、`Q3 ⚠`）与扣分建议，不自动改分或盖章：
   <p align="center">
     <img src="docs/assets/pregrade.png" alt="批量 AI 预判配置" width="80%">
   </p>
   - **AI 错因清单与单题深度仲裁**：每道扣分题均提供中英双语解析与建议英文批注，支持一键编辑放到卷面或调用高阶模型二次仲裁（驳回初评误判）：
   <p align="center">
     <img src="docs/assets/details.png" alt="AI 错因清单与深度仲裁" width="80%">
   </p>
   - **AutoPilot 全自动代批巡航**：自动对高置信度作业仲裁并盖章赋分，遇到低分、空白卷或存疑件自动跳过留审，点击名单即可直达复核：
   <p align="center">
     <img src="docs/assets/autopilot.png" alt="AutoPilot 巡航代批与存疑留审" width="80%">
   </p>
4. **一键导出 `<100MB` Moodle 反馈压缩包**：
   - 采用流式压缩算法，自动跳过未批改及缺交文件夹，生成严格小于 100MB 的单文件 ZIP（或双卷分包 / 高清原图归档）：
   <p align="center">
     <img src="docs/assets/zip.png" alt="一键打包导出小于 100MB 的 ZIP" width="80%">
   </p>
5. **单键极速打分 & 隐私保护**：
   - 支持键盘快捷键一键评级（`A+` ~ `D+`、`0` 分），勾选 **`⚡ 自动下一位`** 后自动加盖矢量印章并跳转下一位；右上角 **`⚙️ 更多`** 可一键开启隐私模糊打码。

---

## 🔄 标准批改工作流（含 AI 收尾与打包）

1. **准备目录**：在 `.env` 中指定 `GRADER_WORK_DIR`（学生提交目录）、`EXCEL_FILE` 与 `TARGET_SCORE_COL`（或直接放在工作目录由系统自动探测）。若是 Moodle 扁平导出文件，可调用 `opengrader.adapter.convert_flat_to_folders` 自动归档为标准子目录。
2. **批量预判 / 巡航代批**：在工作台点击 **「⚡ 批量预判」** 或 **「🤖 巡航代批 (AutoPilot)」**，AI 会自动比对题卷与标准答案生成评分、错因与页码锚点。
3. **人工复核与收尾**：筛选未打分/存疑作业（如空白卷、错传文件、部分作答等），人工确认评级并自动盖章。
4. **同步、打包与清理**：
   - 点击 **「💾 同步 Excel」**（自动备份后写入指定列）；
   - 点击 **「📦 一键打包 (<100M)」** 导出可直接上传 Moodle 的轻量 ZIP；
   - 点击 **「🧹 归档瘦身清理」** 自动保留 `grades_data.json` 与 `<100MB` ZIP 并清理冗余原件。

---

## 📚 详细文档目录

- 🔑 [多模态大模型多 API 配置指南](docs/MULTI_MODEL_SETUP.md)（Gemini AI Studio / Vertex AI / OpenAI / Claude / GLM / Kimi / DeepSeek / 自定义中转）
- 💰 [算力成本与定价测算表](docs/PRICING_GUIDE.md)（各模型图像 Token 折算与全班费用）
- 🪟 [Windows 部署教程](docs/WINDOWS_SETUP.md)（含 uv 与 pip 配置）
- 🍎 [macOS & Linux 部署教程](docs/MAC_LINUX_SETUP.md)

---

## 📄 开源许可证 (License)

本项目采用 **[知识共享 署名-非商业性使用-相同方式共享 4.0 国际许可协议 (CC BY-NC-SA 4.0)](https://creativecommons.org/licenses/by-nc-sa/4.0/)** 开源。

- **署名 (BY)**：使用或分发本项目代码请保留原作者署名与仓库链接。
- **非商业性使用 (NC)**：禁止将本项目用于任何商业盈利目的。
- **相同方式共享 (SA)**：基于本项目的修改或衍生作品必须采用相同的 CC BY-NC-SA 4.0 协议发布。

欢迎高校教师与助教提 Issue 与 PR！
