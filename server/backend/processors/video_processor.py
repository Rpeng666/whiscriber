import os
import yt_dlp
import logging
from pathlib import Path
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

class VideoProcessor:
    """视频处理器，使用yt-dlp下载和转换视频"""
    
    def __init__(self):
        self.ydl_opts = {
            'format': 'bestaudio/best',  # 优先下载最佳音频源
            'outtmpl': '%(title)s.%(ext)s',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                # 直接在提取阶段转换为单声道 16k（空间小且稳定）
                'preferredcodec': 'm4a',
                'preferredquality': '192'
            }],
            # 全局FFmpeg参数：单声道 + 16k 采样率 + faststart
            'postprocessor_args': ['-ac', '1', '-ar', '16000', '-movflags', '+faststart'],
            'prefer_ffmpeg': True,
            'quiet': True,
            'no_warnings': True,
            'noplaylist': True,  # 强制只下载单个视频，不下载播放列表
        }
    
    async def download_video_file(self, url: str, output_dir: Path, progress_callback=None) -> Dict[str, Any]:
        """
        下载视频文件 (MP4)
        
        Args:
            url: 视频链接
            output_dir: 输出目录
            progress_callback: 进度回调函数 (d: dict) -> None
            
        Returns:
            Dict containing: path, title, duration, thumbnail, width, height
        """
        try:
            output_dir.mkdir(exist_ok=True, parents=True)
            import uuid
            import asyncio
            unique_id = str(uuid.uuid4())[:8]
            output_template = str(output_dir / f"video_{unique_id}.%(ext)s")
            
            def _progress_hook(d):
                if progress_callback:
                    progress_callback(d)

            # Custom logger to redirect yt-dlp output to stderr or suppress it
            class YdlLogger:
                def debug(self, msg):
                    pass
                def warning(self, msg):
                    logger.warning(f"[yt-dlp] {msg}")
                def error(self, msg):
                    logger.error(f"[yt-dlp] {msg}")

            ydl_opts = {
                'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best',
                'outtmpl': output_template,
                'quiet': True,
                'no_warnings': True,
                'noplaylist': True,
                'noprogress': True, # Explicitly disable progress bar output to stdout
                'logger': YdlLogger(), # Redirect logs to avoid stdout pollution
                'progress_hooks': [_progress_hook],
                'writethumbnail': True, # Download thumbnail
            }
            
            logger.info(f"开始下载视频文件: {url}")
            
            info = None
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = await asyncio.to_thread(ydl.extract_info, url, False)
                await asyncio.to_thread(ydl.download, [url])
                
            # 查找生成的文件
            found_file = None
            # 优先找 mp4
            potential_mp4 = output_dir / f"video_{unique_id}.mp4"
            if potential_mp4.exists():
                found_file = str(potential_mp4)
            else:
                # 找其他后缀
                for file in output_dir.glob(f"video_{unique_id}.*"):
                    # Exclude thumbnail files
                    if file.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp']:
                        continue
                    found_file = str(file)
                    break
            
            if not found_file:
                raise Exception("Video file not found after download")

            # Find thumbnail
            thumbnail_path = None
            for ext in ['jpg', 'jpeg', 'png', 'webp']:
                thumb = output_dir / f"video_{unique_id}.{ext}"
                if thumb.exists():
                    thumbnail_path = str(thumb)
                    break
            
            # If no local thumbnail, use the URL from info
            thumbnail_url = info.get('thumbnail')
                
            return {
                "path": found_file,
                "title": info.get('title', 'unknown'),
                "duration": info.get('duration', 0),
                "thumbnail_path": thumbnail_path,
                "thumbnail_url": thumbnail_url,
                "width": info.get('width'),
                "height": info.get('height'),
                "uploader": info.get('uploader'),
            }
            
        except Exception as e:
            logger.error(f"Video download failed: {e}")
            raise

    async def download_and_convert(self, url: str, output_dir: Path) -> tuple[str, str]:
        """
        下载视频并转换为m4a格式
        
        Args:
            url: 视频链接
            output_dir: 输出目录
            
        Returns:
            转换后的音频文件路径
        """
        try:
            # 创建输出目录
            output_dir.mkdir(exist_ok=True)
            
            # 生成唯一的文件名
            import uuid
            unique_id = str(uuid.uuid4())[:8]
            output_template = str(output_dir / f"audio_{unique_id}.%(ext)s")
            
            # 更新yt-dlp选项
            ydl_opts = self.ydl_opts.copy()
            ydl_opts['outtmpl'] = output_template
            
            logger.info(f"开始下载视频: {url}")
            
            # 直接同步执行，不使用线程池
            # 在FastAPI中，IO密集型操作可以直接await
            import asyncio
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                # 获取视频信息（放到线程池避免阻塞事件循环）
                info = await asyncio.to_thread(ydl.extract_info, url, False)
                video_title = info.get('title', 'unknown')
                expected_duration = info.get('duration') or 0
                logger.info(f"视频标题: {video_title}")
                
                # 下载视频（放到线程池避免阻塞事件循环）
                await asyncio.to_thread(ydl.download, [url])
            
            # 查找生成的m4a文件
            audio_file = str(output_dir / f"audio_{unique_id}.m4a")
            
            if not os.path.exists(audio_file):
                # 如果m4a文件不存在，查找其他音频格式
                for ext in ['webm', 'mp4', 'mp3', 'wav']:
                    potential_file = str(output_dir / f"audio_{unique_id}.{ext}")
                    if os.path.exists(potential_file):
                        audio_file = potential_file
                        break
                else:
                    raise Exception("未找到下载的音频文件")
            
            # 校验时长，如果和源视频差异较大，尝试一次ffmpeg规范化重封装
            try:
                import subprocess, shlex
                probe_cmd = f"ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 {shlex.quote(audio_file)}"
                out = subprocess.check_output(probe_cmd, shell=True).decode().strip()
                actual_duration = float(out) if out else 0.0
            except Exception as _:
                actual_duration = 0.0
            
            if expected_duration and actual_duration and abs(actual_duration - expected_duration) / expected_duration > 0.1:
                logger.warning(
                    f"音频时长异常，期望{expected_duration}s，实际{actual_duration}s，尝试重封装修复…"
                )
                try:
                    fixed_path = str(output_dir / f"audio_{unique_id}_fixed.m4a")
                    fix_cmd = f"ffmpeg -y -i {shlex.quote(audio_file)} -vn -c:a aac -b:a 160k -movflags +faststart {shlex.quote(fixed_path)}"
                    subprocess.check_call(fix_cmd, shell=True)
                    # 用修复后的文件替换
                    audio_file = fixed_path
                    # 重新探测
                    out2 = subprocess.check_output(probe_cmd.replace(shlex.quote(audio_file.rsplit('.',1)[0]+'.m4a'), shlex.quote(audio_file)), shell=True).decode().strip()
                    actual_duration2 = float(out2) if out2 else 0.0
                    logger.info(f"重封装完成，新时长≈{actual_duration2:.2f}s")
                except Exception as e:
                    logger.error(f"重封装失败：{e}")
            
            logger.info(f"音频文件已保存: {audio_file}")
            return audio_file, video_title
            
        except Exception as e:
            logger.error(f"下载视频失败: {str(e)}")
            raise Exception(f"下载视频失败: {str(e)}")
    
    async def process_local_file(self, file_path: Path, output_dir: Path) -> tuple[str, str]:
        """
        Process a local audio/video file and convert it to the required audio format.
        """
        try:
            import uuid
            import subprocess
            import shlex

            unique_id = str(uuid.uuid4())[:8]
            output_filename = f"audio_{unique_id}.m4a"
            output_path = output_dir / output_filename
            
            logger.info(f"Processing local file: {file_path}")

            # Use ffmpeg to convert the file to the required format
            cmd = f"ffmpeg -i {shlex.quote(str(file_path))} -y -vn -c:a aac -ar 16000 -ac 1 -b:a 192k {shlex.quote(str(output_path))}"
            await asyncio.to_thread(subprocess.run, cmd, shell=True, check=True)

            logger.info(f"Processed audio file saved to: {output_path}")
            return str(output_path), file_path.name

        except Exception as e:
            logger.error(f"Failed to process local file: {e}")
            raise

    def get_video_info(self, url: str) -> dict:
        """
        获取视频信息
        
        Args:
            url: 视频链接
            
        Returns:
            视频信息字典
        """
        try:
            with yt_dlp.YoutubeDL({'quiet': True}) as ydl:
                info = ydl.extract_info(url, download=False)
                return {
                    'title': info.get('title', ''),
                    'duration': info.get('duration', 0),
                    'uploader': info.get('uploader', ''),
                    'upload_date': info.get('upload_date', ''),
                    'description': info.get('description', ''),
                    'view_count': info.get('view_count', 0),
                }
        except Exception as e:
            logger.error(f"获取视频信息失败: {str(e)}")
            raise Exception(f"获取视频信息失败: {str(e)}")
