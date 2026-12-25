# story/llm.py
# ==============================================
# LLM 模型專用模組：處理文字 / 圖片 / 影片生成
# ==============================================

import re
import os, json, base64, time, uuid, requests
from dotenv import load_dotenv
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from PIL import Image

import google.genai as genai
from google.genai.types import Part

# 共用本地工具：只從 utils 匯入，避免循環
from .utils import (
    parse_scene_filename, resolve_sora_frames, image_to_base64, download_minimax_video,
    download_sora_video, guess_mime_type, sanitize_story_theme
)

load_dotenv()

# 🔑 載入環境變數
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
MINIMAX_API_KEY = os.getenv("MINIMAX_API_KEY")
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
AZURE_OPENAI_API_KEY = os.getenv("AZURE_OPENAI_API_KEY")

# 🧠 初始化 Google Gemini client
client = genai.Client(api_key=GOOGLE_API_KEY) if GOOGLE_API_KEY else None

# 🎥 Minimax 常數
MINIMAX_HEADERS = {"Authorization": f"Bearer {MINIMAX_API_KEY}"} if MINIMAX_API_KEY else {}
MINIMAX_VIDEO_API_URL = "https://api.minimax.io/v1/video_generation"
MINIMAX_QUERY_URL = "https://api.minimax.io/v1/query/video_generation"
MINIMAX_RETRIEVE_URL = "https://api.minimax.io/v1/files/retrieve"
MINIMAX_MODEL = "MiniMax-Hailuo-02"

# 🎞️ Azure OpenAI (Sora)
SORA_MODEL_NAME = "sora"
SORA_API_VERSION = os.getenv("AZURE_OPENAI_VERSION", "preview")
SORA_POLL_SECONDS = 10
SORA_TIMEOUT_SECONDS = 300


# ===================== Minimax helpers =====================

def submit_minimax_task(payload: dict, mode_name: str) -> str | None:
    if not MINIMAX_API_KEY:
        print(f"無法執行 {mode_name} 模式：API Key 缺失。")
        return None
    masked_payload = {}
    for key, value in payload.items():
        if isinstance(value, str):
            trimmed = value if len(value) <= 120 else f"{value[:60]}...(長度{len(value)})"
            masked_payload[key] = trimmed
        else:
            masked_payload[key] = value
    try:
        print(f"DEBUG: Minimax API 送出參數（{mode_name}）: {json.dumps(masked_payload, ensure_ascii=False)}")
    except TypeError:
        print(f"DEBUG: Minimax API 送出參數（{mode_name}）: {masked_payload}")
    try:
        response = requests.post(MINIMAX_VIDEO_API_URL, headers=MINIMAX_HEADERS, json=payload)
        if not response.ok:
            error_message = f"Minimax API 請求失敗 (HTTP {response.status_code}): {response.text}"
            print(error_message)
            return None 
        response_data = response.json()
        task_id = response_data.get("task_id")
        if task_id:
            return task_id
        else:
            print(f"Minimax 請求成功但未找到 task_id。完整回應: {response_data}") 
            return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Minimax 網路連接或請求發生嚴重異常: {e}")
        return None


def query_minimax_task_status(task_id: str) -> str | None:
    params = {"task_id": task_id}
    for _ in range(30): 
        time.sleep(10) 
        try:
            response = requests.get(MINIMAX_QUERY_URL, headers=MINIMAX_HEADERS, params=params)
            response.raise_for_status()
            response_json = response.json()
            status = response_json.get("status")
            print(f"任務 ID {task_id} 當前狀態: {status}")
            if status == "Success":
                return response_json.get("file_id")
            elif status == "Fail":
                error_msg = response_json.get('error_message', '未知錯誤')
                raise Exception(f"❌ 視訊生成失敗: {error_msg}")
        except requests.exceptions.RequestException as e:
            print(f"❌ 輪詢時發生網路錯誤: {e}")
        except Exception as e:
            raise e
    raise Exception("❌ 視訊生成任務超時 (超過 5 分鐘)。")


def fetch_minimax_video_url(file_id: str) -> str | None:
    params = {"file_id": file_id}
    try:
        response = requests.get(MINIMAX_RETRIEVE_URL, headers=MINIMAX_HEADERS, params=params)
        response.raise_for_status()
        download_url = response.json().get("file", {}).get("download_url")
        return download_url
    except requests.exceptions.RequestException as e:
        print(f"❌ 檢索視訊下載 URL 時發生錯誤: {e}")
        return None

# ===================== Sora helpers =====================

def create_sora_job(url, headers, data, upload_paths):
    files = []
    handles = []
    upload_names = []
    try:
        for file_path in upload_paths:
            handle = open(file_path, "rb")
            handles.append(handle)
            files.append(("files", (os.path.basename(file_path), handle, guess_mime_type(file_path))))
            upload_names.append(os.path.basename(str(file_path)))
        masked_headers = {key: ("***已遮罩***" if value else value) for key, value in headers.items()}
        debug_payload = {
            "url": url,
            "headers": masked_headers,
            "data": data,
            "upload_files": upload_names,
        }
        try:
            print(f"DEBUG: Sora API 送出參數: {json.dumps(debug_payload, ensure_ascii=False)}")
        except TypeError:
            print(f"DEBUG: Sora API 送出參數: {debug_payload}")
        response = requests.post(url, headers=headers, data=data, files=files, timeout=60)
        response.raise_for_status()
        return response.json()
    finally:
        for handle in handles:
            handle.close()


