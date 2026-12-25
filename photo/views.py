from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_POST
from django.core.files.storage import default_storage
from django.conf import settings 
from django.contrib.staticfiles.finders import find

import requests
import os
from io import BytesIO
from PIL import Image 
import json
import base64
import uuid # 用於生成獨特檔案名稱
import shutil
import numpy as np
import logging # 引入日誌模組


from .video import generate_video,clip_video
from .image import apply_style_to_image,smart_crop_image
from .llm import generate_ai_prompt, generate_ai_scene
from projects.llm import call_sora_video,call_gemini_video

# 獲取日誌記錄器
logger = logging.getLogger(__name__)

# 照片生成提示詞
@require_POST
def photo_generate_prompt_api(request, pk):
    """
    處理前端圖片與提示詞的AI場景生成請求。
    """
    try:
        data = json.loads(request.body.decode('utf-8'))
        prompt_type = data.get('prompt_type','element')
        if prompt_type == 'element':
            prompt = f"""
            你是一位頂尖提示詞工程師與 AI 影像專家，請根據這張照片以及使用者想添加元素: {data.get('prompt')}，
            絕對保留、100% 保持原樣、僅做加法，該如何下指令，讓照片更符合需求，達到無縫融合、光影/畫風/解析度/透視感完美契合。
            只要回傳給我json格式的答案即可，欄位有English prompt、Chinese prompt。
            (附上待編輯照片)
            """
        else:
            prompt = f"""
            你是一位頂尖的提示詞工程師 (Prompt Engineer) 與 AI 影片/動態影像專家。
            你的任務是根據使用者上傳的 [圖片] 和指定的 [動態主題]: {data.get('prompt')}，
            生成一組用於指導 AI 進行「動態影像生成 (Cinemagraph)」的優化指令 (Prompt)。
            只要回傳給我json格式的答案即可，欄位有English prompt、Chinese prompt。
            (附上待編輯照片)
            """
        image_base64 = data.get('image', '').split(',')[1] 

        if not prompt or not image_base64:
            return JsonResponse({"success": False, "error": "提示詞或圖片資料缺失。"}, status=400)

        # 解碼 base64 圖片資料
        image_bytes = base64.b64decode(image_base64)
        
        # 呼叫 AI 模型生成提示詞
        ai_data = generate_ai_prompt(prompt, image_bytes)
        print(f"AI 生成的提示詞資料: {ai_data}")
        print(f"AI 生成的提示詞資料類型: {type(ai_data)}")
        # 檢查是否成功生成
        if ai_data is None or (not isinstance(ai_data, dict) and not isinstance(ai_data, list)):
            return JsonResponse({'success': False, 'error': 'AI 生成提示詞失敗或回傳格式不符。'}, status=500)
        
        if isinstance(ai_data, list) and len(ai_data) > 0:
            ai_data = ai_data[0]  # 取第一個元素作為結果

        english_prompt = ai_data.get('English prompt')
        chinese_prompt = ai_data.get('Chinese prompt')

        return JsonResponse({"success": True, "english_prompt": english_prompt, "chinese_prompt": chinese_prompt})
        
    except json.JSONDecodeError:
        return JsonResponse({"success": False, "error": "無效的 JSON 資料。"}, status=400)
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)

