[English](./README.md) | 简体中文

#  whiscriber (whisper + transciber)

本项目是一个跨平台应用程序，用于视频的转录、摘要和翻译。它使用 Flutter 客户端作为用户界面，并使用 Python 后端进行视频处理和 AI 模型推理。

## 项目结构

项目分为两个主要目录：

-   `/flutter_app`: 包含 Flutter 客户端应用程序。这是适用于移动、桌面和 Web 的用户界面。
-   `/server`: 包含 Python 后端 API。该服务器处理视频下载、处理、转录和翻译。

## 环境要求

-   **Flutter**: 确保您已安装 Flutter SDK。
-   **Python**: Python 3.8 或更高版本。
-   **Docker**: (可选) 用于在容器化环境中运行后端。

## 如何运行

您需要同时运行后端服务器和 Flutter 客户端。

### 1. 运行后端服务器

首先，设置并运行 Python 服务器。

```bash
# 进入 server 目录
cd server

# 安装 Python 依赖
pip install -r requirements.txt

# 运行服务器
python start.py
```

服务器将在 `http://127.0.0.1:8000` 启动。请保持此终端窗口运行。

### 2. 运行 Flutter 客户端

打开一个**新的终端窗口**并运行 Flutter 应用程序。

```bash
# 进入 Flutter 应用目录
cd flutter_app

# 获取 Flutter 依赖
flutter pub get

# 在您希望的平台上运行应用程序（例如：Chrome、Windows、Android 模拟器）
flutter run
```

Flutter 应用程序将启动并连接到本地运行的后端服务器。

## 功能特性

-   **多平台客户端**: 单一 Flutter 代码库，适用于移动、桌面和 Web。
-   **灵活的输入方式**: 通过粘贴视频链接或上传本地文件来处理视频。
-   **多步骤工作流**: 引导式的多步骤流程，用于确认视频详情和选择语言。
-   **会话历史**: 查看当前应用会话中已完成任务的列表。
-   **导出选项**: 下载生成的转录和摘要（.md 文件）。