def poll_sora_job(url, headers, job_id=None):
    deadline = time.time() + SORA_TIMEOUT_SECONDS
    attempt = 0
    job_label = job_id or "unknown"
    print(f"INFO: 開始輪詢 Sora 任務 {job_label}")
    while True:
        response = requests.get(url, headers=headers, timeout=60)
        response.raise_for_status()
        payload = response.json()
        status = str(payload.get("status") or payload.get("state") or "").lower()
        attempt += 1
        print(f"INFO: Sora 任務 {job_label} 第 {attempt} 次輪詢狀態: {status or 'unknown'}")
        if status in {"succeeded", "completed", "ready"}:
            return payload
        if status in {"failed", "canceled", "cancelled", "error"}:
            raise RuntimeError(f"Sora video generation failed: {payload}")
        if time.time() >= deadline:
            raise TimeoutError("Timed out waiting for Sora video generation.")
        time.sleep(SORA_POLL_SECONDS)


def extract_video_urls(payload):
    urls = []

    def walk(value):
        if isinstance(value, dict):
            mime = value.get("mime_type") or value.get("content_type")
            url_value = value.get("url") or value.get("download_url")
            if mime and isinstance(mime, str) and "video" in mime.lower() and isinstance(url_value, str):
                urls.append(url_value)
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            lowered = value.lower()
            if lowered.startswith("http") and (".mp4" in lowered or "video" in lowered):
                urls.append(value)

    walk(payload)
    seen = []
    for url in urls:
        if url not in seen:
            seen.append(url)
    return seen

def download_sora_generations(payload, endpoint, headers, story_theme, scene_id):
    generations = payload.get("generations") or []
    for generation in generations:
        generation_id = generation.get("id")
        if not generation_id:
            continue
        video_endpoint = f"{endpoint}/openai/v1/video/generations/{generation_id}/content/video?api-version={SORA_API_VERSION}"
        try:
            return download_sora_video(video_endpoint, story_theme, scene_id, headers=headers)
        except requests.RequestException:
            continue
    return None, None


def generate_sora_video(first_frame, second_frame, prompt, duration, story_theme, scene_id):
    """
    使用 Azure OpenAI Sora API 生成短片
    - 自動根據圖片比例修正到 API 支援的解析度 (720x720, 1280x720, 720x1280)
    - 根據 UI 秒數 (5s / 10s) 設定 second_frame 的 frame_index
    - inpaint_items 必須用 json.dumps 轉成字串，符合官方 multipart/form-data 要求
    """
    # 確保 frame 路徑轉成 Path 物件，避免 .name 呼叫失敗
    first_frame = Path(first_frame)
    second_frame = Path(second_frame) if second_frame else None

    if not AZURE_OPENAI_ENDPOINT or not AZURE_OPENAI_API_KEY:
        raise RuntimeError("Sora video generation is not configured. 請確認 AZURE_OPENAI_ENDPOINT 與 AZURE_OPENAI_API_KEY 已設定")

    endpoint = AZURE_OPENAI_ENDPOINT.rstrip('/')
    create_url = f"{endpoint}/openai/v1/video/generations/jobs?api-version={SORA_API_VERSION}"
    headers = {"api-key": AZURE_OPENAI_API_KEY}

    # --- Step 1: 圖片尺寸 → 修正到合法輸出大小 ---
    with Image.open(first_frame) as img:
        orig_w, orig_h = img.size
        aspect_ratio = orig_w / orig_h

        if 0.9 <= aspect_ratio <= 1.1:   # 方形
            width, height = 720, 720
        elif aspect_ratio > 1.1:         # 橫式
            width, height = 1280, 720
        else:                            # 直式
            width, height = 720, 1280

    print(f"INFO: 呼叫 Sora API scene_id={scene_id}, duration={duration}s, resolution={width}x{height}, story_theme='{story_theme}'")

    # --- Step 2: 建立 inpaint_items ---
    def build_sora_inpaint_items(first_frame, second_frame, duration):
        # 5 秒 → 140，10 秒 → 290
        frame_index = 140 if duration == 5 else 290 if duration == 10 else 140
        items = [
            {
                "frame_index": 0,
                "type": "image",
                "file_name": first_frame.name,
                "crop_bounds": {
                    "left_fraction": 0.0, "top_fraction": 0.0,
                    "right_fraction": 1.0, "bottom_fraction": 1.0
                },
            }
        ]
        if second_frame:
            items.append({
                "frame_index": frame_index,
                "type": "image",
                "file_name": second_frame.name,
                "crop_bounds": {
                    "left_fraction": 0.0, "top_fraction": 0.0,
                    "right_fraction": 1.0, "bottom_fraction": 1.0
                },
            })
        return items

    inpaint_items = build_sora_inpaint_items(first_frame, second_frame, duration)

    # --- Step 3: 組裝 API 請求 (注意 inpaint_items 必須轉字串) ---
    data = {
        "model": SORA_MODEL_NAME,   # "sora"
        "prompt": prompt or "Generate a cinematic video.",
        "n_seconds": str(duration),  # 官方範例要求字串
        "width": str(width),
        "height": str(height),
        "n_variants": str(1),
        "inpaint_items": json.dumps(inpaint_items),  # ⚠️ 必須是 JSON 字串
    }

    # --- Step 4: 上傳檔案 (multipart/form-data) ---
    upload_paths = [first_frame]
    if second_frame:
        upload_paths.append(second_frame)

    print(f"INFO: 發送 Sora 任務建立請求: {create_url}")
    creation_payload = create_sora_job(create_url, headers, data, upload_paths)
    job_id = creation_payload.get("id")
    job_state = creation_payload.get("status") or creation_payload.get("state")
    print(f"INFO: Sora 任務建立回應 job_id={job_id}, status={job_state}")
    if not job_id:
        raise RuntimeError(f"❌ 建立 Sora 任務失敗: {creation_payload}")

    # --- Step 5: 輪詢任務狀態 ---
    status_url = f"{endpoint}/openai/v1/video/generations/jobs/{job_id}?api-version={SORA_API_VERSION}"
    job_payload = poll_sora_job(status_url, headers, job_id=job_id)
    print(f"INFO: Sora 任務 {job_id} 完成，開始處理下載結果")

    # --- Step 6: 嘗試抓取影片 URL ---
    video_urls = extract_video_urls(job_payload)
    if video_urls:
        print(f"INFO: Sora 任務 {job_id} 取得直接影片 URL，開始下載")
        saved_path, media_url = download_sora_video(video_urls[0], story_theme, scene_id)
        print(f"INFO: Sora 任務 {job_id} 影片下載完成，路徑: {saved_path}")
        return saved_path, media_url

    print(f"INFO: Sora 任務 {job_id} 無直接影片 URL，改用 generations 下載")
    saved_path, media_url = download_sora_generations(job_payload, endpoint, headers, story_theme, scene_id)
    if not media_url:
        raise RuntimeError("❌ Sora 任務完成，但沒有找到可下載的影片")

    print(f"INFO: Sora 任務 {job_id} 影片下載完成，路徑: {saved_path}")
    return saved_path, media_url

