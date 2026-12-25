from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .forms import LLMProjectForm
from .models import LLMProject, ProjectDocument
from django.db.models import Q
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_POST
from django.template.loader import render_to_string
import re
import requests
from requests.exceptions import SSLError
from bs4 import BeautifulSoup
import os
import io
import json
import zipfile
from django.utils import timezone
from .llm import call_gemini, call_gemini_image, call_sora_video,call_sora_text_video,call_gemini_video
from .retriever import search_similar_docs

import base64

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

import time
import os
from datetime import datetime
from django.conf import settings
import tempfile

from google import genai
from google.genai import types


@login_required
def short(request):

    """
    popup 頁面：顯示問題輸入框 + 範例提示詞清單
    """
    pk = 5 #短影音的專案代碼
    obj = get_object_or_404(LLMProject, pk=pk)
    examples_raw = getattr(obj, "example_prompts", "") or ""
    # 把例子逐行拆成 list，忽略空行
    examples = [line.strip() for line in examples_raw.splitlines() if line.strip()]
    return render(request, "projects/short.html", {"obj": obj, "examples": examples})    
    #return render(request, "projects/short.html", {"params": {}})


    