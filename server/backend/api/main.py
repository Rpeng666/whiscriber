import sys
import os
import json
import asyncio
import logging
import re
import io
import docx
import markdown
import srt
import litellm

# Force UTF-8 for stdout/stderr to avoid encoding issues on Windows
if sys.platform.startswith('win'):
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

from xhtml2pdf import pisa
from urllib.parse import quote
from dotenv import load_dotenv
from typing import List, Dict, Any
from datetime import timedelta
from pathlib import Path

# --- ABSOLUTE PATH FIX ---
# Find the directory where this script is located
current_dir = os.path.dirname(os.path.abspath(__file__))
# server/backend/api -> server/
server_root = os.path.abspath(os.path.join(current_dir, "..", ".."))
if server_root not in sys.path:
    sys.path.insert(0, server_root)

# Load environment variables
load_dotenv()

# --- FORCED LOGGING ---
# Create log file in the SAME directory as main.py for maximum visibility
log_file_path = os.path.join(current_dir, "DEBUG_ENGINE.log")

# Ensure handlers are clean
root_logger = logging.getLogger()
for handler in root_logger.handlers[:]:
    root_logger.removeHandler(handler)

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(levelname)s] (%(name)s) %(message)s',
    handlers=[
        logging.StreamHandler(sys.stderr),
        logging.FileHandler(log_file_path, mode='w', encoding='utf-8')
    ]
)
logger = logging.getLogger("BackendEngine")
logger.info("==================================================")
logger.info(f"ENGINE STARTING. Log: {log_file_path}")
logger.info(f"Python Version: {sys.version}")
logger.info("==================================================")

from backend.services.task_manager import TaskManager, TEMP_DIR
from backend.services.pipeline import VideoPipeline
from backend.processors.video_processor import VideoProcessor
from backend.processors.transcriber import Transcriber
from backend.processors.summarizer import Summarizer
from backend.processors.translator import Translator
from backend.processors.transcript_optimizer import TranscriptOptimizer

# Initialize shared components
task_manager = TaskManager()
video_processor = VideoProcessor()
transcriber = Transcriber()
transcript_optimizer = TranscriptOptimizer()
summarizer = Summarizer()
translator = Translator()
video_pipeline = VideoPipeline(
    task_manager,
    video_processor,
    transcriber,
    transcript_optimizer,
    summarizer,
    translator
)

def send_response(data: Dict[str, Any]):
    """Helper to write JSON response to stdout."""
    raw = json.dumps(data)
    sys.stdout.write(raw + "\n")
    sys.stdout.flush()
    logger.debug(f"[IPC OUT] {raw}") # Log to file too!

def send_event(event_name: str, data: Any, task_id: str = None):
    """Helper to send events."""
    send_response({
        "event": event_name,
        "task_id": task_id,
        "data": data
    })

async def handle_download_video(req_id: int, params: Dict[str, Any]):
    logger.info(f"Handling download_video: {params}")
    url = params.get("url")
    if not url:
        send_response({"id": req_id, "error": "No URL provided"})
        return

    def progress_callback(d):
        if d['status'] == 'downloading':
            try:
                p = d.get('_percent_str', '0%').replace('%','')
                progress = float(p)
                speed = d.get('_speed_str', 'N/A')
                eta = d.get('_eta_str', 'N/A')
                send_event("download_progress", {
                    "progress": progress,
                    "speed": speed,
                    "eta": eta,
                    "status": "downloading"
                })
            except Exception:
                pass
        elif d['status'] == 'finished':
            send_event("download_progress", {
                "progress": 100.0,
                "status": "finished"
            })

    try:
        download_dir = Path(server_root) / "downloads"
        # Ensure download directory exists
        if not download_dir.exists():
            download_dir.mkdir(parents=True, exist_ok=True)
            
        result_data = await video_processor.download_video_file(url, download_dir, progress_callback=progress_callback)
        send_response({"id": req_id, "result": result_data})
    except Exception as e:
        logger.error(f"Download video failed: {e}")
        send_response({"id": req_id, "error": str(e)})

