/**
 * 跨境电商批量修图系统 - 前端脚本
 */

// 全局状态
const AppState = {
    ws: null,
    isProcessing: false,
    reconnectAttempts: 0,
    maxReconnectAttempts: 5
};

// 平台预设配置
const PlatformPresets = {
    ozon: { width: 1200, height: 1200, name: 'Ozon' },
    amazon: { width: 2000, height: 2000, name: 'Amazon' },
    shopee: { width: 800, height: 800, name: 'Shopee' }
};

/**
 * 初始化应用
 */
function initApp() {
    connectWebSocket();
    checkServices();
    setupEventListeners();
}

/**
 * 设置事件监听器
 */
function setupEventListeners() {
    // 表单提交
    const form = document.getElementById('process-form');
    if (form) {
        form.addEventListener('submit', handleFormSubmit);
    }
    
    // 扩图比例滑块
    const ratioSlider = document.getElementById('outpaint_ratio');
    if (ratioSlider) {
        ratioSlider.addEventListener('input', function() {
            document.getElementById('ratio_value').textContent = this.value;
        });
    }
    
    // 平台预设选择
    const presetSelect = document.getElementById('platform_preset');
    if (presetSelect) {
        presetSelect.addEventListener('change', function() {
            applyPreset(this.value);
        });
    }
}

/**
 * 连接 WebSocket
 */
function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;
    
    AppState.ws = new WebSocket(wsUrl);
    
    AppState.ws.onopen = function() {
        console.log('WebSocket 连接成功');
        AppState.reconnectAttempts = 0;
        updateStatus('系统就绪', 'green');
    };
    
    AppState.ws.onmessage = function(event) {
        try {
            const data = JSON.parse(event.data);
            handleWebSocketMessage(data);
        } catch (e) {
            console.error('解析消息失败:', e);
        }
    };
    
    AppState.ws.onclose = function() {
        console.log('WebSocket 连接断开');
        updateStatus('连接断开', 'red');
        
        // 尝试重连
        if (AppState.reconnectAttempts < AppState.maxReconnectAttempts) {
            AppState.reconnectAttempts++;
            console.log(`尝试重连 (${AppState.reconnectAttempts}/${AppState.maxReconnectAttempts})...`);
            setTimeout(connectWebSocket, 3000);
        }
    };
    
    AppState.ws.onerror = function(error) {
        console.error('WebSocket 错误:', error);
    };
}

/**
 * 处理 WebSocket 消息
 */
function handleWebSocketMessage(data) {
    switch (data.type) {
        case 'progress':
            updateProgress(data.data);
            break;
        case 'log':
            addLog(data.data);
            break;
        case 'complete':
            handleComplete(data.data);
            break;
        case 'error':
            handleError(data.data);
            break;
        default:
            console.log('未知消息类型:', data.type);
    }
}

/**
 * 更新进度
 */
function updateProgress(data) {
    // 更新进度条
    const progressBar = document.getElementById('progress-bar');
    const progressPercent = document.getElementById('progress-percent');
    const progressText = document.getElementById('progress-text');
    
    if (progressBar) progressBar.style.width = data.percentage + '%';
    if (progressPercent) progressPercent.textContent = data.percentage + '%';
    if (progressText) progressText.textContent = data.message || '处理中...';
    
    // 更新统计
    updateElement('stat-total', data.total);
    updateElement('stat-completed', data.completed_count);
    updateElement('stat-failed', data.errors_count);
    
    // 更新预计剩余时间
    if (data.eta_seconds > 0) {
        const eta = formatTime(data.eta_seconds);
        updateElement('stat-eta', eta);
    }
    
    // 更新当前处理文件
    if (data.message) {
        const filename = data.message.replace('已处理: ', '');
        updateElement('current-file', filename);
    }
}

/**
 * 添加日志
 */
function addLog(data) {
    const container = document.getElementById('log-container');
    if (!container) return;
    
    const logClass = 'log-' + (data.level || 'info').toLowerCase();
    const time = data.timestamp ? new Date(data.timestamp).toLocaleTimeString() : new Date().toLocaleTimeString();
    
    const logLine = document.createElement('div');
    logLine.className = `${logClass} fade-in`;
    logLine.innerHTML = `<span class="text-gray-500">[${time}]</span> ${escapeHtml(data.message)}`;
    
    container.appendChild(logLine);
    container.scrollTop = container.scrollHeight;
    
    // 限制日志行数
    while (container.children.length > 500) {
        container.removeChild(container.firstChild);
    }
}

/**
 * 处理完成
 */
function handleComplete(data) {
    AppState.isProcessing = false;
    toggleButtons(false);
    updateStatus('处理完成', 'green');
    
    // 显示结果面板
    const resultsPanel = document.getElementById('results-panel');
    const resultsContent = document.getElementById('results-content');
    
    if (resultsPanel && resultsContent) {
        resultsPanel.style.display = 'block';
        resultsContent.innerHTML = `
            <div class="grid grid-cols-3 gap-4 text-center">
                <div class="bg-gray-50 rounded-lg p-4">
                    <div class="text-3xl font-bold text-gray-800">${data.total}</div>
                    <div class="text-sm text-gray-500">总计</div>
                </div>
                <div class="bg-green-50 rounded-lg p-4">
                    <div class="text-3xl font-bold text-green-600">${data.completed}</div>
                    <div class="text-sm text-gray-500">成功</div>
                </div>
                <div class="bg-red-50 rounded-lg p-4">
                    <div class="text-3xl font-bold text-red-600">${data.failed}</div>
                    <div class="text-sm text-gray-500">失败</div>
                </div>
            </div>
            ${data.cancelled ? '<p class="text-center text-yellow-600 mt-4">处理已被取消</p>' : ''}
        `;
    }
    
    // 添加完成日志
    addLog({
        level: 'info',
        message: `处理完成: 成功 ${data.completed}/${data.total}, 失败 ${data.failed}`,
        timestamp: new Date().toISOString()
    });
}