# ==============================================
# Django API Endpoints (供前端呼叫)
# ==============================================

@csrf_exempt
def generate_script(request):
    if request.method == 'POST':
        try:
            # ... (前半段獲取 AI 回應的程式碼，直到 generated_text，維持不變)

            data = json.loads(request.body.decode('utf-8'))
            character_info = data.get('character_info', '')
            plot_text = data.get('story_type', '')
            image_data_base64 = data.get('imageData', None)

            if not plot_text and not character_info:
                return JsonResponse({"error": "故事大綱與角色設定至少需填寫一項。"}, status=400)

            image_prompt_part = ""
            if image_data_base64:
                image_prompt_part = "**參考圖片:** 已提供一張參考圖片。請根據圖片中的角色外觀、風格與氛圍來生成所有文字描述，確保腳本與視覺參考一致。"
            
            prompt_content = f"""**任務:**  
你是一位專業電影編劇，負責為一部總長約50秒的AI短片撰寫完整劇本。  
影片共分為五個場景（共約50秒），必須遵循三幕劇結構，並具備清晰的動作、情緒與鏡頭節奏。  
請根據以下資訊，嚴格依格式生成內容：

**使用者資訊:**
- **故事大綱:** {plot_text}
- **角色設定:** {character_info}
- {image_prompt_part}

---

**任務一: 劇本格式 (必須完整填寫所有項目)**
角色形象:  
(生成指令:  
- 必須包含角色名字 + (主角, {{CHARACTER}})和服裝，例如「小安 (主角, {{CHARACTER}})，服裝: 黑色套裝」。  
- 請整合「性格特質、信念與行為傾向」與「服裝描述」一起生成。  
- 若使用者在角色設定中提供了服裝資訊（如顏色、風格、配件等），請精準保留並在後續所有場景中統一服裝外觀，並加上「服裝: （服裝描述）」作為標籤開頭。 
- 若使用者未提及服裝，請自動為主角設計一套合乎故事風格的固定服裝，並在每個場景中保持一致，並加上「服裝: （服裝描述）」作為標籤開頭。 
- 請勿讓主角在不同場景中換裝，除非文本明確指出「更換服裝」的行為。)

場合設定: (明確描述主角身處的場合，模型後續可引用)

設定:  
(請具體描寫故事的開端場景，建立「時間、地點、人物狀態與初始目標」。  
需讓觀眾清楚理解角色想要什麼、為什麼出現在那裡。  
請以**具體事件開場**，例如：  
「在金馬獎慶功宴的閃光燈下，Alex第一次站上鎂光燈焦點，卻在無數祝賀聲中感到陌生與不安。」)

衝突點:  
(請描述故事中主角面臨的**具體挑戰或挫折情境**。  
這可以是外部壓力（他人衝突、現實障礙），或內在掙扎（恐懼、自我懷疑、背叛、抉擇）。  
要讓這段出現**明確的事件**，不要只是抽象情緒。  
例如：  
「面對導演突如其來的邀約與記者的逼問，Alex開始懷疑自己是否配得上這份榮譽。他一度逃離宴會，獨自站在走廊，心跳混亂如鼓。」)

結局:  
(請以「事件解決或角色成長」為重點收尾。  
主角必須在經歷衝突後**做出行動或抉擇**，並顯示心理上的改變。  
請具體描寫**行動、氛圍與情緒落點**，例如：  
「Alex回到宴會廳，接過一杯香檳，對自己微笑。鎂光燈再次閃起，但這次他從容地面對鏡頭，心中重新找回最初的熱情。」)

請確保三段劇情之間有**明確的起承轉合**，像一個完整的短篇故事，  
而非零散的情緒描寫。

請確保整個故事的情節具備「起點 → 衝突 → 高潮 → 收尾」的三幕劇節奏，  
每一幕都應包含具體事件與角色行動，而非僅情緒或內心獨白。  
避免寫成旁白摘要，請以「場景中可被鏡頭拍攝的行為」呈現故事。
---

**任務二: 場景描述 (必須完整填寫所有項目)**

影片共有五個場景，請根據以下長度設計節奏：
- 場景 1：5 秒（開場，節奏快、聚焦主題）  
- 場景 2：10 秒（劇情推進，建立張力）  
- 場景 3：10 秒（衝突高點，動作密集）  
- 場景 4：10 秒（情緒高潮，鏡頭變化多）  
- 場景 5：5 秒（結尾，收束或反思）  

請在劇本之後加入分隔線 "---SCENES---"，  
接著依序輸出五個場景描述（"場景 1:" ~ "場景 5:"），  
每個場景請包含以下三段內容並嚴格遵循以下格式（內容需根據故事腳本及參考圖片生成）：

---

動作描述: (
- 描述角色在該場景的**一連串肢體動作、表情、視線變化與情緒表現**，150字內。  
- 若主角出現，請在開頭使用 {{CHARACTER}}。  
- 動作須同時展現角色的**行為**與**當下情緒**（如緊張地握拳、激動地轉身、微笑著看向遠方）。  
- 動作須隨場景時長調整節奏：  
  - 5 秒場景 → 動作簡潔、節奏快速。  
  - 10 秒場景 → 可包含多段連續動作與情緒轉換。  
- 允許角色與物件或環境互動（例如開門、坐下、換衣、拿起球棒）。  
- 禁止重新定義角色外觀或顏色。)
  
場景描述: (
- 描述環境、光影、氣氛與背景動態，100字內。  
- 必須明確描述時間（例如「早晨」、「白天」、「黃昏」、「夜晚」、「深夜」等），
  讓讀者能清楚感受到場景的時間感與光線變化。  
- 可加入風、燈光、觀眾、雨、煙霧等動態元素，讓畫面更有層次。  
- 若場景有時間、天氣或地點變化（如室內外轉換），請自然帶出。)
  
運鏡描述: (
- 鏡頭應**呼應角色動作與情緒**，呈現電影感。  
- 若主角出現，請在開頭使用 {{CHARACTER}}。
- 支援的運鏡參數包括：  
  [Truck left], [Truck right], [Pan left], [Pan right], [Push in], [Pull out],  
  [Pedestal up], [Pedestal down], [Tilt up], [Tilt down], [Zoom in], [Zoom out],  [Shake]
  [Tracking shot], [Static shot]。  
- 每個場景的【運鏡描述】請僅使用 1~2 種鏡位變化，過程簡潔，不要列出太多連續鏡頭。  
- 可多個參數組合在同一對 [] 內，例如 [Tracking shot, Zoom in]，不可多於 3 個。  
- 可用自然語言補充，但請保持自然且簡短。)

---

**節奏與一致性原則：**
- 所有場景應形成「動作 → 情緒 → 鏡頭」的流動節奏。  
- 5 秒場景以單一動作或強烈情感為主；10 秒場景可展開多段連貫動作與情緒轉折。  
- 避免靜止畫面或無主體的鏡頭，確保每段皆具**動態變化與視覺焦點**。

---

**絕對規則:**
1. 回應必須以「角色形象與外觀:」開頭。  
2. 僅使用上述格式，禁止添加開場白、結語、或任何非格式文字。  
3. 必須生成完整五個場景。
"""
            
            contents = [prompt_content]
            
            if image_data_base64:
                if 'base64,' in image_data_base64:
                    image_data_base64 = image_data_base64.split('base64,', 1)[1]
                
                image_part = Part.from_bytes(
                    data=base64.b64decode(image_data_base64),
                    mime_type="image/jpeg"
                )
                contents.append(image_part)
            
            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=contents
            )
            
            generated_text = response.text

            def cleanup_action_description(match):
                full_action_text = match.group(1).strip()
                
                # 在處理前，先移除所有佔位符
                text_no_placeholder = full_action_text.replace('{{CHARACTER}}', '').replace('{CHARACTER}', '')
                
                # 接續的邏輯不變，但處理的是已經沒有佔位符的文字
                first_sentence = re.split(r'[，。！、\n]', text_no_placeholder, 1)[0].strip()
                
                if ':' in first_sentence:
                    first_sentence = first_sentence.split(':', 1)[1].strip()
                if '：' in first_sentence:
                    first_sentence = first_sentence.split('：', 1)[1].strip()

                return f"動作描述: 主角{first_sentence.strip()}"

            final_text = re.sub(r"動作描述:([\s\S]*?)(?=場景描述:|運鏡描述:|$)", cleanup_action_description, generated_text)
            section_labels = ["\u5834\u666f\u63cf\u8ff0:", "\u904b\u93e1\u63cf\u8ff0:", "\u65c1\u767d\u63cf\u8ff0:", "\u756b\u9762\u60c5\u7dd2:", "\u756b\u9762\u5143\u7d20:"]
            for label in section_labels:
                final_text = re.sub(rf'(?<!^)\s*{re.escape(label)}', f'\n{label}', final_text)
            final_text = final_text.strip()

            return JsonResponse({
                "success": True,
                "script_content": final_text,
            })
        
        except Exception as e:
            error_message = f"API 調用失敗: {e}"
            print(error_message) 
            return JsonResponse({"error": "生成腳本時發生錯誤，請檢查輸入內容或伺服器日誌。"}, status=500)

    return JsonResponse({"error": "只允許 POST 請求。"}, status=405)


