# 🍎 OpenGrader macOS & Linux 配置指南 (macOS & Linux Setup)

本教程指导您在 macOS（Intel / Apple Silicon M1/M2/M3/M4）以及各大 Linux 发行版（Ubuntu, Debian, Fedora, Arch）上部署 OpenGrader。

---

## 方式一：使用现代极速包管理器 uv（最推荐，无缝 Apple Silicon 支持）

### 1. 安装 uv
打开 **Terminal (终端)**：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```
安装完成后重启终端，或者执行 `source $HOME/.cargo/env`。

### 2. 一键启动
进入作业所在目录：
```bash
cd /path/to/your_assignment_folder

# 直接启动（自动创建虚拟隔离环境并运行）
uv run grade.py
```

---

## 方式二：使用 Python & pip / Conda

### 1. 检查或安装 Python 3.9+
在 macOS 终端输入：
```bash
python3 --version
```
如未安装，可通过 [Homebrew](https://brew.sh) 安装：
```bash
brew install python
```

### 2. 赋予脚本执行权限（仅需执行一次）
```bash
chmod +x grade grade.py
```

### 3. 一键启动
在终端中执行任一命令：
```bash
# 方式 A：直接运行启动脚本
./grade

# 方式 B：使用 python3 启动
python3 grade.py
```
初次运行时系统将自动补齐 `requirements.txt` 里的依赖，并在默认浏览器中弹出 `http://127.0.0.1:8765` 工作台！

---

## 常用操作指令

```bash
# 启动工作台
./grade start

# 查看实时批改进度与分数分布图
./grade status

# 查看大模型算力成本对比测算表
./grade pricing

# 同步成绩至 Excel 表格
./grade sync

# 将未提交作业的学生批量登记为 0 分
./grade auto-zero
```
