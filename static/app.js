(() => {
  'use strict';

  const STORAGE_KEY = 'moping-essay-settings-v1';
  const STATUS_LABELS = {
    pending: '等待批改',
    queued: '等待派发',
    processing: '批改中',
    success: '已完成',
    error: '批改失败',
    stopped: '未提交'
  };
  const FALLBACK_RUBRICS = {
    gaokao: {
      id: 'gaokao',
      name: '高考常规评分标准',
      description: '依据高考英语写作阅卷要求，采用五档制综合评价内容、语言、结构与写作规范。',
      dimensions: []
    },
    traits: {
      id: 'traits',
      name: '国际 6+1 Traits',
      description: '六个核心写作特质加呈现规范，共七个维度；按权重折算到 25 / 15 分制。',
      dimensions: []
    }
  };
  const TRAITS_DIMENSIONS = [
    ['ideas', '思想与内容', 'Ideas', '主题是否清晰，细节是否具体、有支撑力。'],
    ['organization', '组织结构', 'Organization', '开头、展开与结尾是否有逻辑，衔接是否自然。'],
    ['voice', '作者声音', 'Voice', '语气是否恰当，表达是否真诚并体现写作目的。'],
    ['word_choice', '词语选择', 'Word Choice', '用词是否准确、生动，是否符合语境与文体。'],
    ['sentence_fluency', '句子流畅度', 'Sentence Fluency', '句式是否有变化，节奏是否自然，朗读是否流畅。'],
    ['conventions', '语言规范', 'Conventions', '语法、拼写、标点与大小写是否准确规范。'],
    ['presentation', '呈现与格式', 'Presentation', '卷面、段落、格式与整体呈现是否清晰易读。']
  ];
  const HANDWRITING_FIELDS = [
    ['slant', '倾斜度'],
    ['spacing', '间隔'],
    ['size', '字体大小'],
    ['roundness', '圆润度'],
    ['corrections', '卷面涂改']
  ];
  const REPORT_TABS = [
    ['overview', '概览'],
    ['errors', '错误'],
    ['polish', '逐句精修'],
    ['essay', '润色全文'],
    ['corpus', '语料'],
    ['original', '原文'],
    ['markdown', 'Markdown']
  ];
  // 创新模式只发精批单，没有错误清单与润色全文
  const INNOVATIVE_TABS = [
    ['sheet', '精批单'],
    ['original', '原文'],
    ['markdown', 'Markdown']
  ];

  const $ = (id) => document.getElementById(id);
  const state = {
    config: null,
    items: [],
    activeTab: 'image',
    running: false,
    run: null,
    handout: { loading: false, data: null, error: '' },
    zipLoading: false,
    saved: loadSavedSettings(),
    modelByProvider: {},
    baseUrlByProvider: {},
    idCounter: 0,
    queueFilter: 'all',
    resultFilter: 'all',
    resultSearch: '',
    // Issue.txt 编辑：baseline 记录最近一次载入/保存的内容，用来判断是否有未保存修改
    issue: {
      essayType: '',
      serverRelPath: '',
      baseline: '',
      fileName: '',
      fileHandle: null,
      busy: false
    }
  };
  state.modelByProvider = { ...(state.saved.models || {}) };
  state.baseUrlByProvider = { ...(state.saved.base_urls || {}) };

  class ApiError extends Error {
    constructor(message, status = 0, data = null) {
      super(message);
      this.name = 'ApiError';
      this.status = status;
      this.data = data;
    }
  }

  function el(tag, className = '', text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function loadSavedSettings() {
    try {
      const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
    } catch (_) {
      return {};
    }
  }

  function saveSettings() {
    const provider = currentProvider();
    if (provider) {
      state.modelByProvider[provider.id] = selectedModel();
      if (needsBaseUrl(provider)) {
        state.baseUrlByProvider[provider.id] = $('base-url').value.trim();
      }
    }
    const concurrency = Math.min(8, Math.max(1, Number.parseInt($('concurrency').value, 10) || 2));
    const settings = {
      provider: $('provider').value,
      models: state.modelByProvider,
      base_urls: state.baseUrlByProvider,
      essay_type: $('essay-type').value,
      mode: currentMode(),
      rubric: selectedRubricId(),
      scoring_enabled: $('scoring-enabled').checked,
      thinking_enabled: $('thinking-enabled').checked,
      handwriting_strict: $('handwriting-strict').checked,
      word_count_eval: $('word-count-eval').checked,
      skill_level: $('skill-level') ? $('skill-level').value : 'full',
      concurrency
    };
    state.saved = settings;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
    } catch (_) {
      // 隐私模式或存储空间不足不影响批改，密钥也绝不会写入此处。
    }
  }

  function uid() {
    state.idCounter += 1;
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
      return window.crypto.randomUUID();
    }
    return `essay-${Date.now()}-${state.idCounter}`;
  }

  function asText(value, fallback = '') {
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);
    return fallback;
  }

  function formatValue(value) {
    if (value === null || value === undefined) return '';
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);
    try {
      return JSON.stringify(value, null, 2);
    } catch (_) {
      return String(value);
    }
  }

  function friendlyError(error) {
    if (error instanceof ApiError) return error.message;
    if (error && error.message) return `操作失败：${error.message}`;
    return '操作失败，请稍后重试。';
  }

  function escapeRegExp(text) {
    return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  // -------------------------------------------------------------------------
  // 网络
  // -------------------------------------------------------------------------

  async function parseResponse(response) {
    const text = await response.text();
    if (!text) return null;
    try {
      return JSON.parse(text);
    } catch (_) {
      return { error: text.slice(0, 500) };
    }
  }

  async function requestJson(url, options = {}) {
    let response;
    try {
      response = await fetch(url, {
        ...options,
        headers: {
          Accept: 'application/json',
          ...(options.body ? { 'Content-Type': 'application/json' } : {}),
          ...(options.headers || {})
        }
      });
    } catch (_) {
      throw new ApiError('无法连接本地 Flask 服务，请确认服务已启动且当前页面可访问。');
    }
    let data;
    try {
      data = await parseResponse(response);
    } catch (_) {
      throw new ApiError('服务响应无法读取，请检查本地服务日志。', response.status);
    }
    if (!response.ok) {
      const message = data && data.error ? asText(data.error) : `请求失败（HTTP ${response.status}）。`;
      throw new ApiError(message, response.status, data);
    }
    if (data && data.success === false) {
      throw new ApiError(asText(data.error, '服务未能完成请求，请稍后重试。'), response.status, data);
    }
    return data;
  }

  async function requestBlob(url) {
    let response;
    try {
      response = await fetch(url, { headers: { Accept: 'application/zip, application/pdf, application/json' } });
    } catch (_) {
      throw new ApiError('下载失败：无法连接本地 Flask 服务。');
    }
    if (!response.ok) {
      let data = null;
      try { data = await parseResponse(response); } catch (_) { /* 保留 HTTP 错误提示 */ }
      throw new ApiError(data && data.error ? asText(data.error) : `下载失败（HTTP ${response.status}）。`, response.status, data);
    }
    try {
      return await response.blob();
    } catch (_) {
      throw new ApiError('下载内容读取失败，请重试。', response.status);
    }
  }

  function toast(message, type = 'info', duration = 4600) {
    const region = $('toast-region');
    while (region.children.length >= 5) region.firstElementChild.remove();
    const item = el('div', `toast is-${type}`);
    item.setAttribute('role', type === 'error' ? 'alert' : 'status');
    const icons = { success: '✓', error: '!', warning: '⚠', info: 'i' };
    item.append(el('span', 'toast-icon', icons[type] || icons.info));
    item.append(el('p', 'toast-message', message));
    const close = el('button', 'toast-close', '×');
    close.type = 'button';
    close.setAttribute('aria-label', '关闭提示');
    let timer;
    const dismiss = () => {
      window.clearTimeout(timer);
      item.classList.add('is-leaving');
      window.setTimeout(() => item.remove(), 210);
    };
    close.addEventListener('click', dismiss);
    item.append(close);
    region.append(item);
    timer = window.setTimeout(dismiss, duration);
  }

  async function checkHealth(notify = false) {
    const button = $('health-status');
    button.className = 'health-status is-checking';
    $('health-text').textContent = '正在检测服务';
    try {
      const data = await requestJson('/api/health');
      if (!data || data.status !== 'ok') throw new ApiError('服务已响应，但健康状态异常。');
      button.className = 'health-status is-online';
      $('health-text').textContent = '服务已连接';
      button.title = 'Flask 服务正常，点击重新检测';
      if (notify) toast('本地服务连接正常。', 'success');
      return true;
    } catch (error) {
      button.className = 'health-status is-offline';
      $('health-text').textContent = '服务未连接';
      button.title = '点击重新检测服务状态';
      if (notify) toast(friendlyError(error), 'error');
      return false;
    }
  }

  async function loadConfig(notify = false) {
    try {
      const config = await requestJson('/api/config');
      if (!config || !Array.isArray(config.providers) || !Array.isArray(config.essay_types) || !Array.isArray(config.rubrics)) {
        throw new ApiError('配置响应缺少 providers、essay_types 或 rubrics，请检查后端合同。');
      }
      state.config = config;
      populateProviders();
      populateEssayTypes();
      renderRubricCards();
      renderMode();
      renderAll();
      if (notify) toast('模型与评分配置已重新加载。', 'success');
    } catch (error) {
      state.config = null;
      renderAll();
      toast(`配置加载失败：${friendlyError(error)}`, 'error', 7000);
    }
  }

  // -------------------------------------------------------------------------
  // 配置与设置面板
  // -------------------------------------------------------------------------

  function currentProvider() {
    if (!state.config) return null;
    return state.config.providers.find((provider) => provider.id === $('provider').value) || null;
  }

  function currentEssayType() {
    if (!state.config) return null;
    return state.config.essay_types.find((type) => type.id === $('essay-type').value) || null;
  }

  function needsBaseUrl(provider = currentProvider()) {
    if (!provider) return false;
    if (provider.needs_base_url !== undefined) return Boolean(provider.needs_base_url);
    return asText(provider.id).toLowerCase() === 'local';
  }

  function isDeepSeekProvider(provider = currentProvider()) {
    if (!provider) return false;
    const identity = `${asText(provider.id)} ${asText(provider.name)}`.toLowerCase();
    return identity.includes('deepseek') || identity.includes('深度求索');
  }

  function populateProviders() {
    const select = $('provider');
    select.replaceChildren();
    state.config.providers.forEach((provider) => {
      const option = el('option', '', provider.name || provider.id);
      option.value = provider.id;
      select.append(option);
    });
    const preferred = state.saved.provider;
    select.value = state.config.providers.some((provider) => provider.id === preferred)
      ? preferred
      : (state.config.providers[0] ? state.config.providers[0].id : '');
    select.disabled = !state.config.providers.length;
    renderProviderFields(true);
  }

  function renderProviderFields(initial = false) {
    const provider = currentProvider();
    const custom = needsBaseUrl(provider);
    $('local-fields').hidden = !custom;
    $('base-url-hint').hidden = !custom;
    $('model-select-field').hidden = custom;
    $('deepseek-key-field').hidden = isDeepSeekProvider(provider) || !provider;
    $('api-key-hint').textContent = provider && provider.needs_api_key ? '必填 · 仅保存在内存' : '可选 · 仅保存在内存';
    $('api-key').placeholder = provider && provider.needs_api_key ? '输入服务商 API Key' : '如服务无需密钥，可留空';

    if (custom) {
      // 每个需要 Base URL 的服务商各记一份，切换服务商时互不覆盖
      const providerId = provider ? provider.id : '';
      const savedUrl = state.baseUrlByProvider[providerId];
      $('base-url').value = savedUrl !== undefined ? savedUrl : asText(provider && provider.base_url);
      const preferred = state.modelByProvider[providerId] || asText(provider && provider.default_model);
      $('local-model').value = preferred;
    } else {
      const select = $('model');
      select.replaceChildren();
      const models = provider && Array.isArray(provider.models) ? provider.models : [];
      models.forEach((model) => {
        const option = el('option', '', model.name || model.id);
        option.value = model.id;
        select.append(option);
      });
      const preferred = state.modelByProvider[provider ? provider.id : ''] || (provider && provider.default_model) || (models[0] && models[0].id) || '';
      select.value = models.some((model) => model.id === preferred) ? preferred : (models[0] ? models[0].id : '');
      select.disabled = !models.length;
    }
    renderReadiness();
  }

  function selectedModel() {
    return needsBaseUrl() ? $('local-model').value.trim() : $('model').value;
  }

  function populateEssayTypes() {
    const select = $('essay-type');
    select.replaceChildren();
    state.config.essay_types.forEach((type) => {
      const option = el('option', '', type.name || type.id);
      option.value = type.id;
      select.append(option);
    });
    const preferred = state.saved.essay_type;
    select.value = state.config.essay_types.some((type) => type.id === preferred)
      ? preferred
      : (state.config.essay_types[0] ? state.config.essay_types[0].id : '');
    select.disabled = !state.config.essay_types.length;
  }

  function configRubric(id) {
    if (!state.config) return FALLBACK_RUBRICS[id];
    return state.config.rubrics.find((rubric) => rubric.id === id) || FALLBACK_RUBRICS[id];
  }

  function selectedRubricId() {
    const checked = document.querySelector('input[name="rubric"]:checked');
    return checked ? checked.value : 'gaokao';
  }

  function currentMode() {
    const checked = document.querySelector('input[name="mode"]:checked');
    return checked && checked.value === 'innovative' ? 'innovative' : 'traditional';
  }

  function essayTypeIsContinuation() {
    const type = currentEssayType();
    const name = asText(type && type.name);
    const id = asText(type && type.id);
    return name.includes('续写') || id.toLowerCase().includes('continu');
  }

  function renderMode() {
    // 创新模式只保留小作文：读后续写时禁用该选项并自动回到常规批改
    const innovativeRadio = document.querySelector('input[name="mode"][value="innovative"]');
    const continuation = essayTypeIsContinuation();
    if (innovativeRadio) {
      innovativeRadio.disabled = continuation;
      innovativeRadio.title = continuation ? '读后续写不提供创新模式' : '';
      if (continuation && innovativeRadio.checked) {
        const traditional = document.querySelector('input[name="mode"][value="traditional"]');
        if (traditional) traditional.checked = true;
      }
    }
    const innovative = currentMode() === 'innovative';
    $('innovative-options').hidden = !innovative;
    const scoring = $('scoring-enabled');
    if (innovative) {
      // 创新模式自带高考压分红线：固定高考常规评分标准并始终评分
      const gaokao = document.querySelector('input[name="rubric"][value="gaokao"]');
      if (gaokao) gaokao.checked = true;
      scoring.checked = true;
    }
    scoring.disabled = innovative;
    renderRubricDetail();
  }

  function rubricMaxScore(rubric) {
    const table = rubric && rubric.max_score_by_type && typeof rubric.max_score_by_type === 'object'
      ? rubric.max_score_by_type
      : {};
    const type = currentEssayType();
    const typeName = asText(type && type.name);
    const typeId = asText(type && type.id);
    const candidates = [typeName, typeId];
    if (rubric.id === 'gaokao') {
      candidates.push(typeName.includes('续写') || typeId.toLowerCase().includes('continu') ? '读后续写' : '小作文');
    }
    candidates.push('通用');
    for (const key of candidates) {
      const value = Number(table[key]);
      if (key && Number.isFinite(value) && value > 0) return value;
    }
    return typeName.includes('续写') || typeId.toLowerCase().includes('continu') ? 25 : 15;
  }

  function renderRubricCards() {
    ['gaokao', 'traits'].forEach((id) => {
      const rubric = configRubric(id);
      $(`${id}-name`).textContent = rubric.name || FALLBACK_RUBRICS[id].name;
      if (id === 'gaokao') {
        $('gaokao-score').textContent = `当前满分 ${rubricMaxScore(rubric)} · 五档制`;
        $('gaokao-short').textContent = '贴合高考阅卷，关注内容、语言与结构。';
      } else {
        $('traits-score').textContent = `七维度加权 · 总分 ${rubricMaxScore(rubric)}`;
        $('traits-short').textContent = '七个维度按权重折算，与高考满分口径一致。';
      }
    });
    const wanted = state.saved.rubric || selectedRubricId();
    const radio = document.querySelector(`input[name="rubric"][value="${wanted === 'traits' ? 'traits' : 'gaokao'}"]`);
    if (radio) radio.checked = true;
  }

  function gaokaoDimensions() {
    const type = currentEssayType();
    const continuation = asText(type && type.name).includes('续写') || asText(type && type.id).toLowerCase().includes('continu');
    if (continuation) {
      return [
        { id: 'content', name: '内容与情节', english_name: 'Content & Plot', description: '题眼兑现、与原文设定一致、伏笔回收、情节推进与情感落点。' },
        { id: 'coherence', name: '结构与衔接', english_name: 'Organization', description: '两段接缝、衔接手段、叙事结构完整度与首尾呼应。' },
        { id: 'language', name: '语言表达', english_name: 'Language', description: '词汇准确与丰富、语法准确、句式多样、与原文风格协同。' }
      ];
    }
    return [
      { id: 'content', name: '内容要点', english_name: 'Content', description: '要点齐全、隐含要点与支撑句。' },
      { id: 'language', name: '语言表达', english_name: 'Language', description: '语法、词汇质感与句式变化。' },
      { id: 'coherence', name: '结构衔接', english_name: 'Organization', description: '三段功能、要点顺序与连接词。' },
      { id: 'format', name: '格式得体', english_name: 'Format', description: '称呼落款、语域、读者意识与礼貌共情。' }
    ];
  }

  function renderRubricDetail() {
    const locked = currentMode() === 'innovative';
    const enabled = $('scoring-enabled').checked;
    const fieldset = $('rubric-fieldset');
    fieldset.classList.toggle('is-disabled', !enabled || locked);
    fieldset.querySelectorAll('input[name="rubric"]').forEach((radio) => { radio.disabled = !enabled || locked; });
    const detail = $('rubric-detail');
    const list = $('rubric-dimensions');
    list.replaceChildren();
    if (!enabled) {
      $('rubric-detail-name').textContent = 'AI 评分已关闭';
      $('rubric-max').textContent = '仅文字批改';
      $('rubric-description').textContent = '仍会按所选流程识别图片或接收文本，并返回文字批改报告；不生成 AI 分数与档位。';
      list.append(el('p', 'scoring-disabled-note', '重新开启“启用 AI 评分”即可选择评分标准。'));
      detail.classList.add('is-disabled');
      return;
    }
    detail.classList.remove('is-disabled');
    const rubric = configRubric(selectedRubricId());
    $('rubric-detail-name').textContent = rubric.name || FALLBACK_RUBRICS[selectedRubricId()].name;
    $('rubric-max').textContent = `满分 ${rubricMaxScore(rubric)}`;
    $('rubric-description').textContent = rubric.description || FALLBACK_RUBRICS[selectedRubricId()].description;
    let dimensions = Array.isArray(rubric.dimensions) ? rubric.dimensions.filter(Boolean) : [];
    if (!dimensions.length && selectedRubricId() === 'traits') {
      dimensions = TRAITS_DIMENSIONS.map(([id, name, english_name, description]) => ({ id, name, english_name, description }));
    }
    if (!dimensions.length) dimensions = gaokaoDimensions();
    const appendDimension = (dimension) => {
      const item = el('div', 'dimension-item');
      const title = el('strong', '', dimension.name || dimension.id || '评分维度');
      if (dimension.english_name) title.append(el('span', '', dimension.english_name));
      item.append(title);
      item.append(el('p', '', dimension.description || '按当前评分标准综合评价。'));
      list.append(item);
    };
    // 小作文有两张维度表（交际型 / 思辨型），都列出来，避免只看到其中一张
    const type = currentEssayType();
    const typeKey = asText(type && type.name) || asText(type && type.id);
    const variants = rubric.variants_by_type && Array.isArray(rubric.variants_by_type[typeKey])
      ? rubric.variants_by_type[typeKey] : [];
    if (variants.length) {
      variants.forEach((variant) => {
        list.append(el(
          'p',
          'scoring-disabled-note',
          `${variant.name || ''} · 满分 ${variant.max_score || rubricMaxScore(rubric)}`,
        ));
        (Array.isArray(variant.dimensions) ? variant.dimensions : []).forEach(appendDimension);
      });
    } else {
      dimensions.forEach(appendDimension);
    }
    if (locked) {
      list.append(el('p', 'scoring-disabled-note', '创新模式自带高考压分红线：固定使用高考常规评分标准，并始终给出预估分。'));
    }
  }

  function renderReadiness() {
    const list = $('readiness-list');
    if (!list) return;
    const provider = currentProvider();
    const hasImages = state.items.some((item) => item.kind === 'image');
    const needsKey = Boolean(provider && provider.needs_api_key);
    const hasKey = Boolean($('api-key').value.trim());
    const needsOcrKey = hasImages && !isDeepSeekProvider(provider);
    const hasOcrKey = Boolean($('deepseek-api-key').value.trim());
    const needsUrl = needsBaseUrl(provider);
    const hasUrl = Boolean($('base-url').value.trim());
    const checks = [
      { ok: Boolean(state.config), text: state.config ? '服务已连接，配置已加载' : '正在连接本地服务' },
      { ok: Boolean(provider && selectedModel()), text: provider ? `服务商：${provider.name || provider.id}` : '请选择服务商与模型' },
      {
        ok: !needsUrl || hasUrl,
        text: needsUrl ? (hasUrl ? 'Base URL 已填写' : '请填写 Base URL') : '使用服务商内置地址'
      },
      {
        ok: !needsKey || hasKey,
        text: needsKey ? (hasKey ? 'API Key 已填写' : '请填写 API Key') : '当前服务商无需 API Key'
      },
      {
        ok: !needsOcrKey || hasOcrKey,
        text: needsOcrKey ? (hasOcrKey ? 'DeepSeek Key 已填写' : '图片识别需要 DeepSeek Key') : '图片识别通道就绪'
      },
      { ok: Boolean($('essay-type').value), text: $('essay-type').value ? `作文类型：${$('essay-type').value}` : '请选择作文类型' },
      { ok: state.items.length > 0, text: state.items.length ? `队列中有 ${state.items.length} 份作文` : '队列中还没有作文' }
    ];
    list.replaceChildren();
    checks.forEach((check) => {
      const item = el('li', check.ok ? 'is-ok' : 'is-todo', check.text);
      list.append(item);
    });
  }

  // -------------------------------------------------------------------------
  // 录入与队列
  // -------------------------------------------------------------------------

  function setActiveTab(tab) {
    state.activeTab = tab === 'text' ? 'text' : 'image';
    ['image', 'text'].forEach((name) => {
      const active = state.activeTab === name;
      $(`tab-${name}`).classList.toggle('is-active', active);
      $(`tab-${name}`).setAttribute('aria-selected', String(active));
      $(`tab-${name}`).tabIndex = active ? 0 : -1;
      $(`${name}-panel`).hidden = !active;
    });
    updateActions();
  }

  function extractStudentName(filename) {
    const extensionRemoved = asText(filename, '未命名学生').replace(/\.[^.]+$/, '').trim();
    const withoutNoise = extensionRemoved
      .replace(/[（(][^（）()]*(?:答题卡|作文|英语|扫描|图片|照片)[^（）()]*[）)]/gi, '')
      .replace(/[【\[][^【】[\]]*(?:答题卡|作文|英语|扫描)[^【】[\]]*[】\]]/gi, '');
    const noise = /^(?:答题卡|英语|作文|英语作文|扫描件?|图片|照片|image|img|scan|page|第?[0-9一二三四五六七八九十]+(?:页|份|张)?|[0-9]+)$/i;
    const parts = withoutNoise.split(/[\s_\-—–·]+/).map((part) => part.trim()).filter((part) => part && !noise.test(part));
    const cleaned = (parts[0] || withoutNoise || '未命名学生').replace(/^(?:姓名|名字)[:：]/, '').trim();
    return (cleaned || '未命名学生').slice(0, 80);
  }

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
    if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function countWords(text) {
    const matches = asText(text).match(/[A-Za-z]+(?:['’\-][A-Za-z]+)*/g);
    return matches ? matches.length : 0;
  }

  function addFiles(fileList) {
    if (state.handout.loading) {
      toast('教师学案正在生成，请完成后再修改队列。', 'warning');
      return;
    }
    const files = Array.from(fileList || []);
    if (!files.length) return;
    let rejected = 0;
    let duplicated = 0;
    let added = 0;
    files.forEach((file) => {
      const looksImage = asText(file.type).startsWith('image/') || /\.(?:jpe?g|png|webp|bmp|gif)$/i.test(file.name);
      if (!looksImage) { rejected += 1; return; }
      const fileKey = `${file.webkitRelativePath || file.name}:${file.size}:${file.lastModified}`;
      if (state.items.some((item) => item.fileKey === fileKey)) { duplicated += 1; return; }
      state.items.push({
        id: uid(),
        kind: 'image',
        file,
        fileKey,
        previewUrl: URL.createObjectURL(file),
        name: extractStudentName(file.name),
        filename: file.name,
        text: '',
        status: 'pending',
        error: '',
        result: null,
        pipelineSteps: [],
        reportTab: 'overview'
      });
      added += 1;
    });
    if (added) {
      invalidateHandout();
      if (!state.running) state.run = null;
      toast(`已添加 ${added} 份答题卡，姓名可在队列中修改。`, 'success');
    }
    if (rejected) toast(`已忽略 ${rejected} 个非图片文件。`, 'warning');
    if (duplicated) toast(`已跳过 ${duplicated} 个重复图片。`, 'info');
    renderAll();
  }

  function addTextItem(silent = false) {
    if (state.handout.loading) {
      toast('教师学案正在生成，请完成后再修改队列。', 'warning');
      return null;
    }
    const name = $('student-name-input').value.trim();
    const essay = $('essay-input').value.trim();
    if (!name) {
      toast('请先填写学生姓名。', 'warning');
      $('student-name-input').focus();
      return null;
    }
    if (!essay) {
      toast('请先粘贴英文作文正文。', 'warning');
      $('essay-input').focus();
      return null;
    }
    const item = {
      id: uid(),
      kind: 'text',
      file: null,
      fileKey: '',
      previewUrl: '',
      name: name.slice(0, 80),
      filename: `${name.slice(0, 80)}.txt`,
      text: essay,
      status: 'pending',
      error: '',
      result: null,
      pipelineSteps: [],
      reportTab: 'overview'
    };
    state.items.push(item);
    $('student-name-input').value = '';
    $('essay-input').value = '';
    $('essay-word-count').textContent = '0 词';
    invalidateHandout();
    if (!state.running) state.run = null;
    renderAll();
    if (!silent) toast(`已将「${item.name}」的作文加入队列。`, 'success');
    return item;
  }

  function maybeAutoAddText() {
    if (state.activeTab !== 'text') return true;
    const hasDraft = $('student-name-input').value.trim() || $('essay-input').value.trim();
    return hasDraft ? Boolean(addTextItem(true)) : true;
  }

  function removeItem(id) {
    if (state.running || state.handout.loading) return;
    const index = state.items.findIndex((item) => item.id === id);
    if (index < 0) return;
    const [removed] = state.items.splice(index, 1);
    if (removed.previewUrl) URL.revokeObjectURL(removed.previewUrl);
    invalidateHandout();
    state.run = null;
    renderAll();
  }

  function clearQueue() {
    if (!state.items.length || state.running || state.handout.loading) return;
    if (!window.confirm('确定清空全部作文及当前批改结果吗？此操作不会影响已保存到输出目录的 PDF。')) return;
    state.items.forEach((item) => { if (item.previewUrl) URL.revokeObjectURL(item.previewUrl); });
    state.items = [];
    state.run = null;
    invalidateHandout();
    renderAll();
    toast('队列与页面结果已清空。', 'success');
  }

  function invalidateHandout() {
    state.handout.data = null;
    state.handout.error = '';
  }

  function makeFilterChips(container, options, activeValue, onSelect) {
    container.replaceChildren();
    options.forEach((option) => {
      const chip = el('button', `filter-chip${option.value === activeValue ? ' is-active' : ''}`);
      chip.type = 'button';
      chip.setAttribute('aria-pressed', String(option.value === activeValue));
      chip.append(document.createTextNode(option.label));
      if (option.count !== undefined) chip.append(el('span', 'chip-count', option.count));
      chip.addEventListener('click', () => onSelect(option.value));
      container.append(chip);
    });
  }

  function renderQueue() {
    const list = $('queue-list');
    list.replaceChildren();
    const total = state.items.length;
    const pending = state.items.filter((item) => item.status !== 'success').length;
    const succeeded = total - pending;
    const failed = state.items.filter((item) => item.status === 'error').length;
    $('empty-queue').hidden = total > 0;
    $('intake-count').textContent = `${total} 份`;
    $('queue-summary').textContent = total
      ? `${total} 份作文 · ${succeeded} 份已完成 · ${pending} 份待处理`
      : '尚未添加作文';

    makeFilterChips(
      $('queue-filters'),
      [
        { value: 'all', label: '全部', count: total },
        { value: 'todo', label: '待处理', count: pending },
        { value: 'success', label: '已完成', count: succeeded },
        { value: 'error', label: '失败', count: failed }
      ],
      state.queueFilter,
      (value) => {
        state.queueFilter = value;
        renderQueue();
      }
    );

    const visible = state.items.filter((item) => {
      if (state.queueFilter === 'todo') return item.status !== 'success';
      if (state.queueFilter === 'success') return item.status === 'success';
      if (state.queueFilter === 'error') return item.status === 'error';
      return true;
    });

    if (total && !visible.length) {
      const note = el('li', 'queue-empty-note', '当前筛选条件下没有作文。');
      list.append(note);
    }

    visible.forEach((item) => {
      const row = el('li', `queue-item is-${item.status}`);
      row.dataset.itemId = item.id;
      const thumb = el('div', 'queue-thumb');
      if (item.kind === 'image') {
        const image = el('img');
        image.src = item.previewUrl;
        image.alt = `${item.name || '学生'}的答题卡缩略图`;
        thumb.append(image);
      } else {
        thumb.append(el('span', '', 'Aa'));
      }
      const main = el('div', 'queue-main');
      const top = el('div', 'queue-item-top');
      const name = el('input', 'queue-name-input');
      name.type = 'text';
      name.value = item.name;
      name.maxLength = 80;
      name.setAttribute('aria-label', '学生姓名');
      name.disabled = state.running || state.handout.loading;
      name.addEventListener('input', () => { item.name = name.value; });
      name.addEventListener('change', () => {
        item.name = name.value.trim() || '未命名学生';
        name.value = item.name;
        renderResults();
      });
      top.append(name, el('span', `status-badge status-${item.status}`, STATUS_LABELS[item.status] || item.status));
      main.append(top);
      const meta = item.kind === 'image'
        ? `${item.filename} · ${formatBytes(item.file.size)}`
        : `直接粘贴文本 · ${countWords(item.text)} 词`;
      main.append(el('span', 'queue-meta', meta));
      if (item.error) main.append(el('p', 'item-error', item.error));
      const remove = el('button', 'remove-item', '×');
      remove.type = 'button';
      remove.title = '从队列删除';
      remove.setAttribute('aria-label', `删除 ${item.name || '该学生'} 的作文`);
      remove.disabled = state.running || state.handout.loading;
      remove.addEventListener('click', () => removeItem(item.id));
      row.append(thumb, main, remove);
      list.append(row);
    });
  }

  // -------------------------------------------------------------------------
  // 报告渲染
  // -------------------------------------------------------------------------

  const PIPELINE_STATUS_CLASS = {
    完成: 'done', 跳过: 'skipped', 失败: 'failed',
    done: 'done', skipped: 'skipped', failed: 'failed', error: 'failed'
  };

  function pipelineStatusClass(status) {
    return PIPELINE_STATUS_CLASS[status] || PIPELINE_STATUS_CLASS[String(status).toLowerCase()] || 'done';
  }

  function makePipelineDetails(steps) {
    if (!Array.isArray(steps) || !steps.length) return null;
    const details = el('details', 'pipeline-details');
    details.append(el('summary', '', `查看处理流程（${steps.length} 步）`));
    const list = el('ol', 'pipeline-list');
    steps.forEach((step, index) => {
      const row = el('li', 'pipeline-step');
      const copy = el('span');
      copy.append(el('strong', '', `${index + 1}. ${step.name || step.step || '处理步骤'}`));
      if (step.result !== undefined && step.result !== null && step.result !== '') {
        copy.append(el('small', '', formatValue(step.result)));
      }
      const status = asText(step.status).trim() || '完成';
      row.append(copy, el('span', `pipeline-step-status is-${pipelineStatusClass(status)}`, status));
      list.append(row);
    });
    details.append(list);
    return details;
  }

  function reportPathUrl(path) {
    const normalized = asText(path).replace(/\\/g, '/').replace(/^\.\//, '').replace(/^\/+/, '');
    // 逐段编码：保留目录分隔符，路径里的 % 与中文都能正确还原
    return `/api/reports/${normalized.split('/').map(encodeURIComponent).join('/')}`;
  }

  function pdfFilename(path, fallback = '墨评Essay-批改报告.pdf') {
    const normalized = asText(path).replace(/\\/g, '/');
    return normalized.split('/').filter(Boolean).pop() || fallback;
  }

  function makePdfActions(path, name) {
    const actions = el('div', 'pdf-actions');
    const preview = el('button', 'button button-quiet button-small', '预览 PDF');
    preview.type = 'button';
    preview.addEventListener('click', () => openPdf(path, `${name} · 批改报告`));
    const download = el('a', 'button button-quiet button-small', '下载 PDF');
    download.href = reportPathUrl(path);
    download.download = pdfFilename(path);
    actions.append(preview, download);
    return actions;
  }

  function buildHighlightedEssay(text, glossary) {
    const frag = document.createDocumentFragment();
    const source = asText(text);
    const items = (Array.isArray(glossary) ? glossary : [])
      .map((item) => ({ expression: asText(item && item.expression).trim(), meaning: asText(item && item.meaning).trim() }))
      .filter((item) => item.expression);
    if (!items.length || !source) {
      frag.append(document.createTextNode(source));
      return { frag, count: 0 };
    }
    const unique = [];
    const seen = new Set();
    items
      .slice()
      .sort((a, b) => b.expression.length - a.expression.length)
      .forEach((item) => {
        const key = item.expression.toLowerCase();
        if (seen.has(key)) return;
        seen.add(key);
        unique.push(item);
      });
    const pattern = unique.map((item) => escapeRegExp(item.expression)).join('|');
    let regex;
    try {
      // 忽略大小写：句首词块常被大写，严格匹配会漏标
      regex = new RegExp(`(${pattern})`, 'gi');
    } catch (_) {
      frag.append(document.createTextNode(source));
      return { frag, count: 0 };
    }
    let cursor = 0;
    let count = 0;
    let match;
    while ((match = regex.exec(source)) !== null) {
      if (match.index > cursor) frag.append(document.createTextNode(source.slice(cursor, match.index)));
      const lower = match[0].toLowerCase();
      const found = unique.find((item) => item.expression.toLowerCase() === lower);
      const mark = el('mark', '', match[0]);
      if (found && found.meaning) mark.append(el('i', '', `（${found.meaning}）`));
      frag.append(mark);
      count += 1;
      cursor = match.index + match[0].length;
      if (regex.lastIndex === match.index) regex.lastIndex += 1;
    }
    if (cursor < source.length) frag.append(document.createTextNode(source.slice(cursor)));
    return { frag, count };
  }

  function makeScoreSummary(report) {
    const wrap = el('div', 'score-summary');
    const maxScore = report.max_score;
    const hasScore = report.total_score !== undefined && report.total_score !== null && report.total_score !== '';

    const content = el('div', 'score-cell');
    content.append(el('span', 'cell-label', '作文内容得分'));
    const contentValue = el('span', 'cell-value', hasScore ? String(report.content_score ?? '—') : '—');
    if (hasScore && maxScore) contentValue.append(el('small', '', ` / ${maxScore}`));
    content.append(contentValue);
    content.append(el('span', 'cell-note', report.band || '未评分'));
    wrap.append(content);

    const handwriting = el('div', 'score-cell');
    handwriting.append(el('span', 'cell-label', '书写加分 / 扣分'));
    const adjustment = Number(report.handwriting_adjustment || 0);
    const adjustmentText = hasScore ? (adjustment > 0 ? `+${adjustment}` : String(adjustment)) : '—';
    handwriting.append(el('span', 'cell-value', adjustmentText));
    const average = report.handwriting_average;
    handwriting.append(el('span', 'cell-note', average ? `书写平均 ${average}/10` : '未提供书写评分'));
    wrap.append(handwriting);

    const total = el('div', 'score-cell is-total');
    total.append(el('span', 'cell-label', '总分'));
    const totalValue = el('span', 'cell-value', hasScore ? String(report.total_score) : '—');
    if (hasScore && maxScore) totalValue.append(el('small', '', ` / ${maxScore}`));
    total.append(totalValue);
    total.append(el('span', 'cell-note', hasScore ? '内容得分 ± 书写加减分' : '本次未开启 AI 评分'));
    wrap.append(total);
    return wrap;
  }

  function makeHandwritingChips(handwriting) {
    if (!handwriting || typeof handwriting !== 'object') return null;
    const chips = el('div', 'handwriting-chips');
    HANDWRITING_FIELDS.forEach(([key, label]) => {
      const value = handwriting[key];
      if (value === undefined || value === null || value === '') return;
      const chip = el('span', 'handwriting-chip');
      chip.append(document.createTextNode(`${label} `));
      chip.append(el('b', '', String(value)));
      chips.append(chip);
    });
    if (handwriting.average !== undefined && handwriting.average !== null && handwriting.average !== '') {
      const chip = el('span', 'handwriting-chip');
      chip.append(document.createTextNode('平均 '));
      chip.append(el('b', '', String(handwriting.average)));
      chips.append(chip);
    }
    return chips.children.length ? chips : null;
  }

  function makeOverviewPane(item, result, report) {
    const pane = el('div', 'report-pane');
    pane.append(makeScoreSummary(report));
    [['情节梗概', report.plot_summary],
      ['情节判断', report.plot_judgement],
      ['叙述节奏（只作反馈，不计入评分）', report.pacing_note]]
      .filter(([, value]) => asText(value).trim())
      .forEach(([label, value]) => {
        const block = el('div', 'teacher-note-box');
        block.append(el('strong', '', `${label}：`));
        block.append(document.createTextNode(asText(value)));
        pane.append(block);
      });
    pane.append(el('p', 'overall-comment', asText(report.overall_comment, '（AI 未返回整体评价。）')));
    if (report.handwriting_note) {
      const note = el('div', 'teacher-note-box');
      note.append(el('strong', '', '书写说明：'));
      note.append(document.createTextNode(report.handwriting_note));
      pane.append(note);
    }
    const chips = makeHandwritingChips(result.handwriting);
    if (chips) pane.append(chips);
    if (report.teacher_note) {
      const note = el('div', 'teacher-note-box');
      note.style.marginTop = '10px';
      note.append(el('strong', '', '教师备注：'));
      note.append(document.createTextNode(report.teacher_note));
      pane.append(note);
    }
    return pane;
  }

  function makeErrorsPane(report) {
    const pane = el('div', 'report-pane');
    const errors = Array.isArray(report.errors) ? report.errors : [];
    if (!errors.length) {
      pane.append(el('p', 'overview-empty', '本次未返回错误记录。'));
      return pane;
    }
    const groups = new Map();
    errors.forEach((error) => {
      const label = asText(error.type_label, '其他');
      if (!groups.has(label)) groups.set(label, []);
      groups.get(label).push(error);
    });
    const wrap = el('div', 'error-groups');
    groups.forEach((items, label) => {
      const group = el('div', 'error-group');
      const head = el('div', 'error-group-head');
      head.append(el('span', '', label));
      head.append(el('span', 'error-group-count', `${items.length} 处`));
      group.append(head);
      items.forEach((error) => {
        const row = el('div', 'error-item');
        if (error.original) {
          const line = el('div', 'error-line is-original');
          line.append(el('span', 'error-tag', '原句'));
          line.append(el('span', 'error-text', error.original));
          row.append(line);
        }
        if (error.corrected) {
          const line = el('div', 'error-line is-corrected');
          line.append(el('span', 'error-tag', '改正'));
          line.append(el('span', 'error-text', error.corrected));
          row.append(line);
        }
        if (error.explanation) row.append(el('p', 'error-explain', error.explanation));
        group.append(row);
      });
      wrap.append(group);
    });
    pane.append(wrap);
    return pane;
  }

  function makePolishPane(report) {
    const pane = el('div', 'report-pane');
    const polish = Array.isArray(report.sentence_polish) ? report.sentence_polish : [];
    if (!polish.length) {
      pane.append(el('p', 'overview-empty', '本次未返回逐句精修。'));
      return pane;
    }
    const list = el('div', 'polish-list');
    polish.forEach((row) => {
      const item = el('div', 'polish-item');
      if (row.original) item.append(el('p', 'polish-original', row.original));
      if (row.polished) item.append(el('p', 'polish-new', row.polished));
      if (row.note) item.append(el('p', 'polish-note', row.note));
      list.append(item);
    });
    pane.append(list);
    return pane;
  }

  function makeEssayPane(report) {
    const pane = el('div', 'report-pane');
    const text = asText(report.polished_essay);
    if (!text) {
      pane.append(el('p', 'overview-empty', '本次未返回润色后全文。'));
      return pane;
    }
    const body = el('div', 'polished-essay');
    const { frag, count } = buildHighlightedEssay(text, report.glossary);
    body.append(frag);
    pane.append(body);
    const glossary = Array.isArray(report.glossary) ? report.glossary : [];
    if (glossary.length) {
      pane.append(el('p', 'report-note', count
        ? `已标出 ${count} 处升级词块，括号内为中文释义。`
        : '本次未能在正文中匹配到升级词块。'));
    }
    return pane;
  }

  function makeCorpusPane(report) {
    const pane = el('div', 'report-pane');
    const corpus = Array.isArray(report.corpus) ? report.corpus : [];
    const pattern = report.sentence_pattern && typeof report.sentence_pattern === 'object'
      ? report.sentence_pattern : null;
    if (!corpus.length && !pattern) {
      pane.append(el('p', 'overview-empty', '本次未返回语料。'));
      return pane;
    }
    const list = el('div', 'corpus-list');
    corpus.forEach((entry) => {
      const item = el('div', 'corpus-item');
      const head = el('div', 'corpus-head');
      head.append(el('span', 'corpus-expression', asText(entry.expression)));
      if (entry.meaning) head.append(el('span', 'corpus-meaning', entry.meaning));
      item.append(head);
      if (entry.usage) item.append(el('p', 'corpus-usage', entry.usage));
      list.append(item);
    });
    if (corpus.length) pane.append(list);
    if (pattern) {
      const box = el('div', 'teacher-note-box');
      box.append(el('strong', '', '高分句式：'));
      box.append(document.createTextNode(asText(pattern.pattern)));
      if (asText(pattern.meaning).trim()) box.append(el('p', 'corpus-usage', asText(pattern.meaning)));
      if (asText(pattern.example).trim()) box.append(el('p', 'corpus-usage', `例句：${asText(pattern.example)}`));
      if (asText(pattern.usage).trim()) box.append(el('p', 'corpus-usage', `用在哪：${asText(pattern.usage)}`));
      pane.append(box);
    }
    return pane;
  }

  function makeOriginalPane(item, result) {
    const pane = el('div', 'report-pane');
    pane.append(el('pre', 'original-essay', asText(result.essay_text, item.text || '未返回原文。')));
    return pane;
  }

  function makeMarkdownPane(item, result) {
    const pane = el('div', 'report-pane');
    const markdown = asText(result.grading_markdown, '本次响应未包含 grading_markdown。');
    pane.append(el('pre', 'raw-markdown', markdown));
    const actions = el('div', 'pdf-actions');
    actions.style.marginTop = '10px';
    const copy = el('button', 'button button-quiet button-small', '复制 Markdown');
    copy.type = 'button';
    copy.addEventListener('click', async () => {
      const ok = await copyText(markdown);
      toast(ok ? '报告 Markdown 已复制到剪贴板。' : '复制失败，请手动选择文本复制。', ok ? 'success' : 'warning');
    });
    actions.append(copy);
    pane.append(actions);
    pane.append(el('p', 'report-note', '安全提示：报告仅作为纯文本显示，AI 返回的 HTML 不会被执行。'));
    return pane;
  }

  function sheetSection(number, title) {
    const section = el('section', 'sheet-section');
    const head = el('h3', 'sheet-heading');
    head.append(el('span', 'sheet-no', String(number)));
    head.append(el('span', '', title));
    section.append(head);
    return section;
  }

  // 中文说明里的英文片段统一成深蓝色，与导出的 PDF 版式保持一致
  function appendRichText(node, text) {
    const source = asText(text);
    const pattern = /[A-Za-z][A-Za-z0-9'’\-\s,.?!:;()]*[A-Za-z0-9.?!]|[A-Za-z]/g;
    let last = 0;
    let match = pattern.exec(source);
    while (match) {
      if (match.index > last) node.append(document.createTextNode(source.slice(last, match.index)));
      node.append(el('span', 'sheet-en', match[0]));
      last = match.index + match[0].length;
      match = pattern.exec(source);
    }
    if (last < source.length) node.append(document.createTextNode(source.slice(last)));
  }

  // 评分项里的数字统一显示成整数（模型偶尔给 5.0）
  function numText(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return asText(value);
    return Number.isInteger(number) ? String(number) : number.toFixed(1);
  }

  function sheetNumbered(items, className) {
    const list = el('ol', `sheet-numbered${className ? ` ${className}` : ''}`);
    items.forEach((build) => {
      const item = el('li');
      item.append(build());
      list.append(item);
    });
    return list;
  }

  function makeSheetPane(report) {
    const pane = el('div', 'report-pane');
    const sheet = report.sheet && typeof report.sheet === 'object' ? report.sheet : null;
    if (!sheet) {
      pane.append(el('p', 'overview-empty', '本次未返回精批单正文。'));
      return pane;
    }

    const body = el('div', 'sheet');
    let number = 0;
    const nextNumber = () => { number += 1; return number; };
    const list = (value) => (Array.isArray(value) ? value : []);
    const text = (value) => asText(value).trim();

    // 一、整体评价与亮点
    const hasScore = sheet.score !== undefined && sheet.score !== null && sheet.score !== '';
    const reviewTargets = list(sheet.review_targets).filter((item) => text(item));
    {
      const section = sheetSection(nextNumber(), '整体评价与亮点');
      const card = el('div', 'sheet-card sheet-verdict');
      if (hasScore) {
        const score = el('p', 'sheet-score');
        score.append(el('span', 'sheet-label', '档次与得分 '));
        score.append(el('strong', '', text(sheet.band)));
        score.append(el('span', 'sheet-score-max', `（实考 ${sheet.score} / ${sheet.max_score ?? ''} 分）`));
        if (text(sheet.level)) {
          score.append(el('span', 'sheet-label', '　当前水平轨道 '));
          score.append(el('span', 'sheet-tag is-level', text(sheet.level)));
          if (text(sheet.level_note)) score.append(el('span', 'sheet-note', ` · ${text(sheet.level_note)}`));
        }
        card.append(score);
      }
      card.append(el(
        'p',
        'sheet-note',
        reviewTargets.length
          ? `复查记录：首次记录，已记下下次盯紧的 ${reviewTargets.length} 个点`
          : '复查记录：首次记录',
      ));
      const highlights = list(sheet.highlights).filter((item) => item && (text(item.quote) || text(item.praise)));
      if (highlights.length) {
        card.append(el('p', 'sheet-note', '写得好的地方'));
        highlights.forEach((item, index) => {
          const line = el('p', 'sheet-text');
          line.append(el('span', 'sheet-num', `${index + 1}. `));
          if (text(item.quote)) line.append(el('strong', 'sheet-quote', `“${text(item.quote)}” `));
          appendRichText(line, item.praise);
          card.append(line);
        });
      }
      if (text(sheet.handwriting_tip)) {
        const line = el('p', 'sheet-text');
        line.append(el('span', 'sheet-label', '卷面提醒 '));
        appendRichText(line, sheet.handwriting_tip);
        card.append(line);
      }
      section.append(card);
      body.append(section);
    }

    // 二、高考评分对照表（黄底项为本阶段练习重点）
    const dimensions = list(sheet.dimensions).filter((item) => item && text(item.name));
    if (dimensions.length) {
      const section = sheetSection(nextNumber(), '高考评分对照表（黄底项为本阶段练习重点）');
      const grid = el('div', 'sheet-dims is-rubric');
      ['高考评分项', '审题与写作要求', '参考分', '老师评语']
        .forEach((label) => grid.append(el('span', 'sheet-dim-head', label)));
      dimensions.forEach((item, index) => {
        const name = el('span', 'sheet-dim-cell is-name' + (item.focus ? ' is-focus' : ''));
        name.dataset.label = '高考评分项';
        appendRichText(name, `${index + 1}. ${text(item.name)}${item.focus ? '（重点）' : ''}`);
        const requirement = el('span', 'sheet-dim-cell is-requirement' + (item.focus ? ' is-focus' : ''));
        requirement.dataset.label = '审题与写作要求';
        appendRichText(requirement, item.requirement);
        const score = el('span', 'sheet-dim-cell is-score' + (item.focus ? ' is-focus' : ''));
        score.dataset.label = '参考分';
        score.textContent = `${numText(item.score)} / ${numText(item.max)} 分`;
        const reason = el('span', 'sheet-dim-cell is-reason' + (item.focus ? ' is-focus' : ''));
        reason.dataset.label = '老师评语';
        appendRichText(reason, item.reason);
        grid.append(name, requirement, score, reason);
      });
      section.append(grid);
      body.append(section);
    }

    // 三、重点修改清单：A 点拨与选择 / B 硬伤当场订正
    const fixesA = list(sheet.fixes_a).filter((item) => item && text(item.original));
    const fixesB = list(sheet.fixes_b).filter((item) => item && (text(item.original) || text(item.explain)));
    if (fixesA.length || fixesB.length) {
      const section = sheetSection(nextNumber(), '重点修改清单（先自己判断，再动笔）');
      if (fixesA.length) {
        section.append(el('p', 'sheet-sub-head', `A. 本阶段重点修改（${fixesA.length} 处 · 点拨与选择）`));
        fixesA.forEach((item, index) => {
          const card = el('div', 'sheet-card sheet-fix-a');
          const head = el('p', 'sheet-text');
          head.append(el('span', 'sheet-num', `${index + 1}. `));
          head.append(el('strong', 'sheet-quote', text(item.original)));
          if (text(item.tag)) head.append(el('span', 'sheet-tag-chip', text(item.tag)));
          card.append(head);
          if (text(item.hint)) {
            const hint = el('p', 'sheet-text');
            hint.append(el('span', 'sheet-label', '想一想 '));
            appendRichText(hint, item.hint);
            card.append(hint);
          }
          list(item.chunks).forEach((chunk) => {
            if (!chunk || !text(chunk.slot)) return;
            const line = el('p', 'sheet-text');
            line.append(el('span', 'sheet-label', `【替 ${text(chunk.slot)}】`));
            list(chunk.options).forEach((option, optionIndex) => {
              if (optionIndex) line.append(el('span', 'sheet-chunk-or', '　或　'));
              const word = el('span', 'sheet-chunk-word');
              appendRichText(word, option && option.text);
              line.append(word);
              const label = text(option && option.label) || (optionIndex ? '进阶' : '');
              if (label) line.append(el('span', 'sheet-chunk-label', `（${label}）`));
            });
            card.append(line);
          });
          card.append(el('p', 'sheet-choices', '我的决定：□ 采纳　　□ 改一改再用　　□ 保留原句'));
          const reason = el('div', 'sheet-lines');
          reason.append(el('span', 'sheet-label', '理由'));
          reason.append(el('span', 'sheet-rule'));
          card.append(reason);
          section.append(card);
        });
      }
      if (fixesB.length) {
        section.append(el('p', 'sheet-sub-head', `B. 用词与语法硬伤（${fixesB.length} 处 · 直接指出 + 当场订正）`));
        const card = el('div', 'sheet-card sheet-fix-b');
        card.append(sheetNumbered(fixesB.map((item) => () => {
          const wrap = el('div');
          const head = el('p', 'sheet-text');
          head.append(el('strong', 'sheet-quote', text(item.original)));
          if (text(item.tag)) head.append(el('span', 'sheet-tag-chip', text(item.tag)));
          wrap.append(head);
          if (text(item.explain)) {
            const line = el('p', 'sheet-text');
            line.append(el('span', 'sheet-label', '直接指出 '));
            appendRichText(line, item.explain);
            wrap.append(line);
          }
          const mode = text(item.fix_mode) || 'rewrite';
          const modeLabel = { fill: '填空', strike: '划掉错误项', rewrite: '整句改写' }[mode] || '整句改写';
          const exercise = el('p', 'sheet-text');
          exercise.append(el('span', 'sheet-label', `当场订正（${modeLabel}） `));
          if (mode === 'fill' && text(item.fix_blank)) {
            appendRichText(exercise, item.fix_blank);
          } else if (mode === 'strike' && text(item.original)) {
            exercise.append(el('strong', 'sheet-quote', text(item.original)));
          }
          wrap.append(exercise);
          const rule = el('div', 'sheet-lines');
          rule.append(el('span', 'sheet-label', '订正'));
          rule.append(el('span', 'sheet-rule'));
          wrap.append(rule);
          return wrap;
        }), 'is-hard'));
        section.append(card);
      } else if (fixesA.length) {
        section.append(el('p', 'sheet-sub-head', 'B. 用词与语法硬伤：无明显硬伤。'));
      }
      body.append(section);
    }

    // 四、2 分钟语境迁移小练
    const drill = sheet.drill && typeof sheet.drill === 'object' ? sheet.drill : {};
    if (text(drill.stem)) {
      const section = sheetSection(nextNumber(), '2 分钟语境迁移小练');
      const card = el('div', 'sheet-card sheet-drill');
      const stem = el('p', 'sheet-text');
      stem.append(el('span', 'sheet-label', '题干 '));
      appendRichText(stem, drill.stem);
      card.append(stem);
      const lines = el('div', 'sheet-lines is-wide');
      lines.append(el('span', 'sheet-label', '作答'));
      const drillLines = Math.min(2, Math.max(1, Number(drill.lines) || 2));
      for (let index = 0; index < drillLines; index += 1) lines.append(el('span', 'sheet-rule'));
      card.append(lines);
      section.append(card);
      body.append(section);
    }

    // 五、给 AI 挑刺 & 5 分钟无 AI 手写重写
    const task = sheet.task && typeof sheet.task === 'object' ? sheet.task : {};
    const constraints = list(task.constraints).filter((item) => text(item));
    {
      const section = sheetSection(nextNumber(), '给 AI 挑刺 & 5 分钟无 AI 手写重写');
      const card = el('div', 'sheet-card sheet-ai');
      const boundary = el('p', 'sheet-text');
      boundary.append(el('span', 'sheet-num', '1. '));
      boundary.append(el('span', 'sheet-label', '拿不准的地方（请和老师、同桌商量）'));
      appendRichText(boundary, text(sheet.ai_boundary) || '本次无');
      card.append(boundary);
      const critique = el('p', 'sheet-text');
      critique.append(el('span', 'sheet-num', '2. '));
      critique.append(el('span', 'sheet-label', '给 AI 挑刺'));
      appendRichText(critique, '我觉得上面 AI 有 1 条修改意见不够准确，或者没理解我的原意，它是：');
      card.append(critique);
      const critiqueLines = el('div', 'sheet-lines is-wide');
      critiqueLines.append(el('span', 'sheet-rule'));
      card.append(critiqueLines);
      if (text(task.target) || constraints.length) {
        const rewrite = el('p', 'sheet-text');
        rewrite.append(el('span', 'sheet-num', '3. '));
        rewrite.append(el('span', 'sheet-label', '5 分钟无 AI 手写重写（行距 1cm，虚线为衡水体辅助线）'));
        appendRichText(rewrite, task.target);
        card.append(rewrite);
        if (constraints.length) {
          card.append(sheetNumbered(constraints.map((item) => () => {
            const content = el('span');
            appendRichText(content, item);
            return content;
          }), 'is-task'));
        }
        const lines = el('div', 'sheet-lines is-wide');
        lines.append(el('span', 'sheet-label', '重写区（手写）'));
        const lineCount = Math.min(5, Math.max(2, Number(sheet.write_lines) || 3));
        for (let index = 0; index < lineCount; index += 1) lines.append(el('span', 'sheet-rule'));
        card.append(lines);
      }
      section.append(card);
      body.append(section);
    }

    const teacher = el('div', 'sheet-lines');
    teacher.append(el('span', 'sheet-label', '教师批注'));
    teacher.append(el('span', 'sheet-rule'));
    body.append(teacher);

    // 教师留存：虚线框，发给学生时可折叠或裁去
    const teacherTags = list(sheet.teacher_tags).filter((item) => text(item));
    const teacherVerdict = text(sheet.teacher_verdict);
    const teacherAlert = text(sheet.teacher_alert);
    const answerKey = fixesB
      .map((item, index) => (text(item.fix) ? `${fixesA.length + index + 1}. ${text(item.fix)}` : ''))
      .filter(Boolean)
      .join('　');
    if (teacherTags.length || teacherVerdict || teacherAlert || reviewTargets.length || answerKey) {
      const box = el('div', 'sheet-teacher');
      box.append(el('p', 'sheet-teacher-head', '教师留存 · 下次批改复查提醒（发给学生时可沿虚线折叠或裁去）'));
      [['共性问题归类', teacherTags.join('　')],
        ['判档核对', teacherVerdict],
        ['面批提醒', teacherAlert],
        ['下次复查要点', reviewTargets.join('；')],
        ['硬伤订正参考答案', answerKey]]
        .filter(([, value]) => value)
        .forEach(([label, value]) => {
          const line = el('p', 'sheet-text');
          line.append(el('span', 'sheet-label', label));
          appendRichText(line, value);
          box.append(line);
        });
      body.append(box);
    }

    pane.append(body);
    return pane;
  }

  function makeReportViewer(item) {
    const result = item.result || {};
    const report = result.report && typeof result.report === 'object' ? result.report : {};
    const wrap = el('div', 'report-viewer');
    const innovative = result.mode === 'innovative' || report.mode === 'innovative';

    const counts = {
      errors: Array.isArray(report.errors) ? report.errors.length : 0,
      polish: Array.isArray(report.sentence_polish) ? report.sentence_polish.length : 0,
      corpus: Array.isArray(report.corpus) ? report.corpus.length : 0
    };
    const panes = innovative
      ? {
        sheet: () => makeSheetPane(report),
        original: () => makeOriginalPane(item, result),
        markdown: () => makeMarkdownPane(item, result)
      }
      : {
        overview: () => makeOverviewPane(item, result, report),
        errors: () => makeErrorsPane(report),
        polish: () => makePolishPane(report),
        essay: () => makeEssayPane(report),
        corpus: () => makeCorpusPane(report),
        original: () => makeOriginalPane(item, result),
        markdown: () => makeMarkdownPane(item, result)
      };
    if (!panes[item.reportTab]) item.reportTab = innovative ? 'sheet' : 'overview';

    const tabs = el('div', 'report-tabs');
    tabs.setAttribute('role', 'tablist');
    const panesWrap = el('div', 'report-panes');

    (innovative ? INNOVATIVE_TABS : REPORT_TABS).forEach(([key, label]) => {
      const active = item.reportTab === key;
      const tab = el('button', `report-tab${active ? ' is-active' : ''}`);
      tab.type = 'button';
      tab.id = `report-tab-${item.id}-${key}`;
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-selected', String(active));
      tab.setAttribute('aria-controls', `report-pane-${item.id}-${key}`);
      tab.tabIndex = active ? 0 : -1;
      const count = counts[key];
      tab.append(document.createTextNode(count ? `${label} ${count}` : label));
      tab.addEventListener('click', () => {
        item.reportTab = key;
        renderResults();
      });
      tabs.append(tab);
    });

    Object.keys(panes).forEach((key) => {
      const pane = panes[key]();
      pane.hidden = item.reportTab !== key;
      pane.dataset.pane = key;
      pane.id = `report-pane-${item.id}-${key}`;
      pane.setAttribute('role', 'tabpanel');
      pane.setAttribute('aria-labelledby', `report-tab-${item.id}-${key}`);
      panesWrap.append(pane);
    });

    wrap.append(tabs, panesWrap);
    return wrap;
  }

  function makeErrorCard(item) {
    const card = el('article', 'result-card is-error');
    card.dataset.itemId = item.id;
    const header = el('header', 'result-header');
    header.append(el('div', 'student-avatar', Array.from(item.name.trim() || '学')[0]));
    const identity = el('div', 'result-identity');
    identity.append(el('h3', '', item.name || '未命名学生'));
    identity.append(el('p', '', item.kind === 'image' ? item.filename : '直接粘贴文本'));
    header.append(identity, el('span', 'status-badge status-error', '批改失败'));
    card.append(header);
    const error = el('div', 'result-error');
    error.append(el('strong', '', '本次请求未完成'));
    error.append(document.createTextNode(item.error || '未知错误，请尝试失败重改。'));
    card.append(error);
    const pipeline = makePipelineDetails(item.pipelineSteps);
    if (pipeline) card.append(pipeline);
    const footer = el('footer', 'result-footer');
    footer.append(el('span', 'result-retry-note', '可修改设置后点击「失败重改」，不会重复提交已成功作文。'));
    const retry = el('button', 'button button-quiet button-small', '单独重改');
    retry.type = 'button';
    retry.disabled = state.running || state.handout.loading;
    retry.addEventListener('click', () => startGrading('retry', [item.id]));
    footer.append(retry);
    card.append(footer);
    return card;
  }

  function makeResultCard(item) {
    const result = item.result;
    const report = result.report && typeof result.report === 'object' ? result.report : {};
    const name = asText(result.student_name, item.name || '未命名学生');
    const rubricName = asText(result.rubric && result.rubric.name, configRubric(selectedRubricId()).name);
    const card = el('article', 'result-card is-success');
    card.dataset.itemId = item.id;
    const header = el('header', 'result-header');
    header.append(el('div', 'student-avatar', Array.from(name.trim() || '学')[0]));
    const identity = el('div', 'result-identity');
    identity.append(el('h3', '', name));
    identity.append(el('p', '', result.mode === 'innovative' ? `创新模式 · ${rubricName}` : rubricName));
    header.append(identity);
    const score = el('div', 'result-score');
    const hasScore = report.total_score !== undefined && report.total_score !== null && report.total_score !== '';
    if (hasScore) {
      score.append(el('strong', '', report.total_score));
      const max = report.max_score !== undefined && report.max_score !== null ? ` / ${report.max_score}` : '';
      score.append(el('span', '', max));
      score.append(el('small', '', report.band || 'AI 评分'));
    } else {
      score.append(el('strong', '', '—'));
      score.append(el('small', '', '未评分'));
    }
    header.append(score);
    card.append(header);

    const meta = el('div', 'result-meta');
    meta.style.padding = '14px 20px 0';
    meta.append(el('span', 'meta-chip', `词数 ${result.word_count ?? countWords(result.essay_text || item.text)}`));
    const handwriting = typeof result.handwriting === 'string'
      ? result.handwriting
      : (result.handwriting ? '手写识别' : (item.kind === 'image' ? '图片 OCR' : '文本输入'));
    meta.append(el('span', 'meta-chip', handwriting));
    meta.append(el('span', 'meta-chip', item.kind === 'image' ? item.filename : '直接粘贴文本'));
    card.append(meta);

    card.append(makeReportViewer(item));

    if (result.pdf_error) {
      const pdfError = el('p', 'pdf-error', `PDF 生成提示：${result.pdf_error}`);
      pdfError.style.padding = '0 20px';
      card.append(pdfError);
    }

    const pipeline = makePipelineDetails(result.pipeline_steps || item.pipelineSteps);
    if (pipeline) {
      pipeline.style.padding = '0 20px';
      card.append(pipeline);
    }

    const footer = el('footer', 'result-footer');
    footer.append(el('span', 'result-retry-note', asText(result.student_key, item.id)));
    if (result.pdf_path) {
      footer.append(makePdfActions(result.pdf_path, name));
    } else if (!result.pdf_error) {
      footer.append(el('span', 'field-hint', '本次未返回 PDF 文件'));
    }
    card.append(footer);
    return card;
  }

  // -------------------------------------------------------------------------
  // 班级概览
  // -------------------------------------------------------------------------

  function renderOverview() {
    const overview = $('overview');
    const completed = state.items.filter((item) => item.status === 'success' && item.result);
    const failed = state.items.filter((item) => item.status === 'error').length;
    if (!completed.length) {
      overview.hidden = true;
      return;
    }
    overview.hidden = false;

    const scored = completed.filter((item) => {
      const report = item.result.report || {};
      return report.total_score !== undefined && report.total_score !== null && report.total_score !== '';
    });
    const maxScore = scored.length ? (scored[0].result.report.max_score || 25) : 25;
    const totals = scored.map((item) => Number(item.result.report.total_score));
    const average = totals.length ? totals.reduce((sum, value) => sum + value, 0) / totals.length : null;
    const handwritingValues = completed
      .map((item) => Number((item.result.report || {}).handwriting_average))
      .filter((value) => Number.isFinite(value) && value > 0);
    const handwritingAverage = handwritingValues.length
      ? handwritingValues.reduce((sum, value) => sum + value, 0) / handwritingValues.length
      : null;

    const stats = $('overview-stats');
    stats.replaceChildren();
    const cards = [
      { label: '已完成', value: String(completed.length), sub: failed ? `失败 ${failed} 份` : '全部成功', suffix: '份' },
      { label: '平均总分', value: average === null ? '—' : average.toFixed(1), sub: scored.length ? `满分 ${maxScore}` : '未开启评分', suffix: average === null ? '' : ` / ${maxScore}` },
      { label: '最高分', value: totals.length ? String(Math.max(...totals)) : '—', sub: totals.length ? `最低 ${Math.min(...totals)} 分` : '—', suffix: '' },
      { label: '书写平均', value: handwritingAverage === null ? '—' : handwritingAverage.toFixed(1), sub: handwritingValues.length ? `${handwritingValues.length} 份有书写评分` : '无书写数据', suffix: handwritingAverage === null ? '' : ' / 10' }
    ];
    cards.forEach((card) => {
      const node = el('div', 'stat-card');
      node.append(el('span', 'stat-label', card.label));
      const value = el('span', 'stat-value', card.value);
      if (card.suffix) value.append(el('small', '', card.suffix));
      node.append(value);
      node.append(el('span', 'stat-sub', card.sub));
      stats.append(node);
    });

    // 档位分布
    const bandBars = $('band-bars');
    bandBars.replaceChildren();
    const bandCounts = new Map();
    scored.forEach((item) => {
      const band = asText(item.result.report.band, '未评分');
      bandCounts.set(band, (bandCounts.get(band) || 0) + 1);
    });
    if (!bandCounts.size) {
      bandBars.append(el('p', 'overview-empty', '本次未开启 AI 评分，无档位分布。'));
    } else {
      const maxCount = Math.max(...bandCounts.values());
      Array.from(bandCounts.entries())
        .sort((a, b) => b[1] - a[1])
        .forEach(([band, count]) => {
          const row = el('div', 'band-bar');
          row.append(el('span', '', band));
          const track = el('span', 'band-track');
          const fill = el('span', 'band-fill');
          fill.style.width = `${Math.round(count / maxCount * 100)}%`;
          track.append(fill);
          row.append(track);
          row.append(el('span', 'band-count', String(count)));
          bandBars.append(row);
        });
    }

    // 高频错误类型
    const errorFreq = $('error-freq');
    errorFreq.replaceChildren();
    const typeCounts = new Map();
    completed.forEach((item) => {
      const errors = (item.result.report || {}).errors || [];
      const seen = new Set();
      errors.forEach((error) => {
        const label = asText(error.type_label, '其他');
        if (seen.has(label)) return;
        seen.add(label);
        typeCounts.set(label, (typeCounts.get(label) || 0) + 1);
      });
    });
    if (!typeCounts.size) {
      errorFreq.append(el('p', 'overview-empty', '暂无错误统计。'));
    } else {
      const sorted = Array.from(typeCounts.entries()).sort((a, b) => b[1] - a[1]).slice(0, 6);
      const maxCount = sorted[0][1];
      sorted.forEach(([label, count]) => {
        const row = el('div', 'freq-row');
        row.append(el('span', '', label));
        const track = el('span', 'freq-track');
        const fill = el('span', 'freq-fill');
        fill.style.width = `${Math.round(count / maxCount * 100)}%`;
        track.append(fill);
        row.append(track);
        row.append(el('span', 'freq-count', `${count} 人`));
        errorFreq.append(row);
      });
    }
  }

  // -------------------------------------------------------------------------
  // 安全 Markdown 渲染（只用 DOM API，不拼接 HTML 字符串）
  // -------------------------------------------------------------------------

  const INLINE_PATTERN = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\n]+\*)|(\[[^\]]+\]\((?:https?:\/\/|mailto:)[^\s)]+\))/g;

  function renderInline(parent, text) {
    const source = asText(text);
    let cursor = 0;
    let match;
    INLINE_PATTERN.lastIndex = 0;
    while ((match = INLINE_PATTERN.exec(source)) !== null) {
      if (match.index > cursor) parent.append(document.createTextNode(source.slice(cursor, match.index)));
      if (match[1]) {
        parent.append(el('code', '', match[1].slice(1, -1)));
      } else if (match[2]) {
        parent.append(el('strong', '', match[2].slice(2, -2)));
      } else if (match[3]) {
        parent.append(el('em', '', match[3].slice(1, -1)));
      } else if (match[4]) {
        const parts = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(match[4]);
        if (parts) {
          const link = el('a', '', parts[1]);
          link.href = parts[2];
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          parent.append(link);
        } else {
          parent.append(document.createTextNode(match[4]));
        }
      }
      cursor = match.index + match[0].length;
      if (INLINE_PATTERN.lastIndex === match.index) INLINE_PATTERN.lastIndex += 1;
    }
    if (cursor < source.length) parent.append(document.createTextNode(source.slice(cursor)));
  }

  function splitTableRow(line) {
    let body = line.trim();
    if (body.startsWith('|')) body = body.slice(1);
    // 末尾的 | 是列分隔符；\| 是单元格里转义出来的竖线，不能当分隔符切
    if (body.endsWith('|') && !body.endsWith('\\|')) body = body.slice(0, -1);
    const cells = [];
    let current = '';
    for (let i = 0; i < body.length; i += 1) {
      const ch = body[i];
      if (ch === '\\' && body[i + 1] === '|') {
        current += '|';
        i += 1;
        continue;
      }
      if (ch === '|') {
        cells.push(current.trim());
        current = '';
        continue;
      }
      current += ch;
    }
    cells.push(current.trim());
    return cells;
  }

  function isTableSeparator(line) {
    return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line || '');
  }

  function renderMarkdown(text) {
    const frag = document.createDocumentFragment();
    const lines = asText(text).replace(/\r\n/g, '\n').split('\n');
    let index = 0;

    const isBlockStart = (line) => {
      const trimmed = (line || '').trim();
      if (!trimmed) return true;
      if (trimmed.startsWith('```')) return true;
      if (/^#{1,6}\s+/.test(trimmed)) return true;
      if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) return true;
      if (trimmed.startsWith('>')) return true;
      if (/^([-*+]|\d+\.)\s+/.test(trimmed)) return true;
      if (trimmed.includes('|') && isTableSeparator(lines[index + 1])) return true;
      return false;
    };

    while (index < lines.length) {
      const line = lines[index];
      const trimmed = line.trim();

      if (!trimmed) { index += 1; continue; }

      if (trimmed.startsWith('```')) {
        const body = [];
        index += 1;
        while (index < lines.length && !lines[index].trim().startsWith('```')) {
          body.push(lines[index]);
          index += 1;
        }
        index += 1;
        const pre = el('pre');
        pre.append(el('code', '', body.join('\n')));
        frag.append(pre);
        continue;
      }

      const heading = /^(#{1,6})\s+(.*)$/.exec(trimmed);
      if (heading) {
        const level = Math.min(4, heading[1].length);
        const node = el(`h${level}`);
        renderInline(node, heading[2]);
        frag.append(node);
        index += 1;
        continue;
      }

      if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
        frag.append(el('hr'));
        index += 1;
        continue;
      }

      if (trimmed.includes('|') && isTableSeparator(lines[index + 1])) {
        const headerCells = splitTableRow(line);
        const bodyRows = [];
        index += 2;
        while (index < lines.length && lines[index].trim().includes('|')) {
          bodyRows.push(splitTableRow(lines[index]));
          index += 1;
        }
        const wrap = el('div', 'md-table-wrap');
        const table = el('table');
        const thead = el('thead');
        const headRow = el('tr');
        headerCells.forEach((cell) => {
          const th = el('th');
          renderInline(th, cell);
          headRow.append(th);
        });
        thead.append(headRow);
        table.append(thead);
        const tbody = el('tbody');
        bodyRows.forEach((row) => {
          const tr = el('tr');
          headerCells.forEach((_, cellIndex) => {
            const td = el('td');
            renderInline(td, row[cellIndex] || '');
            tr.append(td);
          });
          tbody.append(tr);
        });
        table.append(tbody);
        wrap.append(table);
        frag.append(wrap);
        continue;
      }

      if (trimmed.startsWith('>')) {
        const quoteLines = [];
        while (index < lines.length && lines[index].trim().startsWith('>')) {
          quoteLines.push(lines[index].trim().replace(/^>\s?/, ''));
          index += 1;
        }
        const quote = el('blockquote');
        renderInline(quote, quoteLines.join(' '));
        frag.append(quote);
        continue;
      }

      const listMatch = /^([-*+]|\d+\.)\s+/.exec(trimmed);
      if (listMatch) {
        const ordered = /^\d+\./.test(listMatch[1]);
        const list = el(ordered ? 'ol' : 'ul');
        while (index < lines.length) {
          const current = lines[index].trim();
          const itemMatch = /^([-*+]|\d+\.)\s+(.*)$/.exec(current);
          if (!itemMatch) break;
          if (ordered !== /^\d+\./.test(itemMatch[1])) break;
          const li = el('li');
          renderInline(li, itemMatch[2]);
          list.append(li);
          index += 1;
        }
        frag.append(list);
        continue;
      }

      const paragraphLines = [];
      while (index < lines.length && !isBlockStart(lines[index])) {
        paragraphLines.push(lines[index].trim());
        index += 1;
      }
      if (!paragraphLines.length) {
        paragraphLines.push(trimmed);
        index += 1;
      }
      const paragraph = el('p');
      renderInline(paragraph, paragraphLines.join(' '));
      frag.append(paragraph);
    }
    return frag;
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (_) {
      // 继续尝试兜底方案
    }
    try {
      const area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.append(area);
      area.select();
      const ok = document.execCommand('copy');
      area.remove();
      return ok;
    } catch (_) {
      return false;
    }
  }

  // -------------------------------------------------------------------------
  // 结果区
  // -------------------------------------------------------------------------

  function hasResult(item) {
    return (item.status === 'success' && item.result) || item.status === 'error';
  }

  function visibleResults() {
    const keyword = state.resultSearch.trim().toLowerCase();
    return state.items.filter((item) => {
      if (!hasResult(item)) return false;
      if (state.resultFilter === 'success' && item.status !== 'success') return false;
      if (state.resultFilter === 'error' && item.status !== 'error') return false;
      if (keyword) {
        const name = asText(item.result && item.result.student_name, item.name || '').toLowerCase();
        if (!name.includes(keyword)) return false;
      }
      return true;
    });
  }

  function renderResultsMeta() {
    const completed = state.items.filter((item) => item.status === 'success' && item.result);
    const failed = state.items.filter((item) => item.status === 'error');
    const visibleAll = state.items.filter(hasResult);
    $('empty-results').hidden = visibleAll.length > 0;
    $('results-toolbar').hidden = visibleAll.length === 0;
    $('results-summary').textContent = visibleAll.length
      ? `共 ${visibleAll.length} 份结果 · 成功 ${completed.length} · 失败 ${failed.length}`
      : '完成批改后，原文、评分与报告会显示在这里。';

    renderOverview();

    makeFilterChips(
      $('result-filters'),
      [
        { value: 'all', label: '全部', count: visibleAll.length },
        { value: 'success', label: '成功', count: completed.length },
        { value: 'error', label: '失败', count: failed.length }
      ],
      state.resultFilter,
      (value) => {
        state.resultFilter = value;
        renderResults();
      }
    );
  }

  function resultCardNode(item) {
    return item.status === 'error' ? makeErrorCard(item) : makeResultCard(item);
  }

  function renderResults() {
    const list = $('results-list');
    list.replaceChildren();
    renderResultsMeta();
    const visible = visibleResults();
    if (!visible.length) {
      if (state.items.some(hasResult)) {
        list.append(el('p', 'overview-empty', '当前筛选条件下没有结果。'));
      }
      return;
    }
    visible.forEach((item) => list.append(resultCardNode(item)));
  }

  // 批改期只替换刚结束的这一张卡片，其余卡片保持原样（滚动位置与展开状态不丢）
  function patchResultCard(item) {
    renderResultsMeta();
    const list = $('results-list');
    const existing = list.querySelector(`.result-card[data-item-id="${CSS.escape(item.id)}"]`);
    const visible = visibleResults();
    const index = visible.indexOf(item);
    if (existing && index >= 0) existing.replaceWith(resultCardNode(item));
    else if (existing) existing.remove();
    else if (index >= 0) {
      // 新卡片按队列顺序插入，单独补批的作文也留在原来的位置
      const next = visible[index + 1];
      const nextNode = next ? list.querySelector(`.result-card[data-item-id="${CSS.escape(next.id)}"]`) : null;
      if (nextNode) nextNode.before(resultCardNode(item));
      else list.append(resultCardNode(item));
    }
    if (!visible.length) {
      list.replaceChildren(
        ...(state.items.some(hasResult) ? [el('p', 'overview-empty', '当前筛选条件下没有结果。')] : [])
      );
    }
  }

  function pdfPaths() {
    const paths = state.items
      .filter((item) => item.status === 'success' && item.result && item.result.pdf_path)
      .map((item) => item.result.pdf_path);
    if (state.handout.data && state.handout.data.pdf_path) paths.push(state.handout.data.pdf_path);
    return [...new Set(paths)];
  }

  function updateActions() {
    const hasConfig = Boolean(state.config);
    const busy = state.running || state.handout.loading;
    const hasDraft = state.activeTab === 'text'
      && Boolean($('student-name-input').value.trim() || $('essay-input').value.trim());
    const gradeable = state.items.some((item) => item.status !== 'success') || hasDraft;
    $('grade-one').disabled = !hasConfig || busy || !gradeable;
    $('grade-all').disabled = !hasConfig || busy || !gradeable;
    $('retry-failed').disabled = !hasConfig || busy || !state.items.some((item) => item.status === 'error');
    $('stop-grading').disabled = !state.running;
    $('clear-queue').disabled = busy || !state.items.length;
    $('download-zip').disabled = state.zipLoading || !pdfPaths().length;
    $('generate-handout').disabled = !hasConfig || busy || !allItemsSuccessful();
    $('add-text').disabled = state.handout.loading;
    $('choose-images').disabled = state.handout.loading;
    $('choose-folder').disabled = state.handout.loading;
  }

  function renderProgress() {
    const progress = $('run-progress');
    if (!state.run) { progress.hidden = true; return; }
    const run = state.run;
    progress.hidden = false;
    const stopped = run.ids.filter((id) => {
      const item = state.items.find((candidate) => candidate.id === id);
      return item && item.status === 'stopped';
    }).length;
    const active = run.ids.filter((id) => {
      const item = state.items.find((candidate) => candidate.id === id);
      return item && item.status === 'processing';
    }).length;
    const done = Math.min(run.total, run.finished + stopped);
    const percent = run.total ? Math.round(done / run.total * 100) : 100;
    $('progress-text').textContent = state.running
      ? (run.stopRequested ? `停止调度中 · 等待 ${active} 个已提交请求完成` : `正在批改 · ${active} 份进行中`)
      : `本轮结束 · 成功 ${run.succeeded} · 失败 ${run.failed}${stopped ? ` · 未提交 ${stopped}` : ''}`;
    $('progress-detail').textContent = `${done} / ${run.total}`;
    $('progress-bar').style.width = `${percent}%`;
    $('progress-track').setAttribute('aria-valuenow', String(percent));
  }

  function renderHandout() {
    const handout = state.handout;
    $('teacher-loading').hidden = !handout.loading;
    $('teacher-content').hidden = handout.loading || !handout.data;
    $('teacher-empty').hidden = handout.loading || Boolean(handout.data);
    if (handout.loading) return;
    if (handout.data) {
      const data = handout.data;
      const container = $('teacher-markdown');
      container.replaceChildren();
      container.append(renderMarkdown(asText(data.teacher_markdown, '本次响应未包含 teacher_markdown。')));
      const extras = [];
      if (data.student_count !== undefined) extras.push(`${data.student_count} 份作文`);
      if (data.cached) extras.push('使用缓存');
      if (data.reused_summaries) extras.push(`复用 ${data.reused_summaries} 份摘要`);
      $('teacher-meta').textContent = extras.join(' · ');
      $('teacher-status').textContent = '教师学案已生成';
      $('teacher-pdf-preview').hidden = !data.pdf_path;
      $('teacher-pdf-download').hidden = !data.pdf_path;
      $('teacher-pdf-error').hidden = !data.pdf_error;
      $('teacher-pdf-error').textContent = data.pdf_error ? `PDF 生成提示：${data.pdf_error}` : '';
      if (data.pdf_path) {
        $('teacher-pdf-download').href = reportPathUrl(data.pdf_path);
        $('teacher-pdf-download').download = pdfFilename(data.pdf_path, '墨评Essay-教师学案.pdf');
      } else {
        $('teacher-pdf-download').removeAttribute('href');
      }
      return;
    }
    const emptyText = $('teacher-empty').querySelector('p');
    if (handout.error) {
      emptyText.textContent = `学案生成失败：${handout.error}。可点击“生成 / 更新学案”重试。`;
    } else if (allItemsSuccessful()) {
      emptyText.textContent = '全部作文已批改成功，可生成班级教学学案。';
    } else {
      emptyText.textContent = '完成整批作文且全部成功后，即可生成班级教学学案。';
    }
  }

  function renderAll() {
    renderRubricDetail();
    renderQueue();
    renderResults();
    renderProgress();
    renderHandout();
    renderReadiness();
    updateActions();
  }

  function allItemsSuccessful() {
    return state.items.length > 0 && state.items.every((item) => item.status === 'success' && item.result);
  }

  // -------------------------------------------------------------------------
  // 批改调度
  // -------------------------------------------------------------------------

  function buildSettingsSnapshot() {
    const provider = currentProvider();
    const mode = currentMode();
    const innovative = mode === 'innovative';
    return {
      provider: $('provider').value,
      model: selectedModel(),
      api_key: $('api-key').value,
      deepseek_api_key: $('deepseek-api-key').value,
      base_url: needsBaseUrl(provider) ? $('base-url').value.trim() : asText(provider && provider.base_url),
      essay_type: $('essay-type').value,
      mode,
      rubric: innovative ? 'gaokao' : selectedRubricId(),
      scoring_enabled: innovative ? true : $('scoring-enabled').checked,
      handwriting_strict: $('handwriting-strict').checked,
      word_count_eval: $('word-count-eval').checked,
      extra_prompt: $('extra-prompt').value,
      thinking_enabled: $('thinking-enabled').checked,
      skill_level: $('skill-level') ? $('skill-level').value : 'full',
      save_pdf: true,
      concurrency: Math.min(8, Math.max(1, Number.parseInt($('concurrency').value, 10) || 2)),
      needs_api_key: Boolean(provider && provider.needs_api_key),
      deepseek_provider: isDeepSeekProvider(provider),
      needs_base_url: needsBaseUrl(provider)
    };
  }

  function validateRun(items, settings, requireOcrKey = true) {
    if (!state.config || !settings.provider) return '服务商配置尚未加载，请点击顶部服务状态重新连接。';
    if (!settings.essay_type) return '请选择作文类型。';
    if (!settings.model) return '请选择或输入批改模型。';
    if (settings.needs_base_url && !settings.base_url) return '当前服务商需要填写 Base URL（OpenAI 兼容地址）。';
    if (settings.needs_api_key && !settings.api_key.trim()) return '当前服务商需要 API Key，请先填写。';
    const hasImages = items.some((item) => item.kind === 'image');
    if (requireOcrKey && hasImages && !settings.deepseek_provider && !settings.deepseek_api_key.trim()) {
      return '非 DeepSeek 模型批改图片时，需要额外填写用于 OCR 的 DeepSeek Key；纯文本批改无需填写。';
    }
    if (items.some((item) => !item.name.trim())) return '队列中有未填写姓名的作文，请补充学生姓名。';
    if (items.some((item) => item.kind === 'text' && !item.text.trim())) return '队列中有空白文本作文，请补充正文或删除。';
    return '';
  }

  function gradePayload(item, settings) {
    const payload = {
      student_name: item.name.trim(),
      essay_type: settings.essay_type,
      mode: settings.mode,
      rubric: settings.rubric,
      scoring_enabled: settings.scoring_enabled,
      handwriting_strict: settings.handwriting_strict,
      word_count_eval: settings.word_count_eval,
      extra_prompt: settings.extra_prompt,
      provider: settings.provider,
      model: settings.model,
      api_key: settings.api_key,
      deepseek_api_key: settings.deepseek_api_key,
      base_url: settings.base_url,
      thinking_enabled: settings.thinking_enabled,
      save_pdf: true
    };
    if (item.kind === 'image') {
      payload.filename = item.filename;
      // image 在发送前由原始 File 转为 dataURL，避免上传过程中长期持有重复字符串。
    } else {
      payload.essay = item.text;
    }
    return payload;
  }

  function fileToDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new ApiError(`无法读取图片「${file.name}」，请确认文件仍可访问。`));
      reader.onabort = () => reject(new ApiError(`图片「${file.name}」读取被取消。`));
      reader.readAsDataURL(file);
    });
  }

  // 批改期只刷新受影响的区域，不重建全部结果卡片
  function renderRunStep(item) {
    renderQueue();
    patchResultCard(item);
    renderProgress();
    renderHandout();
    renderReadiness();
    updateActions();
  }

  async function gradeItem(item, run) {
    item.status = 'processing';
    item.error = '';
    item.pipelineSteps = [];
    renderRunStep(item);
    try {
      const payload = gradePayload(item, run.settings);
      if (item.kind === 'image') payload.image = await fileToDataUrl(item.file);
      const result = await requestJson('/api/grade', { method: 'POST', body: JSON.stringify(payload) });
      if (!result || result.success !== true) throw new ApiError('批改响应缺少 success:true，请检查后端合同。');
      item.result = result;
      item.status = 'success';
      item.name = asText(result.student_name, item.name);
      item.pipelineSteps = Array.isArray(result.pipeline_steps) ? result.pipeline_steps : [];
      item.reportTab = 'overview';
      run.succeeded += 1;
    } catch (error) {
      item.status = 'error';
      item.error = friendlyError(error);
      item.pipelineSteps = error instanceof ApiError && error.data && Array.isArray(error.data.pipeline_steps)
        ? error.data.pipeline_steps
        : [];
      run.failed += 1;
    } finally {
      run.finished += 1;
      renderRunStep(item);
    }
  }

  async function startGrading(mode, onlyIds = null) {
    if (state.running || state.handout.loading) return;
    if (!maybeAutoAddText()) return;
    let candidates;
    if (Array.isArray(onlyIds) && onlyIds.length) {
      candidates = state.items.filter((item) => onlyIds.includes(item.id) && item.status !== 'success');
    } else if (mode === 'trial') {
      const first = state.items.find((item) => item.status !== 'success');
      candidates = first ? [first] : [];
    } else if (mode === 'retry') {
      candidates = state.items.filter((item) => item.status === 'error');
    } else {
      candidates = state.items.filter((item) => item.status !== 'success');
    }
    if (!candidates.length) {
      toast(mode === 'retry' ? '当前没有需要重改的失败作文。' : '请先添加需要批改的作文。', 'info');
      return;
    }
    const settings = buildSettingsSnapshot();
    const validationError = validateRun(candidates, settings);
    if (validationError) {
      toast(validationError, 'warning', 6500);
      return;
    }
    saveSettings();
    const run = {
      mode,
      settings,
      ids: candidates.map((item) => item.id),
      total: candidates.length,
      finished: 0,
      succeeded: 0,
      failed: 0,
      stopRequested: false
    };
    state.run = run;
    state.running = true;
    candidates.forEach((item) => {
      item.status = 'queued';
      item.error = '';
      item.pipelineSteps = [];
    });
    renderAll();
    let cursor = 0;
    const worker = async () => {
      while (!run.stopRequested) {
        const index = cursor;
        cursor += 1;
        if (index >= run.ids.length) return;
        const item = state.items.find((candidate) => candidate.id === run.ids[index]);
        if (!item || item.status !== 'queued') continue;
        await gradeItem(item, run);
      }
    };
    const workerCount = Math.min(settings.concurrency, candidates.length);
    try {
      await Promise.all(Array.from({ length: workerCount }, () => worker()));
    } finally {
      candidates.forEach((item) => {
        if (item.status === 'queued') item.status = 'stopped';
      });
      state.running = false;
      renderAll();
    }
    const stopped = candidates.filter((item) => item.status === 'stopped').length;
    const summary = `本轮完成：成功 ${run.succeeded} 份，失败 ${run.failed} 份${stopped ? `，停止调度 ${stopped} 份` : ''}。`;
    toast(summary, run.failed ? 'warning' : 'success', 6000);
    if (!run.stopRequested && mode !== 'trial' && allItemsSuccessful()) {
      await generateTeacherHandout({ automatic: true, settings });
    }
  }

  function stopGrading() {
    if (!state.running || !state.run || state.run.stopRequested) return;
    state.run.stopRequested = true;
    let stopped = 0;
    state.run.ids.forEach((id) => {
      const item = state.items.find((candidate) => candidate.id === id);
      if (item && item.status === 'queued') {
        item.status = 'stopped';
        stopped += 1;
      }
    });
    renderAll();
    toast(`已停止派发新任务${stopped ? `，${stopped} 份未提交` : ''}；进行中的请求会等待真实响应。`, 'warning', 6500);
  }

  async function generateTeacherHandout({ automatic = false, settings = null } = {}) {
    if (state.handout.loading || state.running || !allItemsSuccessful()) return;
    const snapshot = settings || buildSettingsSnapshot();
    const validationError = validateRun(state.items, snapshot, false);
    if (validationError) {
      toast(validationError, 'warning');
      return;
    }
    const maxStudents = Number(state.config && state.config.max_handout_students) || 120;
    if (state.items.length > maxStudents) {
      toast(`当前队列有 ${state.items.length} 份作文，一次最多生成 ${maxStudents} 份学案；请先减少队列再生成（可分两次批改）。`, 'warning', 7000);
      return;
    }
    state.handout.loading = true;
    state.handout.error = '';
    state.handout.data = null;
    renderAll();
    const students = state.items.map((item) => ({
      student_name: asText(item.result.student_name, item.name),
      essay_text: asText(item.result.essay_text, item.text),
      student_key: asText(item.result.student_key, item.id)
    }));
    const payload = {
      students,
      essay_type: snapshot.essay_type,
      rubric: snapshot.rubric,
      provider: snapshot.provider,
      model: snapshot.model,
      api_key: snapshot.api_key,
      base_url: snapshot.base_url,
      thinking_enabled: snapshot.thinking_enabled,
      save_pdf: true
    };
    try {
      const data = await requestJson('/api/teacher-handout', { method: 'POST', body: JSON.stringify(payload) });
      if (!data || data.success !== true) throw new ApiError('教师学案响应缺少 success:true，请检查后端合同。');
      state.handout.data = data;
      toast(automatic ? '全部作文已成功批改，教师学案也已生成。' : '教师学案已生成。', 'success', 6000);
    } catch (error) {
      state.handout.error = friendlyError(error);
      toast(`${automatic ? '作文批改已完成，但' : ''}教师学案生成失败：${friendlyError(error)}`, 'error', 7500);
    } finally {
      state.handout.loading = false;
      renderAll();
    }
  }

  async function downloadZip() {
    const paths = pdfPaths();
    if (!paths.length || state.zipLoading) return;
    state.zipLoading = true;
    updateActions();
    toast(`正在打包 ${paths.length} 份 PDF…`, 'info', 2500);
    try {
      // 每个相对路径单独一个 files 参数并整体编码，路径里带逗号也不会被拆错
      const files = paths
        .map((path) => `files=${encodeURIComponent(asText(path).replace(/\\/g, '/').replace(/^\.\//, '').replace(/^\/+/, ''))}`)
        .join('&');
      const blob = await requestBlob(`/api/reports/zip?${files}`);
      const url = URL.createObjectURL(blob);
      const link = el('a');
      link.href = url;
      link.download = `墨评Essay-批改报告-${new Date().toISOString().slice(0, 10)}.zip`;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1500);
      toast('PDF ZIP 已开始下载。', 'success');
    } catch (error) {
      toast(friendlyError(error), 'error', 6500);
    } finally {
      state.zipLoading = false;
      updateActions();
    }
  }

  async function openPdf(path, title) {
    if (!path) return;
    const url = reportPathUrl(path);
    // 文件被移动或删除时先给出提示，而不是在预览框里显示一段 JSON 报错
    try {
      const response = await fetch(url, { method: 'HEAD' });
      if (!response.ok) {
        throw new ApiError(
          response.status === 404
            ? 'PDF 文件不存在或已被移动，请重新批改生成。'
            : `PDF 读取失败（HTTP ${response.status}）。`,
          response.status
        );
      }
    } catch (error) {
      toast(friendlyError(error), 'error', 6500);
      return;
    }
    $('pdf-dialog-title').textContent = title || 'PDF 报告预览';
    $('pdf-frame').src = url;
    $('dialog-pdf-download').href = url;
    $('dialog-pdf-download').download = pdfFilename(path);
    const dialog = $('pdf-dialog');
    if (typeof dialog.showModal === 'function') {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute('open', '');
    }
  }

  function closePdf() {
    const dialog = $('pdf-dialog');
    if (typeof dialog.close === 'function' && dialog.open) dialog.close();
    else dialog.removeAttribute('open');
    $('pdf-frame').removeAttribute('src');
  }

  async function openLocalResource(kind, options = {}) {
    const button = options.button || $(kind === 'issue' ? 'open-issue' : 'open-output');
    const essayType = options.essayType || $('essay-type').value;
    if (!essayType) {
      toast('作文类型尚未加载，请先连接服务。', 'warning');
      return;
    }
    if (button) button.disabled = true;
    try {
      const data = await requestJson(`/api/open-${kind}?essay_type=${encodeURIComponent(essayType)}`);
      if (!data || data.ok !== true) throw new ApiError(asText(data && data.error, '系统未能打开目标位置。'));
      toast(`${kind === 'issue' ? '已请求打开 Issue.txt' : '已请求打开输出目录'}${data.path ? `\n${data.path}` : ''}`, 'success');
    } catch (error) {
      toast(friendlyError(error), 'error', 6500);
    } finally {
      if (button) button.disabled = false;
    }
  }

  // -------------------------------------------------------------------------
  // Issue.txt 编辑
  //   方式一：在弹窗编辑框直接输入内容 →「保存到项目 Issue.txt」→ POST /api/issue
  //           由后端原子写入 train/<作文类型>/Issue.txt（UTF-8、LF），持久化到项目文件。
  //   方式二：在弹窗点「选择并打开 issue.txt 文件」→ 读取本地文件到编辑框
  //           →「写入所选文件」通过文件句柄（File System Access API）写回该文件；
  //           浏览器不支持直接写回时退化为下载同名 issue.txt 副本。
  // -------------------------------------------------------------------------

  function issueEditorValue() {
    return $('issue-editor').value;
  }

  function isIssueDirty() {
    return issueEditorValue() !== state.issue.baseline;
  }

  function setIssueStatus(message, type = 'info') {
    const node = $('issue-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = `issue-status${type ? ` is-${type}` : ''}`;
  }

  function updateIssueMeta() {
    const text = issueEditorValue();
    const lines = text ? text.split('\n').length : 0;
    $('issue-meta').textContent = `${text.length} 字符 · ${lines} 行`;
  }

  function updateIssueTarget() {
    const target = $('issue-target');
    if (!target) return;
    const rel = state.issue.serverRelPath;
    target.textContent = rel ? `方式一保存目标：${rel}` : '方式一保存目标：正在读取…';
  }

  function updateIssueFileState() {
    const name = state.issue.fileName;
    const canWriteBack = Boolean(state.issue.fileHandle);
    const writeBtn = $('issue-write-file');
    writeBtn.disabled = !name;
    writeBtn.textContent = name && !canWriteBack ? '另存为 issue.txt（下载）' : '写入所选文件';
    writeBtn.title = canWriteBack
      ? '直接写回所选的本地 issue.txt 文件'
      : (name ? '当前浏览器不支持直接写回原文件，将下载一份 issue.txt 副本' : '请先选择并打开 issue.txt 文件');
    $('issue-file-name').textContent = name
      ? `当前本地文件：${name}${canWriteBack ? ' · 可直接写回' : ' · 只读打开，可下载副本'}`
      : '尚未选择本地文件';
  }

  function resetLocalIssueFile() {
    state.issue.fileHandle = null;
    state.issue.fileName = '';
    updateIssueFileState();
  }

  function populateIssueEssayTypes() {
    const select = $('issue-essay-type');
    const types = state.config && Array.isArray(state.config.essay_types) ? state.config.essay_types : [];
    select.replaceChildren();
    types.forEach((type) => {
      const option = el('option', '', type.name || type.id);
      option.value = type.id;
      select.append(option);
    });
    select.disabled = !types.length;
  }

  async function loadIssueFromServer({ notify = false } = {}) {
    const essayType = $('issue-essay-type').value;
    if (!essayType) {
      setIssueStatus('作文类型尚未加载，请先连接本地服务。', 'warning');
      return;
    }
    setIssueStatus('正在读取项目 Issue.txt…', 'info');
    try {
      const data = await requestJson(`/api/issue?essay_type=${encodeURIComponent(essayType)}`);
      if (!data || data.ok !== true) throw new ApiError(asText(data && data.error, '读取 Issue.txt 失败。'));
      state.issue.essayType = asText(data.essay_type, essayType);
      state.issue.serverRelPath = asText(data.rel_path) || asText(data.path);
      const content = asText(data.content).replace(/\r\n?/g, '\n');
      $('issue-editor').value = content;
      state.issue.baseline = content;
      updateIssueMeta();
      updateIssueTarget();
      if (data.exists === false) {
        setIssueStatus('项目里还没有该作文类型的 Issue.txt，输入内容后点「保存到项目 Issue.txt」即可创建。', 'warning');
      } else {
        setIssueStatus(`已载入项目 Issue.txt（${content.length} 字符${data.updated_at ? `，最后修改 ${data.updated_at}` : ''}）。`, 'info');
      }
      if (notify) toast('已重新读取项目 Issue.txt。', 'success');
    } catch (error) {
      setIssueStatus(friendlyError(error), 'error');
      if (notify) toast(friendlyError(error), 'error', 6500);
    }
  }

  async function openIssueDialog() {
    if (!state.config) await loadConfig(false);
    populateIssueEssayTypes();
    const select = $('issue-essay-type');
    const preferred = $('essay-type').value;
    if (preferred && Array.from(select.options).some((option) => option.value === preferred)) {
      select.value = preferred;
    }
    resetLocalIssueFile();
    $('issue-file-input').value = '';
    state.issue.baseline = '';
    state.issue.essayType = select.value || '';
    $('issue-editor').value = '';
    updateIssueMeta();
    updateIssueTarget();
    const dialog = $('issue-dialog');
    if (typeof dialog.showModal === 'function') {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute('open', '');
    }
    await loadIssueFromServer();
    $('issue-editor').focus();
  }

  function closeIssueDialog() {
    if (isIssueDirty() && !window.confirm('编辑框里有尚未保存的修改，确定关闭吗？')) return;
    const dialog = $('issue-dialog');
    if (typeof dialog.close === 'function' && dialog.open) dialog.close();
    else dialog.removeAttribute('open');
  }

  async function saveIssueToServer() {
    if (state.issue.busy) return;
    const essayType = $('issue-essay-type').value;
    if (!essayType) {
      toast('作文类型尚未加载，请先连接本地服务。', 'warning');
      return;
    }
    const content = issueEditorValue();
    if (!content.trim() && !window.confirm('内容为空，保存后批改将不使用题目材料，确定保存吗？')) return;
    const button = $('issue-save-server');
    state.issue.busy = true;
    button.disabled = true;
    try {
      const data = await requestJson('/api/issue', {
        method: 'POST',
        body: JSON.stringify({ essay_type: essayType, content })
      });
      if (!data || data.ok !== true) throw new ApiError(asText(data && data.error, '保存 Issue.txt 失败。'));
      state.issue.essayType = asText(data.essay_type, essayType);
      state.issue.serverRelPath = asText(data.rel_path) || asText(data.path);
      state.issue.baseline = content;
      updateIssueTarget();
      setIssueStatus(`已保存到 ${state.issue.serverRelPath}（${asText(data.chars, String(content.length))} 字符，${asText(data.updated_at, '')}），下一次批改立即生效。`, 'success');
      toast('项目 Issue.txt 已保存。', 'success');
    } catch (error) {
      setIssueStatus(friendlyError(error), 'error');
      toast(friendlyError(error), 'error', 6500);
    } finally {
      state.issue.busy = false;
      button.disabled = false;
    }
  }

  async function pickIssueFile() {
    if (typeof window.showOpenFilePicker === 'function') {
      let handle = null;
      try {
        [handle] = await window.showOpenFilePicker({
          multiple: false,
          mode: 'readwrite',
          excludeAcceptAllOption: true,
          types: [{ description: 'Issue.txt', accept: { 'text/plain': ['.txt', '.md'] } }]
        });
      } catch (error) {
        if (error && error.name === 'AbortError') return; // 用户取消选择
        handle = null; // 其它异常（浏览器策略限制等）退回 input[type=file]
      }
      if (handle) {
        try {
          const file = await handle.getFile();
          const text = (await file.text()).replace(/\r\n?/g, '\n');
          state.issue.fileHandle = handle;
          state.issue.fileName = file.name || 'Issue.txt';
          $('issue-editor').value = text;
          state.issue.baseline = text;
          updateIssueMeta();
          updateIssueFileState();
          setIssueStatus(`已打开本地文件「${state.issue.fileName}」（${text.length} 字符），修改后点「写入所选文件」写回原文件。`, 'info');
        } catch (error) {
          setIssueStatus(`读取所选文件失败：${friendlyError(error)}`, 'error');
          toast(`读取所选文件失败：${friendlyError(error)}`, 'error', 6500);
        }
        return;
      }
    }
    $('issue-file-input').click();
  }

  async function onIssueFilePicked() {
    const input = $('issue-file-input');
    const file = input.files && input.files[0];
    input.value = '';
    if (!file) return;
    try {
      const text = (await file.text()).replace(/\r\n?/g, '\n');
      state.issue.fileHandle = null;
      state.issue.fileName = file.name || 'Issue.txt';
      $('issue-editor').value = text;
      state.issue.baseline = text;
      updateIssueMeta();
      updateIssueFileState();
      setIssueStatus(`已打开本地文件「${state.issue.fileName}」（${text.length} 字符）；当前浏览器不支持直接写回原文件，可点「另存为 issue.txt（下载）」或改用「保存到项目 Issue.txt」。`, 'warning');
    } catch (error) {
      setIssueStatus(`读取所选文件失败：${friendlyError(error)}`, 'error');
    }
  }

  async function writeIssueFile() {
    if (state.issue.busy) return;
    const content = issueEditorValue();
    const handle = state.issue.fileHandle;
    if (!handle) {
      if (!state.issue.fileName) {
        toast('请先选择并打开 issue.txt 文件。', 'warning');
        return;
      }
      // 回退方案：浏览器不支持文件写回时，下载一份同名副本供覆盖原文件
      const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = state.issue.fileName || 'Issue.txt';
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1500);
      state.issue.baseline = content;
      setIssueStatus(`已生成「${link.download}」下载，请用它覆盖原文件完成写入。`, 'info');
      return;
    }
    const button = $('issue-write-file');
    state.issue.busy = true;
    button.disabled = true;
    try {
      if (typeof handle.queryPermission === 'function') {
        let permission = await handle.queryPermission({ mode: 'readwrite' });
        if (permission !== 'granted' && typeof handle.requestPermission === 'function') {
          permission = await handle.requestPermission({ mode: 'readwrite' });
        }
        if (permission !== 'granted') throw new ApiError('没有写入该文件的权限，请重新选择文件并在弹窗中允许写入。');
      }
      const writable = await handle.createWritable();
      await writable.write(content);
      await writable.close();
      // 读回校验：确认内容已经真正写入磁盘
      const verifyFile = await handle.getFile();
      const verifyText = await verifyFile.text();
      if (verifyText !== content) throw new ApiError('写入后读回的内容与编辑框不一致，请重试。');
      state.issue.baseline = content;
      setIssueStatus(`已写入「${state.issue.fileName}」（${content.length} 字符），内容已持久化到所选文件。`, 'success');
      toast(`已写入 ${state.issue.fileName}。`, 'success');
    } catch (error) {
      setIssueStatus(friendlyError(error), 'error');
      toast(friendlyError(error), 'error', 6500);
    } finally {
      state.issue.busy = false;
      button.disabled = !state.issue.fileName;
    }
  }

  function togglePassword(inputId, buttonId) {
    const input = $(inputId);
    const button = $(buttonId);
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    button.textContent = show ? '隐藏' : '显示';
    button.setAttribute('aria-pressed', String(show));
    button.setAttribute('aria-label', `${show ? '隐藏' : '显示'}${inputId === 'api-key' ? ' API Key' : ' DeepSeek Key'}`);
  }

  function bindEvents() {
    $('settings-form').addEventListener('submit', (event) => event.preventDefault());
    $('health-status').addEventListener('click', async () => {
      const healthy = await checkHealth(true);
      if (healthy && !state.config) await loadConfig(true);
    });
    $('provider').addEventListener('change', () => {
      renderProviderFields();
      saveSettings();
    });
    $('model').addEventListener('change', () => { saveSettings(); renderReadiness(); });
    $('local-model').addEventListener('change', () => { saveSettings(); renderReadiness(); });
    $('local-model').addEventListener('input', renderReadiness);
    $('base-url').addEventListener('change', saveSettings);
    $('base-url').addEventListener('input', renderReadiness);
    $('essay-type').addEventListener('change', () => {
      renderRubricCards();
      renderMode();
      renderRubricDetail();
      saveSettings();
      renderReadiness();
    });
    document.querySelectorAll('input[name="rubric"]').forEach((radio) => {
      radio.addEventListener('change', () => {
        state.saved.rubric = selectedRubricId();
        renderRubricDetail();
        saveSettings();
      });
    });
    $('scoring-enabled').addEventListener('change', () => {
      renderRubricDetail();
      saveSettings();
    });
    document.querySelectorAll('input[name="mode"]').forEach((radio) => {
      radio.addEventListener('change', () => {
        renderMode();
        saveSettings();
        renderReadiness();
      });
    });
    $('handwriting-strict').addEventListener('change', saveSettings);
    $('word-count-eval').addEventListener('change', saveSettings);
    $('thinking-enabled').addEventListener('change', saveSettings);
    const skillLevel = $('skill-level');
    if (skillLevel) skillLevel.addEventListener('change', saveSettings);
    $('concurrency').addEventListener('change', () => {
      $('concurrency').value = String(Math.min(8, Math.max(1, Number.parseInt($('concurrency').value, 10) || 2)));
      saveSettings();
    });
    $('api-key').addEventListener('input', renderReadiness);
    $('deepseek-api-key').addEventListener('input', renderReadiness);
    $('toggle-api-key').addEventListener('click', () => togglePassword('api-key', 'toggle-api-key'));
    $('toggle-deepseek-key').addEventListener('click', () => togglePassword('deepseek-api-key', 'toggle-deepseek-key'));

    $('tab-image').addEventListener('click', () => setActiveTab('image'));
    $('tab-text').addEventListener('click', () => setActiveTab('text'));
    document.querySelector('.mode-tabs').addEventListener('keydown', (event) => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === 'Home' ? 'image' : event.key === 'End' ? 'text' : (state.activeTab === 'image' ? 'text' : 'image');
      setActiveTab(next);
      $(`tab-${next}`).focus();
    });

    const imageInput = $('image-input');
    const folderInput = $('folder-input');
    const dropZone = $('drop-zone');
    $('choose-images').addEventListener('click', () => imageInput.click());
    $('choose-folder').addEventListener('click', () => folderInput.click());
    imageInput.addEventListener('change', () => { addFiles(imageInput.files); imageInput.value = ''; });
    folderInput.addEventListener('change', () => { addFiles(folderInput.files); folderInput.value = ''; });
    dropZone.addEventListener('click', (event) => {
      if (!event.target.closest('button') && !state.handout.loading) imageInput.click();
    });
    dropZone.addEventListener('keydown', (event) => {
      if ((event.key === 'Enter' || event.key === ' ') && !event.target.closest('button')) {
        event.preventDefault();
        if (!state.handout.loading) imageInput.click();
      }
    });
    ['dragenter', 'dragover'].forEach((type) => {
      dropZone.addEventListener(type, (event) => {
        event.preventDefault();
        event.stopPropagation();
        if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
        dropZone.classList.add('is-dragging');
      });
    });
    dropZone.addEventListener('dragleave', (event) => {
      event.preventDefault();
      if (!dropZone.contains(event.relatedTarget)) dropZone.classList.remove('is-dragging');
    });
    dropZone.addEventListener('drop', (event) => {
      event.preventDefault();
      event.stopPropagation();
      dropZone.classList.remove('is-dragging');
      addFiles(event.dataTransfer ? event.dataTransfer.files : []);
    });
    document.addEventListener('dragover', (event) => event.preventDefault());
    document.addEventListener('drop', (event) => event.preventDefault());

    $('essay-input').addEventListener('input', () => {
      $('essay-word-count').textContent = `${countWords($('essay-input').value)} 词`;
      updateActions();
    });
    $('student-name-input').addEventListener('input', updateActions);
    $('add-text').addEventListener('click', () => addTextItem());
    $('clear-queue').addEventListener('click', clearQueue);
    $('grade-one').addEventListener('click', () => startGrading('trial'));
    $('grade-all').addEventListener('click', () => startGrading('all'));
    $('retry-failed').addEventListener('click', () => startGrading('retry'));
    $('stop-grading').addEventListener('click', stopGrading);
    $('generate-handout').addEventListener('click', () => generateTeacherHandout());
    $('download-zip').addEventListener('click', downloadZip);
    $('result-search').addEventListener('input', (event) => {
      state.resultSearch = event.target.value || '';
      renderResults();
    });
    $('edit-issue').addEventListener('click', openIssueDialog);
    $('open-issue').addEventListener('click', () => openLocalResource('issue'));
    $('open-output').addEventListener('click', () => openLocalResource('output'));
    $('close-issue-dialog').addEventListener('click', closeIssueDialog);
    $('issue-open-system').addEventListener('click', () => openLocalResource('issue', {
      button: $('issue-open-system'),
      essayType: $('issue-essay-type').value || $('essay-type').value
    }));
    $('issue-essay-type').addEventListener('change', async () => {
      if (isIssueDirty() && !window.confirm('编辑框里有未保存的修改，切换作文类型会丢弃这些修改，继续吗？')) {
        $('issue-essay-type').value = state.issue.essayType || $('essay-type').value;
        return;
      }
      resetLocalIssueFile();
      await loadIssueFromServer();
    });
    $('issue-editor').addEventListener('input', updateIssueMeta);
    $('issue-save-server').addEventListener('click', saveIssueToServer);
    $('issue-reload').addEventListener('click', async () => {
      if (isIssueDirty() && !window.confirm('编辑框里有未保存的修改，重新读取会丢弃这些修改，继续吗？')) return;
      resetLocalIssueFile();
      await loadIssueFromServer({ notify: true });
    });
    $('issue-pick-file').addEventListener('click', pickIssueFile);
    $('issue-write-file').addEventListener('click', writeIssueFile);
    $('issue-file-input').addEventListener('change', onIssueFilePicked);
    $('issue-dialog').addEventListener('cancel', (event) => {
      if (isIssueDirty() && !window.confirm('编辑框里有尚未保存的修改，确定关闭吗？')) event.preventDefault();
    });
    $('issue-dialog').addEventListener('click', (event) => {
      if (event.target === $('issue-dialog')) closeIssueDialog();
    });
    $('close-pdf-dialog').addEventListener('click', closePdf);
    $('pdf-dialog').addEventListener('cancel', () => $('pdf-frame').removeAttribute('src'));
    $('pdf-dialog').addEventListener('click', (event) => {
      if (event.target === $('pdf-dialog')) closePdf();
    });
    $('teacher-pdf-preview').addEventListener('click', () => {
      if (state.handout.data && state.handout.data.pdf_path) openPdf(state.handout.data.pdf_path, '教师学案 · PDF 预览');
    });
    window.addEventListener('beforeunload', () => {
      state.items.forEach((item) => { if (item.previewUrl) URL.revokeObjectURL(item.previewUrl); });
    });
  }

  function restorePreferences() {
    $('scoring-enabled').checked = state.saved.scoring_enabled !== false;
    $('thinking-enabled').checked = state.saved.thinking_enabled !== false;
    $('concurrency').value = String(Math.min(8, Math.max(1, Number.parseInt(state.saved.concurrency, 10) || 2)));
    const mode = state.saved.mode === 'innovative' ? 'innovative' : 'traditional';
    const modeRadio = document.querySelector(`input[name="mode"][value="${mode}"]`);
    if (modeRadio) modeRadio.checked = true;
    $('handwriting-strict').checked = state.saved.handwriting_strict !== false;
    $('word-count-eval').checked = state.saved.word_count_eval === true;
    const skillLevel = $('skill-level');
    if (skillLevel) skillLevel.value = state.saved.skill_level === 'core' ? 'core' : 'full';
    // Base URL 由 renderProviderFields 按服务商分别恢复，这里不再预填
  }

  function init() {
    restorePreferences();
    bindEvents();
    renderMode();
    setActiveTab(state.activeTab);
    renderAll();
    checkHealth(false);
    loadConfig(false);
    refreshUpdateBanner();
  }

  // 自动更新检查：读取后端缓存的 GitHub 最新 Release 状态，有新版本时在页脚亮出下载入口。
  // 后端启动时已做首次检查（30 分钟缓存），这里只读 /api/update，网络失败静默不提示。
  async function refreshUpdateBanner() {
    const banner = $('update-banner');
    if (!banner) return;
    try {
      const data = await requestJson('/api/update');
      if (!data || !data.ok || !data.has_update || !data.latest) return;
      const text = $('update-banner-text');
      if (text) text.textContent = `发现新版本 v${data.latest}（当前 v${data.current}），点击下载`;
      banner.href = asText(data.release_url) || 'https://github.com/Lazyepear/MoPing-Essay/releases';
      banner.hidden = false;
    } catch (error) {
      /* 更新检查失败不影响使用 */
    }
  }

  init();
})();
