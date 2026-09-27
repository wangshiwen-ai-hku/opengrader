# 🪟 OpenGrader Windows 极速安装与配置指南 (Windows Setup)

本教程指导您在 Windows 10 / 11 系统上一键配置并运行 OpenGrader。

---

## 方式一：使用现代极速包管理器 uv（强烈推荐，1秒安装）

`uv` 是由 Astral 开发的高性能 Python 工具链（基于 Rust），相比传统 pip 提速 10~100 倍，并自带 Python 版本管理，无需手动配置环境变量。

### 1. 安装 uv
打开 **PowerShell**（以管理员或普通用户运行）：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 2. 下载或克隆 OpenGrader
进入作业工作目录：
```powershell
cd C:\path\to\your_assignment_folder
```

### 3. 一键启动
在项目根目录下直接运行：
```powershell
uv run grade.py
```
> `uv` 会自动为您下载适配合适版本的 Python 环境并秒级安装好所有依赖，随后自动在浏览器中打开批改工作台！

---

## 方式二：使用原生 Python & pip

### 1. 下载并安装 Python 3.9+
1. 访问 [Python 官方下载页](https://www.python.org/downloads/)。
2. 下载 Windows Installer (64-bit)。
3. **⚠️ 极其重要**：在安装界面的第一个窗口，务必勾选底部的 **☑ Add Python to PATH**（将 Python 添加到系统环境变量），然后再点击 **Install Now**。

### 2. 检查安装
打开 **CMD** 或 **PowerShell** 输入：
```cmd
python --version
```
如能正确打印 `Python 3.10.x` 或以上版本，即表示安装成功。

### 3. 安装依赖并启动
直接双击根目录下的 **`grade.bat`** 文件，或者在终端运行：
```cmd
python grade.py
```
系统在第一次运行时会自动执行 `pip install -r requirements.txt` 安装所需依赖，之后每次双击即可直接弹出网页工作台！

---

## 常见问题与排错

### 1. 终端提示 `'python' 不是内部或外部命令`
- **原因**：安装 Python 时未勾选 "Add Python to PATH"。
- **解决**：在开始菜单搜索“环境变量”，编辑用户 Path，将 `C:\Users\用户名\AppData\Local\Programs\Python\Python3xx` 和其下的 `Scripts` 文件夹路径添加进 Path；或者直接重装 Python 并勾选该选项。

### 2. 端口占用 (8765 被占用)
- 如果提示 8765 端口已被占用，可以在命令后指定端口：
  ```cmd
  python grade.py start -p 8888
  ```

### 3. Windows 控制台中文乱码
- OpenGrader 内置了 `sys.stdout.reconfigure(encoding='utf-8')` 自动化处理，无论在旧版 CMD 还是新版 Windows Terminal 中都能完美显示中文与进度条。
