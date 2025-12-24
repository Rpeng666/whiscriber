import logging
import re
import litellm
from typing import Optional

logger = logging.getLogger(__name__)

class Translator:
    """Uses LiteLLM to translate text with a dynamically chosen model."""
    
    LANGUAGE_MAP = {
        "zh": "中文（简体）", "zh-tw": "中文（繁体）", "en": "English",
        "ja": "日本語", "ko": "한국어", "fr": "Français", "de": "Deutsch",
        "es": "Español", "it": "Italiano", "pt": "Português", "ru": "Русский",
        "ar": "العربية", "hi": "हिन्दी"
    }

    def _detect_source_language(self, text: str) -> str:
        """A simple heuristic to detect the source language of the text."""
        total_chars = len(text)
        if total_chars == 0:
            return "en"
        
        # Simple ratio-based detection
        if len(re.findall(r'[\u4e00-\u9fff]', text)) / total_chars > 0.1:
            return "zh"
        if len(re.findall(r'[\u3040-\u309f\u30a0-\u30ff]', text)) / total_chars > 0.05:
            return "ja"
        if len(re.findall(r'[\uac00-\ud7af]', text)) / total_chars > 0.05:
            return "ko"
        return "en"

    async def translate_text(self, text: str, model:str, target_language: str, source_language: Optional[str] = None) -> str:
        """Translates text to the target language."""
        try:
            if not source_language:
                source_language = self._detect_source_language(text)
            
            if not self.should_translate(source_language, target_language):
                return text
            
            source_lang_name = self.LANGUAGE_MAP.get(source_language, source_language)
            target_lang_name = self.LANGUAGE_MAP.get(target_language, target_language)
            
            logger.info(f"Translating from {source_lang_name} to {target_lang_name} with model {model}")
            
            if len(text) > 4000: # Simple character count based chunking
                logger.info(f"Text is long ({len(text)} chars), using chunked translation.")
                return await self._translate_with_chunks(text, model, target_lang_name, source_lang_name)
            else:
                return await self._translate_single_text(text, model, target_lang_name, source_lang_name)
                
        except Exception as e:
            logger.error(f"Translation failed with model {model}: {str(e)}")
            return f"[Error during translation: {str(e)}]\n\n{text}"

    async def _translate_single_text(self, text: str, model: str, target_lang_name: str, source_lang_name: str) -> str:
        """Translates a single block of text."""
        system_prompt = f"You are a professional translator. Translate the following {source_lang_name} text to {target_lang_name}. Maintain the original formatting (including markdown and paragraph breaks). Do not add any extra explanations or comments, only return the translated text."
        user_prompt = f"Please translate the following text to {target_lang_name}:\n\n{text}"

        response = await litellm.acompletion(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=4000,
            temperature=0.1
        )
        return response.choices[0].message.content

    async def _translate_with_chunks(self, text: str, model: str, target_lang_name: str, source_lang_name: str) -> str:
        """Translates long text by chunking."""
        chunks = text.split('\n\n')
        logger.info(f"Split into {len(chunks)} paragraph chunks for translation.")
        
        translated_chunks = []
        for i, chunk in enumerate(chunks):
            if not chunk.strip():
                continue
            logger.info(f"Translating chunk {i+1}/{len(chunks)}...")
            try:
                translated_chunk = await self._translate_single_text(chunk, model, target_lang_name, source_lang_name)
                translated_chunks.append(translated_chunk)
            except Exception as e:
                logger.error(f"Failed to translate chunk {i+1}: {e}")
                translated_chunks.append(f"[Error translating this chunk]\n{chunk}")
        
        return "\n\n".join(translated_chunks)
    
    def should_translate(self, source_language: str, target_language: str) -> bool:
        """Determines if translation is necessary."""
        if not source_language or not target_language:
            return False
        
        source_lang = source_language.lower().strip()
        target_lang = target_language.lower().strip()
        
        if source_lang == target_lang:
            return False
        
        # Handle Chinese variants
        chinese_variants = ["zh", "zh-cn", "zh-hans"]
        if source_lang in chinese_variants and target_lang in chinese_variants:
            return False
        
        return True