# 照片加入元素
@require_POST
def photo_generate_scene_api(request, pk):
    """
    處理前端圖片與提示詞的AI場景生成請求。
    """
    try:
        data = json.loads(request.body.decode('utf-8'))
        isAdvence = data.get('isAdvence',False)
        if isAdvence:
            prompt = data.get('prompt','')
        else:    
            prompt = f"""
            你是一位頂尖AI 影像專家，請根據這張照片以及使用者想添加元素: {data.get('prompt')}，
            絕對保留、100% 保持原樣、僅做加法，該如何下指令，讓照片更符合需求，達到無縫融合、光影/畫風/解析度/透視感完美契合。
            (附上待編輯照片)
            """
        print("使用的提示詞:",prompt)
        image_base64 = data.get('image', '').split(',')[1] 

        if not prompt or not image_base64:
            return JsonResponse({"success": False, "error": "提示詞或圖片資料缺失。"}, status=400)

        # 解碼 base64 圖片資料
        image_bytes = base64.b64decode(image_base64)
        # # 呼叫 AI 模型生成場景
        image_filename = generate_ai_scene(prompt, image_bytes)
        
        # 檢查是否成功生成
        if image_filename is None:
            return JsonResponse({'success': False, 'error': 'AI 生成失敗或沒有返回圖片，試試看「問AI」，也許是提示詞資訊不夠。'}, status=500)

        # 回傳生成的場景圖片
        image_url = os.path.join(settings.MEDIA_URL,'images','scenes',image_filename).replace("\\", "/")
        print(f"圖片儲存路徑:{image_url}")
        return JsonResponse({"success": True, "imageUrl": image_url})

    except json.JSONDecodeError:
        return JsonResponse({"success": False, "error": "無效的 JSON 資料。"}, status=400)
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)

# 照片生成動圖 - Sora
@require_POST
def photo_generate_video_api_sora(request, pk):
    data = json.loads(request.body.decode('utf-8'))
    image_data_url = data.get('image') # 與前端 photo.html 的 'image' key 對應
    
    # 檢查收到的資料是否有效，並安全地取出 Base64 編碼部分
    if not image_data_url or ',' not in image_data_url:
        return JsonResponse({"success": False, "error": "無效的圖片資料格式。"}, status=400)
    
    image_base64 = image_data_url.split(',', 1)[1]
    
    if not image_base64:
        return JsonResponse({"success": False, "error": "圖片資料為空。"}, status=400)
    
    # 解碼 base64 圖片資料
    image_bytes = base64.b64decode(image_base64)

    isAdvence = data.get('isAdvence',False)
    if isAdvence:
        prompt = data.get('prompt','')
    else:
        prompt = f"""
                    你是一位頂尖的AI影片/動態影像專家，任務：生成高品質4秒Cinemagraph。
                    嚴禁鏡頭移動，保持背景絕對靜止，僅允許加入以下元素:{data.get('element')}，
                    進行流暢且物理真實的動畫，確保無縫循環。
                    只要回傳給我json格式的答案即可，欄位有English prompt、Chinese prompt。
                    (附上待編輯照片)
                """
    seconds = 4
    resolution = get_closest_resolution(image_bytes).get('closest_resolution', '720x1280')

    try:
        download_link = call_sora_video(
            prompt=prompt,
            seconds=seconds,
            resolution=resolution,
            image_file=None,
            image_base64=image_base64,
        )
        if download_link:
            return JsonResponse({"success": True, "videoUrl": download_link})
        else:
            return JsonResponse({"success": False, "error": "動圖生成失敗。"}, status=500)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

# 根據圖片尺寸找出最接近的影片解析度    
def get_closest_resolution(image_bytes:bytes):
    # 將 image_data 轉換為 BytesIO 物件
    image_stream = BytesIO(image_bytes)
    # Pillow 讀取圖片
    pil_img = Image.open(image_stream)
    # 圖片尺寸
    width, height = pil_img.size
    aspect_ratio = width / height

    # 找最接近的解析度
    best_match = None
    min_diff = float("inf")

    allowed_resolutions = {
        "480x480": (480, 480),
        "480x854": (480, 854),
        "854x480": (854, 480),
        "720x720": (720, 720),
        "720x1280": (720, 1280),
        "1280x720": (1280, 720),
        "1080x1080": (1080, 1080),
        "1080x1920": (1080, 1920),
        "1920x1080": (1920, 1080),
    }
    
    for name, (w, h) in allowed_resolutions.items():
        allowed_ratio = w / h
        diff = abs(aspect_ratio - allowed_ratio)
        if diff < min_diff:
            min_diff = diff
            best_match = (name, (w, h), allowed_ratio)

    return {
        "image_size": (width, height),  # 原圖尺寸:(1000,1600)
        "image_ratio": round(aspect_ratio, 3), # 原圖比例: 0.625
        "closest_resolution": best_match[0],   # 最接近的解析度名稱: '720x1280'
        "resolution_size": best_match[1],      # 最接近的解析度尺寸: (720,1280)
        "resolution_ratio": round(best_match[2], 3) # 最接近的解析度比例: 0.562
    }

