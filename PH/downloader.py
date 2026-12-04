import yt_dlp
import os
import re
import requests
from pathlib import Path


class PHDownloader:
    def __init__(self, download_path=None):
        if download_path is None:
            self.download_path = Path.home() / "PHVD"
        else:
            self.download_path = Path(download_path)
        self.download_path.mkdir(exist_ok=True)
        
    def get_video_info(self, url):
        """Obtém informações do vídeo"""
        try:
            ydl_opts = {
                'quiet': True,
                'no_warnings': True,
                'skip_download': True,
                'writesubtitles': False,
                'writeautomaticsub': False,
                'noplaylist': True,
                'extract_flat': True, # Obtém informações rápido sem baixar playlist
                'socket_timeout': 60, # Aumenta o timeout
                'retries': 5, # Adiciona tentativas de reconexão
                'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'referer': 'https://www.pornhub.com/',
                'hls_use_mpegts': True, # Melhora suporte a HLS
                'no_check_certificate': True, # Ignorar erros de certificado SSL (pode ser inseguro)
                'min_sleep_interval': 0.5, # Simula comportamento humano
                'max_sleep_interval': 2, 
                # 'proxy': 'http://ВАШ_IP_ПРОКСИ:ПОРТ/', # Раскомментировать для использования прокси
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                return {
                    'title': info.get('title', 'Unknown'),
                    'thumbnail': info.get('thumbnail', ''),
                    'duration': info.get('duration', 0),
                    'view_count': info.get('view_count', 0),
                    'uploader': info.get('uploader', 'Desconhecido'),
                    'url': url
                }
        except Exception as e:
            print(f"Erro ao obter informações do vídeo: {e}")
            raise
    
    def download_video(self, url, progress_callback=None):
        """Baixa o vídeo"""
        try:
            video_path = self.download_path / "videos"
            video_path.mkdir(exist_ok=True)
            
            ydl_opts = {
                'format': 'best',
                'outtmpl': str(video_path / '%(title)s.%(ext)s'),
                'progress_hooks': [progress_callback] if progress_callback else [],
                'quiet': False,
                'no_warnings': False,
                'extract_flat': False,
                'ignoreerrors': False,
                'socket_timeout': 90, # Timeout ainda maior
                'retries': 10, # Muitas tentativas de reconexão
                'fragment_retries': 10,
                'abort_on_unavailable_fragment': False,
                'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'referer': 'https://www.pornhub.com/',
                'hls_use_mpegts': True, # Melhora suporte a HLS
                'http_chunk_size': 10485760,  # Chunks de 10MB para download rápido
                'no_check_certificate': True, # Ignorar erros de certificado SSL (pode ser inseguro)
                'min_sleep_interval': 0.5, # Simula comportamento humano
                'max_sleep_interval': 2,
                # 'proxy': 'http://ВАШ_IP_ПРОКСИ:ПОРТ/', # Раскомментировать для использования прокси
            }
            
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if info:
                    filename = ydl.prepare_filename(info)
                    # Verifica se o arquivo realmente existe
                    if os.path.exists(filename):
                        return filename
                    else:
                        # Tenta encontrar o arquivo por outro caminho
                        for ext in ['mp4', 'webm', 'mkv', 'flv']:
                            potential_file = str(video_path / f"{info.get('title', 'video')}.{ext}")
                            if os.path.exists(potential_file):
                                return potential_file
                return None
        except yt_dlp.utils.DownloadError as e:
            print(f"Erro de download: {e}")
            raise
        except Exception as e:
            print(f"Erro ao baixar vídeo: {e}")
            import traceback
            traceback.print_exc()
            raise
    
    def download_thumbnail(self, thumbnail_url, video_title):
        """Baixa a miniatura do vídeo"""
        if not thumbnail_url:
            return None
            
        try:
            thumb_path = self.download_path / "thumbnails"
            thumb_path.mkdir(exist_ok=True)
            
            # Limpa o nome de caracteres inválidos
            from yt_dlp.utils import sanitize_filename
            safe_title = sanitize_filename(video_title, restricted=True)
            thumb_file = thumb_path / f"{safe_title}.jpg"
            
            response = requests.get(thumbnail_url, timeout=10)
            if response.status_code == 200:
                with open(thumb_file, 'wb') as f:
                    f.write(response.content)
                return str(thumb_file)
        except Exception as e:
            print(f"Erro ao baixar miniatura: {e}")
            return None