@csrf_exempt
def generate_scene_image(request):
    if request.method != 'POST':
        return JsonResponse({"error": "只允許 POST 請求。"}, status=405)

    try:
        if not client:
            raise ValueError("伺服器未設定 Google API 金鑰。")

        data = json.loads(request.body.decode('utf-8'))
        scene_description = data.get('sceneDescription', '')
        style = data.get('style', '寫實')
        character_info = data.get('characterInfo', '主角')
        image_data_base64 = data.get('imageData')

        # === 場合設定注入 ===
        scene_context = data.get('sceneContext', '').strip()
        if scene_context and '場合:' not in scene_description:
            # 若場景描述沒有手動指定場合，則自動加上
            scene_description = f"場合: {scene_context}\n{scene_description}"

        # === 服裝設定注入 ===
        outfit_setting = data.get('outfitSetting', '').strip()
        if outfit_setting and '服裝:' not in scene_description:
            scene_description = f"服裝: {outfit_setting}\n{scene_description}"

        # === 方向與比例參數 ===
        direction = data.get('direction', '橫向')
        ratio = data.get('ratio', '16:9')

        if direction == "直向":
            if ratio == "16:9":
                ratio_label = "9:16 portrait"
            elif ratio == "4:3":
                ratio_label = "3:4 portrait"
            elif ratio == "1:1":
                ratio_label = "1:1 square"
            else:
                ratio_label = "9:16 portrait"
        else:  # 橫向
            if ratio == "16:9":
                ratio_label = "16:9 landscape"
            elif ratio == "4:3":
                ratio_label = "4:3 landscape"
            elif ratio == "1:1":
                ratio_label = "1:1 square"
            else:
                ratio_label = "16:9 landscape"

        ratio_prompt = f"**Aspect Ratio:** {ratio_label}. Ensure the final image fully fills this frame without letterboxing."

        # === 讀取 Base64 圖片 ===
        image_part = None
        if image_data_base64:
            print("INFO: Reading reference image from Base64 data.")
            if 'base64,' in image_data_base64:
                image_data_base64_for_sdk = image_data_base64.split('base64,', 1)[1]
            else:
                image_data_base64_for_sdk = image_data_base64

            image_part = Part.from_bytes(
                data=base64.b64decode(image_data_base64_for_sdk),
                mime_type="image/jpeg"
            )

        if not scene_description.strip():
            return JsonResponse({"error": "請提供場景描述。"}, status=400)

        # === Step 1: 插入角色名稱 ===
        contains_character = '{CHARACTER}' in scene_description
        character_name = character_info.split(',')[0].strip() or '主角'
        final_scene_description = scene_description.replace('{CHARACTER}', character_name)

        # === Step 2: 翻譯中文 → 英文 ===
        translated_description = final_scene_description
        try:
            translate_prompt = (
            "Translate the following Chinese scene description into fluent, cinematic English suitable for AI video generation. "
            "Before translating, rewrite any wording that might sound violent, aggressive, or confrontational "
            "(e.g., 'slap', 'hit', 'defiant', 'standoff', 'intense struggle') "
            "into calm, descriptive, and emotionally balanced expressions that focus on visual storytelling "
            "rather than physical aggression. Avoid words implying direct conflict, body descriptions, or excessive intensity. "
            "Preserve camera terms such as [Pan left], [Zoom in], [Tracking shot]. "
            "Do not add commentary, notes, or quotes.\n\n"
            f"Original text: ```{final_scene_description}```"
            )
            
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[translate_prompt]
            )
            if response and response.text.strip():
                translated_description = response.text.strip()
                print(f"✅ 圖片 prompt 翻譯成功")
                print(f"Scene Description:\n{translated_description}\n")
            else:
                print("⚠️ 翻譯結果為空，使用原文。")
        except Exception as e:
            print(f"⚠️ 翻譯步驟失敗: {e}，使用原始中文。")

        # === Step 3: 風格映射 ===
        style_map = {
            '電影感': 'ultra-realistic photo, cinematic movie still, hyper-detailed, sharp focus',
            '日式動畫': 'modern Japanese anime style, inspired by Kyoto Animation and Makoto Shinkai. Clean and consistent line art, soft cel shading, natural ambient lighting, and gentle color grading. Characters should have smooth outlines, expressive eyes, and subtle gradients instead of harsh contrast. Backgrounds should feel like real-world anime settings — softly painted with balanced depth and warm atmosphere. Avoid painterly textures, photorealistic rendering, or overly dramatic lighting. Keep a calm, cinematic look that feels like a slice-of-life anime production still.',
            '手繪插畫': 'Lisa Larson style illustration, naive art, nordic folk art, simple geometric shapes, bold black outlines, flat muted colors, playful and childlike, hand-drawn ink lines, minimalistic composition. ',
            '3D卡通': 'Pixar-style 3D render, cute and appealing character, soft lighting, detailed textures. Ensure environmental lighting and character scale are consistent with the background. Avoid exaggerated perspective or oversized subject scale. Lighting should feel cinematic but not photorealistic — emphasize clarity over realism.'        
            }
        api_style = style_map.get(style, 'photorealistic')

        # === Step 4: 組合最終英文 prompt（加入通用邊界與否定條款） ===
        # 根據是否含 {CHARACTER} 來切換角色規則
        if contains_character:
            character_identity_rules = """
**Character Identity Rules (when the protagonist is present):**
- Treat “the person in the reference image” as the protagonist in this scene.
- Do NOT transfer this identity to other people in the scene.
- Supporting characters should be distinct individuals who fit the setting and art style.
- Keep the camera focus primarily on the protagonist’s action or emotion.
"""
        else:
            character_identity_rules = """
**Character Identity Rules (when the protagonist is absent):**
- The person in the reference image is NOT present in this shot unless explicitly stated.
- Do NOT hallucinate or partially blend their facial features into other characters.
- Supporting characters should look consistent with the overall art style and setting, but remain distinct.
"""

        # 通用角色外觀與配角一致性規則
        character_rules = f"""
**Character Appearance Rules:**
- Maintain identical clothing style, color, and outfit details throughout all scenes unless explicitly stated otherwise in the script.
- Supporting characters should look visually consistent with the overall art style and setting, but do not need to match the reference.
- Avoid changing the main character’s identity or blending their appearance with others.
- Background figures may appear, but keep their facial details minimal or softly rendered.
- Ensure the scene focuses on the main character’s action or emotion.
{character_identity_rules}
"""

        # 通用空間邊界與禁止條款
        universal_boundary = (
            "\n**Spatial Boundary (universal):**\n"
            "- Use toward/at/beside/behind phrasing; do NOT assume entering restricted areas.\n"
            "- If there is any entrance/threshold/rail, the subject stops before crossing it.\n"
            "- Keep the viewpoint at the stated observer position; do NOT relocate the scene.\n"
        )
        negatives_block = (
            "\n**Forbid:** no text/UI overlays, no motion blur, no reflections revealing another room, no redesign/relocation.\n"
        )

        # === 組合最終 prompt ===
        if image_part:
            if contains_character:
                prompt_content = f"""Create a {api_style} image based on the reference image provided.

                {ratio_prompt}

                {character_rules}

                **Scene Description:** {translated_description}
                {universal_boundary}
                {negatives_block}"""
            else:
                prompt_content = f"""Create a {api_style} image using the reference image ONLY for style, color palette, and lighting reference.

                {ratio_prompt}

                {character_rules}

                **Scene Description:** {translated_description}
                {universal_boundary}
                {negatives_block}"""
        else:
            prompt_content = f"""Create a {api_style} image.

            {ratio_prompt}

            {character_rules}

            **Scene Description:** {translated_description}
            {universal_boundary}
            {negatives_block}"""

        # ✅ Step 5: 發送英文 prompt 至 Gemini Image 模型
        contents = [prompt_content]
        if image_part:
            contents.append(image_part)

        response = client.models.generate_content(
            model='gemini-2.5-flash-image-preview',
            contents=contents
        )

        image_bytes = None
        if response.candidates:
            for part in response.candidates[0].content.parts:
                if part.inline_data is not None:
                    image_bytes = part.inline_data.data
                    break

        if not image_bytes:
            raise Exception("API 回應成功但未包含圖片資料。")

        # 🖼️ Step 6: 儲存輸出圖片
        story_theme = data.get('storyTheme', 'untitled-story')
        scene_id = data.get('sceneId', 'unknown')
        safe_theme = "".join(filter(lambda x: x.isalnum() or x.isspace(), story_theme)).strip().replace(" ", "-")[:50] or "untitled-story"
        image_name = f'{safe_theme}-scene_{str(scene_id)}-{uuid.uuid4().hex[:8]}.png'

        scene_media_path = os.path.join(settings.MEDIA_ROOT, 'story', 'scene')
        os.makedirs(scene_media_path, exist_ok=True)

        file_path = os.path.join(scene_media_path, image_name)
        with open(file_path, 'wb') as f:
            f.write(image_bytes)

        image_url = f"{settings.MEDIA_URL}story/scene/{image_name}"
        return JsonResponse({"success": True, "imageUrl": image_url, "imagePath": file_path})

    except Exception as e:
        error_message = f"❌ 圖片生成錯誤: {e}"
        print(error_message)
        return JsonResponse({
            "error": f"生成圖片時發生錯誤，請檢查伺服器日誌。詳細錯誤: {str(e)}"
        }, status=500)