/**
 * 处理错误
 */
function handleError(data) {
    AppState.isProcessing = false;
    toggleButtons(false);
    updateStatus('处理出错', 'red');
    
    addLog({
        level: 'error',
        message: data.message || '未知错误',
        timestamp: new Date().toISOString()
    });
}

/**
 * 表单提交处理
 */
async function handleFormSubmit(e) {
    e.preventDefault();
    
    if (AppState.isProcessing) {
        alert('正在处理中，请等待完成或取消当前任务');
        return;
    }
    
    const formData = new FormData(e.target);
    const steps = formData.getAll('steps');
    
    if (steps.length === 0) {
        alert('请至少选择一个处理步骤');
        return;
    }
    
    const config = {
        input_dir: formData.get('input_dir'),
        output_dir: formData.get('output_dir'),
        steps: steps,
        outpaint_ratio: parseFloat(formData.get('outpaint_ratio')),
        outpaint_mode: formData.get('outpaint_mode'),
        resize_width: parseInt(formData.get('resize_width')),
        resize_height: parseInt(formData.get('resize_height'))
    };
    
    // 验证输入
    if (!config.input_dir) {
        alert('请输入输入目录路径');
        return;
    }
    if (!config.output_dir) {
        alert('请输入输出目录路径');
        return;
    }
    
    // 重置 UI
    resetUI();
    
    // 开始处理
    AppState.isProcessing = true;
    toggleButtons(true);
    updateStatus('处理中...', 'yellow');
    
    // 发送处理请求
    if (AppState.ws && AppState.ws.readyState === WebSocket.OPEN) {
        AppState.ws.send(JSON.stringify({
            action: 'start',
            config: config
        }));
    } else {
        handleError({ message: 'WebSocket 未连接' });
    }
}

/**
 * 取消处理
 */
function cancelProcess() {
    if (AppState.ws && AppState.ws.readyState === WebSocket.OPEN) {
        AppState.ws.send(JSON.stringify({ action: 'cancel' }));
        addLog({
            level: 'warning',
            message: '正在取消处理...',
            timestamp: new Date().toISOString()
        });
    }
}

/**
 * 应用平台预设
 */
function applyPreset(platform) {
    if (platform && PlatformPresets[platform]) {
        const preset = PlatformPresets[platform];
        document.getElementById('resize_width').value = preset.width;
        document.getElementById('resize_height').value = preset.height;
    }
}

/**
 * 检查服务状态
 */
async function checkServices() {
    try {
        const response = await fetch('/api/check-services');
        const data = await response.json();
        
        updateServiceStatus('lama-status', data.lama_cleaner);
        updateServiceStatus('comfyui-status', data.comfyui);
    } catch (error) {
        console.error('检查服务状态失败:', error);
        updateServiceStatus('lama-status', false);
        updateServiceStatus('comfyui-status', false);
    }
}

/**
 * 更新服务状态显示
 */
function updateServiceStatus(elementId, isOnline) {
    const element = document.getElementById(elementId);
    if (element) {
        if (isOnline) {
            element.innerHTML = '<i class="fas fa-circle text-green-400 mr-1"></i> 在线';
            element.className = 'flex items-center text-xs text-green-600';
        } else {
            element.innerHTML = '<i class="fas fa-circle text-red-400 mr-1"></i> 离线';
            element.className = 'flex items-center text-xs text-red-600';
        }
    }
}

/**
 * 更新状态显示
 */
function updateStatus(text, color) {
    const statusText = document.getElementById('status-text');
    const statusIndicator = document.getElementById('status-indicator');
    
    if (statusText) statusText.textContent = text;
    if (statusIndicator) {
        statusIndicator.className = `fas fa-circle text-${color}-400 text-xs mr-2`;
    }
}

/**
 * 切换按钮状态
 */
function toggleButtons(processing) {
    const startBtn = document.getElementById('start-btn');
    const cancelBtn = document.getElementById('cancel-btn');
    
    if (startBtn && cancelBtn) {
        if (processing) {
            startBtn.classList.add('hidden');
            cancelBtn.classList.remove('hidden');
        } else {
            startBtn.classList.remove('hidden');
            cancelBtn.classList.add('hidden');
        }
    }
}

/**
 * 重置 UI
 */
function resetUI() {
    // 重置进度
    updateElement('progress-bar', null, el => el.style.width = '0%');
    updateElement('progress-percent', '0%');
    updateElement('progress-text', '准备中...');
    updateElement('stat-total', '0');
    updateElement('stat-completed', '0');
    updateElement('stat-failed', '0');
    updateElement('stat-eta', '--');
    updateElement('current-file', '-');
    
    // 隐藏结果面板
    const resultsPanel = document.getElementById('results-panel');
    if (resultsPanel) resultsPanel.style.display = 'none';
}

/**
 * 清空日志
 */
function clearLogs() {
    const container = document.getElementById('log-container');
    if (container) {
        container.innerHTML = '<div class="text-gray-500">日志已清空</div>';
    }
}

// 工具函数

function updateElement(id, value, callback) {
    const element = document.getElementById(id);
    if (element) {
        if (callback) {
            callback(element);
        } else if (value !== null && value !== undefined) {
            element.textContent = value;
        }
    }
}

function formatTime(seconds) {
    if (seconds < 60) {
        return Math.round(seconds) + 's';
    } else if (seconds < 3600) {
        return Math.round(seconds / 60) + 'm';
    } else {
        return Math.round(seconds / 3600) + 'h';
    }
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// 页面加载完成后初始化
document.addEventListener('DOMContentLoaded', initApp);
