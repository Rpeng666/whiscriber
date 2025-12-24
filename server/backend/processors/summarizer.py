import logging
import re
import litellm

logger = logging.getLogger(__name__)

class Summarizer:
    """Uses LiteLLM to generate summaries with a dynamically chosen model."""
    
    LANGUAGE_MAP = {
        "en": "English", "zh": "中文（简体）", "es": "Español", "fr": "Français", 
        "de": "Deutsch", "it": "Italiano", "pt": "Português", "ru": "Русский",
        "ja": "日本語", "ko": "한국어", "ar": "العربية"
    }

    async def summarize(self, transcript: str, model: str, target_language: str = "zh") -> str:
        """Generates a summary for the video transcript."""
        try:
            # Use character count for a rough estimate of whether to chunk.
            # This avoids dependency on a specific tokenizer.
            if len(transcript) <= 4000:
                return await self._summarize_single_text(transcript, model, target_language)
            else:
                logger.info(f"Transcript is long ({len(transcript)} chars), using chunked summarization.")
                return await self._summarize_with_chunks(transcript, model, target_language)
        except Exception as e:
            logger.error(f"Failed to generate summary with model {model}: {str(e)}")
            # Return a simple error message instead of a complex fallback
            return f"Error: Could not generate summary. Details: {str(e)}"

    async def _summarize_single_text(self, transcript: str, model: str, target_language: str) -> str:
        """Summarizes a single piece of text."""
        language_name = self.LANGUAGE_MAP.get(target_language, "中文（简体）")
        
        system_prompt = f"You are a professional content analyst. Please generate a comprehensive, well-structured summary in {language_name} for the following text. Use Markdown format with double line breaks between paragraphs."
        user_prompt = f"Based on the following content, write a comprehensive, well-structured summary in {language_name}:\n\n{transcript}"

        logger.info(f"Generating summary in {language_name} with model {model}...")
        
        response = await litellm.acompletion(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=3500,
            temperature=0.3
        )
        
        return response.choices[0].message.content

    async def _summarize_with_chunks(self, transcript: str, model: str, target_language: str) -> str:
        """Summarizes long text by chunking."""
        language_name = self.LANGUAGE_MAP.get(target_language, "中文（简体）")
        chunks = self._smart_chunk_text(transcript)
        logger.info(f"Split into {len(chunks)} chunks for summarization.")
        
        chunk_summaries = []
        for i, chunk in enumerate(chunks):
            logger.info(f"Summarizing chunk {i+1}/{len(chunks)} with model {model}...")
            prompt = f"This is chunk {i+1} of {len(chunks)}. Please summarize the key points of this text chunk in {language_name}, focusing on its main arguments and conclusions. Output only the summary content.\n\nText chunk:\n{chunk}"
            
            try:
                response = await litellm.acompletion(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=1000,
                    temperature=0.2
                )
                chunk_summaries.append(response.choices[0].message.content)
            except Exception as e:
                logger.error(f"Failed to summarize chunk {i+1}: {e}")
                chunk_summaries.append(f"[Error summarizing chunk {i+1}]")
        
        combined_summary_text = "\n\n---\n\n".join(chunk_summaries)
        logger.info("Integrating final summary...")
        return await self._integrate_chunk_summaries(combined_summary_text, model, target_language)

    def _smart_chunk_text(self, text: str, max_chars_per_chunk: int = 3500) -> list:
        """Splits text by paragraphs and sentences to respect logical units."""
        chunks = []
        current_chunk = ""
        paragraphs = text.split('\n\n')

        for paragraph in paragraphs:
            if len(current_chunk) + len(paragraph) + 2 > max_chars_per_chunk:
                if current_chunk:
                    chunks.append(current_chunk)
                current_chunk = paragraph
            else:
                current_chunk += "\n\n" + paragraph if current_chunk else paragraph
        
        if current_chunk:
            chunks.append(current_chunk)
        
        return chunks

    async def _integrate_chunk_summaries(self, combined_summaries: str, model: str, target_language: str) -> str:
        """Integrates chunk summaries into a final, coherent summary."""
        language_name = self.LANGUAGE_MAP.get(target_language, "中文（简体）")
        
        prompt = f"You are a content integration expert. Please integrate the following segmented summaries into a single, complete, and coherent summary in {language_name}. Remove redundancies, organize the content logically, and ensure a smooth flow. Output in Markdown format.\n\nSegmented Summaries:\n{combined_summaries}"

        try:
            response = await litellm.acompletion(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=3500,
                temperature=0.3
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Failed to integrate summaries: {e}")
            return f"Error: Could not integrate summaries. Raw chunk summaries below:\n\n{combined_summaries}"

