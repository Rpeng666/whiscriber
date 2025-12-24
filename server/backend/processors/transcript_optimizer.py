import logging
import litellm
import os

logger = logging.getLogger(__name__)

class TranscriptOptimizer:
    """优化转录文本，修复标点、断句和明显的语法错误"""
    
    def __init__(self):
        pass

    async def optimize_transcript(self, text: str, model: str = None) -> str:
        """
        使用 LLM 优化转录文本
        """
        # Fallback to env if no model provided
        target_model = model or os.getenv("SUMMARY_MODEL", "gpt-3.5-turbo")
        
        try:
            system_prompt = "You are a professional editor. Your task is to take a raw speech-to-text transcript and fix punctuation, casing, and obvious transcription errors while preserving the original meaning and speaker's tone. Output ONLY the optimized text."
            user_prompt = f"Optimize this transcript:\n\n{text}"

            logger.info(f"Optimizing transcript with model: {target_model}")
            
            response = await litellm.acompletion(
                model=target_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.2
            )
            
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Transcript optimization failed: {e}")
            return text # Return original text on failure