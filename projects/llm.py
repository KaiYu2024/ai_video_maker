# yourapp/llm.py
import google.generativeai as generativeai
import os

import requests
import base64
import json
import re
from typing import Tuple, Optional
import time
from datetime import datetime
from django.conf import settings
import io
from google.genai import types
from google import genai

MODEL = "veo-3.0-generate-preview"

def call_gemini_video(prompt: str, image_file=None, image_base64: str = None) -> str:
    
    # return '/media/20251006161553_gemini_0.mp4'


    cleanup_old_files(settings.MEDIA_ROOT)


    """呼叫 Gemini Video API 產生影片，回傳下載連結"""
    API_KEY = os.getenv("GOOGLE_API_KEY")
    if not API_KEY:
        raise Exception("API key missing")

    client = genai.Client(api_key=API_KEY)

    # 讀取圖片成 bytes
    image_bytes = None
    if image_file:
        image_file.seek(0)
        image_bytes = image_file.read()
    elif image_base64:
        try:
            image_bytes = base64.b64decode(image_base64)
        except Exception:
            raise Exception("Invalid base64 image data")



    # 建立 video generation job
    operation = client.models.generate_videos(
        model=MODEL,
        prompt=prompt,
        image=types.Image(
            image_bytes=image_bytes,
            mime_type="image/png"
        ),
        # config=types.GenerateVideosConfig(
        #     aspect_ratio=resolution
        # ),
    )

    # Poll until done
    while not operation.done:
        print(f"Waiting for operation {getattr(operation, 'name', '<no-name>')} ...")
        time.sleep(10)
        operation = client.operations.get(operation)

    if not getattr(operation, "response", None):
        raise Exception("No response from video generation operation")

    generated_videos = operation.response.generated_videos
    if not generated_videos:
        raise Exception("No videos were generated")

    # Save video
    now = datetime.now().strftime('%Y%m%d%H%M%S')
    file_name = f"{now}_gemini_0.mp4"
    file_path = os.path.join(settings.MEDIA_ROOT, file_name)
    download_link = f"{settings.MEDIA_URL}{file_name}"

    video = generated_videos[0]
    client.files.download(file=video.video)
    video.video.save(file_path)
    print(f"Video saved to {file_path}")

    return download_link

# Helper: 檢查是否像 base64 字串
_base64_re = re.compile(r'^[A-Za-z0-9+/=\s]+$')

def call_gemini(role_prompt: str, question: str, context: str = "") -> str:
    """
    呼叫 Gemini 模型並取得回答（可選擇傳入 context）
    """
    try:
        generativeai.configure(api_key=os.getenv("GOOGLE_API_KEY"))
        
        # model = genai.GenerativeModel('gemini-1.5-pro') 已淘汰
        # model = genai.GenerativeModel('gemini-2.0-flash-lite') 常出錯
        # model = genai.GenerativeModel('gemini-2.5-flash')
        model = generativeai.GenerativeModel('gemini-2.5-flash-lite')

        # 建 Prompt：明確要求「先用 context，再回答；沒有就說不知道」
        full_prompt = f"""{role_prompt}

你會依據「已知資料」回答，並避免臆測。

[已知資料]
{context if context else "（無）"}

[請依照以下問題或是提示詞調整回答]
{question}
"""

        response = model.generate_content(full_prompt)
        return response.text

    except Exception as e:
        print(f"呼叫 Gemini 發生錯誤: {e}")
        return "很抱歉，無法處理您的請求，請稍後再試。"



def _looks_like_base64(s: str) -> bool:
    if not isinstance(s, str):
        return False
    s2 = s.strip()
    return len(s2) > 100 and bool(_base64_re.match(s2))

