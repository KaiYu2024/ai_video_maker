from django.urls import path
from . import views

urlpatterns = [
    # ask ai prompt
    path("edit/<int:pk>/generate_prompt", views.photo_generate_prompt_api, name="photo_generate_prompt_api"),
    # photo
    path("edit/<int:pk>/generate_scene", views.photo_generate_scene_api, name="photo_generate_scene_api"),
    # video
    path("edit/<int:pk>/generate_video", views.generate_video_api, name="generate_video_api"),
    # Sora
    path("edit/<int:pk>/generate_video_sora", views.photo_generate_video_api_sora, name="photo_generate_video_api_sora"),
    # Gemini
    path("edit/<int:pk>/generate_video_gemini", views.photo_generate_video_api_gemini, name="photo_generate_video_api_gemini"),
]