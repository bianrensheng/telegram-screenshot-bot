# Telegram截图机器人 / Telegram Screenshot Bot

> 远程截图工具：通过Telegram指令远程截取任意显示器的屏幕截图 | Remote screenshot tool via Telegram commands

## 📖 项目介绍 / Project Description

**中文**: Telegram截图机器人，支持通过Telegram发送指令远程截取电脑屏幕截图。支持多显示器环境，可选择特定显示器进行截图，适用于远程监控、工作查看等场景。支持Windows和macOS跨平台运行。

**English**: Telegram screenshot bot that allows remote screen capture via Telegram commands. Supports multi-monitor environments with the ability to select specific displays. Works on both Windows and macOS.

## ✨ 功能特性 / Features

- 📸 **远程截图** - 通过Telegram指令远程截取电脑屏幕
- 🖥️ **多显示器支持** - 支持多显示器环境，可选择特定显示器
- 🔒 **白名单控制** - 只有授权用户可以使用机器人
- 💻 **跨平台支持** - Windows和macOS均可运行
- 🎯 **智能检测** - 自动检测显示器配置和最佳截图方法
- 📊 **实时反馈** - 截图进度实时反馈，显示处理状态

## 🚀 快速开始 / Quick Start

### 安装依赖
```bash
pip install pyTelegramBotAPI pillow pyautogui

# Windows 额外依赖（推荐）
pip install mss pywin32

# macOS 不需要额外依赖
```

### 配置机器人
1. **获取Bot Token**: 从 [@BotFather](https://t.me/BotFather) 创建新机器人获取Token
2. **获取用户ID**: 从 [@userinfobot](https://t.me/userinfobot) 获取您的Telegram用户ID
3. **修改配置**: 编辑 `telegram_screenshot_bot.py`
```python
# 第64行：替换为您的Bot Token
BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"

# 第67-70行：替换为您的Telegram用户ID
ALLOWED_USERS = [
    123456789,  # 替换为您的ID
]
```

### 运行机器人
```bash
python telegram_screenshot_bot.py
```

## 📖 使用说明 / Usage

### Telegram指令
- `/start` - 显示帮助信息和可用指令
- `/screenshot` 或 `/ss` - 截取默认显示器（显示器0）
- `/screenshot 1` 或 `/ss 1` - 截取指定编号的显示器
- `/displays` - 查看所有显示器信息

### 使用流程
1. 在电脑上运行机器人程序
2. 在Telegram中找到您的机器人
3. 发送 `/start` 查看帮助
4. 发送 `/screenshot` 获取截图
5. 如果有多个显示器，使用 `/screenshot 1` 选择特定显示器

## 🎨 功能说明 / Function Description

### 多显示器支持
- 自动检测所有连接的显示器
- 显示每个显示器的分辨率和位置信息
- 支持选择特定显示器进行截图
- 智能处理显示器编号和坐标

### 截图方法（按优先级）
**Windows**:
1. MSS库（推荐）- 高性能多显示器支持
2. PyAutoGUI - 备用方案
3. 手动配置 - 最后备用

**macOS**:
1. screencapture命令 - 原生截图工具
2. PyAutoGUI - 备用方案

### 白名单安全控制
- 只有配置的用户ID可以使用机器人
- 其他用户发送指令会被拒绝
- 保护隐私和安全

## 💡 使用场景 / Use Cases

1. **远程监控**: 远程查看电脑当前屏幕状态
2. **工作查看**: 出门在外查看电脑上的工作内容
3. **多屏管理**: 管理多显示器环境，选择性截图
4. **快速分享**: 快速截图并通过Telegram分享
5. **自动化辅助**: 配合其他自动化脚本使用

## 🛠️ 技术栈 / Tech Stack

- **pyTelegramBotAPI** - Telegram Bot API封装
- **PIL/Pillow** - 图像处理
- **PyAutoGUI** - 跨平台截图
- **MSS** - Windows高性能截图（可选）
- **pywin32** - Windows显示器检测（可选）

## 📁 项目结构 / Project Structure

```
git-telegram-screenshot-bot/
├── telegram_screenshot_bot.py    # 主程序文件
├── requirements.txt              # Python依赖
└── README.md                     # 项目说明
```

## ⚙️ 配置说明 / Configuration

### 必需配置
```python
# Bot Token（必需）
BOT_TOKEN = "从@BotFather获取"

# 白名单用户（必需）
ALLOWED_USERS = [你的Telegram用户ID]
```

### 可选配置
- 截图质量
- 临时文件路径
- 日志级别

## ⚠️ 免责声明 / Disclaimer

- 本工具仅用于合法的远程访问自己的电脑
- 请勿用于未经授权的监控或截图
- 使用本工具请遵守当地法律法规
- 请妥善保管Bot Token和用户ID，防止泄露

## 📄 许可证 / License

MIT License - 可自由使用和修改 | Free to use and modify

---

⭐ **如果觉得这个项目有帮助，请给个星标！**  
⭐ **If you find this project helpful, please give it a star!**