# 照片生成動圖 - Gemini
@require_POST
def photo_generate_video_api_gemini(request, pk):
    """
    Accepts:
      - multipart form upload: field name 'image' (file)
      - or POST field 'imageBase64' (base64 png/jpg data without data: prefix)
      - plus 'prompt' form field

    Returns JSON: {"downloadLink": "<gcs://.../video.mp4>"}
    """
    data = json.loads(request.body.decode('utf-8'))

    isAdvence = data.get('isAdvence',False)
    if isAdvence:
        prompt = data.get('prompt','')
    else:
        prompt = f"""
                    你是一位頂尖的AI影片/動態影像專家，任務：生成高品質4秒Cinemagraph。
                    嚴禁鏡頭移動，保持背景絕對靜止，僅允許加入以下元素:{data.get('element')}，
                    進行流暢且物理真實的動畫，確保無縫循環。
                    只要回傳給我json格式的答案即可，欄位有English prompt、Chinese prompt。
                    (附上待編輯照片)
                """

    image_data_url = data.get('image') # 與前端 photo.html 的 'image' key 對應
    
    # 檢查收到的資料是否有效，並安全地取出 Base64 編碼部分
    if not image_data_url or ',' not in image_data_url:
        return JsonResponse({"success": False, "error": "無效的圖片資料格式。"}, status=400)
    
    image_base64 = image_data_url.split(',', 1)[1]
    
    if not image_base64:
        return JsonResponse({"success": False, "error": "圖片資料為空。"}, status=400)
    
    try:
        download_link = call_gemini_video(prompt, image_file=None, image_base64=image_base64)
        
        if not download_link:
            print("Gemini 動圖生成失敗，未收到回傳連結。")
            return JsonResponse({"success": False, "error": "動圖生成失敗。"}, status=500)
        
        
        print('Gemini 影片下載連結:', download_link)
        return JsonResponse({"success": True, "videoUrl": download_link})
    
    except Exception as e:
        print("❌ Error in project_generate_video_api_gemini:", str(e))
        return JsonResponse({"error": str(e)}, status=500)

# 為了確保影片剪輯順序與前端使用者拖曳的順序一致，
# 我們需要根據前端傳來的檔名 (vlogitem_0.jpg, vlogitem_1.mp4...) 進行排序。
def get_file_index(uploaded_file):
    """從檔名 (例如 'vlogitem_0.jpg') 中提取索引值以便排序。"""
    try:
        # 分離檔名與副檔名，例如 'vlogitem_0.jpg' -> 'vlogitem_0'
        filename_without_ext = os.path.splitext(uploaded_file.name)[0]
        # 從 'vlogitem_0' 中取得最後一個 '_' 後的數字 '0'
        index_str = filename_without_ext.split('_')[-1]
        return int(index_str)
    except (ValueError, IndexError):
        # 如果解析檔名失敗，返回一個極大的數字，使其排在列表最後，避免程式中斷
        return float('inf')
        
