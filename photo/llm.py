import google.generativeai as generativeai
from django.conf import settings 

import os
from dotenv import load_dotenv
from io import BytesIO
from PIL import Image
import time
import json

from google import genai 
from google.genai import types
from google.genai.types import GenerateContentConfig, Modality,HarmCategory, HarmBlockThreshold

load_dotenv()

def generate_ai_scene(prompt_text: str, image_data: bytes) -> str:
    """
    接收前端發來的圖片與提示詞，並呼叫 Gemini API 進行圖片合成。
    """
    if not prompt_text or not image_data:
        # 使用 HTTPException 或自訂錯誤類別，以便在 views.py 中捕捉
        raise ValueError("提示詞和圖片資料為必填項。")
    
    # 將 image_data 轉換為 BytesIO 物件
    image_stream = BytesIO(image_data)
    
    # 這裡可以根據需要調整要傳入的模型和參數
    gemini_input = [Image.open(image_stream),prompt_text]
    
    try:
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GOOGLE_API_KEY not set in environment")
        client = genai.Client(
            api_key=api_key,
        )
        safety_settings = [
            {
                "category": HarmCategory.HARM_CATEGORY_HARASSMENT,
                "threshold": HarmBlockThreshold.BLOCK_NONE,
            },
            {
                "category": HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                "threshold": HarmBlockThreshold.BLOCK_NONE,
            },
            {
                "category": HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                "threshold": HarmBlockThreshold.BLOCK_NONE,
            },
            {
                "category": HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                "threshold": HarmBlockThreshold.BLOCK_NONE,
            },
        ]
        response = client.models.generate_content(
            model="gemini-2.5-flash-image-preview",
            contents=gemini_input,
            config=GenerateContentConfig(
                safety_settings=safety_settings,
                response_modalities=[Modality.TEXT, Modality.IMAGE]
            )
        )
    except Exception as e:
        print(f"AI 場景生成失敗: {e}")
        # 回傳一個空的列表或包含錯誤訊息的列表，以便前端處理
        return None
    
    if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
        for part in response.candidates[0].content.parts:
            print("part:", part)
            if part.text is not None:
                print(part.text)
                # return_object.append(["text", part.text])
            if part.inline_data is not None:
                image = Image.open(BytesIO(part.inline_data.data))

                image_dir_absolute = os.path.join('media/images/scenes')
                os.makedirs(image_dir_absolute, exist_ok=True)
                # 獲取當前的時間
                timestamp = int(time.time())
                filename = f"generate_scene_output_{timestamp}.jpg"
                filepath = os.path.join(image_dir_absolute, filename)
                print(f'圖片儲存路徑:{filepath}')
                image.save(filepath)

                return filename
            
        return None

def generate_ai_prompt(prompt_text: str, image_data: bytes) -> str:
    """
    接收前端發來的圖片與提示詞，並呼叫 Gemini API 進行圖片合成。
    """
    if not prompt_text or not image_data:
        # 使用 HTTPException 或自訂錯誤類別，以便在 views.py 中捕捉
        raise ValueError("提示詞和圖片資料為必填項。")
    
    # 將 image_data 轉換為 BytesIO 物件
    image_stream = BytesIO(image_data)
    
    # 這裡可以根據需要調整要傳入的模型和參數
    gemini_input = [Image.open(image_stream),prompt_text]
    
    try:
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GOOGLE_API_KEY not set in environment")
        
        generativeai.configure(api_key=api_key)
        
        model = generativeai.GenerativeModel('gemini-2.5-flash-lite')
        
        response = model.generate_content(gemini_input)

    except Exception as e:
        print(f"AI 提示詞生成失敗: {e}")
        return None
    
    if response.text:
        try:
            # 清理並解析 Gemini 回傳的 JSON 字串
            cleaned_text = response.text.strip().replace('```json', '').replace('```', '')
            
            prompt_data = json.loads(cleaned_text)

            print(prompt_data)
            return prompt_data
        
        except json.JSONDecodeError as e:
            print(f"解析 AI 回傳的 JSON 失敗: {e}")
            print(f"原始回傳文字: {response.text}")
            return None
        
    return None