async def handle_process_video(req_id: int, params: Dict[str, Any]):
    logger.info(f"Handling process_video: {params}")
    url = params.get("url")
    path = params.get("path")
    target_url = url or path
    lang = params.get("summary_language", "zh")
    s_model = params.get("summary_model") or os.getenv("SUMMARY_MODEL", "gpt-3.5-turbo")
    t_model = params.get("translation_model") or os.getenv("TRANSLATE_MODEL", "gpt-4")
    
    if not target_url:
        send_response({"id": req_id, "error": "No URL or Path provided"})
        return

    task_id, message = task_manager.create_task(target_url, lang)
    if task_id and "created" in message:
        asyncio.create_task(video_pipeline.process_video_task(
            task_id, target_url, lang, s_model, t_model, is_local_file=(path is not None)
        ))
        send_response({"id": req_id, "result": {"task_id": task_id, "message": message}})
    else:
        send_response({"id": req_id, "error": message})

async def handle_get_status(req_id: int, params: Dict[str, Any]):
    task_id = params.get("task_id")
    task = task_manager.get_task(task_id)
    send_response({"id": req_id, "result": task})

async def handle_llm_completion(req_id: int, params: Dict[str, Any]):
    logger.info(f"Handling LLM completion request for model: {params.get('model')}")
    try:
        kwargs = {
            "model": params["model"],
            "messages": params["messages"],
            "temperature": params.get("temperature", 0.3),
            "max_tokens": params.get("max_tokens", 2000),
        }
        if params.get("api_key"):
            kwargs["api_key"] = params.get("api_key")
            
        import litellm
        response = await litellm.acompletion(**kwargs)
        content = response['choices'][0]['message']['content']
        send_response({"id": req_id, "result": content})
    except Exception as e:
        logger.error(f"LLM Bridge Error: {e}")
        send_response({"id": req_id, "error": str(e)})

async def handle_cancel_task(req_id: int, params: Dict[str, Any]):
    task_id = params.get("task_id")
    result = await task_manager.delete_task(task_id)
    send_response({"id": req_id, "result": result})

def strip_markdown(text: str) -> str:
    text = re.sub(r'#+\s+', '', text)
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'\*(.*?)\*', r'\1', text)
    return text

def format_as_srt(segments: List[Dict]) -> str:
    subs = []
    for i, seg in enumerate(segments, start=1):
        subs.append(srt.Subtitle(
            index=i,
            start=timedelta(seconds=seg['start']),
            end=timedelta(seconds=seg['end']),
            content=seg['text'].strip()
        ))
    return srt.compose(subs)

def format_as_vtt(segments: List[Dict]) -> str:
    output = ["WEBVTT\n"]
    for seg in segments:
        start_t = timedelta(seconds=seg['start'])
        end_t = timedelta(seconds=seg['end'])
        def fmt(td):
            ts = int(td.total_seconds())
            ms = int(td.microseconds / 1000)
            return f"{ts//3600:02d}:{(ts%3600)//60:02d}:{ts%60:02d}.{ms:03d}"
        output.append(f"{fmt(start_t)} --> {fmt(end_t)}\n{seg['text'].strip()}\n")
    return "\n".join(output)

async def main():
    logger.info("Main loop started.")
    
    async def progress_monitor():
        last_statuses = {}
        while True:
            await asyncio.sleep(1)
            for tid, task in list(task_manager.tasks.items()):
                status_str = f"{task.get('status')}_{task.get('progress')}_{task.get('message')}"
                if last_statuses.get(tid) != status_str:
                    send_event("task_update", task, task_id=tid)
                    last_statuses[tid] = status_str

    asyncio.create_task(progress_monitor())

    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            logger.info("Stdin closed. Exiting.")
            break
        
        try:
            logger.debug(f"[IPC IN] {line.strip()}")
            request = json.loads(line)
            req_id = request.get("id")
            method = request.get("method")
            params = request.get("params", {})

            if method == "process_video":
                await handle_process_video(req_id, params)
            elif method == "download_video":
                await handle_download_video(req_id, params)
            elif method == "get_status":
                await handle_get_status(req_id, params)
            elif method == "llm_completion":
                await handle_llm_completion(req_id, params)
            elif method == "cancel_task":
                await handle_cancel_task(req_id, params)
            elif method == "exit":
                logger.info("Manual exit command received.")
                break
            else:
                send_response({"id": req_id, "error": f"Unknown method: {method}"})
        except Exception as e:
            logger.error(f"Command processing failed: {e}")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Engine interrupted by user.")
    except Exception as e:
        logger.critical(f"Engine crashed: {e}")
