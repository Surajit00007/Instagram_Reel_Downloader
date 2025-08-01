from flask import Flask, render_template, request, jsonify, send_file
import instaloader
import os
import tempfile
import shutil
from moviepy import VideoFileClip
import threading
import time
from urllib.parse import urlparse
import re
import subprocess
import json

app = Flask(__name__)

# Create directories for temporary files
TEMP_DIR = tempfile.mkdtemp()
DOWNLOAD_DIR = os.path.join(TEMP_DIR, 'downloads')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

class InstagramDownloader:
    def __init__(self):
        self.loader = instaloader.Instaloader(
            download_videos=True,
            download_video_thumbnails=False,
            download_geotags=False,
            download_comments=False,
            save_metadata=False,
            compress_json=False
        )
        
        # Quality presets
        self.quality_presets = {
            'high': {'width': None, 'height': None, 'bitrate': '2000k'},
            'medium': {'width': 720, 'height': 1280, 'bitrate': '1000k'},
            'low': {'width': 480, 'height': 854, 'bitrate': '500k'},
            'custom': {'width': None, 'height': None, 'bitrate': None}
        }
        
        # Compression presets
        self.compression_presets = {
            'none': {'crf': None, 'preset': None},
            'light': {'crf': 23, 'preset': 'medium'},
            'medium': {'crf': 28, 'preset': 'medium'},
            'heavy': {'crf': 35, 'preset': 'fast'}
        }
    
    def convert_video_format(self, input_path, output_path, output_format, quality='medium', compression='light', custom_width=None, custom_height=None):
        """Convert video to different format with quality and compression options"""
        try:
            video = VideoFileClip(input_path)
            
            # Get quality settings
            if quality == 'custom' and custom_width and custom_height:
                width, height = int(custom_width), int(custom_height)
                bitrate = self.quality_presets['medium']['bitrate']
            else:
                preset = self.quality_presets.get(quality, self.quality_presets['medium'])
                width, height = preset['width'], preset['height']
                bitrate = preset['bitrate']
            
            # Resize video if dimensions specified
            if width and height:
                video = video.resize((width, height))
            
            # Get compression settings
            comp_settings = self.compression_presets.get(compression, self.compression_presets['light'])
            
            # Prepare codec settings based on format
            codec_params = {}
            if output_format.lower() == 'mp4':
                codec_params = {
                    'codec': 'libx264',
                    'audio_codec': 'aac'
                }
            elif output_format.lower() == 'avi':
                codec_params = {
                    'codec': 'libx264',
                    'audio_codec': 'mp3'
                }
            elif output_format.lower() == 'mov':
                codec_params = {
                    'codec': 'libx264',
                    'audio_codec': 'aac'
                }
            
            # Add compression parameters
            ffmpeg_params = []
            if comp_settings['crf']:
                ffmpeg_params.extend(['-crf', str(comp_settings['crf'])])
            if comp_settings['preset']:
                ffmpeg_params.extend(['-preset', comp_settings['preset']])
            if bitrate and compression == 'none':
                ffmpeg_params.extend(['-b:v', bitrate])
            
            # Write video with specified parameters
            video.write_videofile(
                output_path,
                codec=codec_params.get('codec', 'libx264'),
                audio_codec=codec_params.get('audio_codec', 'aac'),
                ffmpeg_params=ffmpeg_params,
                verbose=False,
                logger=None
            )
            
            video.close()
            return True
        except Exception as e:
            print(f"Conversion error: {e}")
            return False
    
    def extract_audio_with_quality(self, input_path, output_path, audio_quality='medium'):
        """Extract audio from video with specified quality"""
        try:
            video_clip = VideoFileClip(input_path)
            audio_clip = video_clip.audio
            
            # Map audio quality to bitrate
            quality_map = {
                'high': '320k',
                'medium': '192k',
                'low': '128k'
            }
            
            bitrate = quality_map.get(audio_quality, '192k')
            
            # Extract audio with specified bitrate
            audio_clip.write_audiofile(
                output_path, 
                bitrate=bitrate,
                verbose=False, 
                logger=None
            )
            
            # Clean up
            audio_clip.close()
            video_clip.close()
            return True
        except Exception as e:
            print(f"Audio extraction error: {e}")
            return False
    
    def extract_shortcode(self, url):
        """Extract shortcode from Instagram URL"""
        patterns = [
            r'instagram\.com/reel/([A-Za-z0-9_-]+)',
            r'instagram\.com/p/([A-Za-z0-9_-]+)',
            r'instagram\.com/tv/([A-Za-z0-9_-]+)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None
    
    def download_reel(self, url, download_type='video', output_format='mp4', quality='medium', compression='light', custom_width=None, custom_height=None, audio_quality='medium'):
        """Download Instagram reel as video or audio"""
        try:
            shortcode = self.extract_shortcode(url)
            if not shortcode:
                return {'success': False, 'error': 'Invalid Instagram URL'}
            
            # Get post from shortcode
            post = instaloader.Post.from_shortcode(self.loader.context, shortcode)
            
            if not post.is_video:
                return {'success': False, 'error': 'This post is not a video/reel'}
            
            # Create unique filename
            timestamp = str(int(time.time()))
            
            if download_type == 'video':
                # Download video
                original_filename = f"original_{timestamp}.mp4"
                final_filename = f"reel_{timestamp}.{output_format.lower()}"
                original_path = os.path.join(DOWNLOAD_DIR, original_filename)
                final_path = os.path.join(DOWNLOAD_DIR, final_filename)
                
                # Download the post
                temp_target = os.path.join(DOWNLOAD_DIR, f"temp_{timestamp}")
                self.loader.download_post(post, target=temp_target)
                
                # Find the downloaded video file
                for file in os.listdir(temp_target):
                    if file.endswith('.mp4'):
                        shutil.move(os.path.join(temp_target, file), original_path)
                        break
                
                # Clean up temp directory
                shutil.rmtree(temp_target, ignore_errors=True)
                
                if os.path.exists(original_path):
                    # Convert video with quality and format options
                    if output_format.lower() == 'mp4' and quality == 'high' and compression == 'none':
                        # No conversion needed for high quality MP4
                        shutil.move(original_path, final_path)
                    else:
                        # Convert video
                        success = self.convert_video_format(
                            original_path, final_path, output_format, 
                            quality, compression, custom_width, custom_height
                        )
                        if success:
                            os.remove(original_path)  # Remove original after conversion
                        else:
                            # If conversion fails, use original
                            shutil.move(original_path, final_path)
                    
                    return {
                        'success': True, 
                        'file_path': final_path,
                        'filename': final_filename,
                        'type': 'video',
                        'format': output_format,
                        'quality': quality,
                        'compression': compression
                    }
            
            elif download_type == 'audio':
                # Download video first, then extract audio
                video_filename = f"temp_video_{timestamp}.mp4"
                audio_filename = f"audio_{timestamp}.mp3"
                video_path = os.path.join(DOWNLOAD_DIR, video_filename)
                audio_path = os.path.join(DOWNLOAD_DIR, audio_filename)
                
                # Download the post
                temp_target = os.path.join(DOWNLOAD_DIR, f"temp_{timestamp}")
                self.loader.download_post(post, target=temp_target)
                
                # Find the downloaded video file
                for file in os.listdir(temp_target):
                    if file.endswith('.mp4'):
                        shutil.move(os.path.join(temp_target, file), video_path)
                        break
                
                # Clean up temp directory
                shutil.rmtree(temp_target, ignore_errors=True)
                
                if os.path.exists(video_path):
                    # Extract audio using the new method with quality control
                    success = self.extract_audio_with_quality(video_path, audio_path, audio_quality)
                    
                    if success:
                        os.remove(video_path)  # Remove temporary video file
                        
                        return {
                            'success': True,
                            'file_path': audio_path,
                            'filename': audio_filename,
                            'type': 'audio',
                            'audio_quality': audio_quality
                        }
                    else:
                        # Fallback to basic extraction if quality extraction fails
                        video_clip = VideoFileClip(video_path)
                        audio_clip = video_clip.audio
                        audio_clip.write_audiofile(audio_path, verbose=False, logger=None)
                        
                        # Clean up
                        audio_clip.close()
                        video_clip.close()
                        os.remove(video_path)  # Remove temporary video file
                        
                        return {
                            'success': True,
                            'file_path': audio_path,
                            'filename': audio_filename,
                            'type': 'audio',
                            'audio_quality': 'default'
                        }
            
            return {'success': False, 'error': 'Download failed'}
            
        except Exception as e:
            return {'success': False, 'error': str(e)}

downloader = InstagramDownloader()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/download', methods=['POST'])
def download():
    data = request.get_json()
    url = data.get('url', '').strip()
    download_type = data.get('type', 'video')
    output_format = data.get('format', 'mp4')
    quality = data.get('quality', 'medium')
    compression = data.get('compression', 'light')
    custom_width = data.get('custom_width')
    custom_height = data.get('custom_height')
    audio_quality = data.get('audio_quality', 'medium')
    
    if not url:
        return jsonify({'success': False, 'error': 'URL is required'})
    
    if 'instagram.com' not in url:
        return jsonify({'success': False, 'error': 'Please provide a valid Instagram URL'})
    
    result = downloader.download_reel(
        url, download_type, output_format, quality, 
        compression, custom_width, custom_height, audio_quality
    )
    return jsonify(result)

@app.route('/download_file/<filename>')
def download_file(filename):
    file_path = os.path.join(DOWNLOAD_DIR, filename)
    if os.path.exists(file_path):
        return send_file(file_path, as_attachment=True)
    return "File not found", 404

@app.route('/cleanup')
def cleanup():
    """Clean up old files"""
    try:
        for filename in os.listdir(DOWNLOAD_DIR):
            file_path = os.path.join(DOWNLOAD_DIR, filename)
            if os.path.getctime(file_path) < time.time() - 3600:  # Remove files older than 1 hour
                os.remove(file_path)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)