/* FastPDF front-end behaviour */
(function () {
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const customIcons = window.FASTPDF_CUSTOM_ICONS || {};

  // Prefer a custom image (e.g. a Flaticon download), fall back to the sprite.
  function iconMarkup(...names) {
    for (const name of names) {
      if (customIcons[name]) return `<img src="${customIcons[name]}" alt="" class="icon-img" aria-hidden="true">`;
    }
    return `<svg aria-hidden="true"><use href="/static/icons.svg#i-${names[0]}"></use></svg>`;
  }

  function toast(message, isError = false) {
    const el = $('#toast');
    if (!el) return;
    el.textContent = message;
    el.style.background = isError ? '#a3201c' : '';
    el.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.remove('show'), 3200);
  }
  window.fastpdfToast = toast;

  // Known icons are coloured in CSS. Unknown icons get a harmonious accent.
  function autoColorIcons(root = document) {
    root.querySelectorAll('[data-icon]').forEach(el => {
      if (getComputedStyle(el).getPropertyValue('--ic').trim()) return;
      let hue = 0;
      for (const char of el.dataset.icon) hue = (hue * 31 + char.charCodeAt(0)) % 360;
      el.style.setProperty('--ic', `hsl(${hue} 78% 52%)`);
    });
  }
  autoColorIcons();
  window.fastpdfAutoColorIcons = autoColorIcons;

  $('#hamburger')?.addEventListener('click', () => $('#mobileNav')?.classList.toggle('open'));

  $$('.lang-btn').forEach(btn => btn.addEventListener('click', () => {
    toast('Language set to ' + btn.dataset.lang + '. Translate the interface with your locale pack.');
  }));

  $('#logoutBtn')?.addEventListener('click', async () => {
    await fetch('/api/auth/logout', { method: 'POST' });
    location.reload();
  });

  // Home tool filtering
  const filter = $('#toolFilter');
  if (filter) {
    filter.addEventListener('click', e => {
      const btn = e.target.closest('.tag');
      if (!btn) return;
      $$('.tag', filter).forEach(b => b.classList.toggle('active', b === btn));
      let shown = 0;
      $$('.tools__item').forEach(card => {
        const match = btn.dataset.filter === 'All' || card.dataset.category === btn.dataset.filter;
        card.hidden = !match;
        if (match) shown++;
      });
      $('#toolsEmpty').hidden = shown !== 0;
    });
  }

  // ---------------- Tool sub-pages ----------------
  const workarea = $('#workarea');
  if (!workarea) return;

  // 3D document preview: drag, touch or arrow keys rotate the page stack.
  const preview = $('#pdf3d');
  if (preview) {
    const state = { x: -8, y: -18, px: 0, py: 0, dragging: false };
    const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
    const apply = () => {
      preview.style.setProperty('--rx', state.x.toFixed(1) + 'deg');
      preview.style.setProperty('--ry', state.y.toFixed(1) + 'deg');
    };
    const engage = () => preview.classList.add('engaged');
    apply();

    preview.addEventListener('pointerdown', e => {
      if (e.target.closest('.pdf3d__reset')) return;
      state.dragging = true;
      state.px = e.clientX;
      state.py = e.clientY;
      preview.classList.add('dragging');
      preview.focus({ preventScroll: true });
      try { preview.setPointerCapture(e.pointerId); } catch (_) { /* synthetic events */ }
      engage();
      e.preventDefault();
    });
    preview.addEventListener('pointermove', e => {
      if (!state.dragging) return;
      state.y = clamp(state.y + (e.clientX - state.px) * 0.45, -42, 42);
      state.x = clamp(state.x - (e.clientY - state.py) * 0.45, -30, 30);
      state.px = e.clientX;
      state.py = e.clientY;
      apply();
    });
    const stopDrag = e => {
      if (!state.dragging) return;
      state.dragging = false;
      preview.classList.remove('dragging');
      if (e && preview.hasPointerCapture && preview.hasPointerCapture(e.pointerId)) {
        preview.releasePointerCapture(e.pointerId);
      }
    };
    preview.addEventListener('pointerup', stopDrag);
    preview.addEventListener('pointercancel', stopDrag);
    preview.addEventListener('lostpointercapture', stopDrag);

    preview.addEventListener('keydown', e => {
      const step = e.shiftKey ? 8 : 3;
      let handled = true;
      switch (e.key) {
        case 'ArrowLeft': state.y = clamp(state.y - step, -42, 42); break;
        case 'ArrowRight': state.y = clamp(state.y + step, -42, 42); break;
        case 'ArrowUp': state.x = clamp(state.x + step, -30, 30); break;
        case 'ArrowDown': state.x = clamp(state.x - step, -30, 30); break;
        case 'Home': state.x = -8; state.y = -18; break;
        default: handled = false;
      }
      if (handled) { e.preventDefault(); engage(); apply(); }
    });
    $('.pdf3d__reset', preview)?.addEventListener('click', e => {
      e.stopPropagation();
      state.x = -8;
      state.y = -18;
      apply();
    });
  }

  const slug = workarea.dataset.slug;
  const action = workarea.dataset.action || 'Process';
  const canAddMany = workarea.dataset.multiple === 'true' || ['compare_pdf', 'sign_pdf'].includes(slug);
  const fileInput = $('#fileInput');
  const dropZone = $('#dropZone');
  const fileList = $('#fileList');
  const processBtn = $('#processBtn');
  const clearBtn = $('#clearBtn');
  const addMoreBtn = $('#addMoreBtn');
  const urlInput = $('#urlInput');
  const urlAddBtn = $('#urlAddBtn');
  const urlStatus = $('#urlStatus');
  const alertBox = $('#alert');
  const results = $('#results');
  const resultList = $('#resultList');
  const resultSummary = $('#resultSummary');
  const progress = $('#progress');
  const progressBar = $('#progressBar');
  let files = [];
  let draggedIndex = null;

  function humanSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1024 / 1024).toFixed(1) + ' MB';
  }

  function fileKind(name) {
    const ext = (name.split('.').pop() || '').toLowerCase();
    if (ext === 'pdf') return 'pdf';
    if (['doc', 'docx'].includes(ext)) return 'word';
    if (['xls', 'xlsx', 'csv'].includes(ext)) return 'excel';
    if (['ppt', 'pptx'].includes(ext)) return 'powerpoint';
    if (['jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp'].includes(ext)) return 'image';
    if (ext === 'zip') return 'archive';
    if (['txt', 'md', 'rtf'].includes(ext)) return 'text';
    return 'pdf';
  }

  function showAlert(message, success = false) {
    alertBox.hidden = false;
    alertBox.textContent = message;
    alertBox.classList.toggle('success', success);
  }

  function urlValue() {
    return (urlInput?.value || '').trim();
  }

  function canProcess() {
    return files.length > 0 || !!urlValue();
  }

  function renderFiles() {
    fileList.hidden = files.length === 0;
    fileList.innerHTML = '';
    files.forEach((file, index) => {
      const row = document.createElement('div');
      row.className = 'file-row';
      row.dataset.icon = 'file-' + fileKind(file.name);
      row.draggable = true;
      row.innerHTML = `
        <span class="file-row__drag" aria-hidden="true">⋮⋮</span>
        <span class="file-row__index">${index + 1}</span>
        ${iconMarkup(fileKind(file.name), 'doc')}
        <span class="file-row__name"></span><span class="file-row__size">${humanSize(file.size)}</span>
        <span class="file-row__actions">
          ${canAddMany ? '<button type="button" data-action="up" aria-label="Move up" title="Move up">↑</button><button type="button" data-action="down" aria-label="Move down" title="Move down">↓</button>' : ''}
          <button type="button" data-action="remove" aria-label="Remove file" title="Remove">×</button>
        </span>`;
      $('.file-row__name', row).textContent = file.name;

      $$('button', row).forEach(button => button.addEventListener('click', () => {
        const kind = button.dataset.action;
        if (kind === 'remove') files.splice(index, 1);
        if (kind === 'up' && index > 0) [files[index - 1], files[index]] = [files[index], files[index - 1]];
        if (kind === 'down' && index < files.length - 1) [files[index + 1], files[index]] = [files[index], files[index + 1]];
        renderFiles();
      }));

      row.addEventListener('dragstart', e => {
        draggedIndex = index;
        row.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
      });
      row.addEventListener('dragend', () => { row.classList.remove('dragging'); draggedIndex = null; });
      row.addEventListener('dragover', e => e.preventDefault());
      row.addEventListener('drop', e => {
        e.preventDefault();
        if (draggedIndex === null || draggedIndex === index) return;
        const [moved] = files.splice(draggedIndex, 1);
        files.splice(index, 0, moved);
        draggedIndex = null;
        renderFiles();
      });
      fileList.appendChild(row);
    });
    processBtn.disabled = !canProcess();
    clearBtn.hidden = !canProcess();
    addMoreBtn.hidden = !canAddMany || files.length === 0;
    results.hidden = true;
  }

  function addFiles(incoming) {
    if (!incoming.length) return;
    files = canAddMany ? [...files, ...incoming] : incoming.slice(0, 1);
    renderFiles();
    showAlert(`${incoming.length} file${incoming.length === 1 ? '' : 's'} added.`, true);
  }

  // Source tabs
  $$('.source-tab').forEach(tab => tab.addEventListener('click', () => {
    if (tab.dataset.source === 'cloud') {
      toast('Cloud import is available with FastPDF Premium. Use your device or a web link for now.');
      return;
    }
    $$('.source-tab').forEach(t => {
      const active = t === tab;
      t.classList.toggle('active', active);
      t.setAttribute('aria-selected', String(active));
    });
    $$('.upload-panel').forEach(panel => { panel.hidden = panel.dataset.panel !== tab.dataset.source; });
  }));

  fileInput?.addEventListener('change', () => { addFiles([...fileInput.files]); fileInput.value = ''; });
  addMoreBtn?.addEventListener('click', () => fileInput?.click());

  ['dragenter', 'dragover'].forEach(type => dropZone?.addEventListener(type, e => {
    e.preventDefault();
    dropZone.classList.add('dragover');
  }));
  ['dragleave', 'drop'].forEach(type => dropZone?.addEventListener(type, e => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
  }));
  dropZone?.addEventListener('drop', e => addFiles([...e.dataTransfer.files]));

  function updateUrlState() {
    if (!urlInput) return;
    const value = urlValue();
    processBtn.disabled = !canProcess();
    clearBtn.hidden = !canProcess();
    if (value) {
      urlStatus.textContent = 'Web link ready. Press ' + action + ' to download and process it.';
    }
  }
  urlInput?.addEventListener('input', updateUrlState);
  urlAddBtn?.addEventListener('click', () => {
    const value = urlValue();
    if (!value) return showAlert('Enter a URL first.');
    try {
      const parsed = new URL(value.startsWith('http') ? value : 'https://' + value);
      if (!parsed.hostname.includes('.')) throw new Error('Invalid host');
    } catch (_) {
      return showAlert('Enter a valid URL, for example https://example.com/file.pdf.');
    }
    updateUrlState();
    toast('Web link added.');
  });

  clearBtn?.addEventListener('click', () => {
    files = [];
    if (urlInput) urlInput.value = '';
    if (urlStatus) urlStatus.textContent = 'We’ll download and process the linked file when you press ' + action + '.';
    renderFiles();
    if (fileInput) fileInput.value = '';
    results.hidden = true;
    $$('.ai-result').forEach(box => box.remove());
    showAlert('All files cleared.', true);
  });

  $$('.option--range input[type=range]').forEach(input => {
    input.addEventListener('input', () => input.parentElement.querySelector('output').textContent = input.value);
  });

  function collectOptions() {
    const opts = {};
    $$('[data-option]').forEach(wrapper => {
      const input = $('input,select,textarea', wrapper);
      if (!input) return;
      opts[wrapper.dataset.option] = input.type === 'checkbox' ? input.checked : input.value;
    });
    if (urlInput) opts.url = urlValue();
    return opts;
  }

  function renderResults(payload) {
    results.hidden = false;
    resultList.innerHTML = '';
    resultSummary.textContent = payload.message || '';
    payload.files.forEach(file => {
      const row = document.createElement('div');
      row.className = 'result-row';
      const kind = fileKind(file.name);
      row.dataset.icon = 'file-' + kind;
      const icon = {
        image: 'pdfjpg', archive: 'compress', text: 'doc', word: 'pdfword',
        excel: 'pdfexcel', powerpoint: 'pdfppt', pdf: 'doc'
      }[kind] || 'doc';
      row.innerHTML = `${iconMarkup(kind, icon)}
        <span class="result-row__name"></span><span class="result-row__size">${humanSize(file.size)}</span>
        <a href="${file.url}" download="${file.name.replace(/"/g, '')}">Download</a>`;
      $('.result-row__name', row).textContent = file.name;
      resultList.appendChild(row);
    });
    $('#downloadAllBtn').hidden = payload.files.length < 2;
    $$('.ai-result').forEach(box => box.remove());
    results.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

    if (['pdf_summarize', 'translate_pdf'].includes(slug) && payload.files[0]) {
      enhanceAI(payload.files[0].url, collectOptions());
    }
  }

  async function enhanceAI(url, opts) {
    try {
      const text = await (await fetch(url)).text();
      const response = await fetch('/api/ai', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action: slug === 'pdf_summarize' ? 'summarize' : 'translate',
          text, length: opts.length, language: opts.language,
        }),
      });
      const data = await response.json();
      if (!data.ok) return;
      const box = document.createElement('div');
      box.className = 'results ai-result';
      const heading = document.createElement('h3');
      heading.textContent = slug === 'pdf_summarize' ? 'AI summary' : 'Translation';
      const pre = document.createElement('pre');
      pre.style.cssText = 'white-space:pre-wrap;font:14px/1.6 inherit;color:var(--text)';
      pre.textContent = data.text;
      const note = document.createElement('p');
      note.style.cssText = 'font-size:12px;color:var(--muted);margin-top:12px';
      note.textContent = 'Engine: ' + data.engine + (data.notice ? ' · ' + data.notice : '');
      box.append(heading, pre, note);
      results.after(box);
    } catch (error) {
      toast('AI enhancement unavailable: ' + error.message, true);
    }
  }

  // Floral bloom played when a tool finishes successfully.
  function celebrate() {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    $$('.bloom').forEach(el => el.remove());
    const anchor = !results.hidden ? results : processBtn;
    const rect = anchor.getBoundingClientRect();
    const x = Math.max(40, Math.min(innerWidth - 40, rect.left + rect.width / 2));
    const y = Math.max(48, Math.min(innerHeight - 48, rect.top + Math.min(70, rect.height / 2)));

    const palette = ['#e53935', '#fb7185', '#f59e0b', '#16a34a', '#38bdf8', '#a855f7', '#22c55e', '#f472b6'];
    const cluster = document.createElement('div');
    cluster.className = 'bloom__cluster';
    cluster.style.left = x + 'px';
    cluster.style.top = y + 'px';
    for (let i = 0; i < 12; i++) {
      const petal = document.createElement('span');
      petal.className = 'bloom__petal';
      petal.style.setProperty('--a', (i * 30) + 'deg');
      petal.style.setProperty('--petal', palette[i % palette.length]);
      petal.style.setProperty('--delay', (i % 3) * 0.04 + 's');
      cluster.appendChild(petal);
    }
    for (let i = 0; i < 8; i++) {
      const spark = document.createElement('span');
      spark.className = 'bloom__spark';
      spark.style.setProperty('--a', (i * 45 + 12) + 'deg');
      spark.style.setProperty('--d', (28 + (i % 3) * 12) + 'px');
      cluster.appendChild(spark);
    }
    const ring = document.createElement('span');
    ring.className = 'bloom__ring';
    const mark = document.createElement('span');
    mark.className = 'bloom__mark';
    mark.textContent = '✓';
    cluster.append(ring, mark);

    const layer = document.createElement('div');
    layer.className = 'bloom';
    layer.setAttribute('aria-hidden', 'true');
    layer.appendChild(cluster);
    document.body.appendChild(layer);
    setTimeout(() => layer.remove(), 1300);
  }

  $('#downloadAllBtn')?.addEventListener('click', () => {
    $$('.result-row a', resultList).forEach((link, i) => setTimeout(() => link.click(), i * 250));
    toast('Downloading all files…');
  });

  processBtn?.addEventListener('click', async () => {
    alertBox.hidden = true;
    results.hidden = true;
    const opts = collectOptions();
    if (!canProcess()) return showAlert('Please choose at least one file or enter a web link.');
    const body = new FormData();
    body.append('tool', slug);
    body.append('options', JSON.stringify(opts));
    files.forEach(file => body.append('files', file, file.name));

    processBtn.disabled = true;
    $('.btn__label', processBtn).textContent = 'Working…';
    $('.spinner', processBtn).hidden = false;
    progress.hidden = false;
    progressBar.style.width = '20%';

    try {
      const response = await fetch('/api/process', { method: 'POST', body });
      progressBar.style.width = '85%';
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || 'Something went wrong.');
      progressBar.style.width = '100%';
      renderResults(data);
      celebrate();
      showAlert('Finished successfully.', true);
    } catch (error) {
      showAlert(error.message || String(error));
      toast(error.message || 'Could not process the files.', true);
    } finally {
      processBtn.disabled = !canProcess();
      $('.btn__label', processBtn).textContent = action;
      $('.spinner', processBtn).hidden = true;
      setTimeout(() => { progress.hidden = true; progressBar.style.width = '0'; }, 500);
    }
  });
})();
