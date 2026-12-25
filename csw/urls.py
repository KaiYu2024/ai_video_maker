"""
URL configuration for csw project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.menu, name='menu')
Class-based views
    1. Add an import:  from other_app.views import menu
    2. Add a URL to urlpatterns:  path('', menu.as_view(), name='menu')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include 
from demo.views import demo_view
from django.urls import path
from csw.views import menu,home
from accounts.views import user_login, user_logout
from django.conf import settings
from django.conf.urls.static import static




urlpatterns = [
    path('admin/', admin.site.urls),
    path('demo/', demo_view), # Include demo app URLs
    path("", menu, name="menu"),
    path("home", home, name="home"),
    path("login/", user_login, name="login"),
    path("accounts/login/", user_login, name="login"),
    path("logout/", user_logout, name="logout"),  
    path("accounts/logout/", user_logout, name="logout"),  
    path('', include('core.urls')),  # 首頁
    path('accounts/', include('django.contrib.auth.urls')),  # 登入/登出  
    path('project/', include('projects.urls')),   
    path('photo/', include('photo.urls')),
    path('project/story/', include('story.urls')),
]
# 在開發環境下提供媒體檔案服務
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)