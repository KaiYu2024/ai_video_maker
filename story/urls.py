from django.urls import path
from . import views
from . import llm  

urlpatterns = [
    path('generate_script/', llm.generate_script, name='story_generate_script'),
    path('generate_scene_image/', llm.generate_scene_image, name='story_generate_scene_image'),
    path('generate_video/', llm.generate_video, name='story_generate_video'),
    path('generate_full_story_video/', views.generate_full_story_video, name='story_generate_full_story_video'),
]