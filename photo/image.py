import os
import json
from PIL import Image, ImageEnhance
# --- 針對 Pillow 10.0.0+ 版本的緊急修正 ---
# Image.ANTIALIAS 常數在 Pillow 10.0.0 中已被移除。
# MoviePy 可能仍在使用它，因此我們將其加回並指向新的等效項目。
if not hasattr(Image, 'ANTIALIAS'):
    Image.ANTIALIAS = Image.Resampling.LANCZOS


from io import BytesIO
from azure.ai.vision.imageanalysis import ImageAnalysisClient
from azure.ai.vision.imageanalysis.models import VisualFeatures
from azure.core.credentials import AzureKeyCredential
from PIL import Image
import concurrent.futures

def apply_style_to_image(images, style_name: str):
    """根據風格名稱調整圖片的亮度、對比和飽和度。"""
    
    # 假設你已經將上述 JSON 內容儲存在 styles.json 檔案中
    with open('static/styles.json', 'r', encoding='utf-8') as f:
        STYLES = json.load(f)

    styled_images = []
    styles_key = {'vintage':'暖色調復古','bw':'柔和日系','vibrant':'冷色調電影感'}
    
    try:    
        style_data = STYLES.get(styles_key.get(style_name))
        if not style_data:
            print(f"警告: 找不到 '{style_name}' 風格檔，將使用原始圖片。")
            return images
        
        for image in images:

            # 確保圖片是 RGB 模式，以便分通道處理
            if image.mode != 'RGB':
                image = image.convert('RGB')

            # 先進行亮度、對比和飽和度的增強
            enhancements = style_data.get('enhancements', {})
            if 'Color' in enhancements:
                enhancer = ImageEnhance.Color(image)
                image = enhancer.enhance(enhancements['Color'])
            
            if 'Contrast' in enhancements:
                enhancer = ImageEnhance.Contrast(image)
                image = enhancer.enhance(enhancements['Contrast'])
            
            if 'Brightness' in enhancements:
                enhancer = ImageEnhance.Brightness(image)
                image = enhancer.enhance(enhancements['Brightness'])
            
            # 接著進行 RGB 通道調整
            rgb_adjustments = style_data.get('rgb_adjustments', {})
            if rgb_adjustments:
                # 分離 RGB 通道
                r, g, b = image.split()

                # 根據 JSON 中的參數調整每個通道
                if 'R' in rgb_adjustments:
                    r = r.point(lambda i: i * rgb_adjustments['R'])
                if 'G' in rgb_adjustments:
                    g = g.point(lambda i: i * rgb_adjustments['G'])
                if 'B' in rgb_adjustments:
                    b = b.point(lambda i: i * rgb_adjustments['B'])

                # 合併回新圖片
                image = Image.merge('RGB', (r, g, b))

            styled_images.append(image)
            

        return styled_images
    
    except Exception as e:
        # 記錄詳細錯誤以方便除錯
        print(f"設定濾鏡錯誤: {e}")
        return styled_images

# 定義不同比例對應的標準影片解析度
TARGET_RESOLUTIONS = {
    '16:9': (1920, 1080), # Full HD
    '9:16': (1080, 1920), # 垂直影片
    '1:1': (1080, 1080),  # 社群媒體正方形
    '4:3': (1440, 1080), # 傳統比例
    '3:4': (1080, 1440), # 垂直比例
}
# 如果遇到未定義的比例，使用預設值
DEFAULT_RESOLUTION = (1920, 1080)

def _process_one_image(args):
    """
    這是一個輔助函式，負責處理單一圖片的完整裁切與縮放流程。
    這是將會在每個執行緒中獨立運行的工作單元。
    """
    image, ratio_str, image_client, target_resolution = args
    
    try:
        w, h = map(int, ratio_str.split(':'))
        target_aspect_ratio = w / h
    except:
        ratio_str = '16:9'
        target_aspect_ratio = 16 / 9

    AZURE_MIN_ASPECT_RATIO, AZURE_MAX_ASPECT_RATIO = 0.75, 1.8
    api_aspect_ratio = target_aspect_ratio if AZURE_MIN_ASPECT_RATIO <= target_aspect_ratio <= AZURE_MAX_ASPECT_RATIO else 1.0

    intermediate_crop = image
    try:
        print(f"--- 正在為一張圖片呼叫 Azure API (比例: {api_aspect_ratio:.2f}) ---")
        image_bytes = BytesIO()
        image.save(image_bytes, format='JPEG')
        image_bytes.seek(0)
        
        analysis_result = image_client.analyze(
            image_bytes,
            visual_features=[VisualFeatures.SMART_CROPS],
            smart_crops_aspect_ratios=[api_aspect_ratio]
        )

        if analysis_result.smart_crops and len(analysis_result.smart_crops) > 0:
            box = analysis_result.smart_crops.list[0].bounding_box
            intermediate_crop = image.crop((box.x, box.y, box.x + box.width, box.y + box.height))
        else:
            print("警告: Azure 智慧裁切失敗，將使用原始圖片進行中央裁切。")

    except Exception as e:
        print(f"Azure API 呼叫失敗: {e}，將使用原始圖片進行中央裁切。")

    current_ratio = intermediate_crop.width / intermediate_crop.height
    if abs(current_ratio - target_aspect_ratio) > 0.01:
        source_width, source_height = intermediate_crop.size
        if current_ratio > target_aspect_ratio:
            new_height = source_height
            new_width = int(target_aspect_ratio * new_height)
            left = (source_width - new_width) / 2
            top = 0
        else:
            new_width = source_width
            new_height = int(new_width / target_aspect_ratio)
            left = 0
            top = (source_height - new_height) / 2
        
        cropped_img = intermediate_crop.crop((left, top, left + new_width, top + new_height))
    else:
        cropped_img = intermediate_crop

    final_image = cropped_img.resize(target_resolution, Image.Resampling.LANCZOS)
    return final_image


def smart_crop_image(images, ratio_str: str = '16:9')-> list:
    """
    使用並行的 ThreadPoolExecutor 來加速 Azure 智慧裁切，然後將所有圖片統一縮放到標準解析度。
    """
    image_client = ImageAnalysisClient(
        credential=AzureKeyCredential(os.getenv("AZURE_VISION_API_KEY")),
        endpoint=os.getenv("AZURE_VISION_ENDPOINT"),
        region=os.getenv("AZURE_VISION_REGION"),
    )

    target_resolution = TARGET_RESOLUTIONS.get(ratio_str, DEFAULT_RESOLUTION)
    
    # 為每個並行任務準備參數
    tasks = [(image, ratio_str, image_client, target_resolution) for image in images]

    processed_images = []
    # 使用 ThreadPoolExecutor 來並行執行所有圖片的處理任務
    # max_workers 預設會使用一個合理的數量，您也可以手動指定
    with concurrent.futures.ThreadPoolExecutor() as executor:
        print(f"--- 開始使用多執行緒並行處理 {len(images)} 張圖片 ---")
        # executor.map 會將 tasks 中的每個項目分配給一個執行緒去執行 _process_one_image 函式
        # 它會按照原始順序返回結果
        results_iterator = executor.map(_process_one_image, tasks)
        processed_images = list(results_iterator) # 將結果從迭代器轉換為列表
    
    print("--- 所有圖片處理完成 ---")
    return processed_images


