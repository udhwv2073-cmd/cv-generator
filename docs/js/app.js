(() => {
  'use strict';

  /* ------------------------------------------------------------------ */
  /*  ثوابت                                                              */
  /* ------------------------------------------------------------------ */

  const TEMPLATE_NAMES = ['modern', 'classic', 'ats', 'formal', 'elegant'];
  const DEFAULT_TEMPLATE = 'modern';
  const DEFAULT_COLOR = '#2b6cb0';
  const DEFAULT_PROFILE = 'الافتراضي';
  const STORAGE_KEY = 'cv_generator_store_v1';
  const TEMPLATE_BASE = 'templates/';
  const SAMPLE_URL = 'data/sample.json';
  const MAX_PROFILES = 20;
  const MAX_PROFILE_NAME = 80;
  const MAX_IMPORT_BYTES = 2 * 1024 * 1024;
  const MAX_PHOTO_BYTES = 8 * 1024 * 1024;

  const SECTION_LABELS = {
    summary: 'الملخص المهني',
    skills: 'المهارات',
    experience: 'الخبرات العملية',
    projects: 'المشاريع',
    education: 'التعليم',
    certificates: 'الشهادات',
    languages: 'اللغات',
    links: 'الروابط'
  };

  const DEFAULT_ORDER = ['summary', 'skills', 'experience', 'projects', 'education', 'certificates', 'languages', 'links'];

  const LIMITS = {
    experience: 40,
    projects: 40,
    education: 20,
    certificates: 30,
    languages: 20,
    links: 20
  };

  const SECTION_CONFIG = {
    experience: {
      template: 'tpl-experience',
      blank: { company: '', role: '', start: '', end: '', current: false, years: '', description: '' }
    },
    projects: {
      template: 'tpl-projects',
      blank: { title: '', description: '', url: '' }
    },
    education: {
      template: 'tpl-education',
      blank: { institution: '', degree: '', field: '', years: '', description: '' }
    },
    certificates: {
      template: 'tpl-certificates',
      blank: { name: '', issuer: '', year: '', url: '' }
    },
    languages: {
      template: 'tpl-languages',
      blank: { name: '', level: '' }
    },
    links: {
      template: 'tpl-links',
      blank: { label: '', url: '' }
    }
  };

  const STOPWORDS = new Set(
    `في من على إلى عن مع هذا هذه ذلك تلك التي الذي أن إن كان كانت يكون تكون هل ما
    لا لم لن قد كل أو و ثم بعد قبل بين خلال حيث كما لدى عند حتى إذا أي أيضا
    أيضاً تم يتم يمكن يجب ذات ذو ضمن نحن أنت أنا هو هي هم كنت لكن غير جميع بعض
    أكثر اقل أقل جدا جدًا على الى ان ال التي والى وفي ومن وعلى وهو وهي
    the and for with you your yours are was were will would can could should
    have has had from that this these those with without into over under about
    not but or as at by to of in on for a an is it its be been being we they`.split(/\s+/).filter(Boolean)
  );

  const _TOKEN_RE = /[A-Za-z][A-Za-z0-9+#.\-]{1,}|[\u0600-\u06FF][\u0600-\u06FF\u0640]{1,}/g;
  const _ARABIC_DIACRITICS_RE = /[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]/g;
  const _SAFE_PHOTO_RE = /^data:image\/(?:png|jpe?g|webp|gif);base64,[A-Za-z0-9+/=\s]+$/i;
  const _HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

  /* ------------------------------------------------------------------ */
  /*  حالة التطبيق                                                       */
  /* ------------------------------------------------------------------ */

  let store = null;
  let data = null;
  let uiOrder = [];
  let checkedSections = new Set();
  let templateCache = {};
  let templatesReady = false;
  let renderTimer = null;
  let saveTimer = null;
  let lastWrite = null;
  let toastId = 0;

  /* ------------------------------------------------------------------ */
  /*  أدوات مساعدة                                                       */
  /* ------------------------------------------------------------------ */

  const $ = (id) => document.getElementById(id);

  function cleanText(value, max) {
    if (value === null || value === undefined) return '';
    let text = String(value).replace(/\u0000/g, '').trim();
    if (text.length > max) text = text.slice(0, max).replace(/\s+$/, '');
    return text;
  }

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function asBool(value) {
    if (typeof value === 'boolean') return value;
    if (typeof value === 'number') return value === 1 || value === 0 ? value === 1 : false;
    if (typeof value === 'string') {
      return ['1', 'true', 'on', 'yes', 'نعم', 'حتى الآن'].includes(value.trim().toLowerCase());
    }
    return false;
  }

  function isSafeWebUrl(value) {
    if (!value || value.length > 500) return false;
    try {
      const parsed = new URL(value);
      return (parsed.protocol === 'http:' || parsed.protocol === 'https:') && Boolean(parsed.hostname);
    } catch (error) {
      return false;
    }
  }

  function isSafeLinkUrl(value) {
    if (!value || value.length > 500) return false;
    try {
      const parsed = new URL(value);
      if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
        return Boolean(parsed.hostname);
      }
      if (parsed.protocol === 'mailto:') {
        return Boolean(parsed.pathname && parsed.pathname.includes('@'));
      }
      return false;
    } catch (error) {
      return false;
    }
  }

  function isSafePhoto(value) {
    if (!value) return false;
    if (_SAFE_PHOTO_RE.test(value)) return true;
    return isSafeWebUrl(value);
  }

  function formatPeriod(start, end, current) {
    const from = cleanText(start, 100);
    const to = cleanText(end, 100);
    if (current) return from ? `${from} - حتى الآن` : 'حتى الآن';
    if (from && to) return `${from} - ${to}`;
    return from || to;
  }

  function safeFileName(text, fallback) {
    let name = cleanText(text, 100)
      .replace(/[^\p{L}\p{N}\-_. ]+/gu, '')
      .replace(/\s+/g, '-')
      .replace(/^[-.]+|[-.]+$/g, '');
    return (name || fallback || 'cv') + '';
  }

  function timeLabel() {
    try {
      return new Date().toLocaleTimeString('ar', { hour: '2-digit', minute: '2-digit' });
    } catch (error) {
      return '';
    }
  }

  function emptyData() {
    return {
      template: DEFAULT_TEMPLATE,
      primary_color: DEFAULT_COLOR,
      name: '',
      job_title: '',
      email: '',
      phone: '',
      photo: '',
      summary: '',
      skills: [],
      experience: [],
      projects: [],
      education: [],
      certificates: [],
      languages: [],
      links: [],
      section_order: [...DEFAULT_ORDER]
    };
  }

  function normalizeData(raw) {
    const src = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
    const result = emptyData();

    result.template = TEMPLATE_NAMES.includes(src.template) ? src.template : DEFAULT_TEMPLATE;
    result.primary_color = _HEX_COLOR_RE.test(src.primary_color || '') ? src.primary_color : DEFAULT_COLOR;
    result.name = cleanText(src.name, 200);
    result.job_title = cleanText(src.job_title, 200);
    result.email = cleanText(src.email, 254);
    result.phone = cleanText(src.phone, 50);
    result.photo = isSafePhoto(cleanText(src.photo, 1500000)) ? cleanText(src.photo, 1500000) : '';
    result.summary = cleanText(src.summary, 5000);

    // المهارات
    let skillsRaw = src.skills;
    if (typeof skillsRaw === 'string') skillsRaw = skillsRaw.split(/[,،\n]/);
    if (!Array.isArray(skillsRaw)) skillsRaw = [];
    const seenSkills = new Set();
    result.skills = [];
    for (const skill of skillsRaw.slice(0, 60)) {
      const text = cleanText(skill, 100);
      const key = text.toLocaleLowerCase('ar');
      if (text && !seenSkills.has(key)) {
        seenSkills.add(key);
        result.skills.push(text);
      }
    }

    // الخبرات
    if (Array.isArray(src.experience)) {
      result.experience = src.experience.slice(0, LIMITS.experience).map((item) => {
        const it = item && typeof item === 'object' ? item : {};
        const start = cleanText(it.start, 100);
        const end = cleanText(it.end, 100);
        const current = asBool(it.current);
        const manualYears = cleanText(it.years, 100);
        const description = cleanText(it.description, 2000);
        const company = cleanText(it.company, 500);
        const role = cleanText(it.role, 500);
        const period = formatPeriod(start, end, current) || manualYears;
        if (!company && !role && !period && !description) return null;
        return { company, role, start, end, current, years: period, period, description };
      }).filter(Boolean);
    }

    // المشاريع
    if (Array.isArray(src.projects)) {
      result.projects = src.projects.slice(0, LIMITS.projects).map((item) => {
        const it = item && typeof item === 'object' ? item : {};
        let url = cleanText(it.url, 500);
        if (url && !isSafeWebUrl(url)) url = '';
        const title = cleanText(it.title, 500);
        const description = cleanText(it.description, 2000);
        if (!title && !description) return null;
        return { title, description, url };
      }).filter(Boolean);
    }

    // التعليم
    if (Array.isArray(src.education)) {
      result.education = src.education.slice(0, LIMITS.education).map((item) => {
        const it = item && typeof item === 'object' ? item : {};
        const institution = cleanText(it.institution, 500);
        const degree = cleanText(it.degree, 500);
        const field = cleanText(it.field, 500);
        const years = cleanText(it.years, 100);
        const description = cleanText(it.description, 2000);
        if (!institution && !degree && !field && !years && !description) return null;
        return { institution, degree, field, years, description };
      }).filter(Boolean);
    }

    // الشهادات
    if (Array.isArray(src.certificates)) {
      result.certificates = src.certificates.slice(0, LIMITS.certificates).map((item) => {
        const it = item && typeof item === 'object' ? item : {};
        const name = cleanText(it.name, 500);
        const issuer = cleanText(it.issuer, 500);
        const year = cleanText(it.year, 100);
        let url = cleanText(it.url, 500);
        if (url && !isSafeWebUrl(url)) url = '';
        if (!name && !issuer && !year) return null;
        return { name, issuer, year, url };
      }).filter(Boolean);
    }

    // اللغات
    if (Array.isArray(src.languages)) {
      result.languages = src.languages.slice(0, LIMITS.languages).map((item) => {
        const it = item && typeof item === 'object' ? item : {};
        const name = cleanText(it.name, 500);
        const level = cleanText(it.level, 500);
        if (!name) return null;
        return { name, level };
      }).filter(Boolean);
    }

    // الروابط
    if (Array.isArray(src.links)) {
      result.links = src.links.slice(0, LIMITS.links).map((item) => {
        const it = item && typeof item === 'object' ? item : {};
        const url = cleanText(it.url, 500);
        if (!url || !isSafeLinkUrl(url)) return null;
        return { label: cleanText(it.label, 500) || url, url };
      }).filter(Boolean);
    }

    // ترتيب الأقسام
    let order = src.section_order;
    if (typeof order === 'string') order = order.split(',').map((part) => part.trim()).filter(Boolean);
    if (!Array.isArray(order)) order = [...DEFAULT_ORDER];
    const seenSections = new Set();
    result.section_order = [];
    for (const key of order) {
      if (typeof key === 'string' && SECTION_LABELS[key] && !seenSections.has(key)) {
        seenSections.add(key);
        result.section_order.push(key);
      }
    }

    return result;
  }

  function normalizeStore(raw) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
    if (!raw.profiles || typeof raw.profiles !== 'object' || Array.isArray(raw.profiles)) return null;
    const sourceNames = Object.keys(raw.profiles).slice(0, MAX_PROFILES);
    const profiles = {};
    for (const rawName of sourceNames) {
      const name = cleanText(rawName, MAX_PROFILE_NAME);
      if (!name) continue;
      profiles[name] = normalizeData(raw.profiles[rawName]);
    }
    const names = Object.keys(profiles);
    if (!names.length) return null;
    let active = cleanText(raw.active, MAX_PROFILE_NAME);
    if (!profiles[active]) active = names[0];
    return { active, profiles };
  }

  function parseSkills(value) {
    const seen = new Set();
    const result = [];
    for (const part of String(value || '').split(/[,،\n]/)) {
      const text = cleanText(part, 100);
      const key = text.toLocaleLowerCase('ar');
      if (text && !seen.has(key)) {
        seen.add(key);
        result.push(text);
      }
      if (result.length >= 60) break;
    }
    return result;
  }

  /* ------------------------------------------------------------------ */
  /*  التخزين المحلي                                                     */
  /* ------------------------------------------------------------------ */

  function readStorage() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      return normalizeStore(JSON.parse(raw));
    } catch (error) {
      return null;
    }
  }

  function saveNow() {
    if (!store || !data) return;
    store.profiles[store.active] = data;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
      setSaveStatus(`تم الحفظ ✓ ${timeLabel()}`, true);
    } catch (error) {
      setSaveStatus('تعذّر الحفظ المحلي', false);
      showToast('تعذّر الحفظ في المتصفح — قد تكون المساحة ممتلئة.', 'error');
    }
  }

  function scheduleSave() {
    clearTimeout(saveTimer);
    setSaveStatus('يتم الحفظ…', false);
    saveTimer = setTimeout(saveNow, 450);
  }

  function setSaveStatus(text, ok) {
    const el = $('saveStatus');
    if (!el) return;
    el.textContent = text;
    el.classList.toggle('ok', Boolean(ok));
  }

  /* ------------------------------------------------------------------ */
  /*  السير الذاتية (الملفات الشخصية)                                    */
  /* ------------------------------------------------------------------ */

  function renderProfileSelect() {
    const select = $('profileSelect');
    select.innerHTML = '';
    for (const name of Object.keys(store.profiles)) {
      const option = document.createElement('option');
      option.value = name;
      option.textContent = name;
      option.selected = name === store.active;
      select.appendChild(option);
    }
  }

  function switchProfile(name) {
    if (!store.profiles[name] || name === store.active) return;
    saveNow();
    store.active = name;
    data = store.profiles[name];
    refreshAll();
    showToast(`تم فتح «${name}»`);
  }

  function refreshAll() {
    syncFormFromData();
    renderAllDynamic();
    resetOrderUi();
    renderOrder();
    renderProfileSelect();
    updatePhotoUI();
    hideJobResults();
    schedulePreview(true);
  }

  function uniqueName(base) {
    const cleanBase = cleanText(base, MAX_PROFILE_NAME) || 'سيرة';
    if (!store.profiles[cleanBase]) return cleanBase;
    let index = 2;
    while (store.profiles[`${cleanBase} (${index})`]) index += 1;
    return `${cleanBase} (${index})`;
  }

  function createProfile() {
    if (Object.keys(store.profiles).length >= MAX_PROFILES) {
      showToast(`الحد الأقصى ${MAX_PROFILES} سيرة.`, 'error');
      return;
    }
    const requested = cleanText($('profileNameInput').value, MAX_PROFILE_NAME);
    if (requested && store.profiles[requested]) {
      showToast('هذا الاسم مستخدم بالفعل.', 'error');
      return;
    }
    const name = requested || uniqueName('سيرة جديدة');
    store.profiles[name] = emptyData();
    store.active = name;
    data = store.profiles[name];
    $('profileNameInput').value = '';
    refreshAll();
    saveNow();
    showToast(`تم إنشاء «${name}»`, 'success');
  }

  function duplicateProfile() {
    if (Object.keys(store.profiles).length >= MAX_PROFILES) {
      showToast(`الحد الأقصى ${MAX_PROFILES} سيرة.`, 'error');
      return;
    }
    const requested = cleanText($('profileNameInput').value, MAX_PROFILE_NAME);
    if (requested && store.profiles[requested]) {
      showToast('هذا الاسم مستخدم بالفعل.', 'error');
      return;
    }
    const name = requested || uniqueName(`نسخة من ${store.active}`);
    store.profiles[name] = normalizeData(clone(data));
    store.active = name;
    data = store.profiles[name];
    $('profileNameInput').value = '';
    refreshAll();
    saveNow();
    showToast(`تم نسخ السيرة إلى «${name}»`, 'success');
  }

  function renameProfile() {
    const requested = cleanText($('profileNameInput').value, MAX_PROFILE_NAME);
    if (!requested) {
      showToast('اكتب الاسم الجديد أولًا.', 'error');
      return;
    }
    if (requested === store.active) {
      $('profileNameInput').value = '';
      return;
    }
    if (store.profiles[requested]) {
      showToast('هذا الاسم مستخدم بالفعل.', 'error');
      return;
    }
    const oldName = store.active;
    store.profiles[requested] = store.profiles[oldName];
    delete store.profiles[oldName];
    store.active = requested;
    $('profileNameInput').value = '';
    renderProfileSelect();
    saveNow();
    showToast(`تمت إعادة التسمية إلى «${requested}»`, 'success');
  }

  function deleteProfile() {
    if (!window.confirm(`حذف السيرة «${store.active}»؟ لا يمكن التراجع.`)) return;
    const oldName = store.active;
    delete store.profiles[oldName];
    if (!Object.keys(store.profiles).length) {
      store.profiles[DEFAULT_PROFILE] = emptyData();
      store.active = DEFAULT_PROFILE;
    } else {
      store.active = Object.keys(store.profiles)[0];
    }
    data = store.profiles[store.active];
    refreshAll();
    saveNow();
    showToast(`تم حذف «${oldName}»`, 'success');
  }

  /* ------------------------------------------------------------------ */
  /*  مزامنة النموذج                                                     */
  /* ------------------------------------------------------------------ */

  const BASE_BINDINGS = [
    ['name', 'name'],
    ['jobTitle', 'job_title'],
    ['email', 'email'],
    ['phone', 'phone'],
    ['summary', 'summary']
  ];

  function syncFormFromData() {
    for (const [id, key] of BASE_BINDINGS) {
      $(id).value = data[key] || '';
    }
    $('template').value = data.template;
    $('primaryColor').value = data.primary_color;
    $('skills').value = data.skills.join(', ');
    $('jobDescription').value = '';
  }

  function bindBaseInputs() {
    for (const [id, key] of BASE_BINDINGS) {
      $(id).addEventListener('input', (event) => {
        data[key] = event.target.value;
        touch();
      });
    }

    $('template').addEventListener('change', (event) => {
      data.template = TEMPLATE_NAMES.includes(event.target.value) ? event.target.value : DEFAULT_TEMPLATE;
      touch({ immediate: true });
    });

    $('primaryColor').addEventListener('input', (event) => {
      data.primary_color = event.target.value;
      touch();
    });

    $('skills').addEventListener('input', (event) => {
      data.skills = parseSkills(event.target.value);
      touch();
    });
  }

  /* ------------------------------------------------------------------ */
  /*  الأقسام الديناميكية                                                */
  /* ------------------------------------------------------------------ */

  function renderDynamicSection(section) {
    const config = SECTION_CONFIG[section];
    const container = $(`${section}-container`);
    if (!config || !container) return;

    const items = Array.isArray(data[section]) ? data[section] : (data[section] = []);
    container.innerHTML = '';

    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.textContent = 'لا توجد عناصر بعد — اضغط زر الإضافة للبدء.';
      container.appendChild(empty);
    } else {
      const template = $(config.template);
      items.forEach((item, index) => {
        const fragment = template.content.cloneNode(true);
        const row = fragment.firstElementChild;
        row.dataset.index = String(index);
        row.querySelectorAll('[data-field]').forEach((input) => {
          const field = input.dataset.field;
          if (input.tagName === 'SELECT') {
            input.value = item[field] ? '1' : '';
          } else {
            input.value = item[field] || '';
          }
          if (!input.getAttribute('aria-label')) {
            const group = input.closest('.form-group');
            const label = group ? group.querySelector('label') : null;
            if (label) input.setAttribute('aria-label', label.textContent.trim());
          }
        });
        container.appendChild(row);
      });
    }

    const addButton = document.querySelector(`[data-add="${section}"]`);
    if (addButton) addButton.disabled = items.length >= LIMITS[section];
  }

  function renderAllDynamic() {
    Object.keys(SECTION_CONFIG).forEach(renderDynamicSection);
  }

  function bindDynamicEvents() {
    for (const section of Object.keys(SECTION_CONFIG)) {
      const container = $(`${section}-container`);
      if (!container) continue;

      container.addEventListener('input', (event) => {
        const input = event.target.closest('[data-field]');
        if (!input) return;
        const row = input.closest('.dynamic-item');
        if (!row) return;
        const index = Number(row.dataset.index);
        const item = data[section][index];
        if (!item) return;
        const field = input.dataset.field;
        item[field] = input.tagName === 'SELECT' ? input.value === '1' : input.value;
        touch();
      });

      container.addEventListener('change', (event) => {
        const input = event.target.closest('[data-field]');
        if (!input || input.tagName !== 'SELECT') return;
        const row = input.closest('.dynamic-item');
        if (!row) return;
        const item = data[section][Number(row.dataset.index)];
        if (item) item[input.dataset.field] = input.value === '1';
        touch();
      });

      container.addEventListener('click', (event) => {
        const button = event.target.closest('button');
        if (!button) return;
        const row = button.closest('.dynamic-item');
        if (!row) return;
        const index = Number(row.dataset.index);
        const items = data[section];

        if (button.hasAttribute('data-remove')) {
          items.splice(index, 1);
          renderDynamicSection(section);
          touch();
          return;
        }

        const move = button.dataset.move;
        if (move === 'up' && index > 0) {
          [items[index - 1], items[index]] = [items[index], items[index - 1]];
          renderDynamicSection(section);
          touch();
        } else if (move === 'down' && index < items.length - 1) {
          [items[index + 1], items[index]] = [items[index], items[index + 1]];
          renderDynamicSection(section);
          touch();
        }
      });

      let dragIndex = null;

      container.addEventListener('dragstart', (event) => {
        const row = event.target.closest('.dynamic-item');
        if (!row) return;
        dragIndex = Number(row.dataset.index);
        row.classList.add('dragging');
        event.dataTransfer.effectAllowed = 'move';
        try {
          event.dataTransfer.setData('text/plain', String(dragIndex));
        } catch (error) { /* تجاهل */ }
      });

      container.addEventListener('dragover', (event) => {
        const row = event.target.closest('.dynamic-item');
        if (!row || dragIndex === null) return;
        event.preventDefault();
        container.querySelectorAll('.drag-over').forEach((el) => el.classList.remove('drag-over'));
        row.classList.add('drag-over');
      });

      container.addEventListener('dragleave', (event) => {
        const row = event.target.closest('.dynamic-item');
        if (row) row.classList.remove('drag-over');
      });

      container.addEventListener('drop', (event) => {
        const row = event.target.closest('.dynamic-item');
        if (!row || dragIndex === null) return;
        event.preventDefault();
        const target = Number(row.dataset.index);
        if (target !== dragIndex) {
          const items = data[section];
          const [moved] = items.splice(dragIndex, 1);
          items.splice(target, 0, moved);
          renderDynamicSection(section);
          touch();
        }
        dragIndex = null;
        container.querySelectorAll('.dragging, .drag-over').forEach((el) => el.classList.remove('dragging', 'drag-over'));
      });

      container.addEventListener('dragend', () => {
        dragIndex = null;
        container.querySelectorAll('.dragging, .drag-over').forEach((el) => el.classList.remove('dragging', 'drag-over'));
      });
    }

    document.querySelectorAll('[data-add]').forEach((button) => {
      button.addEventListener('click', () => {
        const section = button.dataset.add;
        const config = SECTION_CONFIG[section];
        if (!config) return;
        if (data[section].length >= LIMITS[section]) {
          showToast(`بلغت الحد الأقصى لهذا القسم (${LIMITS[section]}).`, 'error');
          return;
        }
        data[section].push({ ...config.blank });
        renderDynamicSection(section);
        touch();
        const container = $(`${section}-container`);
        const lastRow = container.lastElementChild;
        const firstInput = lastRow ? lastRow.querySelector('input, textarea, select') : null;
        if (firstInput) firstInput.focus();
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /*  ترتيب الأقسام                                                      */
  /* ------------------------------------------------------------------ */

  function resetOrderUi() {
    const saved = Array.isArray(data.section_order) ? data.section_order : [];
    checkedSections = new Set(saved.filter((key) => SECTION_LABELS[key]));
    uiOrder = [...saved.filter((key) => SECTION_LABELS[key])];
    for (const key of DEFAULT_ORDER) {
      if (!uiOrder.includes(key)) uiOrder.push(key);
    }
  }

  function renderOrder() {
    const list = $('sectionOrderList');
    list.innerHTML = '';
    uiOrder.forEach((key, index) => {
      const row = document.createElement('div');
      row.className = 'section-order-row';
      row.dataset.section = key;

      const label = document.createElement('label');
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.checked = checkedSections.has(key);
      label.appendChild(checkbox);
      label.appendChild(document.createTextNode(' ' + SECTION_LABELS[key]));

      const controls = document.createElement('div');
      controls.className = 'order-controls';

      const up = document.createElement('button');
      up.type = 'button';
      up.className = 'icon-btn';
      up.dataset.orderMove = 'up';
      up.textContent = '↑';
      up.setAttribute('aria-label', `تحريك ${SECTION_LABELS[key]} لأعلى`);
      up.disabled = index === 0;

      const down = document.createElement('button');
      down.type = 'button';
      down.className = 'icon-btn';
      down.dataset.orderMove = 'down';
      down.textContent = '↓';
      down.setAttribute('aria-label', `تحريك ${SECTION_LABELS[key]} لأسفل`);
      down.disabled = index === uiOrder.length - 1;

      controls.appendChild(up);
      controls.appendChild(down);
      row.appendChild(label);
      row.appendChild(controls);
      list.appendChild(row);
    });
  }

  function commitOrder() {
    data.section_order = uiOrder.filter((key) => checkedSections.has(key));
  }

  function bindOrderEvents() {
    const list = $('sectionOrderList');

    list.addEventListener('change', (event) => {
      if (!event.target.matches('input[type="checkbox"]')) return;
      const row = event.target.closest('.section-order-row');
      if (!row) return;
      if (event.target.checked) checkedSections.add(row.dataset.section);
      else checkedSections.delete(row.dataset.section);
      commitOrder();
      touch();
    });

    list.addEventListener('click', (event) => {
      const button = event.target.closest('[data-order-move]');
      if (!button) return;
      const row = button.closest('.section-order-row');
      if (!row) return;
      const index = uiOrder.indexOf(row.dataset.section);
      const delta = button.dataset.orderMove === 'up' ? -1 : 1;
      const target = index + delta;
      if (index < 0 || target < 0 || target >= uiOrder.length) return;
      [uiOrder[index], uiOrder[target]] = [uiOrder[target], uiOrder[index]];
      renderOrder();
      commitOrder();
      touch();
    });
  }

  /* ------------------------------------------------------------------ */
  /*  الصورة الشخصية                                                     */
  /* ------------------------------------------------------------------ */

  function updatePhotoUI() {
    const box = $('photoPreview');
    if (data.photo && isSafePhoto(data.photo)) {
      const image = document.createElement('img');
      image.src = data.photo;
      image.alt = 'الصورة الشخصية';
      box.replaceChildren(image);
      $('photoUrl').value = /^https?:/i.test(data.photo) ? data.photo : '';
    } else {
      const span = document.createElement('span');
      span.setAttribute('aria-hidden', 'true');
      span.textContent = '👤';
      box.replaceChildren(span);
      $('photoUrl').value = '';
    }
  }

  function croppedSquareDataUrl(file, size) {
    return new Promise((resolve, reject) => {
      const objectUrl = URL.createObjectURL(file);
      const image = new Image();
      image.onload = () => {
        try {
          const side = Math.min(image.naturalWidth, image.naturalHeight);
          const sx = (image.naturalWidth - side) / 2;
          const sy = (image.naturalHeight - side) / 2;
          const canvas = document.createElement('canvas');
          canvas.width = size;
          canvas.height = size;
          const context = canvas.getContext('2d');
          context.fillStyle = '#ffffff';
          context.fillRect(0, 0, size, size);
          context.drawImage(image, sx, sy, side, side, 0, 0, size, size);
          resolve(canvas.toDataURL('image/jpeg', 0.9));
        } catch (error) {
          reject(error);
        } finally {
          URL.revokeObjectURL(objectUrl);
        }
      };
      image.onerror = () => {
        URL.revokeObjectURL(objectUrl);
        reject(new Error('تعذّر قراءة الصورة.'));
      };
      image.src = objectUrl;
    });
  }

  async function handlePhotoFile(file) {
    if (!file) return;
    if (!/^image\/(png|jpe?g|webp)$/i.test(file.type)) {
      showToast('الصيغة غير مدعومة — استخدم PNG أو JPG أو WebP.', 'error');
      return;
    }
    if (file.size > MAX_PHOTO_BYTES) {
      showToast('حجم الصورة أكبر من 8 ميجابايت.', 'error');
      return;
    }
    try {
      const dataUrl = await croppedSquareDataUrl(file, 512);
      data.photo = dataUrl;
      updatePhotoUI();
      touch();
      showToast('تم رفع الصورة وقصّها.', 'success');
    } catch (error) {
      showToast('تعذّر معالجة الصورة.', 'error');
    }
    $('photoFile').value = '';
  }

  function applyPhotoUrl() {
    const value = cleanText($('photoUrl').value, 1500000);
    if (!value) {
      data.photo = '';
      updatePhotoUI();
      touch();
      return;
    }
    if (!isSafeWebUrl(value)) {
      showToast('رابط الصورة يجب أن يبدأ بـ http أو https.', 'error');
      return;
    }
    data.photo = value;
    updatePhotoUI();
    touch();
  }

  function removePhoto() {
    data.photo = '';
    updatePhotoUI();
    touch();
  }

  /* ------------------------------------------------------------------ */
  /*  المعاينة والتصدير                                                   */
  /* ------------------------------------------------------------------ */

  async function loadTemplates() {
    const entries = await Promise.all(TEMPLATE_NAMES.map(async (name) => {
      const response = await fetch(`${TEMPLATE_BASE}${name}.html`, { cache: 'no-cache' });
      if (!response.ok) throw new Error(`تعذّر تحميل القالب ${name}`);
      return [name, await response.text()];
    }));
    templateCache = Object.fromEntries(entries);
    templatesReady = true;
    window.nunjucks.configure({ autoescape: true, trimBlocks: true, lstripBlocks: true });
  }

  function buildRenderData() {
    // نسخة منظفة: تمنع الروابط غير الآمنة وتضمن الحقول المطلوبة.
    return normalizeData(data);
  }

  function renderCvHtml() {
    if (!templatesReady) throw new Error('القوالب لم تُحمّل بعد.');
    const view = buildRenderData();
    const source = templateCache[view.template] || templateCache[DEFAULT_TEMPLATE];
    lastWrite = view;
    return window.nunjucks.renderString(source, view);
  }

  function schedulePreview(immediate) {
    clearTimeout(renderTimer);
    const status = $('previewStatus');
    if (status) status.textContent = 'جارٍ التحديث…';
    renderTimer = setTimeout(() => {
      try {
        const html = renderCvHtml();
        $('previewFrame').srcdoc = html;
        if (status) status.textContent = `تم التحديث ${timeLabel()}`;
      } catch (error) {
        if (status) status.textContent = 'تعذّر تحديث المعاينة';
      }
    }, immediate ? 0 : 220);
  }

  function touch(options) {
    scheduleSave();
    schedulePreview(Boolean(options && options.immediate));
  }

  function downloadBlob(content, mimeType, filename) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }

  function exportHtml() {
    try {
      const html = renderCvHtml();
      downloadBlob(html, 'text/html;charset=utf-8', `${safeFileName(data.name, 'cv')}.html`);
      showToast('تم تنزيل ملف HTML.', 'success');
    } catch (error) {
      showToast('تعذّر توليد HTML — تأكد من تحميل القوالب.', 'error');
    }
  }

  function exportWord() {
    try {
      const html = renderCvHtml();
      downloadBlob('\ufeff' + html, 'application/msword', `${safeFileName(data.name, 'cv')}.doc`);
      showToast('تم تنزيل نسخة Word (‎.doc) — تفتح في Word وGoogle Docs.', 'success');
    } catch (error) {
      showToast('تعذّر توليد Word.', 'error');
    }
  }

  function printCv() {
    let html;
    try {
      html = renderCvHtml();
    } catch (error) {
      showToast('تعذّر تجهيز المعاينة للطباعة.', 'error');
      return;
    }

    // إطار مخفي داخل الصفحة: لا يحتاج نافذة منبثقة ولا يُحجب.
    const frame = document.createElement('iframe');
    frame.setAttribute('aria-hidden', 'true');
    frame.style.position = 'fixed';
    frame.style.left = '-9999px';
    frame.style.top = '0';
    frame.style.width = '1px';
    frame.style.height = '1px';
    frame.style.border = '0';
    document.body.appendChild(frame);

    const cleanup = () => {
      window.setTimeout(() => frame.remove(), 1200);
    };

    try {
      const doc = frame.contentDocument || frame.contentWindow.document;
      doc.open();
      doc.write(html);
      doc.close();

      const trigger = () => {
        if (frame.dataset.printed === '1') return;
        frame.dataset.printed = '1';
        try {
          frame.contentWindow.focus();
          frame.contentWindow.print();
        } catch (error) {
          showToast('تعذّر فتح نافذة الطباعة في هذا المتصفح.', 'error');
        }
        cleanup();
      };

      if (doc.readyState === 'complete') {
        window.setTimeout(trigger, 250);
      } else {
        frame.addEventListener('load', () => window.setTimeout(trigger, 250), { once: true });
        window.setTimeout(trigger, 1500);
      }
    } catch (error) {
      frame.remove();
      showToast('تعذّر تجهيز الطباعة.', 'error');
      return;
    }

    const afterPrint = () => {
      frame.remove();
      window.removeEventListener('afterprint', afterPrint);
    };
    window.addEventListener('afterprint', afterPrint);
  }

  function exportJson() {
    const payload = JSON.stringify(store, null, 2);
    const date = new Date().toISOString().slice(0, 10);
    downloadBlob(payload, 'application/json;charset=utf-8', `cv-backup-${date}.json`);
    showToast('تم تصدير نسخة احتياطية JSON.', 'success');
  }

  async function importJsonFile(file) {
    if (!file) return;
    if (file.size > MAX_IMPORT_BYTES) {
      showToast('حجم الملف أكبر من 2 ميجابايت.', 'error');
      return;
    }
    let parsed;
    try {
      parsed = JSON.parse(await file.text());
    } catch (error) {
      showToast('ملف JSON غير صالح.', 'error');
      return;
    }

    if (parsed && Array.isArray(parsed.profiles) === false && parsed.profiles && typeof parsed.profiles === 'object') {
      const imported = normalizeStore(parsed);
      if (!imported) {
        showToast('لا توجد سير صالحة في الملف.', 'error');
        return;
      }
      if (!window.confirm('سيتم استبدال جميع السير الحالية بمحتوى النسخة الاحتياطية. هل تريد المتابعة؟')) return;
      store = imported;
      data = store.profiles[store.active];
      refreshAll();
      saveNow();
      showToast('تم استيراد النسخة الاحتياطية بالكامل.', 'success');
      return;
    }

    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      const importedData = normalizeData(parsed);
      if (!importedData.name && !importedData.summary && !importedData.experience.length && !importedData.skills.length) {
        showToast('الملف لا يحتوي بيانات سيرة واضحة.', 'error');
        return;
      }
      const name = uniqueName(cleanText(parsed.profile_name, MAX_PROFILE_NAME) || 'سيرة مستوردة');
      if (Object.keys(store.profiles).length >= MAX_PROFILES) {
        showToast(`الحد الأقصى ${MAX_PROFILES} سيرة.`, 'error');
        return;
      }
      store.profiles[name] = importedData;
      store.active = name;
      data = store.profiles[name];
      refreshAll();
      saveNow();
      showToast(`تم استيراد السيرة «${name}».`, 'success');
      return;
    }

    showToast('صيغة الملف غير مدعومة.', 'error');
  }

  /* ------------------------------------------------------------------ */
  /*  مطابقة الوصف الوظيفي (منقولة من cv_service.py)                     */
  /* ------------------------------------------------------------------ */

  function normalizeKeyword(value) {
    let result = String(value || '').toLocaleLowerCase('ar');
    result = result.replace(_ARABIC_DIACRITICS_RE, '');
    result = result
      .replace(/أ/g, 'ا')
      .replace(/إ/g, 'ا')
      .replace(/آ/g, 'ا')
      .replace(/ى/g, 'ي')
      .replace(/ة/g, 'ه');
    result = result.replace(/^[.\-_/]+|[.\-_/]+$/g, '');
    if (result.length > 4 && result.startsWith('ال')) result = result.slice(2);
    return result;
  }

  function extractKeywords(text, limit) {
    const counts = new Map();
    const originals = new Map();
    const source = String(text || '');
    _TOKEN_RE.lastIndex = 0;
    let match;
    while ((match = _TOKEN_RE.exec(source)) !== null) {
      const original = match[0].replace(/^[.\-_/]+|[.\-_/]+$/g, '');
      const key = normalizeKeyword(original);
      if (key.length < 3 || STOPWORDS.has(key) || /^\d+$/.test(key)) continue;
      counts.set(key, (counts.get(key) || 0) + 1);
      if (!originals.has(key)) originals.set(key, original);
    }
    const ranked = [...counts.keys()].sort((a, b) => {
      const diff = counts.get(b) - counts.get(a);
      if (diff) return diff;
      return a < b ? -1 : a > b ? 1 : 0;
    });
    return ranked.slice(0, Math.max(1, limit)).map((key) => originals.get(key));
  }

  function sectionPlainText(source, section) {
    const parts = [];
    if (section === 'summary') parts.push(source.summary || '');
    if (section === 'skills') parts.push(...(source.skills || []).map(String));
    if (section === 'experience') {
      for (const item of source.experience || []) {
        for (const key of ['company', 'role', 'period', 'years', 'description']) parts.push(item[key] || '');
      }
    }
    if (section === 'projects') {
      for (const item of source.projects || []) {
        for (const key of ['title', 'description', 'url']) parts.push(item[key] || '');
      }
    }
    if (section === 'education') {
      for (const item of source.education || []) {
        for (const key of ['institution', 'degree', 'field', 'description', 'years']) parts.push(item[key] || '');
      }
    }
    if (section === 'certificates') {
      for (const item of source.certificates || []) {
        for (const key of ['name', 'issuer', 'year']) parts.push(item[key] || '');
      }
    }
    if (section === 'languages') {
      for (const item of source.languages || []) {
        for (const key of ['name', 'level']) parts.push(item[key] || '');
      }
    }
    if (section === 'links') {
      for (const item of source.links || []) {
        for (const key of ['label', 'url']) parts.push(item[key] || '');
      }
    }
    return parts.filter(Boolean).join('\n');
  }

  function cvPlainText(source) {
    const parts = [source.name || '', source.job_title || ''];
    for (const section of DEFAULT_ORDER) parts.push(sectionPlainText(source, section));
    return parts.filter(Boolean).join('\n');
  }

  function analyzeJobMatch(source, jobDescription) {
    const keywords = extractKeywords(jobDescription, 30);
    const cvKeywords = new Set(extractKeywords(cvPlainText(source), 500).map(normalizeKeyword));
    const matched = [];
    const missing = [];
    for (const keyword of keywords) {
      if (cvKeywords.has(normalizeKeyword(keyword))) matched.push(keyword);
      else missing.push(keyword);
    }
    const total = keywords.length;
    const score = total ? Math.round((100 * matched.length) / total) : 0;

    const sections = DEFAULT_ORDER.map((key) => {
      const sectionKeywords = new Set(extractKeywords(sectionPlainText(source, key), 500).map(normalizeKeyword));
      const sectionMatched = keywords.filter((kw) => sectionKeywords.has(normalizeKeyword(kw)));
      return {
        key,
        label: SECTION_LABELS[key],
        matched: sectionMatched.length,
        total,
        score: total ? Math.round((100 * sectionMatched.length) / total) : 0
      };
    });

    return { score, matched, missing, total, sections };
  }

  function hideJobResults() {
    const results = $('jobMatchResults');
    if (results) results.hidden = true;
  }

  function renderJobMatch(result) {
    $('jobScore').textContent = `${result.score}%`;
    $('jobScoreText').textContent = result.total
      ? `تغطية ${result.matched.length} من ${result.total} كلمة مفتاحية`
      : 'لا توجد كلمات مفتاحية قابلة للتحليل';
    $('jobProgress').style.width = `${result.score}%`;

    const sectionScores = $('sectionScores');
    sectionScores.innerHTML = '';
    for (const section of result.sections) {
      const row = document.createElement('div');
      row.className = 'section-score-row';

      const label = document.createElement('span');
      label.textContent = section.label;

      const bar = document.createElement('span');
      bar.className = 'bar';
      const fill = document.createElement('span');
      fill.style.width = `${section.score}%`;
      bar.appendChild(fill);

      const value = document.createElement('span');
      value.textContent = `${section.score}%`;

      row.appendChild(label);
      row.appendChild(bar);
      row.appendChild(value);
      sectionScores.appendChild(row);
    }

    const matchedBox = $('matchedKeywords');
    matchedBox.innerHTML = '';
    for (const keyword of result.matched) {
      const chip = document.createElement('span');
      chip.className = 'chip good';
      chip.textContent = keyword;
      matchedBox.appendChild(chip);
    }
    if (!result.matched.length) {
      const chip = document.createElement('span');
      chip.className = 'chip';
      chip.textContent = 'لا توجد كلمات مطابقة';
      matchedBox.appendChild(chip);
    }

    const missingBox = $('missingKeywords');
    missingBox.innerHTML = '';
    for (const keyword of result.missing) {
      const chip = document.createElement('span');
      chip.className = 'chip bad';
      chip.textContent = keyword;
      missingBox.appendChild(chip);
    }
    if (!result.missing.length) {
      const chip = document.createElement('span');
      chip.className = 'chip good';
      chip.textContent = 'كل الكلمات مغطاة 🎉';
      missingBox.appendChild(chip);
    }

    $('jobMatchResults').hidden = false;
  }

  function runJobAnalysis() {
    const description = $('jobDescription').value.trim();
    if (!description) {
      showToast('الصق الوصف الوظيفي أولًا.', 'error');
      return;
    }
    renderJobMatch(analyzeJobMatch(buildRenderData(), description));
  }

  /* ------------------------------------------------------------------ */
  /*  واجهة المستخدم                                                     */
  /* ------------------------------------------------------------------ */

  function showToast(message, type) {
    const stack = $('toastStack');
    const toast = document.createElement('div');
    toast.className = `toast${type ? ' ' + type : ''}`;
    toast.textContent = message;
    toast.dataset.id = String(++toastId);
    stack.appendChild(toast);
    setTimeout(() => {
      toast.remove();
    }, 4200);
  }

  function openPreview() {
    $('previewPanel').classList.add('open');
  }

  function closePreview() {
    $('previewPanel').classList.remove('open');
  }

  /* ------------------------------------------------------------------ */
  /*  ربط الأحداث العامة                                                 */
  /* ------------------------------------------------------------------ */

  function bindStaticEvents() {
    bindBaseInputs();
    bindDynamicEvents();
    bindOrderEvents();

    $('profileSelect').addEventListener('change', (event) => switchProfile(event.target.value));
    $('profileNewBtn').addEventListener('click', createProfile);
    $('profileDuplicateBtn').addEventListener('click', duplicateProfile);
    $('profileRenameBtn').addEventListener('click', renameProfile);
    $('profileDeleteBtn').addEventListener('click', deleteProfile);

    $('photoFile').addEventListener('change', (event) => handlePhotoFile(event.target.files[0]));
    $('photoUrl').addEventListener('change', applyPhotoUrl);
    $('photoUrl').addEventListener('blur', applyPhotoUrl);
    $('removePhotoBtn').addEventListener('click', removePhoto);

    $('downloadHtmlBtn').addEventListener('click', exportHtml);
    $('downloadWordBtn').addEventListener('click', exportWord);
    $('printPdfBtn').addEventListener('click', printCv);
    $('exportJsonBtn').addEventListener('click', exportJson);

    $('importJsonBtn').addEventListener('click', () => $('importFile').click());
    $('importFile').addEventListener('change', async (event) => {
      const file = event.target.files[0];
      event.target.value = '';
      await importJsonFile(file);
    });

    $('analyzeJobBtn').addEventListener('click', runJobAnalysis);

    $('loadSampleBtn').addEventListener('click', async () => {
      if (!window.confirm('استبدال بيانات السيرة الحالية بالنموذج التجريبي؟')) return;
      try {
        const response = await fetch(SAMPLE_URL, { cache: 'no-cache' });
        if (!response.ok) throw new Error('fetch failed');
        data = normalizeData(await response.json());
      } catch (error) {
        data = normalizeData({});
      }
      store.profiles[store.active] = data;
      refreshAll();
      saveNow();
      showToast('تم تحميل النموذج التجريبي.', 'success');
    });

    $('clearCvBtn').addEventListener('click', () => {
      if (!window.confirm('بدء سيرة فارغة وحذف بيانات السيرة الحالية؟')) return;
      data = emptyData();
      store.profiles[store.active] = data;
      refreshAll();
      saveNow();
      showToast('تم بدء سيرة جديدة فارغة.', 'success');
    });

    $('previewFab').addEventListener('click', openPreview);
    $('closePreviewBtn').addEventListener('click', closePreview);

    document.addEventListener('keydown', (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault();
        saveNow();
        showToast('تم حفظ البيانات محليًا.', 'success');
      }
    });

    window.addEventListener('beforeunload', () => {
      if (store && data) {
        try {
          store.profiles[store.active] = data;
          localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
        } catch (error) { /* تجاهل */ }
      }
    });
  }

  async function fetchSample() {
    try {
      const response = await fetch(SAMPLE_URL, { cache: 'no-cache' });
      if (!response.ok) throw new Error('sample unavailable');
      return normalizeData(await response.json());
    } catch (error) {
      return normalizeData({});
    }
  }

  async function init() {
    bindStaticEvents();

    try {
      await loadTemplates();
    } catch (error) {
      $('previewStatus').textContent = 'تعذّر تحميل القوالب';
      showToast('تعذّر تحميل قوالب السيرة — افتح الصفحة عبر خادم ويب.', 'error');
    }

    const saved = readStorage();
    if (saved) {
      store = saved;
    } else {
      const sample = await fetchSample();
      store = {
        active: DEFAULT_PROFILE,
        profiles: { [DEFAULT_PROFILE]: sample }
      };
    }

    data = store.profiles[store.active];
    syncFormFromData();
    renderAllDynamic();
    resetOrderUi();
    renderOrder();
    renderProfileSelect();
    updatePhotoUI();
    schedulePreview(true);
    saveNow();

    if (!templatesReady) {
      $('previewStatus').textContent = 'المعاينة غير متاحة';
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();
