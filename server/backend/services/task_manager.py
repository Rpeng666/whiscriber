import asyncio
import json
import logging
import threading
from pathlib import Path
import uuid
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
import re

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent.parent
TEMP_DIR = PROJECT_ROOT / "temp"
TEMP_DIR.mkdir(exist_ok=True)
TASKS_FILE = TEMP_DIR / "tasks.json"

class TaskManager:
    def __init__(self):
        self.tasks_lock = threading.Lock()
        self.tasks = self.load_tasks()
        self.processing_urls = set()
        self.active_tasks = {}
        self.sse_connections = {}

    def load_tasks(self):
        try:
            if TASKS_FILE.exists():
                with open(TASKS_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            logger.error(f"Failed to load tasks: {e}")
        return {}

    def save_tasks(self):
        try:
            with self.tasks_lock:
                with open(TASKS_FILE, 'w', encoding='utf-8') as f:
                    json.dump(self.tasks, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Failed to save tasks: {e}")

    async def broadcast_task_update(self, task_id: str, task_data: dict):
        logger.info(f"Broadcasting task update: {task_id}, status: {task_data.get('status')}")
        if task_id in self.sse_connections:
            connections_to_remove = []
            for queue in self.sse_connections[task_id]:
                try:
                    await queue.put(json.dumps(task_data, ensure_ascii=False))
                except Exception as e:
                    logger.warning(f"Failed to send message to queue: {e}")
                    connections_to_remove.append(queue)
            
            for queue in connections_to_remove:
                self.sse_connections[task_id].remove(queue)
            
            if not self.sse_connections[task_id]:
                del self.sse_connections[task_id]

    def sanitize_title_for_filename(self, title: str) -> str:
        if not title:
            return "untitled"
        safe = re.sub(r"[^\\w\\-\\s]", "", title)
        safe = re.sub(r"\\s+", "_", safe).strip("._-")
        return safe[:80] or "untitled"
        
    def get_task(self, task_id: str):
        return self.tasks.get(task_id)

    def get_task_by_short_id(self, short_id: str):
        for task in self.tasks.values():
            if task.get("result") and task["result"].get("short_id") == short_id:
                return task
        return None

    async def get_task_stream(self, task_id: str):
        task = self.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")

    def create_task(self, url: str, summary_language: str):
        if url in self.processing_urls:
            for tid, task in self.tasks.items():
                if task.get("url") == url:
                    return tid, "This video is already being processed, please wait..."
            
        task_id = str(uuid.uuid4())
        self.processing_urls.add(url)
        
        self.tasks[task_id] = {
            "status": "processing",
            "progress": 0,
            "message": "Starting to process video...",
            "script": None,
            "summary": None,
            "error": None,
            "url": url
        }
        self.save_tasks()
        
        return task_id, "Task created, processing..."

    def set_active_task(self, task_id: str, task):
        self.active_tasks[task_id] = task

    async def update_task(self, task_id, status=None, progress=None, message=None, result=None):
        if task_id in self.tasks:
            if status:
                self.tasks[task_id]['status'] = status
            if progress:
                self.tasks[task_id]['progress'] = progress
            if message:
                self.tasks[task_id]['message'] = message
            if result:
                self.tasks[task_id].update(result)
            
            self.save_tasks()
            await self.broadcast_task_update(task_id, self.tasks[task_id])

    async def complete_task(self, task_id: str, url: str, result: dict):
        self.processing_urls.discard(url)
        if task_id in self.active_tasks:
            del self.active_tasks[task_id]
        await self.update_task(task_id, status='completed', progress=100, message='Processing complete!', result=result)

    async def fail_task(self, task_id: str, url: str, error: str):
        self.processing_urls.discard(url)
        if task_id in self.active_tasks:
            del self.active_tasks[task_id]
        await self.update_task(task_id, status='error', message=f"Processing failed: {error}", result={'error': error})

    async def delete_task(self, task_id: str):
        if task_id not in self.tasks:
            raise HTTPException(status_code=404, detail="Task not found")
    
        if task_id in self.active_tasks:
            task = self.active_tasks[task_id]
            if not task.done():
                task.cancel()
                logger.info(f"Task {task_id} has been cancelled")
            del self.active_tasks[task_id]
    
        task_url = self.tasks[task_id].get("url")
        if task_url:
            self.processing_urls.discard(task_url)
    
        del self.tasks[task_id]
        self.save_tasks()
        return {"message": "Task has been cancelled and deleted"}

    async def get_task_stream(self, task_id: str):
        if task_id not in self.tasks:
            raise HTTPException(status_code=404, detail="Task not found")
    
        async def event_generator():
            queue = asyncio.Queue()
            
            if task_id not in self.sse_connections:
                self.sse_connections[task_id] = []
            self.sse_connections[task_id].append(queue)
            
            try:
                current_task = self.tasks.get(task_id, {})
                yield f"data: {json.dumps(current_task, ensure_ascii=False)}\\n\n"
                
                while True:
                    try:
                        data = await asyncio.wait_for(queue.get(), timeout=30.0)
                        yield f"data: {data}\\n\n"
                        
                        task_data = json.loads(data)
                        if task_data.get("status") in ["completed", "error"]:
                            break
                            
                    except asyncio.TimeoutError:
                        yield f"data: {json.dumps({'type': 'heartbeat'}, ensure_ascii=False)}\\n\n"
                        
            except asyncio.CancelledError:
                logger.info(f"SSE connection cancelled: {task_id}")
            except Exception as e:
                logger.error(f"SSE stream exception: {e}")
            finally:
                if task_id in self.sse_connections and queue in self.sse_connections[task_id]:
                    self.sse_connections[task_id].remove(queue)
                    if not self.sse_connections[task_id]:
                        del self.sse_connections[task_id]
        
        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET",
                "Access-Control-Allow-Headers": "Cache-Control"
            }
        )
