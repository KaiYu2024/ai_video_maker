# story/views.py

from django.shortcuts import render
import os, json, base64, time, uuid, requests
from pathlib import Path
from urllib.parse import urlparse, unquote
from dotenv import load_dotenv
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings

import google.genai as genai


# 共用本地工具：只從 utils 匯入，避免循環
from .utils import (
    parse_scene_filename, resolve_sora_frames, image_to_base64, download_minimax_video,
    download_sora_video, guess_mime_type, sanitize_story_theme
)


def story_tool_view(request):
    return render(request, 'projects/story.html')

import subprocess
import tempfile
@csrf_exempt
def generate_full_story_video(request):
    """
    合併單場景短片成為完整故事影片。
    - 會針對每個場景取出最新的影片檔案
    - 若前端有提供影片列表則以該列表為主，避免主題變更後找不到檔案
    - 已修正：
        * ffmpeg 合併後長度異常（重算 PTS）
        * Windows cp950 解碼錯誤
    """
    if request.method != "POST":
        return JsonResponse({"error": "僅支援 POST 請求"}, status=405)

    try:
        data = json.loads(request.body.decode("utf-8"))
        story_theme = data.get("storyTheme")
        if not story_theme:
            return JsonResponse({"error": "缺少 storyTheme"}, status=400)

        safe_theme = sanitize_story_theme(story_theme)
        video_dir = Path(settings.MEDIA_ROOT) / "story" / "video"
        if not video_dir.exists():
            return JsonResponse({"error": "尚未產出任何影片檔案"}, status=404)

        base_media_root = Path(settings.MEDIA_ROOT).resolve()

        def _safe_join(relative_path: str):
            if not relative_path:
                return None
            candidate = (base_media_root / Path(relative_path)).resolve()
            try:
                candidate.relative_to(base_media_root)
            except ValueError:
                return None
            return candidate

        def resolve_clip_path(url: str):
            if not url:
                return None
            parsed = urlparse(url)
            raw_path = unquote(parsed.path if parsed.scheme else url).strip()
            if not raw_path:
                return None

            media_url = settings.MEDIA_URL or ''
            potential_relatives = []

            if media_url:
                normalized_media = media_url if media_url.startswith('/') else f"/{media_url}"
                if not normalized_media.endswith('/'):
                    normalized_media = f"{normalized_media}/"
                if raw_path.startswith(normalized_media):
                    potential_relatives.append(raw_path[len(normalized_media):])
                else:
                    stripped = normalized_media.strip('/')
                    if stripped and stripped in raw_path:
                        idx = raw_path.find(stripped)
                        if idx != -1:
                            potential_relatives.append(raw_path[idx + len(stripped):].lstrip('/'))

            if raw_path.startswith('/'):
                potential_relatives.append(raw_path.lstrip('/'))
            else:
                potential_relatives.append(raw_path)

            for rel in potential_relatives:
                rel = rel.lstrip('\\/')
                if not rel:
                    continue
                candidate = _safe_join(rel)
                if candidate and candidate.exists():
                    return candidate

            absolute_candidate = Path(raw_path)
            if absolute_candidate.exists():
                try:
                    absolute_candidate.relative_to(base_media_root)
                except ValueError:
                    return None
                return absolute_candidate
            return None

        latest_by_scene = {}
        orphan_payload_paths = []

        # === 收集候選影片 ===
        video_clips = data.get("videoClips") or []
        if isinstance(video_clips, list):
            for clip in video_clips:
                if isinstance(clip, dict):
                    clip_url = clip.get("url") or clip.get("videoUrl")
                    explicit_path = clip.get("videoPath") or clip.get("path")
                    scene_idx = clip.get("sceneId")
                else:
                    clip_url = clip
                    explicit_path = None
                    scene_idx = None

                resolved_path = None
                if explicit_path:
                    candidate = Path(str(explicit_path)).resolve()
                    if candidate.exists():
                        try:
                            candidate.relative_to(base_media_root)
                            resolved_path = candidate
                        except ValueError:
                            resolved_path = None
                if resolved_path is None and clip_url:
                    resolved_path = resolve_clip_path(str(clip_url))

                if resolved_path is None or not resolved_path.exists():
                    continue

                try:
                    parsed_idx = int(scene_idx) if scene_idx is not None else None
                except (TypeError, ValueError):
                    parsed_idx = None

                if parsed_idx is None:
                    parsed = parse_scene_filename(resolved_path)
                    parsed_idx = parsed[1] if parsed else None

                if parsed_idx is None:
                    orphan_payload_paths.append(resolved_path)
                    continue

                current = latest_by_scene.get(parsed_idx)
                if (current is None) or (resolved_path.stat().st_mtime > current.stat().st_mtime):
                    latest_by_scene[parsed_idx] = resolved_path

        entries = []
        for path in video_dir.glob(f"{safe_theme}-scene_*.mp4"):
            parsed = parse_scene_filename(path)
            if not parsed:
                continue
            _, index = parsed
            entries.append((index, path))

        for index, path in entries:
            existing = latest_by_scene.get(index)
            if (existing is None) or (path.stat().st_mtime > existing.stat().st_mtime):
                latest_by_scene[index] = path

        if not latest_by_scene and not orphan_payload_paths:
            return JsonResponse({"error": "沒有找到可合併的影片"}, status=404)

        ordered_files = []
        seen_paths = set()

        def push_file(target: Path):
            resolved = str(target.resolve())
            if resolved not in seen_paths:
                ordered_files.append(target)
                seen_paths.add(resolved)

        for idx in sorted(latest_by_scene.keys()):
            push_file(latest_by_scene[idx])

        for extra_path in sorted(orphan_payload_paths, key=lambda item: item.stat().st_mtime):
            push_file(extra_path)

        if not ordered_files:
            return JsonResponse({"error": "沒有找到可合併的影片"}, status=404)

        files = ordered_files

        print("\n=== Merge Candidates ===")
        for idx in sorted(latest_by_scene.keys()):
            path_obj = latest_by_scene[idx]
            print(f"  Scene {idx}: {path_obj.name} (mtime {time.ctime(path_obj.stat().st_mtime)})")
        for path_obj in orphan_payload_paths:
            print(f"  Extra: {path_obj.name} (mtime {time.ctime(path_obj.stat().st_mtime)})")
        print("==========================\n")

        # === 建立 concat list ===
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", suffix=".txt") as handle:
            for clip_path in files:
                handle.write(f"file '{clip_path.resolve().as_posix()}'\n")
            list_path = Path(handle.name)

        # === 版本化輸出檔名 ===
        import re
        existing_files = sorted(video_dir.glob(f"{safe_theme}_full_v*.mp4"))
        last_version = 0
        for f in existing_files:
            match = re.search(r"_v(\d+)\.mp4$", f.name)
            if match:
                last_version = max(last_version, int(match.group(1)))
        new_version = last_version + 1

        output_name = f"{safe_theme}_full_v{new_version}.mp4"
        output_path = video_dir / output_name

        # === ffmpeg 合併執行 ===
        try:
            primary_command = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-fflags", "+genpts",
                "-f", "concat", "-safe", "0",
                "-i", str(list_path),
                "-c", "copy",
                "-movflags", "+faststart",
                "-avoid_negative_ts", "make_zero",
                str(output_path),
            ]
            result = subprocess.run(
                primary_command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore"
            )
            if result.returncode != 0:
                fallback_command = [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-f", "concat", "-safe", "0",
                    "-i", str(list_path),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-an",
                    "-movflags", "+faststart",
                    "-avoid_negative_ts", "make_zero",
                    str(output_path),
                ]
                result = subprocess.run(
                    fallback_command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="ignore"
                )
                if result.returncode != 0:
                    raise RuntimeError(result.stderr.strip() or "ffmpeg 合併失敗")
        finally:
            try:
                list_path.unlink()
            except FileNotFoundError:
                pass

        media_url = f"{settings.MEDIA_URL}story/video/{output_name}"
        media_url = f"{settings.MEDIA_URL}story/video/{output_name}"
        print(f"✅ 合併完成，輸出檔案: {output_name}")

        return JsonResponse({
            "success": True,
            "videoUrl": media_url,
            "videoPath": str(output_path),
            "mergedCount": len(files),
        })

    except Exception as e:
        error_message = f"處理故事影片合併時發生錯誤: {e}"
        print("❌", error_message)
        return JsonResponse({"error": error_message}, status=500)



