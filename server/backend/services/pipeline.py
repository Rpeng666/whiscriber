import asyncio
import logging
from pathlib import Path
import aiofiles
from backend.services.task_manager import TaskManager, TEMP_DIR
from backend.processors.video_processor import VideoProcessor
from backend.processors.transcriber import Transcriber
from backend.processors.summarizer import Summarizer
from backend.processors.translator import Translator
from backend.processors.transcript_optimizer import TranscriptOptimizer

logger = logging.getLogger(__name__)

class VideoPipeline:
    def __init__(
        self,
        task_manager: TaskManager,
        video_processor: VideoProcessor,
        transcriber: Transcriber,
        transcript_optimizer: TranscriptOptimizer,
        summarizer: Summarizer,
        translator: Translator,
    ):
        self.task_manager = task_manager
        self.video_processor = video_processor
        self.transcriber = transcriber
        self.transcript_optimizer = transcript_optimizer
        self.summarizer = summarizer
        self.translator = translator

    async def process_video_task(
        self, 
        task_id: str, 
        url_or_path: str, 
        summary_language: str,
        summary_model: str,
        translation_model: str,
        is_local_file: bool = False
    ):
        try:
            if is_local_file:
                await self.task_manager.update_task(task_id, progress=10, message="Processing local file...")
                audio_path, video_title = await self.video_processor.process_local_file(Path(url_or_path), TEMP_DIR)
            else:
                await self.task_manager.update_task(task_id, progress=10, message="Downloading video...")
                audio_path, video_title = await self.video_processor.download_and_convert(url_or_path, TEMP_DIR)
            
            # Add video_title to task result early
            await self.task_manager.update_task(task_id, result={"video_title": video_title})

            await self.task_manager.update_task(task_id, progress=35, message="File processed, preparing to transcribe...")
            await self.task_manager.update_task(task_id, progress=40, message="Transcribing audio...")
            
            # The transcriber now returns a dict with segments and full_text
            transcription_result = await self.transcriber.transcribe(audio_path)
            raw_script = transcription_result['full_text']
            segments = transcription_result['segments']

            short_id = task_id.replace("-", "")[:6]
            safe_title = self.task_manager.sanitize_title_for_filename(video_title)
            
            await self.task_manager.update_task(task_id, progress=55, message="Optimizing transcript...")
            script = await self.transcript_optimizer.optimize_transcript(raw_script)
            
            detected_language = transcription_result['detected_language']
            logger.info(f"Detected language: {detected_language}, Summary language: {summary_language}")
            
            translation_content = None
            if detected_language and self.translator.should_translate(detected_language, summary_language):
                logger.info(f"Translation needed: {detected_language} -> {summary_language}")
                await self.task_manager.update_task(task_id, progress=70, message="Generating translation...")
                translation_content = await self.translator.translate_text(script, translation_model, summary_language, detected_language)

            await self.task_manager.update_task(task_id, progress=80, message="Generating summary...")
            summary = await self.summarizer.summarize(script, summary_model, summary_language)
            
            # --- Filename Generation ---
            script_filename = f"transcript_{safe_title}_{short_id}.md"
            summary_filename = f"summary_{safe_title}_{short_id}.md"
            translation_filename = f"translation_{safe_title}_{short_id}.md" if translation_content else None
            
            # --- Save pre-formatted files for simple download (optional) ---
            script_with_header = f"# {video_title}\n\n{script}\n\nsource: {url_or_path}\n"
            summary_with_header = f"# {video_title}\n\n{summary}\n\nsource: {url_or_path}\n"

            async with aiofiles.open(TEMP_DIR / script_filename, "w", encoding="utf-8") as f:
                await f.write(script_with_header)
            async with aiofiles.open(TEMP_DIR / summary_filename, "w", encoding="utf-8") as f:
                await f.write(summary_with_header)
            if translation_content and translation_filename:
                translation_with_header = f"# {video_title}\n\n{translation_content}\n\nsource: {url_or_path}\n"
                async with aiofiles.open(TEMP_DIR / translation_filename, "w", encoding="utf-8") as f:
                    await f.write(translation_with_header)

            # --- Final Task Result with Raw Components ---
            task_result = {
                "video_title": video_title,
                "source_url": url_or_path,
                "raw_script": script,
                "raw_summary": summary,
                "raw_translation": translation_content,
                "segments": segments, # Added segments for video jump
                "short_id": short_id,
                "safe_title": safe_title,
                "detected_language": detected_language,
                "summary_language": summary_language,
                "script_filename": script_filename,
                "summary_filename": summary_filename,
                "translation_filename": translation_filename,
            }
            
            await self.task_manager.complete_task(task_id, url_or_path, task_result)

        except Exception as e:
            logger.error(f"Task {task_id} failed: {str(e)}")
            await self.task_manager.fail_task(task_id, url_or_path, str(e))