def _extract_base64(obj) -> Optional[Tuple[str, Optional[str]]]:
    """
    嘗試從回傳 JSON（可能結構不固定）遞歸找出第一個 imageBytes 或 image 圖片字串與 mimeType
    回傳 (base64_str, mimeType) 或 None
    """
    if isinstance(obj, dict):
        # 常見位置
        if 'imageBytes' in obj and isinstance(obj['imageBytes'], str):
            return obj['imageBytes'], obj.get('mimeType')
        if 'image' in obj:
            image = obj['image']
            if isinstance(image, dict):
                if 'imageBytes' in image and isinstance(image['imageBytes'], str):
                    return image['imageBytes'], image.get('mimeType')
                # 有些版本可能直接 image: "<base64>"
                if isinstance(image, str) and _looks_like_base64(image):
                    return image, None
        # 搜尋子鍵
        for v in obj.values():
            found = _extract_base64(v)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _extract_base64(item)
            if found:
                return found
    elif isinstance(obj, str):
        if _looks_like_base64(obj):
            return obj, None
    return None

# 各種模型說明
# https://cloud.google.com/vertex-ai/generative-ai/docs/models/imagen/3-0-generate-001?hl=zh-tw
def call_gemini_image(
    prompt: str,
    ratio: str = "square",
    model: str = "imagen-3.0-generate-002"
) -> Tuple[bytes, str]:
    """
    使用 REST 呼叫 Imagen (Gemini) 產生圖片。
    回傳 (image_bytes, mime_type)；失敗會 raise Exception。

    model 可改成 "imagen-3.0-fast-generate-001" 或其他有權限的版本。
    
    ratio 支援：
      - "square"   → 1:1  (1024x1024)
      - "portrait" → 3:4  (896x1280)
      - "wide"     → 4:3  (1280x896)
      - "tall"     → 9:16 (768x1408)
      - "cinema"   → 16:9 (1408x768)
    """

    ratio_map = {
        "square": "1:1",
        "portrait": "3:4",
        "wide": "4:3",
        "tall": "9:16",
        "cinema": "16:9",
    }

    aspect_ratio = ratio_map.get(ratio, "1:1")  # 預設 square

    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY not set in environment")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:predict"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    payload = {
        "instances": [{"prompt": prompt}],
        "parameters": {
            "sampleCount": 1,
            "numberOfImages": 1,
            "aspectRatio": aspect_ratio
        }
    }

    resp = requests.post(url, headers=headers, json=payload, timeout=120)
    try:
        resp.raise_for_status()
    except requests.HTTPError as e:
        raise RuntimeError(f"HTTP error: {e}, body: {resp.text}")

    data = resp.json()

    found = _extract_base64(data)
    if not found:
        raise RuntimeError(f"No image found in response: {json.dumps(data)[:2000]}")

    b64_str, mime = found
    try:
        img_bytes = base64.b64decode(b64_str)
    except Exception as e:
        raise RuntimeError(f"Failed to decode base64 image: {e}")

    if not mime:
        mime = "image/png"
    return img_bytes, mime




# AXj1QPpt1IMNhHnhhHnpcfcWkbHXLcEvOMOxZiVUCiv8r3PFAeabJQQJ99BIACfhMk5XJ3w3AAABACOGAJ6j
# swedencentral
# https://openaigene20250904.openai.azure.com/

# 2rZFec5wC79E8bgc6cPm4ZAaUn3VMeU7dzDYu2TgHx7Ca0QHvYuDJQQJ99BIACHYHv6XJ3w3AAABACOGlGIW
# eastus2
# https://openaigene20250904-2.openai.azure.com/

#ALsa8OYN0NpsLX4sbtWYdE0MAT5K2YROkPsdsOVr5kMYcG1k49e5JQQJ99BHACfhMk5XJ3w3AAABACOGwUYG
#swedencentral
#https://azureopenaigene20250815.openai.azure.com/

#https://learn.microsoft.com/en-us/azure/ai-foundry/foundry-models/concepts/models-sold-directly-by-azure?utm_source=chatgpt.com&tabs=global-standard-aoai%2Cstandard-chat-completions%2Cglobal-standard&pivots=azure-openai
#sora	East US 2 (Global Standard)
#Sweden Central(Global Standard)
#https://www.notion.so/Sora-Azure-Video-generation-models-276dc59e42d580c58b5fc53baa47f503