@csrf_exempt
def generate_video(request):
    """
    通用影片生成 API
    - 根據前端傳的 model 分流到 Sora 或 Minimax
    - model = "sora" → 使用 Azure OpenAI Sora API
    - model = "hailuo-02" → 使用 Minimax (Hailuo) API
    """
    if request.method != 'POST':
        return JsonResponse({"error": "僅支援 POST 請求。"}, status=405)

    try:
        data = json.loads(request.body.decode('utf-8'))
        first_frame_path = data.get('imagePath')
        last_frame_path = data.get('lastImagePath')
        scene_description = data.get('sceneDescription', '')

        try:
            scene_id = int(data.get('sceneId', 1) or 1)
        except (TypeError, ValueError):
            scene_id = 1

        raw_duration = data.get('duration')
        try:
            duration = int(raw_duration)
        except (TypeError, ValueError):
            duration = None

        if not duration:
            # 預設第一與第五場為 5 秒，其餘場景為 10 秒，確保前端未送值時仍有合理時長
            duration = 5 if scene_id in (1, 5) else 10

        model_choice = (data.get('model') or '').lower()
        story_theme = data.get('storyTheme', '')

        if not scene_description.strip():
            return JsonResponse({"error": "請提供影片場景描述。"}, status=400)

        # 🌍 Step 1: 內嵌翻譯 (中文 → 英文, fallback)
        translated_scene_description = scene_description
        try:
            translate_prompt = (
            "Translate the following Chinese scene description into fluent, cinematic English suitable for AI video generation. "
            "Before translating, rewrite any wording that might sound violent, aggressive, or confrontational "
            "(e.g., 'slap', 'hit', 'defiant', 'standoff', 'intense struggle') "
            "into calm, descriptive, and emotionally balanced expressions that focus on visual storytelling "
            "rather than physical aggression. Avoid words implying direct conflict, body descriptions, or excessive intensity. "
            "Preserve camera terms such as [Pan left], [Zoom in], [Tracking shot], and [Cut to close-up]. "
            "Do not add commentary, notes, or quotes.\n\n"
            "After translation, append the following creative directive (do not translate it):\n"
            "\"Use the same artistic style as the original image reference. "
            "Ensure the lighting, tone, and texture match the same illustration style of the reference image.\"\n\n"
            f"Original text: ```{scene_description}```"
            )

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[translate_prompt]
            )
            if response and response.text.strip():
                # 把翻譯結果寫回
                translated_scene_description = response.text.strip()
                # --- 自動替換高風險字詞（防止 output_moderation） ---
                sanitization_map = {
                    "slap": "tap",
                    "slaps": "lightly taps",
                    "hit": "touch",
                    "hits": "taps",
                    "defiant": "determined",
                    "standoff": "moment",
                    "intensity": "effort",
                    "full figure": "full posture",
                    "sweat-streaked": "sweaty",
                    "frustrated": "focused",
                }
                for bad, safe in sanitization_map.items():
                    translated_scene_description = re.sub(
                        rf"\\b{bad}\\b", safe, translated_scene_description, flags=re.IGNORECASE
                    )

                print("✅ 影片 prompt 翻譯成功（含語氣委婉化與字詞淨化）")
            else:
                print("⚠️ 翻譯結果為空，使用原文。")
        except Exception as e:
            print(f"⚠️ 翻譯失敗: {e}，使用原始中文。")

        # --- 分流：Sora 模型 ---
        if model_choice == 'sora':
            # ✅ 以「下一幕」作為 last frame
            first_frame, second_frame = resolve_sora_frames(
                story_theme, scene_id,
                first_frame_path=first_frame_path,
                last_frame_path=last_frame_path,  # 可由前端傳 scene_{scene_id+1} 的圖
                use_next_scene_as_last=True
            )

            if not first_frame:
                return JsonResponse({"error": "找不到場景圖片，請重新生成。"}, status=400)

            print(f"🎥 使用 Sora 模型，最終英文 prompt:\n{translated_scene_description}\n")

            saved_path, media_url = generate_sora_video(
                first_frame, second_frame, translated_scene_description, duration, story_theme, scene_id
            )

            return JsonResponse({
                "success": True,
                "videoUrl": media_url,
                "videoPath": saved_path
            })

        # --- 分流：Minimax (Hailuo-02) 模型 ---
        elif model_choice == 'hailuo-02':
            if duration == 5:
                print("INFO: Hailuo 模型不支援 5s，已自動改為 6s")
                duration = 6

            if not first_frame_path:
                return JsonResponse({"error": "請先生成場景圖片 (第一幀)。"}, status=400)

            # ✅ 自動補足 next_scene 作為 last frame（若前端未傳）
            expected_last_scene_id = scene_id + 1 if isinstance(scene_id, int) else None
            if last_frame_path:
                validated = ensure_valid_last_frame_path(story_theme, last_frame_path, expected_last_scene_id)
                if not validated:
                    print(f"INFO: 前端提供的 last frame 無效，已忽略：{last_frame_path}")
                last_frame_path = validated

            if not last_frame_path and expected_last_scene_id is not None:
                auto_next = find_scene_image(story_theme, expected_last_scene_id)
                auto_next = ensure_valid_last_frame_path(story_theme, auto_next, expected_last_scene_id)
                if auto_next:
                    last_frame_path = auto_next
                    print(f"INFO: 自動套用下一幕做為 last frame：{last_frame_path}")
                else:
                    print(f"INFO: 找不到 scene_{expected_last_scene_id} 的場景圖，改用單張模式")

            if last_frame_path:
                try:
                    if Path(last_frame_path).resolve() == Path(first_frame_path).resolve():
                        print("INFO: last frame 與第一幀相同，改用單張模式")
                        last_frame_path = None
                except Exception:
                    last_frame_path = None


            # 轉換圖片為 Base64
            base64_first_frame = image_to_base64(first_frame_path)
            if not base64_first_frame:
                return JsonResponse({"error": f"無法讀取第一幀圖片：{first_frame_path}"}, status=500)

            base64_last_frame = None
            if last_frame_path:
                base64_last_frame = image_to_base64(last_frame_path)
                if not base64_last_frame:
                    print(f"INFO: 找不到最後一幀圖片，改用單張模式：{last_frame_path}")
                    base64_last_frame = None

            print(f"🎬 使用 Hailuo 模型，最終英文 prompt:\n{translated_scene_description}\n")

            # 組合 payload
            payload = {
                "prompt": translated_scene_description,  # ✅ 使用完整 prompt
                "first_frame_image": base64_first_frame,
                "model": MINIMAX_MODEL,
                "duration": int(duration),
                "resolution": "768P",  # 512P, 768P
            }

            if base64_last_frame:
                payload["last_frame_image"] = base64_last_frame
                print("INFO: 使用 Minimax First/Last Frame to Video 模式。")
            else:
                print("INFO: 使用 Minimax First Frame to Video 模式。")

            # --- 發送任務 ---
            task_id = submit_minimax_task(payload, "Minimax Image-to-Video")
            if not task_id:
                return JsonResponse({"error": "Minimax 任務建立失敗，請稍後再試。"}, status=500)

            file_id = query_minimax_task_status(task_id)
            if not file_id:
                return JsonResponse({"error": "Minimax 任務查詢失敗，請稍後再試。"}, status=500)

            video_url = fetch_minimax_video_url(file_id)
            if not video_url:
                return JsonResponse({"error": "無法取得 Minimax 影片網址。"}, status=500)

            # --- 下載影片 ---
            try:
                saved_path, media_url = download_minimax_video(
                    video_url, story_theme, scene_id, headers=MINIMAX_HEADERS
                )
            except requests.exceptions.RequestException as e:
                print(f"ERROR: Minimax 影片下載請求失敗: {e}")
                return JsonResponse({"error": "Minimax 影片下載失敗，請稍後再試。"}, status=500)
            except Exception as e:
                print(f"ERROR: Minimax 影片儲存時發生錯誤: {e}")
                return JsonResponse({"error": "無法儲存 Minimax 影片檔案。"}, status=500)

            return JsonResponse({
                "success": True,
                "videoUrl": media_url,
                "videoPath": saved_path
            })

        
        # --- 其他未知模型 ---
        else:
            return JsonResponse({"error": f"未知模型: {model_choice}"}, status=400)

    except Exception as e:
        error_message = f"❌ 處理影片生成時發生錯誤: {e}"
        print(error_message)
        return JsonResponse({"error": error_message}, status=500)


