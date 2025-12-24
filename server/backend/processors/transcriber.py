import os
from faster_whisper import WhisperModel
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

class Transcriber:
    """音频转录器，使用Faster-Whisper进行语音转文字"""
    
    def __init__(self, model_size: str = "base"):
        self.model_size = model_size
        self.model = None
        self.last_detected_language = None
        
    def _load_model(self):
        if self.model is None:
            logger.info(f"正在加载Whisper模型: {self.model_size}")
            try:
                self.model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
                logger.info("模型加载完成")
            except Exception as e:
                logger.error(f"模型加载失败: {str(e)}")
                raise Exception(f"模型加载失败: {str(e)}")
    
    async def transcribe(self, audio_path: str, language: Optional[str] = None) -> Dict[str, Any]:
        """
        转录音频文件并返回结构化数据
        """
        try:
            if not os.path.exists(audio_path):
                raise Exception(f"音频文件不存在: {audio_path}")
            
            self._load_model()
            logger.info(f"开始转录音频: {audio_path}")
            
            import asyncio
            def _do_transcribe():
                # Returning as a list to ensure it's fully iterated within the thread
                return list(self.model.transcribe(
                    audio_path,
                    language=language,
                    beam_size=5,
                    vad_filter=True,
                ))
            
            # segments is a generator in faster-whisper, we need to convert to list
            result_tuple = await asyncio.to_thread(_do_transcribe)
            segments = result_tuple[0]
            info = result_tuple[1]
            
            detected_language = info.language
            self.last_detected_language = detected_language
            
            # Build structured data
            raw_segments = []
            transcript_lines = []
            
            for segment in segments:
                start_time = self._format_time(segment.start)
                end_time = self._format_time(segment.end)
                text = segment.text.strip()
                
                # For UI display (Legacy Markdown support)
                transcript_lines.append(f"**[{start_time}]** {text}")
                
                # For Video Jump (New structured data)
                raw_segments.append({
                    "start": segment.start,
                    "end": segment.end,
                    "text": text
                })
            
            full_text = "\n\n".join(transcript_lines)
            
            return {
                "full_text": full_text,
                "segments": raw_segments,
                "detected_language": detected_language,
                "language_probability": info.language_probability
            }
            
        except Exception as e:
            logger.error(f"转录失败: {str(e)}")
            raise Exception(f"转录失败: {str(e)}")
    
    def _format_time(self, seconds: float) -> str:
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        return f"{minutes:02d}:{secs:02d}"

    def get_detected_language(self, transcript_text: Optional[str] = None) -> Optional[str]:
        return self.last_detected_language