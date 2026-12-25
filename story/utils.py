# story/utils.py
import os, base64, uuid, requests, mimetypes
from pathlib import Path
from django.conf import settings

def sanitize_story_theme(theme):
    sanitized = "".join(ch for ch in (theme or "") if ch.isalnum() or ch.isspace()).strip().replace(" ", "-")[:50]
    return sanitized or "untitled-story"


def parse_scene_filename(path_obj):
    stem = path_obj.stem
    if "-scene_" not in stem:
        return None
    prefix, remainder = stem.split("-scene_", 1)
    digits = []
    for char in remainder:
        if char.isdigit():
            digits.append(char)
        else:
            break
    if not digits:
        return None
    try:
        return prefix, int("".join(digits))
    except ValueError:
        return None

def collect_story_scene_images(safe_theme):
    scene_dir = Path(settings.MEDIA_ROOT) / "story" / "scene"
    if not scene_dir.exists():
        return []
    entries = []
    pattern_prefix = f"{safe_theme}-scene_"
    for path_obj in scene_dir.iterdir():
        if not path_obj.is_file():
            continue
        if not path_obj.name.startswith(pattern_prefix):
            continue
        parsed = parse_scene_filename(path_obj)
        if not parsed:
            continue
        _, index = parsed
        entries.append((index, path_obj))
    return sorted(entries, key=lambda item: item[0])

def resolve_sora_frames(story_theme, scene_id, first_path, last_path):
    first = Path(first_path) if first_path else None
    second = Path(last_path) if last_path else None
    if first and not first.exists():
        raise FileNotFoundError(f"Scene image not found: {first}")
    if second and not second.exists():
        second = None
    if (second is None or not second.exists()) and story_theme:
        safe_theme = sanitize_story_theme(story_theme)
        entries = collect_story_scene_images(safe_theme)
        for index, path_obj in entries:
            if index == scene_id + 1:
                second = path_obj
                break
    return first, second

def guess_mime_type(path_obj):
    mime, _ = mimetypes.guess_type(str(path_obj))
    return mime or "image/png"


def image_to_base64(filepath: str) -> str | None:
    try:
        with open(filepath, "rb") as f:
            encoded_string = base64.b64encode(f.read()).decode('utf-8')
            return f"data:image/png;base64,{encoded_string}"
    except FileNotFoundError:
        print(f"❌ 錯誤: 找不到圖片檔案於 {filepath}")
        return None
    except Exception as e:
        print(f"❌ 讀取或編碼圖片時發生錯誤: {e}")
        return None

def _download_video_generic(url: str, story_theme: str, scene_id: int, subdir: str = "video", headers=None):
    video_dir = Path(settings.MEDIA_ROOT) / "story" / subdir
    video_dir.mkdir(parents=True, exist_ok=True)
    safe = sanitize_story_theme(story_theme)
    filename = f"{safe}-scene_{scene_id}-{uuid.uuid4().hex[:8]}.mp4"
    target = video_dir / filename
    resp = requests.get(url, headers=headers, stream=True, timeout=120)
    resp.raise_for_status()
    with open(target, "wb") as h:
        for chunk in resp.iter_content(8192):
            if chunk:
                h.write(chunk)
    media_url = f"{settings.MEDIA_URL}story/{subdir}/{filename}"
    return str(target), media_url

def download_minimax_video(url: str, story_theme: str, scene_id: int, headers=None):
    return _download_video_generic(url, story_theme, scene_id, "video", headers=headers)

def download_sora_video(url: str, story_theme: str, scene_id: int, headers=None):
    return _download_video_generic(url, story_theme, scene_id, "video", headers=headers)