import os, re, hashlib
from pathlib import Path
from django.conf import settings

def resolve_sora_frames(story_theme, scene_id, first_frame_path=None, last_frame_path=None, use_next_scene_as_last=True):
    """回傳 (first_frame, last_frame)。last_frame = 下一幕的場景圖。"""
    def _ok(p): return p and os.path.exists(p)

    # 先用前端傳的；沒有就到媒體目錄找當前幕的圖
    first = first_frame_path if _ok(first_frame_path) else find_scene_image(story_theme, scene_id)

    second = None
    if use_next_scene_as_last:
        # 期望前端直接把「下一幕的圖」塞在 last_frame_path
        if _ok(last_frame_path):
            second = last_frame_path
        else:
            # 後備：自動找 scene_{scene_id+1} 的圖
            second = find_scene_image(story_theme, scene_id + 1)

    if not _ok(second):
        print(f"INFO: 找不到 scene_{scene_id+1} 圖，改為單張模式（無 last_frame）。")
        second = None

    return first, second


def find_scene_image(story_theme, scene_id):
    """依檔名規則尋找：<prefix>-scene_<n>-*.{png,jpg,jpeg,webp}"""
    exts = {".png", ".jpg", ".jpeg", ".webp"}
    base = Path(settings.MEDIA_ROOT) / "story"
    # 常見子資料夾名稱都掃一下
    for sub in ("image", "images", "img"):
        p = base / sub
        if not p.exists():
            continue
        for f in sorted(p.glob(f"*scene_{scene_id}-*")):
            if f.suffix.lower() in exts:
                return str(f)
    return None

