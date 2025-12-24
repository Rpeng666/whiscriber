English | [简体中文](./README_zh.md)

# AI Video Transcriber (Flutter + Python)

This project is a cross-platform application to transcribe, summarize, and translate videos. It uses a Flutter client for the user interface and a Python backend for video processing and AI model inference.

## Project Structure

The project is organized into two main directories:

-   `/flutter_app`: Contains the Flutter client application. This is the user interface for mobile, desktop, and web.
-   `/server`: Contains the Python backend API. This server handles video downloading, processing, transcription, and translation.

## Requirements

-   **Flutter:** Make sure you have the Flutter SDK installed.
-   **Python:** Python 3.8 or higher.
-   **Docker:** (Optional) For running the backend in a containerized environment.

## How to Run

You need to run both the backend server and the Flutter client simultaneously.

### 1. Run the Backend Server

First, set up and run the Python server.

```bash
# Navigate to the server directory
cd server

# Install Python dependencies
pip install -r requirements.txt

# Run the server
python start.py
```

The server will start on `http://127.0.0.1:8000`. Keep this terminal window running.

### 2. Run the Flutter Client

Open a **new terminal window** and run the Flutter application.

```bash
# Navigate to the Flutter app directory
cd flutter_app

# Get Flutter dependencies
flutter pub get

# Run the app on your desired platform (e.g., Chrome, Windows, Android emulator)
flutter run
```

The Flutter application will launch and connect to the locally running backend server.

## Features

-   **Multi-platform Client:** A single Flutter codebase for mobile, desktop, and web.
-   **Flexible Input:** Process videos by pasting a URL or uploading a local file.
-   **Multi-step Workflow:** A guided, multi-step process for confirming video details and selecting languages.
-   **Session History:** View a list of completed tasks within the current app session.
-   **Export Options:** Download generated transcripts and summaries as `.md` files.