#https://learn.microsoft.com/zh-tw/azure/ai-foundry/openai/video-generation-quickstart?tabs=windows%2Ckeyless%2Ctext-prompt
#https://learn.microsoft.com/zh-tw/azure/ai-foundry/openai/concepts/video-generation
# Sora 有一些技術上的限制需要留意：
# Sora 支援下列輸出解析度維度：480x480、480x854、854x480、720x720、720x1280、1280x720、1080x1080、1080x1920、1920x1080。
# Sora 可以製作 1 到 20 秒的視頻。
# 您可以在單一作業中要求多個視訊變體：針對 1080p 解析度，此功能已停用;針對 720p，最大值為兩個變體：對於其他解析度，最大值為四個變體。
# 您可以同時執行兩個影片建立作業。 您必須先等候其中一個作業完成，才能建立另一個作業。
# 作業在建立之後可使用長達 24 小時。 隨後，您必須建立新的工作，以便再次生成影片。
# 您最多可以使用兩張影像作為輸入（產生的視訊會在它們之間插值內容）。
# 您可以使用一個最多五秒鐘的視頻作為輸入。

def call_sora_video(
    prompt: str,
    seconds: int,
    resolution: str,
    image_file=None,
    image_base64: str = None,
) -> str:
    """
    呼叫 Azure OpenAI Sora API 產生影片 (或圖片)。
    回傳下載連結 (str)，失敗會 raise Exception。

    參數:
      - prompt: 文字提示
      - seconds: 影片長度 (1-20 秒)
      - resolution: 解析度 (480x480、480x854、854x480、720x720、
                               720x1280、1280x720、1080x1080、
                               1080x1920、1920x1080)
      - image_file: Django UploadedFile (可選)
      - image_base64: base64 字串 (可選)
    """
    # return "/media/20251006154416_sora.mp4"

    # 驗證輸入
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

    cleanup_old_files(settings.MEDIA_ROOT)

    if resolution not in allowed_resolutions:
        raise ValueError(f"Invalid resolution. Allowed: {list(allowed_resolutions.keys())}")
    width, height = allowed_resolutions[resolution]

    if not (1 <= seconds <= 20):
        raise ValueError("Seconds must be between 1 and 20")

    if not prompt:
        raise ValueError("Prompt is required")

    if not image_file and not image_base64:
        raise ValueError("Either image_file or image_base64 is required")

    # 連線設定
    endpoint = os.environ["AZURE_OPENAI_ENDPOINT"]
    api_key = os.environ["AZURE_OPENAI_API_KEY"]
    api_version = os.environ["AZURE_OPENAI_VERSION"]

    headers = {"api-key": api_key}

    create_url = f"{endpoint}/openai/v1/video/generations/jobs?api-version={api_version}"

    # inpaint_items: 決定輸入的影像如何使用
    inpaint_items = [
        {
            "frame_index": 0,
            "type": "image",
            "file_name": "input.jpg",
            "crop_bounds": {
                "left_fraction": 0.0,
                "top_fraction": 0.0,
                "right_fraction": 1.0,
                "bottom_fraction": 1.0,
            },
        }
    ]

    data = {
        "prompt": prompt,
        "width": width,
        "height": height,
        "n_seconds": seconds,
        "model": "sora",
        "inpaint_items": json.dumps(inpaint_items),
    }

    files = []
    if image_file:
        files = [("files", (image_file.name, image_file, image_file.content_type))]
    elif image_base64:
        image_bytes = base64.b64decode(image_base64)
        image_stream = io.BytesIO(image_bytes)
        files = [("files", ("input.jpg", image_stream, "image/jpeg"))]

    # 建立工作
    resp = requests.post(
        create_url,
        headers={k: v for k, v in headers.items() if k.lower() != "content-type"},
        data=data,
        files=files,
    )
    resp.raise_for_status()

    job_id = resp.json()["id"]
    print(f"✅ 任務已建立，任務 ID: {job_id}")

    # 輪詢狀態
    status_url = f"{endpoint}/openai/v1/video/generations/jobs/{job_id}?api-version={api_version}"
    status = None
    while status not in ("succeeded", "failed", "cancelled"):
        time.sleep(5)
        status_resp = requests.get(status_url, headers=headers).json()
        status = status_resp.get("status")
        print("Current job status:", status)

    if status != "succeeded":
        raise RuntimeError(f"Video generation failed, status: {status}")

    generations = status_resp.get("generations", [])
    if not generations:
        raise RuntimeError("No generation results found")

    generation_id = generations[0].get("id")
    video_url = f"{endpoint}/openai/v1/video/generations/{generation_id}/content/video?api-version={api_version}"

    video_resp = requests.get(video_url, headers=headers)
    video_resp.raise_for_status()

    # 存檔

    # 確保目錄存在
    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)

    now = datetime.now().strftime("%Y%m%d%H%M%S")
    file_name = f"{now}_sora.mp4"
    file_path = os.path.join(settings.MEDIA_ROOT, file_name)
    with open(file_path, "wb") as f:
        f.write(video_resp.content)

    download_link = f"{settings.MEDIA_URL}{file_name}"
    return download_link



