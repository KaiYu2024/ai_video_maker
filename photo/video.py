import time
import subprocess
from django.conf import settings
import logging
from PIL import Image
import os
import uuid
import numpy as np

# 從 image.py 匯入 apply_style_to_image 函式
from .image import apply_style_to_image

logger = logging.getLogger(__name__)

def clip_video(input_path: str, output_path: str, duration: int = 4):
    """
    使用 FFmpeg 將影片剪輯到指定的長度。
    """
    ffmpeg_cmd = [
        'ffmpeg',
        '-i', input_path,
        '-t', str(duration), # 剪輯到指定的秒數
        '-c', 'copy',        # 直接複製編碼，速度極快
        '-y',                # 覆蓋已存在的檔案
        output_path
    ]
    logger.info(f"正在執行 FFmpeg 剪輯指令: {' '.join(ffmpeg_cmd)}")
    try:
        subprocess.run(ffmpeg_cmd, 
                    check=True, 
                    capture_output=True,
                    stdout=subprocess.DEVNULL, # 不要顯示正常輸出
                    stderr=subprocess.PIPE, # 捕捉錯誤輸出
                )
        logger.info(f"影片成功剪輯至: {output_path}")
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"FFmpeg 剪輯失敗: {e.stderr.decode('utf-8', errors='ignore')}")
        return False

