const state = { tasks: [], stats: {}, runtime: {}, selectedId: null, busy: false };
const labels = {
  CN_ID_CARD: '身份证号', CN_MOBILE: '手机号码', LANDLINE: '固定电话', EMAIL: '电子邮箱',
  BANK_CARD: '银行卡号', BANK_ACCOUNT: '银行账号', USCC: '统一社会信用代码', PASSPORT: '护照号码',
  PLATE_NUMBER: '车牌号码', PERSON: '人员姓名', COMPANY: '公司机构', ADDRESS: '详细地址', PROJECT: '项目名称',
  DOCUMENT_NUMBER: '业务单号', SECRET: '密码或密钥', DATE: '日期', AMOUNT: '金额'
};
const supported = ['txt','md','csv','json','xml','html','log','xls','xlsx','xlsm','doc','docx','pdf','jpg','jpeg','png','webp','heic','tiff','bmp'];

const $ = selector => document.querySelector(selector);
const escapeHtml = value => String(value ?? '').replace(/[&<>'"]/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[char]));
const formatSize = bytes => bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${(bytes/1024).toFixed(1)} KB` : `${(bytes/1048576).toFixed(1)} MB`;
const shortDate = value => value ? new Date(value).toLocaleString('zh-CN', {month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}) : '-';
const extension = filename => (filename.split('.').pop() || 'FILE').slice(0,4).toUpperCase();

async function api(url, options = {}) {
  const response = await fetch(url, {cache: 'no-store', headers: {'Content-Type':'application/json', ...(options.headers || {})}, ...options});
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || `请求失败 (${response.status})`);
  return payload;
}

function toast(message, error = false) {
  const element = $('#toast');
  element.textContent = message;
  element.className = `toast show${error ? ' error' : ''}`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => element.className = 'toast', 3200);
}

function setBusy(busy, message = '') {
  state.busy = busy;
  $('#dropStatus').textContent = busy ? (message || '本地处理中…') : '等待文件';
}

async function loadData(preserveSelection = true) {
  const payload = await api('/api/bootstrap');
  state.tasks = payload.tasks || [];
  state.stats = payload.stats || {};
  state.runtime = payload.runtime || {};
  if (!preserveSelection || !state.tasks.some(task => task.id === state.selectedId)) state.selectedId = state.tasks[0]?.id || null;
  renderAll();
}

function renderAll() {
  renderRuntime(); renderStats(); renderTasks(); renderReview(); renderHistory(); renderRules();
}

function renderRuntime() {
  const badge = $('.runtime-badge');
  if (state.runtime.local_only && state.runtime.external_api === false) {
    badge.classList.add('ok');
    $('#runtimeText').textContent = `本地模式 · OCR ${state.runtime.ocr_available ? '就绪' : '未构建'}`;
  } else {
    badge.classList.remove('ok'); $('#runtimeText').textContent = '运行边界未确认';
  }
}

function renderStats() {
  const stats = [
    ['任务总数', state.stats.total || 0, 'FILES'], ['待人工确认', state.stats.pending || 0, 'REVIEW'],
    ['已安全导出', state.stats.exported || 0, 'EXPORTED'], ['已发现项', state.stats.findings || 0, 'FINDINGS']
  ];
  $('#statsGrid').innerHTML = stats.map(([name,value,unit]) => `<article class="stat"><div><span>${name}</span><br><em>${unit}</em></div><strong>${value}</strong></article>`).join('');
}

function statusClass(status) { return status === '已生成' ? 'done' : ['需再次检查','扫描失败'].includes(status) ? 'warn' : ''; }
function renderTasks() {
  $('#taskCount').textContent = `${state.tasks.length} 份`;
  $('#taskList').innerHTML = state.tasks.length ? state.tasks.map(task => `
    <button class="task-item ${task.id === state.selectedId ? 'active' : ''}" data-task-id="${task.id}">
      <span class="file-glyph">${escapeHtml(extension(task.filename))}</span>
      <span class="task-copy"><strong title="${escapeHtml(task.filename)}">${escapeHtml(task.filename)}</strong><small>${formatSize(task.size_bytes)} · ${task.finding_count} 项 · ${shortDate(task.created_at)}</small></span>
      <span class="status ${statusClass(task.status)}">${escapeHtml(task.status)}</span>
    </button>`).join('') : '<div class="empty-mini">还没有脱敏任务</div>';
  document.querySelectorAll('[data-task-id]').forEach(button => button.addEventListener('click', () => { state.selectedId = button.dataset.taskId; renderTasks(); renderReview(); }));
}

function currentTask() { return state.tasks.find(task => task.id === state.selectedId); }
function renderReview() {
  const panel = $('#reviewPanel'); const task = currentTask();
  if (!task) { panel.innerHTML = '<div class="empty-review"><div class="empty-grid"></div><p>SELECT A FILE</p><h2>选择左侧任务开始人工复核</h2><span>自动识别不等于最终安全，导出前请确认每一项。</span></div>'; return; }
  const findings = task.scan?.findings || [];
  const summary = Object.entries(task.summary || {}).map(([name,count]) => `<span class="summary-chip">${escapeHtml(name)} <strong>${count}</strong></span>`).join('') || '<span class="summary-chip">暂未发现敏感项</span>';
  const warnings = (task.scan?.warnings || []).map(value => escapeHtml(value)).join('<br>');
  const rows = findings.map(item => `<tr>
    <td><input class="finding-enabled" type="checkbox" data-id="${item.id}" ${item.enabled ? 'checked' : ''} aria-label="启用${escapeHtml(item.label)}脱敏"></td>
    <td><span class="type-pill">${escapeHtml(item.label || labels[item.entity_type])}</span></td>
    <td><span class="original-value" title="${escapeHtml(item.original)}">${escapeHtml(item.original)}</span></td>
    <td><input class="finding-replacement" type="text" data-id="${item.id}" value="${escapeHtml(item.replacement)}" aria-label="替换值"></td>
    <td>${escapeHtml(item.location)}</td><td class="confidence">${Math.round((item.confidence || 0) * 100)}%</td>
  </tr>`).join('');
  const verification = task.verification?.checked
    ? (task.verification.remaining_count === 0
      ? '<span class="verification ok">✓ 导出后自动复检未发现剩余默认敏感项</span>'
      : `<span class="verification">复检仍发现 ${task.verification.remaining_count} 项，请再次检查</span>`)
    : task.verification?.warning
      ? `<span class="verification">${escapeHtml(task.verification.warning)}</span>`
      : task.scan?.kind === 'pdf'
        ? '<span class="verification">PDF生成后会立即下载，请人工逐页复核</span>'
        : '<span class="verification">生成副本后将自动扫描一次</span>';
  panel.innerHTML = `<div class="review-head"><div><p class="section-index">B / REVIEW</p><h2>${escapeHtml(task.filename)}</h2><p>${escapeHtml(task.scan?.kind || 'file').toUpperCase()} · ${formatSize(task.size_bytes)} · SHA-256 ${task.sha256.slice(0,12)}…</p></div><div class="review-actions"><button class="btn" id="rescanTask">重新扫描</button><a class="btn" href="${task.original_url}">下载原件</a>${task.output_url ? `<a class="btn primary" href="${task.output_url}">下载脱敏副本</a>` : ''}</div></div>
  <div class="summary-strip">${summary}</div>${warnings ? `<div class="warnings">${warnings}</div>` : ''}
  <div class="findings-toolbar"><strong>识别结果 · ${findings.length} 项</strong><button id="toggleAll" type="button">切换全部选择</button></div>
  <div class="finding-table-wrap"><table class="finding-table"><thead><tr><th>处理</th><th>类型</th><th>本地原文</th><th>脱敏替换</th><th>位置</th><th>置信</th></tr></thead><tbody>${rows || '<tr><td colspan="6" class="empty-mini">没有可复核项，仍建议手工检查原文</td></tr>'}</tbody></table></div>
  <div class="review-footer">${verification}<div><button class="btn" id="saveReview" ${findings.length ? '' : 'disabled'}>保存复核</button> <button class="btn primary" id="exportTask">${task.scan?.kind === 'pdf' ? '生成并下载PDF安全副本' : '生成安全副本'}</button></div></div>`;
  $('#toggleAll')?.addEventListener('click', () => { const boxes = [...document.querySelectorAll('.finding-enabled')]; const shouldCheck = boxes.some(box => !box.checked); boxes.forEach(box => box.checked = shouldCheck); });
  $('#saveReview')?.addEventListener('click', () => saveReview(task.id));
  $('#exportTask')?.addEventListener('click', () => exportTask(task.id));
  $('#rescanTask')?.addEventListener('click', () => rescanTask(task.id));
}

function collectReview() {
  return [...document.querySelectorAll('.finding-enabled')].map(box => ({ id: box.dataset.id, enabled: box.checked, replacement: document.querySelector(`.finding-replacement[data-id="${box.dataset.id}"]`)?.value || '' }));
}
async function saveReview(id, quiet = false) {
  try { await api(`/api/privacy/tasks/${id}/review`, {method:'PATCH', body:JSON.stringify({findings: collectReview()})}); await loadData(); if (!quiet) toast('复核结果已保存在本机'); }
  catch (error) { toast(error.message, true); throw error; }
}
async function exportTask(id) {
  if (state.busy) return;
  setBusy(true, '正在生成安全副本…');
  try {
    if (document.querySelectorAll('.finding-enabled').length) await saveReview(id, true);
    const payload = await api(`/api/privacy/tasks/${id}/export`, {method:'POST', body:'{}'});
    await loadData();
    if (payload.task?.output_url) {
      const link = document.createElement('a');
      link.href = payload.task.output_url;
      link.download = '';
      document.body.appendChild(link);
      link.click();
      link.remove();
    }
    toast(payload.task?.scan?.kind === 'pdf' ? 'PDF安全副本已生成并开始下载，请逐页检查' : '脱敏副本已生成，并完成本地复检');
  }
  catch (error) { toast(error.message, true); } finally { setBusy(false); }
}
async function rescanTask(id) {
  if (state.busy) return;
  setBusy(true, '正在重新扫描本地原件…');
  try {
    await api(`/api/privacy/tasks/${id}/rescan`, {method:'POST', body:'{}'});
    await loadData();
    toast('已按最新规则重新扫描本地原件');
  } catch (error) { toast(error.message, true); } finally { setBusy(false); }
}

function renderHistory() {
  $('#historyTable').innerHTML = state.tasks.length ? `<table class="history-table"><thead><tr><th>文件</th><th>状态</th><th>识别项</th><th>文件大小</th><th>创建时间</th></tr></thead><tbody>${state.tasks.map(task => `<tr><td>${escapeHtml(task.filename)}</td><td><span class="status ${statusClass(task.status)}">${task.status}</span></td><td>${task.finding_count}</td><td>${formatSize(task.size_bytes)}</td><td>${shortDate(task.created_at)}</td></tr>`).join('')}</tbody></table>` : '<div class="empty-mini">暂无任务记录</div>';
}

function renderRules() {
  const details = {CN_ID_CARD:'18位校验码与出生日期双重校验',BANK_CARD:'16–19位号码和 Luhn 校验',DOCUMENT_NUMBER:'合同、订单、发票、流水、凭证等上下文',PERSON:'中文姓名的字段与句子上下文',COMPANY:'中文机构后缀与表头语义',ADDRESS:'地址字段与中文上下文',SECRET:'密码、Token、API Key 等高风险字段',DATE:'合法日期，默认仅提示',AMOUNT:'人民币符号或单位，默认仅提示'};
  $('#ruleGrid').innerHTML = Object.entries(details).map(([type,detail]) => `<article class="rule-card"><span>${type}</span><strong>${labels[type]}</strong><p>${detail}</p></article>`).join('');
}

async function uploadFiles(files) {
  if (state.busy || !files.length) return;
  setBusy(true, `准备本地扫描 ${files.length} 个文件…`);
  try {
    for (let i=0; i<files.length; i++) {
      const file = files[i]; const ext = extension(file.name).toLowerCase();
      if (!supported.includes(ext)) { toast(`不支持的文件：${file.name}`, true); continue; }
      if (file.size > 40 * 1024 * 1024) { toast(`文件超过40MB：${file.name}`, true); continue; }
      $('#dropStatus').textContent = `本地扫描 ${i+1}/${files.length}`;
      const content = await fileToDataUrl(file);
      const payload = await api('/api/privacy/upload', {method:'POST', body:JSON.stringify({filename:file.name, mime_type:file.type, content_base64:content})});
      state.selectedId = payload.task.id;
      toast(payload.duplicate ? '已存在相同文件，已打开原任务' : `${file.name} 已在本地扫描完成`);
    }
    await loadData();
  } catch (error) { toast(error.message, true); } finally { setBusy(false); $('#fileInput').value = ''; }
}
function fileToDataUrl(file) { return new Promise((resolve,reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = () => reject(new Error('无法读取本地文件')); reader.readAsDataURL(file); }); }

function bindUI() {
  $('#chooseFile').addEventListener('click', event => { event.stopPropagation(); $('#fileInput').click(); });
  $('#dropZone').addEventListener('click', event => { if (event.target.id !== 'chooseFile') $('#fileInput').click(); });
  $('#fileInput').addEventListener('change', event => uploadFiles([...event.target.files]));
  ['dragenter','dragover'].forEach(name => $('#dropZone').addEventListener(name, event => { event.preventDefault(); $('#dropZone').classList.add('dragover'); }));
  ['dragleave','drop'].forEach(name => $('#dropZone').addEventListener(name, event => { event.preventDefault(); $('#dropZone').classList.remove('dragover'); }));
  $('#dropZone').addEventListener('drop', event => uploadFiles([...event.dataTransfer.files]));
  document.querySelectorAll('.nav-item').forEach(button => button.addEventListener('click', () => {
    document.querySelectorAll('.nav-item,.view').forEach(element => element.classList.remove('active'));
    button.classList.add('active'); $(`#view-${button.dataset.view}`).classList.add('active');
    $('#pageTitle').textContent = button.textContent.replace(/^\d+/, '').trim();
  }));
}

bindUI();
loadData(false).catch(error => { $('#runtimeText').textContent = '本地服务未连接'; toast(error.message, true); });