def call_sora_text_video(prompt, width=480, height=480, seconds=5, model="sora"):
    """呼叫 Azure OpenAI Sora API 產生影片，回傳下載連結"""
    endpoint = os.environ['AZURE_OPENAI_ENDPOINT']
    api_key = os.environ['AZURE_OPENAI_API_KEY']
    api_version = os.environ['AZURE_OPENAI_VERSION']

    headers = {"api-key": api_key, "Content-Type": "application/json"}

    # 1. 建立影片生成工作
    create_url = f"{endpoint}/openai/v1/video/generations/jobs?api-version={api_version}"
    body = {"prompt": prompt, "width": width, "height": height, "n_seconds": seconds, "model": model}
    resp = requests.post(create_url, headers=headers, json=body)
    resp.raise_for_status()
    job_id = resp.json()["id"]

    # 2. 輪詢狀態
    status_url = f"{endpoint}/openai/v1/video/generations/jobs/{job_id}?api-version={api_version}"
    status = None
    status_resp = {}
    while status not in ("succeeded", "failed", "cancelled"):
        time.sleep(5)
        status_resp = requests.get(status_url, headers=headers).json()
        status = status_resp.get("status")
        print("Current job status:", status)

    # 3. 若成功，下載影片內容
    if status == "succeeded":
        generations = status_resp.get("generations", [])
        if not generations:
            raise Exception("No generation results found.")

        generation_id = generations[0]["id"]
        video_url = f"{endpoint}/openai/v1/video/generations/{generation_id}/content/video?api-version={api_version}"
        video_resp = requests.get(video_url, headers=headers)
        if not video_resp.ok:
            raise Exception("Failed to fetch video content")

        # 確保目錄存在
        os.makedirs(settings.MEDIA_ROOT, exist_ok=True)

        now = datetime.now().strftime('%Y%m%d%H%M%S')
        file_name = f"{now}_sora_0.mp4"
        file_path = os.path.join(settings.MEDIA_ROOT, file_name)
        download_link = f"{settings.MEDIA_URL}{file_name}"

        with open(file_path, "wb") as f:
            f.write(video_resp.content)
        print("Video saved to", file_path)

        return download_link

    else:
        raise Exception(f"Video generation failed. Status={status}")    


def cleanup_old_files(directory: str, days: int = 2) -> None:
    """
    刪除指定目錄下，超過 days 天沒有修改的檔案。

    Args:
        directory (str): 要清理的資料夾路徑
        days (int): 保留天數 (超過這個天數的檔案會被刪除)
    """
    if not os.path.exists(directory):
        print(f"⚠️ 目錄不存在: {directory}")
        return

    expire_time = time.time() - days * 24 * 60 * 60  # N 天前的 timestamp

    for fname in os.listdir(directory):
        fpath = os.path.join(directory, fname)
        if os.path.isfile(fpath):
            mtime = os.path.getmtime(fpath)
            if mtime < expire_time:
                try:
                    os.remove(fpath)
                    print(f"🗑 已刪除過期檔案: {fpath}")
                except Exception as e:
                    print(f"⚠️ 刪除失敗 {fpath}: {e}")