def ensure_valid_last_frame_path(story_theme, candidate_path, expected_scene_id=None):
    """確認 last frame 路徑存在且符合主題/場景命名規則"""
    if not candidate_path:
        return None

    candidate = Path(candidate_path)
    if not candidate.exists() or not candidate.is_file():
        print(f"INFO: 指定的 last frame 檔案不存在：{candidate_path}")
        return None

    if candidate.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp'}:
        print(f"INFO: last frame 檔案格式不支援：{candidate_path}")
        return None

    parsed = parse_scene_filename(candidate)
    safe_theme = sanitize_story_theme(story_theme or "")
    if safe_theme:
        if not parsed or parsed[0] != safe_theme:
            print(f"INFO: last frame 與當前主題不符：{candidate_path}")
            return None
    if expected_scene_id is not None:
        if not parsed or parsed[1] != expected_scene_id:
            print(f"INFO: last frame 場景編號不符合預期 scene_{expected_scene_id}：{candidate_path}")
            return None

    return str(candidate)



    candidate = Path(candidate_path)
    if not candidate.exists() or not candidate.is_file():
        print(f"INFO: 指定的 last frame 檔案不存在：{candidate_path}")
        return None

    if candidate.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp'}:
        print(f"INFO: last frame 檔案格式不支援：{candidate_path}")
        return None

    parsed = parse_scene_filename(candidate)
    safe_theme = sanitize_story_theme(story_theme or "")
    if safe_theme:
        if not parsed or parsed[0] != safe_theme:
            print(f"INFO: last frame 與當前主題不符：{candidate_path}")
            return None
    if expected_scene_id is not None:
        if not parsed or parsed[1] != expected_scene_id:
            print(f"INFO: last frame 場景編號不符合預期 scene_{expected_scene_id}：{candidate_path}")
            return None

    return str(candidate)