# 最後影片生成   
@require_POST
def generate_video_api(request, pk):
    session_id = str(uuid.uuid4())
    # 這是相對於 MEDIA_ROOT 的路徑，用於 storage.save
    temp_dir_relative = os.path.join('temp', session_id)
    # 這是完整的伺服器檔案系統路徑，用於 os.makedirs
    temp_dir_absolute = os.path.join(settings.MEDIA_ROOT, temp_dir_relative)
    os.makedirs(temp_dir_absolute, exist_ok=True)
    
        
    media_paths = [] # 用於儲存 Pillow 圖片物件或影片檔案路徑
    music_path = None
    try:
        uploaded_files = request.FILES.getlist('new_media')
        if not uploaded_files:
            raise ValueError("錯誤：沒有提供任何媒體檔案來生成影片。")

        # 根據從檔名中解析出的索引來排序檔案列表
        uploaded_files.sort(key=get_file_index)
        
        for uploaded_file in uploaded_files:
            file_path = default_storage.save(os.path.join(temp_dir_relative, uploaded_file.name), uploaded_file)
            full_path = os.path.join(settings.MEDIA_ROOT, file_path)
            media_paths.append(full_path)

        if not media_paths:
            raise ValueError("錯誤：提供的檔案中沒有有效的圖片或影片。")
        
        # 獲取其他參數
        transition = request.POST.get('transition','fade')
        style = request.POST.get('filter','none')
        music_file = request.FILES.get('music')
        music_url = request.POST.get('music_url')
        ratio = request.POST.get('ratio')
        
        print('============正在取得背景音樂============')

        if music_file:
            temp_music_dir = os.path.join(settings.MEDIA_ROOT, 'musics', 'temp')
            os.makedirs(temp_music_dir, exist_ok=True)
            unique_filename = str(uuid.uuid4()) + os.path.splitext(music_file.name)[1]
            music_path = os.path.join(temp_music_dir, unique_filename)
            with open(music_path, 'wb+') as destination:
                for chunk in music_file.chunks():
                    destination.write(chunk)
        
        elif music_url:
            if music_url.startswith(settings.STATIC_URL):
                relative_path = music_url.replace(settings.STATIC_URL, '', 1)
                music_path = find(relative_path)
                if not music_path or not os.path.exists(music_path):
                    logger.error(f"找不到指定的本地音樂檔案: {music_url}")
                    return JsonResponse({"success": False, "error": f"找不到指定的音樂檔案: {music_url}"}, status=400)
            elif music_url.startswith(('http://', 'https://')):
                response = requests.get(music_url, stream=True)
                if response.status_code == 200:
                    temp_music_dir = os.path.join(settings.MEDIA_ROOT, 'musics', 'temp')
                    os.makedirs(temp_music_dir, exist_ok=True)
                    file_ext = os.path.splitext(music_url.split('/')[-1])[1] or '.mp3'
                    unique_filename = str(uuid.uuid4()) + file_ext
                    music_path = os.path.join(temp_music_dir, unique_filename)
                    with open(music_path, 'wb') as f:
                        shutil.copyfileobj(response.raw, f)
                else:
                    return JsonResponse({"success": False, "error": "無法下載指定的音樂 URL。"}, status=400)
            else:
                logger.error(f"不支援的音樂 URL 格式: {music_url}")
                return JsonResponse({"success": False, "error": f"不支援的音樂路徑格式: {music_url}"}, status=400)
        
        print('============呼叫生成影片函式============')
        # 傳遞混合的 media_list 和 style 參數
        video_filename = generate_video(media_paths, music_path, temp_dir_absolute, transition, ratio, style)
        video_url = os.path.join(settings.MEDIA_URL, 'videos', video_filename).replace("\\", "/")
        print(f'============影片生成完成!影片url:{video_url}============')
        
        return JsonResponse({"success": True, "videoUrl": video_url})
        
    except Exception as e:
        logger.exception("generate_video_api 發生未預期錯誤")
        return JsonResponse({"success": False, "error": f"伺服器內部錯誤: {str(e)}"}, status=500)
    finally:
        logger.info("正在清理暫存檔案...")
        if music_path and 'temp' in music_path and os.path.exists(music_path):
            os.remove(music_path)
        
        if os.path.exists(temp_dir_absolute):
            shutil.rmtree(temp_dir_absolute)
        logger.info("暫存檔案清理完畢。")
