// ✨ --- 全域變數與 DOM 元素 ---
const csrfToken = document.querySelector('[name=csrfmiddlewaretoken]').value;
        const imageUpload = document.getElementById('image-upload');
        const referenceImagePreview = document.getElementById('reference-image-preview');
        const referencePlaceholder = document.getElementById('reference-placeholder');
        const fileStatus = document.getElementById('file-status');
        const directionSelect = document.getElementById('direction');
        const ratioSelect = document.getElementById('ratio');
        const generateScriptBtn = document.getElementById('generate-script-btn');
        const scriptContent = document.getElementById('script-content');
        const sceneContainer = document.getElementById('scene-container');
        const loader = document.getElementById('loader');
        const errorMessage = document.getElementById('error-message');
        const plotTextarea = document.getElementById('plot-text');
        const characterTextarea = document.getElementById('character-text');
        const imagePreviewModal = document.getElementById('imagePreviewModal');
        const previewImageElement = document.getElementById('previewImg');
        const videoPreviewModal = document.getElementById('videoPreviewModal');
        const previewVideoElement = document.getElementById('previewVideo');
        const errorPopup = document.getElementById('error-popup');
        const errorPopupTitle = document.getElementById('error-popup-title');
        const errorPopupMessage = document.getElementById('error-popup-message');
        const errorPopupClose = document.getElementById('error-popup-close');
        
        if (errorPopupTitle) {
            errorPopupTitle.textContent = '\u932F\u8AA4\u901A\u77E5';
        }

        if (errorPopupClose) {
            errorPopupClose.textContent = '\u6211\u77E5\u9053\u4E86';
        }
        
        
        let originalFile = null;
        let originalCharacterRefBase64 = null; 
        let sceneImagePaths = {};
        let globalModelSelection = '';

        // ✨ --- 初始化 ---
        window.addEventListener('DOMContentLoaded', () => {
            for (let i = 1; i <= 5; i++) {
                sceneContainer.appendChild(createSceneBlock(i));
            }
            sceneContainer.appendChild(createStoryVideoButton());
            const storyVideoBtn = document.getElementById('generate-story-video-btn');
            if (storyVideoBtn) {
                storyVideoBtn.addEventListener('click', handleGenerateStoryVideo);
            }
            const primaryModelSelect = document.getElementById('model-select-1');
            if (primaryModelSelect) {
                globalModelSelection = primaryModelSelect.value;
                primaryModelSelect.addEventListener('change', (event) => {
                    globalModelSelection = event.target.value;
                    syncSecondaryModelSelectors(globalModelSelection);
                });
            }
            syncSecondaryModelSelectors(globalModelSelection);
        });

        // ✨ --- 事件監聽 ---
        imageUpload.addEventListener('change', handleImageUpload);
        directionSelect.addEventListener('change', processAndPreviewImage);
        ratioSelect.addEventListener('change', processAndPreviewImage);
        generateScriptBtn.addEventListener('click', handleGenerateScript);
        sceneContainer.addEventListener('click', handleSceneActions);
        sceneContainer.addEventListener('change', handleDurationCheckbox);


        // ✨ --- 功能函式 ---

        function handleDurationCheckbox(event) {
            if (!event.target.classList.contains('duration-checkbox')) return;
            
            const checkbox = event.target;
            const sceneId = checkbox.dataset.sceneId;
            const allCheckboxes = document.querySelectorAll(`input[name="duration-${sceneId}"]`);

            if (checkbox.checked) {
                allCheckboxes.forEach(cb => {
                    if (cb !== checkbox) {
                        cb.checked = false;
                    }
                });
            } else {
                const checkedCount = Array.from(allCheckboxes).filter(cb => cb.checked).length;
                if (checkedCount === 0) {
                    document.querySelector(`input[name="duration-${sceneId}"][value="5"]`).checked = true;
                }
            }
        }

        function handleImageUpload(event) {
            const file = event.target.files[0];
            if (file) {
                fileStatus.textContent = ` `;
                originalFile = file;
                processAndPreviewImage();
            } else {
                fileStatus.textContent = '';
                referencePlaceholder.classList.remove('hidden');
                referenceImagePreview.classList.add('hidden');
                originalFile = null;
                originalCharacterRefBase64 = null;
            }
        }

        async function processAndPreviewImage() {
            if (!originalFile) return;
            const direction = directionSelect.value;
            const ratioStr = ratioSelect.value;
            const [w, h] = ratioStr.split(':').map(Number);
            let targetAspect = w / h;
            if (direction === '直向' && w !== h) targetAspect = h / w;

            const image = new Image();
            image.src = URL.createObjectURL(originalFile);
            
            image.onload = () => {
                const canvas = document.createElement('canvas');
                const ctx = canvas.getContext('2d');
                const { naturalWidth: originalWidth, naturalHeight: originalHeight } = image;
                const originalAspect = originalWidth / originalHeight;

                let canvasWidth, canvasHeight;
                if (originalAspect > targetAspect) {
                    canvasWidth = originalWidth;
                    canvasHeight = originalWidth / targetAspect;
                } else {
                    canvasHeight = originalHeight;
                    canvasWidth = originalHeight * targetAspect;
                }

                canvas.width = canvasWidth;
                canvas.height = canvasHeight;
                ctx.fillStyle = 'black';
                ctx.fillRect(0, 0, canvasWidth, canvasHeight);
                const dx = (canvasWidth - originalWidth) / 2;
                const dy = (canvasHeight - originalHeight) / 2;
                ctx.drawImage(image, dx, dy, originalWidth, originalHeight);
                
                const processedDataUrl = canvas.toDataURL('image/jpeg');
                originalCharacterRefBase64 = processedDataUrl.split(',')[1];
                referenceImagePreview.src = processedDataUrl;
                referencePlaceholder.classList.add('hidden');
                referenceImagePreview.classList.remove('hidden');
                URL.revokeObjectURL(image.src);
            };
            image.onerror = () => {
                 fileStatus.textContent = '錯誤：無法讀取圖片檔案。';
                 URL.revokeObjectURL(image.src);
            }
        }

        function createSceneBlock(sceneNumber) {
            const isFiveSecondScene = sceneNumber === 1 || sceneNumber === 5;
            const fiveSecondCheckedAttr = isFiveSecondScene ? 'checked' : '';
            const tenSecondCheckedAttr = isFiveSecondScene ? '' : 'checked';
            const isPrimaryModelSelector = sceneNumber === 1;
            const modelSelectDisabledAttr = isPrimaryModelSelector ? '' : 'disabled';
            const modelPlaceholderLabel = isPrimaryModelSelector ? '請選擇模型' : '請選擇模型';

            const sceneBlock = document.createElement('div');
            sceneBlock.className = 'scene-item grid grid-cols-1 md:grid-cols-5 items-start gap-4 border-b border-gray-200 pb-6 last:border-b-0';

            sceneBlock.innerHTML = `
                <div class="col-span-1">
                    <!-- 預覽圖容器 -->
                    <div class="aspect-video bg-gray-200 rounded-lg relative overflow-hidden flex items-center justify-center">
                        <img id="scene-image-${sceneNumber}" src="" alt="場景 ${sceneNumber} 預覽" class="w-full h-full object-cover hidden" data-path=""/>
                        <div id="scene-placeholder-${sceneNumber}" class="absolute inset-0 flex items-center justify-center text-center p-2">場景 ${sceneNumber} 預覽圖</div>

                        <!-- 場景圖 Loader -->
                        <div id="image-loader-${sceneNumber}" class="absolute inset-0 bg-white/80 flex flex-col items-center justify-center hidden z-10">
                            <div class="image-loader"></div>
                            <p class="mt-2 text-sm text-gray-700">正在生成場景圖...</p>
                        </div>

                        <!-- 短片 -->
                        <video id="scene-video-${sceneNumber}" 
                            controls 
                            class="absolute inset-0 w-full h-full object-cover hidden rounded-lg shadow-lg scale-105">
                        </video>

                        <!-- 短片 Loader -->
                        <div id="video-loader-${sceneNumber}" class="absolute inset-0 bg-black/80 flex flex-col items-center justify-center text-white hidden">
                            <div class="video-loader-spinner"></div>
                            <p class="mt-2 text-sm">正在生成短片...</p>
                        </div>
                    </div>

                    <!-- 場景圖 / 場景短片按鈕 -->
                    <div class="flex flex-col items-center justify-center mt-3 gap-2">
                        <!-- 場景圖按鈕（生成圖片後顯示） -->
                        <button id="scene-view-btn-${sceneNumber}" 
                                class="scene-view-btn flex items-center gap-2 px-4 py-2 bg-gray-100 text-gray-700 rounded-lg shadow-sm hover:bg-gray-200 hidden transition"
                                type="button"
                                data-scene-id="${sceneNumber}">
                            <img src="/static/view.svg" alt="View icon" class="w-5 h-5 opacity-80">
                            <span class="font-medium">場景圖</span>
                        </button>

                        <!-- 場景短片按鈕（影片生成後顯示） -->
                        <button id="scene-video-btn-${sceneNumber}"
                                class="scene-video-btn flex items-center gap-2 px-4 py-2 bg-gray-100 text-gray-700 rounded-lg shadow-sm hover:bg-gray-200 hidden transition"
                                type="button"
                                data-scene-id="${sceneNumber}">
                            <img src="/static/view.svg" alt="Video icon" class="w-5 h-5 opacity-80">
                            <span class="font-medium">場景短片</span>
                        </button>
                    </div>
                </div>

                <div class="col-span-1 md:col-span-4 space-y-3">
                    <textarea id="scene-content-${sceneNumber}" class="w-full p-3 border border-gray-300 rounded-lg resize-y focus:outline-none focus:ring-2 focus:ring-indigo-500 scene-content" rows="6" placeholder="動作描述: &#10;場景描述:"></textarea>
                    
                    <div class="flex flex-col md:flex-row justify-between items-center gap-4">
                        <div class="w-full text-red-500 text-sm">
                            <div id="image-error-message-${sceneNumber}" class="hidden"></div>
                            <div id="video-error-message-${sceneNumber}" class="hidden"></div>
                        </div>
                        
                        <div class="flex items-center gap-2 flex-shrink-0 w-full md:w-auto">
                            <button class="generate-image-btn px-4 py-2 bg-blue-600 text-white font-semibold rounded-lg hover:bg-blue-700 transition-colors shadow-sm" data-scene-id="${sceneNumber}">
                                生成場景圖
                            </button>
                            <button class="generate-video-btn px-4 py-2 bg-green-600 text-white font-semibold rounded-lg hover:bg-green-700 transition-colors shadow-sm" data-scene-id="${sceneNumber}">
                                生成短片
                            </button>
                            <select id="model-select-${sceneNumber}" class="model-select border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500" data-scene-id="${sceneNumber}" ${modelSelectDisabledAttr}>
                                <option value="" selected>${modelPlaceholderLabel}</option>
                                <option value="sora">Sora</option>
                                <option value="hailuo-02">Hailuo-02</option>
                            </select>
                            <div class="flex items-center gap-2 text-sm flex-shrink-0">
                                <label class="flex items-center gap-1 cursor-pointer">
                                    <input type="checkbox" name="duration-${sceneNumber}" value="5" class="duration-checkbox rounded text-indigo-600" data-scene-id="${sceneNumber}" ${fiveSecondCheckedAttr}> 5s
                                </label>
                                <label class="flex items-center gap-1 cursor-pointer">
                                    <input type="checkbox" name="duration-${sceneNumber}" value="10" class="duration-checkbox rounded text-indigo-600" data-scene-id="${sceneNumber}" ${tenSecondCheckedAttr}> 10s
                                </label>
                            </div>
                        </div>
                    </div>
                </div>
            `;

            return sceneBlock;
        }


        function createStoryVideoButton() {
            const wrapper = document.createElement('div');
            wrapper.className = 'flex flex-col items-center pt-6 gap-2';
            wrapper.innerHTML = `
                <button id="generate-story-video-btn" class="px-6 py-3 bg-purple-600 text-white font-semibold rounded-full shadow-md hover:bg-purple-700 transition-colors">
                    產生故事影片
                </button>
                <p id="story-video-status" class="text-sm text-gray-600 hidden"></p>
            `;
            return wrapper;
        }

        function syncSecondaryModelSelectors(modelValue) {
            const selectors = document.querySelectorAll('.model-select[data-scene-id]');
            selectors.forEach(select => {
                if (select.dataset.sceneId !== '1') {
                    select.value = modelValue || '';
                }
            });
        }

        function focusPrimaryModelSelector() {
            const primarySelector = document.getElementById('model-select-1');
            if (primarySelector) {
                primarySelector.focus();
            }
        }

        async function handleGenerateStoryVideo() {
            const statusElement = document.getElementById('story-video-status');
            const messageElement = document.getElementById('story-video-message');
            if (!statusElement) return;

            const storyTheme = plotTextarea.value.trim() || "untitled-story";

            // 顯示處理中
            statusElement.textContent = "正在合併場景影片，請稍候...";
            statusElement.classList.remove("hidden");
            if (messageElement) messageElement.classList.add("hidden");

            try {
                const response = await fetch("/project/story/generate_full_story_video/", {
                    method: "POST",
                    headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                    body: JSON.stringify({ storyTheme })
                });

                const result = await response.json();
                if (!response.ok || !result.success) {
                    throw new Error(result.error || `伺服器錯誤: ${response.status}`);
                }

                // 成功後顯示訊息
                statusElement.textContent = "";
                statusElement.classList.add("hidden");
                if (messageElement) {
                    messageElement.classList.remove("hidden");
                }

                // 顯示影片播放器
                const parentWrapper = statusElement.parentNode;
                const existingPreview = document.getElementById("story-video-preview-wrapper");
                if (existingPreview) {
                    existingPreview.remove();
                }

                const videoContainer = document.createElement("div");
                videoContainer.id = "story-video-preview-wrapper";
                videoContainer.className = "w-full mt-4 flex flex-col items-center gap-3";
                videoContainer.innerHTML = `
                    <video controls class="w-full rounded-lg shadow">
                        <source src="${result.videoUrl}" type="video/mp4">
                        您的瀏覽器不支援影片播放
                    </video>
                    <a href="${result.videoUrl}" download class="px-6 py-3 bg-purple-600 text-white font-semibold rounded-full shadow-md hover:bg-purple-700 transition-colors">
                        下載影片
                    </a>
                `;
                parentWrapper.appendChild(videoContainer);

            } catch (err) {
                console.error("合併故事影片失敗:", err);
                statusElement.textContent = `合併失敗：${err.message}`;
                statusElement.classList.remove("hidden");
            }
        }

            async function handleGenerateScript() {
                const plotText = plotTextarea.value.trim();
                const characterText = characterTextarea.value.trim();

                // 新劇情至少需要故事或角色設定
                if (!plotText && !characterText) {
                    showGlobalError('請至少輸入故事大綱或角色設定！');
                    return;
                }

                showLoading(true);

                const payload = {
                    character_info: characterText,
                    story_type: plotText,
                    imageData: originalCharacterRefBase64,
                };

                try {
                    const response = await fetch('/project/story/generate_script/', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                        body: JSON.stringify(payload)
                    });

                    if (!response.ok) {
                        let errorMsg = `請求失敗: ${response.status}`;
                        try {
                            const errorData = await response.json();
                            errorMsg = errorData.error || errorMsg;
                        } catch (e) {
                            // 忽略解析錯誤，維持原錯誤碼
                        }
                        throw new Error(errorMsg);
                    }

                    const result = await response.json();
                    if (result.error) {
                        throw new Error(result.error);
                    }

                    resetSceneMediaState();
                    parseAndDisplayResult(result);
                } catch (error) {
                    console.error('生成劇情時發生錯誤:', error);
                    showGlobalError('生成劇情失敗，請稍後再試。');
                } finally {
                    showLoading(false);
                }
            }

            async function handleSceneActions(event) {
                const actionButton = event.target.closest('.generate-image-btn, .generate-video-btn, .scene-video-btn');
                if (!actionButton) {
                    return;
                }

                const sceneId = Number.parseInt(actionButton.dataset.sceneId, 10);
                if (Number.isNaN(sceneId)) {
                    return;
                }

                    // === 場景短片預覽 ===
                if (actionButton.classList.contains('generate-image-btn')) {
                    const sceneContentTextarea = document.getElementById(`scene-content-${sceneId}`);
                    const fullScenePrompt = (sceneContentTextarea?.value || '').trim();
                    hideError(sceneId, 'image');

                    if (!fullScenePrompt) {
                    showError(sceneId, 'image', '請先填寫場景描述！');
                    return;
                    }

                    // 準備 payload（維持你原本行為：一律使用 Base64）
                    const payload = {
                    sceneDescription: fullScenePrompt,
                    style: document.getElementById('style').value,
                    storyTheme: plotTextarea.value.trim(),
                    sceneId: sceneId,
                    characterInfo: characterTextarea.value.trim(),
                    imageData: originalCharacterRefBase64,
                    };

                    // 🔍 從已生成的腳本中提取「場合設定」，自動帶入每個場景
                    const scriptText = document.getElementById('script-content')?.textContent || '';
                    const matchContext = scriptText.match(/場合設定[:：]\s*(.*)/);
                    const sceneContext = matchContext ? matchContext[1].trim() : '';
                    if (sceneContext) {
                        payload.sceneContext = sceneContext;
                    }
                    
                    // 服裝設定（從角色設定或腳本裡抓）
                    const matchOutfit = scriptText.match(/服裝[:：]\s*(.*)/);
                    const outfitSetting = matchOutfit ? matchOutfit[1].trim() : '';
                    if (outfitSetting) {
                        payload.outfitSetting = outfitSetting;
                    }
                    

                    if (!payload.imageData) {
                    showError(sceneId, 'image', '請先上傳一張參考圖片！');
                    return;
                    }

                    // 切換顯示狀態：顯示圖片預留、隱藏影片
                    document.getElementById(`scene-image-${sceneId}`).classList.remove('hidden');
                    document.getElementById(`scene-video-${sceneId}`).classList.add('hidden');
                    document.getElementById(`scene-placeholder-${sceneId}`).classList.remove('hidden');

                    // 呼叫生成 API
                    const imageResult = await executeImageGeneration(sceneId, payload);

                    if (imageResult && imageResult.imagePath) {
                    sceneImagePaths[sceneId] = imageResult.imagePath;
                    document.getElementById(`scene-image-${sceneId}`).dataset.path = imageResult.imagePath;
                    localStorage.setItem(`scene-image-${sceneId}`, imageResult.imagePath);
                    }
                }

                // === 生成短片（最小更動：先驗證、再鎖按鈕；僅場景一可選模型） ===
                else if (actionButton.classList.contains('generate-video-btn')) {
                    hideError(sceneId, 'video');

                    const imageElement = document.getElementById(`scene-image-${sceneId}`);

                    // ---------- PRE-CHECKS：確認必備條件 ----------
                    // 1) 確保本幕已生成場景圖
                    const imagePath = imageElement?.dataset?.path;
                    if (!imagePath) {
                        showError(sceneId, 'video', '請先生成本幕場景圖');
                        return; // 沒有參考圖就不送出請求
                    }

                    // 2) 確認影片模型已選擇
                    const modelSelect = document.getElementById(`model-select-${sceneId}`) || document.getElementById('model-select-1');
                    const selectedModel = (modelSelect?.value || '').trim();
                    if (!selectedModel) {
                        showError(sceneId, 'video', '請先選擇影片模型');
                        return; // 沒選模型不可繼續
                    }

                    // 3) 取得使用者輸入的場景描述與時長設定
                    const sceneContentTextarea = document.getElementById(`scene-content-${sceneId}`);
                    const fullScenePrompt = (sceneContentTextarea?.value || '').trim();
                    const defaultDuration = (sceneId === 1 || sceneId === 5) ? '5' : '10';
                    const durationSelection = document.querySelector(`input[name="duration-${sceneId}"]:checked`);
                    const duration = durationSelection?.value || defaultDuration; // 預設依場景決定 5s / 10s

                    // 自動帶入下一幕的場景圖做為 last frame（如無則傳遞 null）
                    const nextSceneId = sceneId + 1;
                    const nextImageElement = document.getElementById(`scene-image-${nextSceneId}`);
                    const nextImagePath = nextImageElement?.dataset?.path || null;

                    const payload = {
                    imagePath: imagePath,            // 當前場景圖
                    lastImagePath: nextImagePath,    // 下一幕場景圖（可能為 null）
                    sceneDescription: fullScenePrompt,
                    duration: duration,
                    model: selectedModel,
                    storyTheme: plotTextarea.value.trim(),
                    sceneId: sceneId,
                    };

// ---------- 現在才鎖 UI，並保證最後一定還原 ----------
                    const imageBtn = document.querySelector(`.generate-image-btn[data-scene-id="${sceneId}"]`);
                    const videoGenBtn = document.querySelector(`.generate-video-btn[data-scene-id="${sceneId}"]`);
                    const loader = document.getElementById(`video-loader-${sceneId}`);

                    const lock = () => {
                    if (imageBtn) {
                        imageBtn.disabled = true;
                        imageBtn.classList.add('opacity-50', 'cursor-not-allowed');
                        imageBtn.dataset.originalText = imageBtn.textContent;
                        imageBtn.textContent = '處理中…';
                    }
                    if (videoGenBtn) {
                        videoGenBtn.disabled = true;
                        videoGenBtn.classList.add('opacity-50', 'cursor-not-allowed');
                        videoGenBtn.dataset.originalText = videoGenBtn.textContent;
                        videoGenBtn.textContent = '生成中...';
                    }
                    if (loader) loader.classList.remove('hidden');
                    };

                    const unlock = () => {
                    if (loader) loader.classList.add('hidden');
                    if (imageBtn) {
                        imageBtn.disabled = false;
                        imageBtn.classList.remove('opacity-50', 'cursor-not-allowed');
                        if (imageBtn.dataset.originalText) imageBtn.textContent = imageBtn.dataset.originalText;
                    }
                    if (videoGenBtn) {
                        videoGenBtn.disabled = false;
                        videoGenBtn.classList.remove('opacity-50', 'cursor-not-allowed');
                        if (videoGenBtn.dataset.originalText) videoGenBtn.textContent = videoGenBtn.dataset.originalText;
                    }
                    };

                    lock();

                    try {
                    const response = await fetch('/project/story/generate_video/', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(payload),
                    });

                    if (!response.ok) {
                        let failureReason = '';
                        let formattedReason = '';
                        try {
                            const errorJson = await response.json();
                            formattedReason = extractFailureReason(errorJson);
                            if (!formattedReason) {
                                failureReason = errorJson.failure_reason || errorJson.error || '';
                            }
                        } catch {
                            const t = await response.text();
                            formattedReason = extractFailureReason(t);
                            if (!formattedReason) {
                                failureReason = t;
                            }
                        }
                        const displayMessage = formattedReason || extractFailureReason(failureReason) || "'failure_reason': 'unknown_error'";
                        throw new Error(displayMessage);
                    }

                    const result = await response.json();

                    if (result.success && result.videoUrl) {
                        const videoElement = document.getElementById(`scene-video-${sceneId}`);
                        if (videoElement) {
                        videoElement.src = result.videoUrl;
                        videoElement.dataset.path = result.videoUrl;
                        videoElement.classList.remove('hidden');
                        videoElement.load();
                        }
                        // 顯示影片時隱藏圖片
                        if (imageElement) imageElement.classList.add('hidden');

                        // 顯示「場景短片」按鈕（影片生成完成後才出現）
                        const videoBtn = document.getElementById(`scene-video-btn-${sceneId}`);
                        if (videoBtn) {
                            videoBtn.classList.remove('hidden');
                            videoBtn.dataset.videoUrl = result.videoUrl;
                        }

                        // 記錄影片 URL 到 localStorage
                        localStorage.setItem(`scene-video-${sceneId}`, result.videoUrl);

                        hideError(sceneId, 'video');
                    } else {
                        const failureMessage = extractFailureReason(result.failure_reason || result.error) || "'failure_reason': 'unknown_error'";
                        showError(sceneId, 'video', failureMessage);
                        console.error(result);
                    }
                    } catch (err) {
                    console.error('生成短片時出錯：', err);
                    const failureMessage = extractFailureReason(err?.message || err) || "'failure_reason': 'unknown_error'";
                    showError(sceneId, 'video', failureMessage);
                    } finally {
                    unlock(); // 永遠還原 UI
                    }
                }
                    // === 顯示場景短片 ===
                else if (actionButton.classList.contains('scene-video-btn')) {
                    const videoElement = document.getElementById(`scene-video-${sceneId}`);
                    const storedUrl = actionButton.dataset.videoUrl || videoElement?.src || localStorage.getItem(`scene-video-${sceneId}`);
                    if (storedUrl) {
                        window.showVideoPreview(storedUrl);
                    }
                }
            }


        // 【方案二修改】將參數改為接收單一 payload 物件
        async function executeImageGeneration(sceneId, payload) {
            const imageElement = document.getElementById(`scene-image-${sceneId}`);
            const placeholder = document.getElementById(`scene-placeholder-${sceneId}`);
            const viewBtn = document.getElementById(`scene-view-btn-${sceneId}`);

            try {
                showImageLoading(sceneId, true);

                const response = await fetch("/project/story/generate_scene_image/", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload),
                });

                const result = await response.json();

                if (result.success && result.imageUrl) {
                    // 更新圖片
                    imageElement.src = result.imageUrl;
                    imageElement.dataset.path = result.imagePath;
                    localStorage.setItem(`scene-image-${sceneId}`, result.imagePath); // ✅ 存到 localStorage
                    imageElement.classList.remove("hidden");
                    placeholder.classList.add("hidden");

                    // 顯示「檢視」按鈕
                    if (viewBtn) {
                        viewBtn.classList.remove("hidden");
                        viewBtn.onclick = () => showImagePreview(imageElement.src);
                    }

                    return result;
                } else {
                    console.error("生成場景圖失敗", result);
                    return null;
                }
            } catch (err) {
                console.error("生成場景圖 API 錯誤:", err);
                return null;
            } finally {
                showImageLoading(sceneId, false);
            }
        }

        // 【方案一修改】移除 CORS 代理，直接請求圖片 URL
        async function urlToBase64(url) {
            try {
                // 直接請求圖片的 URL，因為與網頁同源
                const response = await fetch(url);
                const blob = await response.blob();
                return new Promise((resolve, reject) => {
                    const reader = new FileReader();
                    reader.onloadend = () => resolve(reader.result.split(',')[1]);
                    reader.onerror = reject;
                    reader.readAsDataURL(blob);
                });
            } catch (error) {
                console.error("URL to Base64 轉換失敗:", error);
                // 如果失敗，則嘗試回退到原始參考圖
                return originalCharacterRefBase64;
            }
        }

        function parseAndDisplayResult(result) {
            const fullScript = result.script_content || '從後端獲取腳本失敗或內容為空。';
            scriptContent.textContent = fullScript.split('---SCENES---')[0].trim();
            
            const sceneContents = document.querySelectorAll('.scene-content');
            sceneContents.forEach(textarea => textarea.value = '');

            const sceneRegex = /場景\s*\d+\s*:([\s\S]*?)(?=場景\s*\d+\s*:|$)/g;
            const scenes = [...fullScript.matchAll(sceneRegex)];
            scenes.forEach((match, index) => {
                if (index < sceneContents.length) {
                    sceneContents[index].value = match[1].trim();
                }
            });
        }

        // --- UI 輔助函式 ---
        function showLoading(isLoading) {
            loader.classList.toggle('hidden', !isLoading);
            scriptContent.classList.toggle('hidden', isLoading);
            errorMessage.classList.add('hidden');
            generateScriptBtn.disabled = isLoading;
            generateScriptBtn.classList.toggle('opacity-50', isLoading);
        }
        
        function showImageLoading(sceneId, isLoading) {
            const loaderEl = document.getElementById(`image-loader-${sceneId}`);
            const placeholder = document.getElementById(`scene-placeholder-${sceneId}`);
            const imgEl = document.getElementById(`scene-image-${sceneId}`);
            loaderEl.classList.toggle('hidden', !isLoading);
            if (isLoading) {
                placeholder.classList.add('hidden');
                imgEl.classList.add('hidden');
            }
        }
        
        function showVideoLoading(sceneId, isLoading) {
            document.getElementById(`video-loader-${sceneId}`).classList.toggle('hidden', !isLoading);
            const placeholder = document.getElementById(`scene-placeholder-${sceneId}`);
            const imageElement = document.getElementById(`scene-image-${sceneId}`);
            const videoElement = document.getElementById(`scene-video-${sceneId}`);
            
            if (isLoading) {
                placeholder.classList.add('hidden');
                imageElement.classList.add('hidden');
                videoElement.classList.add('hidden');
            }
        }

        function showGlobalError(message) {
            scriptContent.classList.add('hidden');
            errorMessage.textContent = message;
            errorMessage.classList.remove('hidden');
        }

        function showError(sceneId, type, message) {
              const errorDivId = type === 'video' ? `video-error-message-${sceneId}` : `image-error-message-${sceneId}`;
              const errorDiv = document.getElementById(errorDivId);
              const oppositeDivId = type === 'video' ? `image-error-message-${sceneId}` : `video-error-message-${sceneId}`;
              const oppositeDiv = document.getElementById(oppositeDivId);

              if (oppositeDiv) {
                  oppositeDiv.classList.add('hidden');
              }

              if (errorDiv) {
                  errorDiv.textContent = message;
                  errorDiv.classList.remove('hidden');
              }

              handleFailurePopup(type, message);
          }
  
          function hideError(sceneId, type) {
              const errorDivId = type === 'video' ? `video-error-message-${sceneId}` : `image-error-message-${sceneId}`;
              const targetDiv = document.getElementById(errorDivId);
              if (targetDiv) {
                  targetDiv.classList.add('hidden');
              }
          }
 
          function handleFailurePopup(type, message) {
            if (!message) {
                return;
            }

            const normalizedMessage = typeof message === 'string' ? message : String(message || '');
            const failureKey = parseFailureReasonValue(normalizedMessage);

            // ✅ 同時處理 input_moderation 與 output_moderation
            if (failureKey === 'output_moderation' || failureKey === 'input_moderation') {
                showErrorPopup('請切換模型，再重新生成短片');
            } 
            else if (type === 'video' && (failureKey || normalizedMessage.trim())) {
                showErrorPopup('系統錯誤，請重試');
            }
        }
 
          function parseFailureReasonValue(message) {
              if (!message) {
                  return '';
              }
              const match = message.match(/'failure_reason'\s*:\s*'([^']+)'/);
              return match ? match[1] : '';
          }

          function showErrorPopup(message) {
              if (!errorPopup || !errorPopupMessage) {
                  return;
              }
              errorPopupMessage.textContent = message;
              errorPopup.classList.remove('hidden');
          }

          function hideErrorPopup() {
              if (!errorPopup) {
                  return;
              }
              errorPopup.classList.add('hidden');
          }

          function extractFailureReason(raw) {
              if (!raw) return '';
            if (typeof raw === 'string') {
                const match = raw.match(/'failure_reason'\s*:\s*'([^']+)'/);
                if (match) {
                    return `'failure_reason': '${match[1]}'`;
                }
                const trimmed = raw.trim();
                if (trimmed && trimmed.length < 80 && !trimmed.includes('\n')) {
                    return `'failure_reason': '${trimmed}'`;
                }
                try {
                    const parsed = JSON.parse(raw);
                    return extractFailureReason(parsed);
                } catch (_) {
                    return '';
                }
            }
            if (typeof raw === 'object' && raw !== null) {
                if (Object.prototype.hasOwnProperty.call(raw, 'failure_reason') && raw.failure_reason) {
                    return `'failure_reason': '${raw.failure_reason}'`;
                }
            }
            return '';
        }

        // 重置所有場景圖狀態並清除殘留快取
        function resetSceneMediaState() {
            sceneImagePaths = {};
            Object.keys(localStorage)
                .filter((key) => key.startsWith('scene-image-'))
                .forEach((key) => localStorage.removeItem(key));

            document.querySelectorAll('[id^="scene-image-"]').forEach((img) => {
                img.src = '';
                img.dataset.path = '';
                img.classList.add('hidden');
            });

            document.querySelectorAll('[id^="scene-placeholder-"]').forEach((placeholder) => {
                placeholder.classList.remove('hidden');
            });

            document.querySelectorAll('.scene-view-btn').forEach((btn) => btn.classList.add('hidden'));
        }

        window.showImagePreview = function(url) {
            if (!url || !imagePreviewModal || !previewImageElement) {
                return;
            }
            previewImageElement.src = url;
            imagePreviewModal.classList.remove('hidden');
        };

        window.closeImagePreview = function() {
            if (!imagePreviewModal || !previewImageElement) {
                return;
            }
            previewImageElement.src = '';
            imagePreviewModal.classList.add('hidden');
        };

        // 影片預覽彈窗：提供短片放大檢視
        window.showVideoPreview = function(url) {
            if (!url || !videoPreviewModal || !previewVideoElement) {
                return;
            }
            previewVideoElement.src = url;
            previewVideoElement.load();
            const playPromise = previewVideoElement.play();
            if (playPromise && typeof playPromise.then === 'function') {
                playPromise.catch(() => {});
            }
            videoPreviewModal.classList.remove('hidden');
        };

        window.closeVideoPreview = function() {
            if (!videoPreviewModal || !previewVideoElement) {
                return;
            }
            previewVideoElement.pause();
            previewVideoElement.removeAttribute('src');
            previewVideoElement.load();
            videoPreviewModal.classList.add('hidden');
        };

        if (imagePreviewModal) {
            imagePreviewModal.addEventListener('click', (event) => {
                if (event.target === imagePreviewModal) {
                    window.closeImagePreview();
                }
            });
        }

        if (previewImageElement) {
            previewImageElement.addEventListener('click', (event) => {
                event.stopPropagation();
            });
        }

        if (videoPreviewModal) {
            videoPreviewModal.addEventListener('click', (event) => {
                if (event.target === videoPreviewModal) {
                    window.closeVideoPreview();
                }
            });
        }

        if (previewVideoElement) {
            previewVideoElement.addEventListener('click', (event) => {
                event.stopPropagation();
            });
        }

        if (errorPopupClose) {
            errorPopupClose.addEventListener('click', hideErrorPopup);
        }

        if (errorPopup) {
            errorPopup.addEventListener('click', (event) => {
                if (event.target === errorPopup) {
                    hideErrorPopup();
                }
            });
        }

        window.addEventListener('keydown', (event) => {
            if (event.key !== 'Escape') {
                return;
            }
            if (imagePreviewModal && !imagePreviewModal.classList.contains('hidden')) {
                window.closeImagePreview();
            }
            if (videoPreviewModal && !videoPreviewModal.classList.contains('hidden')) {
                window.closeVideoPreview();
            }
            if (errorPopup && !errorPopup.classList.contains('hidden')) {
                hideErrorPopup();
            }
        });
