# 🎓 OpenGrader: 通用多模态 AI 极速作业批改工作台 & PDF 自动盖章系统

<p align="center">
  <b>面向高校教师与助教的高性能、多模态、可迁移作业评阅与分发利器</b><br>
  <span>支持 Google Gemini • OpenAI GPT-4o • Anthropic Claude • 智谱 GLM-4V • 月之暗面 Kimi • DeepSeek</span>
</p>

---

## 🌟 核心特性

- 🚀 **极速启动与零配置迁移**：支持 Windows、macOS 和 Linux。自动探测作业目录下的 Excel 成绩表、题卷 PDF 与答案 PDF，随拷随用。
- 🤖 **全能多模态 AI 智能判卷**：
  - 接入 **Gemini 2.5 Flash / 1.5 Pro**、**GPT-4o / GPT-4o mini**、**Claude 3.5 Sonnet**、**GLM-4V**、**Kimi**、**DeepSeek** 等大模型。
  - 端到端比对标准题卷与手写卷面，自动定位错题至学生卷面具体页码，一键直达。
  - 中英双语输出分析与批注，严格遵循“多给分”与“错一处扣一级”的标准评分阶梯。
- 💰 **极致成本控制 & 实时定价估算**：
  - 针对长卷面多图片优化，内置各厂商 Token 与成本核算引擎。
  - 实测使用 Gemini 2.5 Flash 仅约 **1.0 HKD / 份**；使用 GPT-4o mini 仅需 **0.014 HKD / 份**（400 份作业仅需 6 港币）！
- 📜 **连续平铺流式卷面阅览**：
  - 告别传统单页翻页，作业长图顺滑向下滚动，支持双列并排对照。
  - 内置 90°/180° 一键顺时针旋转，完美解决手机拍照横斜问题。
- ⌨️ **单键极速打分与自动进位**：
  - 键盘 `1`~`9`、`0`、`X` 一键评级 (`A+`~`D+`, `0分`)，0.25 秒内自动盖章并无缝进位至下一位学生。
- 🏷️ **PDF 首页矢宽高保真印章**：
  - 采用 PyMuPDF 原生矢量与字体渲染，自动在学生 PDF 第一页加盖精致等级徽章与评语。
- 📊 **Excel 安全回写与时间戳备份**：
  - 基于学号与行号双重校验，杜绝同名同姓混淆；每次同步前自动创建带时间戳的完整备份文件。
- 🔒 **内置隐私演示模式**：
  - 一键对学生姓名、学号等敏感隐私信息进行高斯模糊打码，教学演示与录屏无泄露风险。

---

## 🚀 极速上手 (Quick Start)

### 1. 使用 modern 包管理器 `uv`（最快，推荐）

```bash
# 1. 复制配置模板并填入你的 API Key（任选其一即可）
cp .env.example .env

# 2. 一键启动
uv run grade.py
```

### 2. 使用原生 Python & pip

```bash
# Windows
grade.bat

# macOS / Linux
chmod +x grade
./grade
```

浏览器将自动弹出本地工作台：`http://127.0.0.1:8765`。

---

## 💻 命令行常用指令 (CLI)

```bash
# 启动 Web 工作台
python grade.py start

# 查看实时批改进度与等级分布直方图
python grade.py status

# 查看各大模型算力成本与计费测算表
python grade.py pricing

# 命令行单独调用 AI 评阅指定学生（可选指定模型并自动盖章）
python grade.py ai-grade "张三" -m "gpt-4o-mini" --apply

# 后台异步批量调用 AI 进行作业预判
python grade.py batch-ai --limit 50 -m "gemini-2.5-flash"

# 一键将所有未提交作业的学生标记为 0 分（缺交）
python grade.py auto-zero

# 成绩同步回写至 Excel 表格
python grade.py sync
```

---

## 📚 详细文档目录

- 🔑 [多模态大模型 API Key 配置指南](docs/MULTI_MODEL_SETUP.md)（Gemini, OpenAI, Claude, GLM, Kimi, DeepSeek）
- 💰 [算力成本与定价测算表](docs/PRICING_GUIDE.md)（各模型图像 Token 折算与全班费用）
- 🪟 [Windows 部署教程](docs/WINDOWS_SETUP.md)（含 uv 与 pip 配置）
- 🍎 [macOS & Linux 部署教程](docs/MAC_LINUX_SETUP.md)

---

## 📄 开源许可证

本项目采用 [MIT License](LICENSE) 开源。欢迎高校教师与助教提 Issue 与 PR！