def generate_video(media_paths, music_path, video_temp_dir, transition, ratio, style):
    """
    [高效能版] 使用 FFmpeg 進行影片合成。
    引入預處理流程，先將所有媒體轉換為標準化暫存檔，再進行合成，以避免資源耗盡導致當機。
    """
    image_duration = 4.0
    transition_duration = 1.0

    # 根據 ratio 設定目標尺寸
    try:
        w_ratio, h_ratio = map(int, ratio.split(':'))
        # 以 1080p 為基準解析度
        if w_ratio > h_ratio: # 橫向影片
            w, h = 1920, 1080
        elif h_ratio > w_ratio: # 直向影片
            w, h = 1080, 1920
        else: # 方形影片
            w, h = 1080, 1080
    except (ValueError, IndexError):
        logger.warning(f"無效的 ratio '{ratio}'，將使用預設值 16:9")
        w, h = 1920, 1080
        
    target_size = f"{w}x{h}"
    logger.info(f"目標影片尺寸根據 ratio '{ratio}' 設定為: {target_size}")


    # 1. 確定最終影片的目標尺寸 (以第一個媒體為基準)
    first_media = media_paths[0]
    try:
        if first_media.lower().endswith(('.png', '.jpg', '.jpeg')):
            with Image.open(first_media) as img:
                w, h = img.size
        else:
            # 使用 ffprobe 獲取影片尺寸，比 MoviePy 更輕量
            cmd = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=s=x:p=0', first_media]
            result = subprocess.run(
                cmd, 
                capture_output=True, 
                text=True, 
                check=True
            )
            w, h = map(int, result.stdout.strip().split('x'))
    except Exception as e:
        logger.error(f"無法獲取第一個媒體的尺寸: {e}")
        # 提供一個預設值以避免崩潰
        w, h = 1920, 1080

    # 確保目標尺寸 w 和 h 永遠為偶數
    w = int(w / 2) * 2
    h = int(h / 2) * 2

    target_size = f"{w}x{h}"
    logger.info(f"目標影片尺寸設定為: {target_size}")

    # 2. [核心優化] 預處理所有媒體，生成標準化的暫存影片檔
    processed_clips_paths = []
    media_durations = []

    try:
        for i, media_path in enumerate(media_paths):
            temp_clip_path = os.path.join(video_temp_dir, f"preprocessed_{i}.mp4")
            preprocess_cmd = ['ffmpeg', '-y']

            #順序: 1. setsar (標準化像素), 2. scale (縮放), 3. pad (填充)
            vf_chain = f"setsar=1,scale={w}:{h}:force_original_aspect_ratio=decrease,pad=w={w}:h={h}:x='(ow-iw)/2':y='(oh-ih)/2':color=black,format=yuv420p"

            if media_path.lower().endswith(('.png', '.jpg', '.jpeg')):
                # --- 處理圖片 ---
                with Image.open(media_path) as img:
                    if style != 'none':
                        styled_img = apply_style_to_image([img], style)[0]
                    else:
                        styled_img = img.copy()
                    
                    temp_img_path = os.path.join(video_temp_dir, f"temp_img_{i}.jpg")
                    styled_img.save(temp_img_path, quality=90)
                    img.close()
                    if styled_img is not img: styled_img.close()
                
                # 將處理後的圖片轉換為標準影片
                preprocess_cmd.extend([
                    '-loop', '1',
                    '-i', temp_img_path,
                    '-c:v', 'libx264',
                    '-t', str(image_duration),
                    '-pix_fmt', 'yuv420p',
                    '-vf', vf_chain, # 使用新的濾鏡鏈
                    '-r', '24',
                    #'-an',    # 移除影片原音軌，避免與背景音樂衝突或產生不可預期的行為
                    temp_clip_path
                ])
                media_durations.append(image_duration)

            else: # --- 處理影片 ---
                preprocess_cmd.extend([
                    '-i', media_path,
                    '-t', str(image_duration), # 將影片剪輯為 4 秒
                    '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p',
                    '-vf', vf_chain, # 使用新的濾鏡鏈
                    '-r', '24',
                    temp_clip_path
                ])

                # 讀取原始影片長度，轉場計算僅需裁剪後的真實秒數
                trimmed_duration = image_duration
                probe_cmd = [
                    'ffprobe',
                    '-v', 'error',
                    '-show_entries', 'format=duration',
                    '-of', 'default=noprint_wrappers=1:nokey=1',
                    media_path
                ]
                try:
                    probe_result = subprocess.run(
                        probe_cmd,
                        capture_output=True,
                        text=True,
                        check=True
                    )
                    original_duration = float(probe_result.stdout.strip())
                    if original_duration > 0:
                        trimmed_duration = min(image_duration, original_duration)
                except FileNotFoundError:
                    # 若 ffprobe 不存在，直接退回預設裁剪秒數避免程式終止
                    logger.warning("系統找不到 ffprobe 指令，將改用預設裁剪秒數")
                except (subprocess.CalledProcessError, ValueError) as probe_error:
                    # 使用 ffprobe 失敗時，改以預期裁剪秒數繼續流程
                    logger.warning(
                        "無法以 ffprobe 取得影片時長，改用預設裁剪秒數: %s",
                        probe_error
                    )

                media_durations.append(trimmed_duration)
            
            subprocess.run(
                preprocess_cmd, 
                check=True,
                stdout=subprocess.DEVNULL, # 不要顯示正常輸出
                stderr=subprocess.PIPE # 捕捉錯誤輸出
            )
            processed_clips_paths.append(temp_clip_path)

        # 3. 生成最終的合成指令 (現在變得非常簡單)
        ffmpeg_cmd = ['ffmpeg', '-y']
        for path in processed_clips_paths:
            ffmpeg_cmd.extend(['-i', path])
        if music_path:
            ffmpeg_cmd.extend(['-i', music_path])

        # 構建轉場 filtergraph
        filter_complex = []
        last_stream = "[0:v]"
        cumulative_duration = media_durations[0]

        if len(processed_clips_paths) > 1:
            # ffmpeg_transition = "fade"
            ffmpeg_transition = {
                'fade': 'fade',
                'slide': 'slideleft',
                'wipe': 'wipeleft',
                'diagbl': 'diagbl',
                'circle': 'circleopen'
            }
            for i in range(1, len(processed_clips_paths)):
                offset = cumulative_duration - transition_duration
                if offset < 0: offset = 0
                
                input_stream = f"[{i}:v]"
                output_stream = f"[chain{i}]"
                
                filter_complex.append(
                    f"{last_stream}{input_stream}xfade=transition={ffmpeg_transition.get(transition)}:duration={transition_duration}:offset={offset}{output_stream}"
                )
                last_stream = output_stream
                cumulative_duration += media_durations[i] - transition_duration
        else:
            cumulative_duration = media_durations[0]

        final_video_stream = "[final_v]"
        filter_complex.append(f"{last_stream}format=yuv420p{final_video_stream}")

        filter_complex = ";".join(filter_complex)
        ffmpeg_cmd.extend(['-filter_complex', filter_complex])
        ffmpeg_cmd.extend(['-map', final_video_stream])

        # 音訊映射
        if music_path:
            ffmpeg_cmd.extend(['-map', f"{len(processed_clips_paths)}:a"])
            ffmpeg_cmd.extend(['-shortest'])
        else:
            ffmpeg_cmd.extend(['-t', str(cumulative_duration)])

        # 4. 輸出設定 (使用軟體編碼 + 執行緒限制)
        output_dir_absolute = os.path.join(settings.MEDIA_ROOT, 'videos')
        os.makedirs(output_dir_absolute, exist_ok=True)

        timestamp = int(time.time())
        output_filename = f"final_video_{timestamp}.mp4"
        output_path = os.path.join(settings.MEDIA_ROOT, 'videos', output_filename)

        ffmpeg_cmd.extend([
            '-c:v', 'libx264',
            '-preset', 'fast',
            '-crf', '23',
            '-threads', '2', # **[核心優化]** 限制 CPU 使用核心數，避免卡死
            '-c:a', 'aac',
            '-movflags', '+faststart',
            output_path
        ])

        # 5. 執行最終合成指令
        print("============正在使用 FFmpeg 進行最終合成=============")
        logger.info("FFmpeg Command: " + " ".join(ffmpeg_cmd))

        try:
            # 以文字模式擷取輸出內容，避免錯誤時失去 FFmpeg 的診斷資訊
            subprocess.run(
                ffmpeg_cmd,
                check=True,
                timeout=300,
                stdout=subprocess.DEVNULL, # 不要顯示正常輸出
                stderr=subprocess.PIPE, # 捕捉錯誤輸出
                text=True
            )
        except subprocess.CalledProcessError as e:
            # --- 捕捉到錯誤時，詳細記錄 FFMpeg 的輸出 ---
            print("!!!!!! FFmpeg 最終合成失敗 !!!!!!")
            print(f"FFmpeg Return Code: {e.returncode}")
            print(f"FFmpeg Stderr:\n{e.stderr}")
            logger.error(f"FFmpeg 最終合成失敗: {e.stderr}")
            raise e # 繼續向上拋出錯誤
            
        print('============影片生成完成!============')
        return output_filename
    
    except Exception as e:
        logger.exception("生成影片時發生錯誤")
        # 向上拋出，讓 views.py 捕捉並回傳錯誤訊息
        raise e

