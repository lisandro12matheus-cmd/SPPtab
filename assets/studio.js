(() => {
  'use strict';

  // TabulaStudio (protótipo). Fluxo: pedido -> interpretador por regras (servidor) ->
  // cartão "Entendi assim" -> bloco com especificação -> motor -> gráfico/tabela.
  // Painel em grade de 12 colunas; clicar numa categoria filtra os outros blocos.
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const UFS = { AC:'Acre', AL:'Alagoas', AP:'Amapá', AM:'Amazonas', BA:'Bahia', CE:'Ceará', DF:'Distrito Federal', ES:'Espírito Santo', GO:'Goiás', MA:'Maranhão', MT:'Mato Grosso', MS:'Mato Grosso do Sul', MG:'Minas Gerais', PA:'Pará', PB:'Paraíba', PR:'Paraná', PE:'Pernambuco', PI:'Piauí', RJ:'Rio de Janeiro', RN:'Rio Grande do Norte', RS:'Rio Grande do Sul', RO:'Rondônia', RR:'Roraima', SC:'Santa Catarina', SP:'São Paulo', SE:'Sergipe', TO:'Tocantins' };
  const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
  const PALETTE = ['#7753a6', '#2f78dc', '#14a391', '#e08a2c', '#c2477a', '#5b6b8c', '#8fb339', '#3aa6c9', '#b4874b', '#4f9d6b'];
  // Cores por categoria vêm do dicionário de cada base (a mesma vacina tem a mesma cor em
  // todos os blocos); dimensões ordenadas (faixas, consultas) usam uma escala sequencial.
  const SEQUENTIAL = ['#d8ccec', '#bca6dd', '#9f80cb', '#835fb7', '#6c4b9f', '#553a80', '#3f2b60', '#2c1e45'];
  const IGNORED_CODES = new Set(['9', 'ign', '', 'I']);
  const BASE_COLOR = '#7753a6';
  let drawBase = null;  // base do bloco que está sendo desenhado
  const WIDTHS = [3, 4, 6, 8, 12];
  const validSpan = (value) => Number.isInteger(value) && value >= 3 && value <= 12;
  const MIN_HEIGHT = 120; const MAX_HEIGHT = 1000;
  const validHeight = (value) => (Number.isFinite(value) && value >= MIN_HEIGHT && value <= MAX_HEIGHT ? Math.round(value) : undefined);
  const RESIZE_HANDLE = '<span class="resize-handle" title="Arraste para mudar a largura e a altura · clique duplo volta à altura automática" aria-hidden="true"></span>';
  const WIDTH_LABELS = { 3: '¼', 4: '⅓', 6: '½', 8: '⅔', 12: 'inteiro' };
  const FIRST_YEAR = 2026;
  const RECORTE_KEY = 'spptab-studio-recorte-v1';
  const BASE_KEY = 'spptab-studio-base-v1';
  const DRAFT_KEY = 'spptab-studio-draft-v1';

  const $ = (id) => document.getElementById(id);
  const el = {
    panelName: $('panelName'), uf: $('recUf'), mun: $('recMun'), ano: $('recAno'), monthToggle: $('monthToggle'), monthPop: $('monthPop'),
    recorteNote: $('recorteNote'), compareToggle: $('compareToggle'), comparePop: $('comparePop'), askForm: $('askForm'), askInput: $('askInput'), askButton: $('askButton'), manualButton: $('manualButton'),
    suggestions: $('suggestions'), interp: $('interp'), blocks: $('blocks'), canvasEmpty: $('canvasEmpty'), emptyTemplates: $('emptyTemplates'),
    panelFilters: $('panelFilters'), panelMeta: $('panelMeta'), baseSelect: $('baseSelect'), baseHint: $('baseHint'),
    editorDialog: $('editorDialog'), editorForm: $('editorForm'), editorBody: $('editorBody'), editorError: $('editorError'), editorTitle: $('editorTitle'),
    listDialog: $('listDialog'), listTitle: $('listTitle'), listSubtitle: $('listSubtitle'), listBody: $('listBody'),
    specDialog: $('specDialog'), specDsl: $('specDsl'), specJson: $('specJson'), specTitle: $('specTitle'), specError: $('specError'), toast: $('toast'),
    progress: $('panelProgress'), ppTitle: $('ppTitle'), ppStage: $('ppStage'), ppFill: $('ppFill'),
    home: $('studioHome'), editor: $('studioEditor'), homePanels: $('homePanels'), homeTemplates: $('homeTemplates'), homeTplFilter: $('homeTplFilter'),
    homeSearch: $('homeSearch'), homeCount: $('homeCount'), basePicker: $('basePicker'), bpCat: $('bpCat'), bpName: $('bpName'),
    baseDialog: $('baseDialog'), baseList: $('baseList'), baseSearch: $('baseSearch'),
    setupBar: $('setupBar'), setupAdd: $('setupAdd'), setupPanel: $('setupPanel'), pageTabs: $('pageTabs')
  };

  const state = {
    catalog: null,      // catálogo da base ativa (a do seletor)
    catalogs: {},       // catálogos já lidos, por base
    bases: [],
    base: 'pni-residentes',
    compare: [],        // municípios para comparar (ou 'uf')
    compareIncludeMain: true,  // o município do painel entra na comparação?
    municipalities: [],
    panel: { id: null, nome: 'Novo painel', recorte: null, blocos: [] },
    panelFilters: [],   // [{ campo, valores, rotulo, origem }]
    pending: null,      // interpretação aguardando "Criar bloco"
    refining: null,     // id do bloco que um pedido vai ajustar
    editing: null,      // { blockId | null }
    queue: [], running: 0
  };

  // ---------------------------------------------------------------- utilidades
  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[c]));
  }
  function uid() { return Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => b.toString(16).padStart(2, '0')).join(''); }
  function fmt(value, decimals = 0, unit = '') {
    if (value === null || value === undefined || Number.isNaN(value)) return '—';
    const text = Number(value).toLocaleString('pt-BR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    return unit === 'R$' ? `R$ ${text}` : text + (unit === '%' ? '%' : '');
  }
  function compact(value, unit = '') {
    if (value === null || value === undefined) return '';
    const abs = Math.abs(value); const suffix = unit === '%' ? '%' : ''; const prefix = unit === 'R$' ? 'R$ ' : '';
    if (abs >= 1e6) return prefix + (value / 1e6).toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + ' mi';
    if (abs >= 1e4) return prefix + (value / 1e3).toLocaleString('pt-BR', { maximumFractionDigits: 0 }) + ' mil';
    return prefix + value.toLocaleString('pt-BR', { maximumFractionDigits: unit === '%' ? 1 : 0 }) + suffix;
  }
  function monthRange(list) {
    if (!list?.length) return '';
    const contiguous = list.every((v, i) => i === 0 || v === list[i - 1] + 1);
    if (list.length === 1) return MONTHS[list[0] - 1];
    return contiguous ? `${MONTHS[list[0] - 1]}–${MONTHS[list[list.length - 1] - 1]}` : list.map((v) => MONTHS[v - 1]).join(', ');
  }
  function periodText(recorte) { const m = recorte.meses || []; return m.length ? `${monthRange(m)}/${recorte.ano}` : ''; }
  const compareKey = (r) => JSON.stringify([r?.comparar || [], r?.incluir_principal !== false]);
  function ownCompare(spec) { return compareKey(spec.recorte) !== compareKey(state.panel.recorte); }
  function keepOwnCompare(block, recorte) {
    // Um bloco que pediu a própria comparação mantém a lista e a escolha de incluir o município do painel.
    const own = block.compararProprio ? { comparar: block.especificacao.recorte.comparar, incluir: block.especificacao.recorte.incluir_principal } : null;
    block.especificacao.recorte = { ...recorte };
    if (!own) return;
    delete block.especificacao.recorte.comparar; delete block.especificacao.recorte.incluir_principal;
    if (own.comparar) block.especificacao.recorte.comparar = own.comparar;
    if (own.incluir === false) block.especificacao.recorte.incluir_principal = false;
  }
  function sameRecorte(a, b) { return a && b && a.uf === b.uf && a.municipio === b.municipio && a.ano === b.ano && JSON.stringify(a.meses) === JSON.stringify(b.meses); }
  function dimInfo(dimension, baseId = drawBase) { return state.catalogs[baseId]?.dimensoes.find((d) => d.id === dimension); }
  function colorFor(dimension, code, index = 0, baseId = drawBase) {
    const info = dimInfo(dimension, baseId);
    if (info?.cores?.[code]) return info.cores[code];
    if (info?.sequencial) {
      if (IGNORED_CODES.has(code)) return '#c9d1d7';
      const order = (state.catalogs[baseId]?.valores[dimension] || []).map((v) => v.id).filter((c) => !IGNORED_CODES.has(c));
      const pos = Math.max(0, order.indexOf(code));
      return SEQUENTIAL[Math.round((pos / Math.max(1, order.length - 1)) * (SEQUENTIAL.length - 2)) + 1] || SEQUENTIAL[pos % SEQUENTIAL.length];
    }
    return PALETTE[index % PALETTE.length];
  }
  function hasFixedColors(dimension) { const info = dimInfo(dimension); return Boolean(info && (Object.keys(info.cores || {}).length || info.sequencial)); }
  function baseColor(baseId = drawBase) { return state.catalogs[baseId]?.base.cor || BASE_COLOR; }
  let toastTimer = null;
  function toast(message) {
    el.toast.textContent = message; el.toast.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.toast.hidden = true; }, 3400);
  }
  async function api(action, body = {}) {
    const response = await fetch('api.php', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-SPPtab-CSRF': csrf }, body: JSON.stringify({ action, ...body }) });
    let data = null;
    try { data = await response.json(); } catch (_) { throw new Error('O serviço local não respondeu em JSON.'); }
    if (!data || data.ok === false && !('entendido' in data)) throw new Error(data?.error || 'Falha no serviço local.');
    return data;
  }
  function saveDraft() {
    try { localStorage.setItem(DRAFT_KEY, JSON.stringify({ ...state.panel, blocos: state.panel.blocos.map(stripBlock), filtros: fixedFilters() })); } catch (_) {}
    updatePanelMeta();
    recordHistory();
  }
  function stripBlock(block) {
    if (block.tipo === 'texto') return { id: block.id, tipo: 'texto', titulo: block.titulo, texto: block.texto, largura: block.largura, pagina: block.pagina, ...(validHeight(block.altura) ? { altura: block.altura } : {}) };
    return { id: block.id, especificacao: block.especificacao, titulo: block.titulo, pedido: block.pedido, largura: block.largura, proprio: block.proprio, vista: block.vista, pagina: block.pagina, ...(validHeight(block.altura) ? { altura: block.altura } : {}), ...(block.compararProprio ? { compararProprio: true } : {}), ...(block.drill?.length ? { drill: block.drill } : {}) };
  }
  const isText = (block) => block?.tipo === 'texto';
  function fixedFilters() { return state.panelFilters.filter((f) => f.fixo).map(({ campo, valores, rotulo, rotuloCampo, base }) => ({ campo, valores, rotulo, rotuloCampo, base })); }

  // Desfazer/refazer: fotografias da estrutura do painel (blocos, nome e filtros fixos).
  const history = { past: [], future: [], last: null, restoring: false };
  function snapshot() { return JSON.stringify({ nome: state.panel.nome, paginas: state.panel.paginas, blocos: state.panel.blocos.map(stripBlock), filtros: fixedFilters() }); }
  function updateUndoButtons() {
    const undo = document.getElementById('undoPanel'); const redo = document.getElementById('redoPanel');
    if (undo) undo.disabled = !history.past.length;
    if (redo) redo.disabled = !history.future.length;
  }
  function recordHistory() {
    if (history.restoring) return;
    const snap = snapshot();
    if (snap === history.last) return;
    if (history.last !== null) { history.past.push(history.last); if (history.past.length > 60) history.past.shift(); }
    history.future = []; history.last = snap; updateUndoButtons();
  }
  function restoreSnapshot(snap) {
    history.restoring = true;
    const data = JSON.parse(snap);
    const old = new Map(state.panel.blocos.map((b) => [b.id, b]));
    const filtersChanged = JSON.stringify(data.filtros) !== JSON.stringify(fixedFilters());
    state.panel.nome = data.nome; el.panelName.value = data.nome;
    if (data.paginas) state.panel.paginas = data.paginas;
    state.panel.blocos = data.blocos.map((b) => {
      const previous = old.get(b.id);
      if (isText(b)) return { ...b };
      const same = previous && JSON.stringify(previous.especificacao) === JSON.stringify(b.especificacao);
      return { ...b, resultado: same && !filtersChanged ? previous.resultado : null, erro: null };
    });
    state.panelFilters = [...data.filtros.map((f) => ({ ...f, fixo: true, origem: 'painel' })), ...state.panelFilters.filter((f) => !f.fixo)];
    renderPanelFilters(); renderBlocks(); renderPageTabs();
    state.panel.blocos.filter((b) => !isText(b) && !b.resultado).forEach(enqueue);
    history.last = snap;
    saveDraft();
    history.restoring = false; updateUndoButtons();
  }
  function undo() { if (!history.past.length) return; history.future.push(history.last); restoreSnapshot(history.past.pop()); }
  function redo() { if (!history.future.length) return; history.past.push(history.last); restoreSnapshot(history.future.pop()); }
  function normalizeWidth(value, spec) {
    if (validSpan(value)) return value;
    if (value === 2) return 12;
    return defaultWidth(spec);
  }
  function defaultWidth(spec) {
    const kind = spec.visual?.tipo; const row = spec.linhas?.[0];
    if (kind === 'indicador') return 3;
    if (kind === 'mapa') return 12;
    if (kind === 'rosca') return 4;
    if (kind === 'linha' || spec.colunas?.length) return 8;
    if (kind === 'barras_horizontais') return row === 'vacina' || row === 'dose' ? 6 : 4;
    if (kind === 'tabela') return row === 'vacina' || spec.colunas?.length ? 8 : 4;
    return 6;
  }

  // ---------------------------------------------------------------- recorte
  function readRecorte() {
    const meses = Array.from(el.monthPop.querySelectorAll('input:checked')).map((i) => Number(i.value)).sort((a, b) => a - b);
    const option = el.mun.selectedOptions[0];
    const out = { uf: el.uf.value, municipio: el.mun.value, municipio_nome: option ? option.dataset.name || option.textContent : '', ano: Number(el.ano.value), meses };
    const compare = state.compare === 'uf' ? 'uf' : (state.compare || []).filter((c) => c !== out.municipio);
    if (compare === 'uf' || compare.length) out.comparar = compare;
    if (compare !== 'uf' && compare.length && state.compareIncludeMain === false) out.incluir_principal = false;
    return out;
  }
  function updateCompareToggle() {
    const c = state.compare;
    const mainName = el.mun.selectedOptions[0]?.dataset.name || 'município do painel';
    el.compareToggle.textContent = c === 'uf' ? 'UF inteira' : c?.length ? (state.compareIncludeMain === false ? `só ${c.length} (sem ${mainName})` : `+ ${c.length} município${c.length > 1 ? 's' : ''}`) : 'nenhum';
    el.compareToggle.title = c === 'uf' ? 'Todos os municípios da UF (bases que permitem)' : (c || []).map((code) => state.municipalities.find((m) => m.code === code)?.name || code).join(', ');
    updateSetupSummary();
  }
  function buildComparePop() {
    const chosen = state.compare === 'uf' ? [] : state.compare || [];
    const main = el.mun.value;
    el.comparePop.innerHTML = `<p class="compare-help">Os municípios escolhidos entram nos blocos agrupados por município (ranking, mapa, comparação). Até 10; no SINASC também a UF inteira.</p>
      <label class="opt include-main"><input type="checkbox" value="main" ${state.compareIncludeMain === false ? '' : 'checked'}><span><b>Incluir ${escapeHtml(el.mun.selectedOptions[0]?.dataset.name || 'o município do painel')}</b><small>município do painel · desmarque para comparar só os escolhidos</small></span></label>
      <label class="opt uf-all"><input type="checkbox" value="uf" ${state.compare === 'uf' ? 'checked' : ''}><span><b>UF inteira</b><small>todos os municípios · só nas bases que permitem</small></span></label>
      <input type="search" class="compare-search" placeholder="Buscar município…">
      <div class="compare-list">${state.municipalities.filter((m) => m.code !== main).map((m) => `<label class="opt" data-text="${escapeHtml(m.name.toLowerCase())}"><input type="checkbox" value="${escapeHtml(m.code)}" ${chosen.includes(m.code) ? 'checked' : ''}><span>${escapeHtml(m.name)}</span></label>`).join('')}</div>
      <div class="month-quick"><button type="button" data-cq="clear">Limpar</button><button type="button" data-cq="ok">Aplicar</button></div>`;
  }
  function updateMonthToggle() {
    const r = readRecorte();
    el.monthToggle.textContent = r.meses.length ? monthRange(r.meses) : 'nenhum mês';
    updateSetupSummary();
  }
  function buildMonthPop(selected, published) {
    el.monthPop.innerHTML = `<div class="month-grid">${MONTHS.map((m, i) => {
      const value = i + 1; const pub = !published || published.includes(value);
      return `<label class="${pub ? '' : 'unpublished'}" title="${pub ? '' : 'Ainda não publicado pelo Ministério'}"><input type="checkbox" value="${value}" ${selected.includes(value) ? 'checked' : ''}><span>${m}</span></label>`;
    }).join('')}</div><div class="month-quick"><button type="button" data-q="pub">Publicados</button><button type="button" data-q="s1">1º semestre</button><button type="button" data-q="s2">2º semestre</button><button type="button" data-q="ok">Aplicar</button></div>`;
  }
  async function loadMunicipalities(uf, preferred) {
    el.mun.innerHTML = '<option>Carregando…</option>'; el.mun.disabled = true;
    try {
      const data = await api('municipalities', { uf });
      state.municipalities = data.municipalities || [];
    } catch (error) { state.municipalities = []; toast(error.message); }
    el.mun.innerHTML = state.municipalities.map((m) => `<option value="${escapeHtml(m.code)}" data-name="${escapeHtml(m.name)}">${escapeHtml(m.name)}</option>`).join('');
    el.mun.disabled = false;
    const choice = state.municipalities.find((m) => m.code === preferred) || state.municipalities[0];
    if (choice) el.mun.value = choice.code;
  }
  function activeFirstYear() { return state.bases.find((b) => b.id === state.base)?.primeiro_ano || FIRST_YEAR; }
  function fillYears(preferred) {
    const thisYear = new Date().getFullYear(); const first = activeFirstYear();
    const current = Number(preferred || el.ano.value || thisYear);
    el.ano.innerHTML = Array.from({ length: Math.max(1, thisYear - first + 1) }, (_, i) => first + i).reverse().map((y) => `<option>${y}</option>`).join('');
    el.ano.value = String(current >= first && current <= thisYear ? current : thisYear);
  }
  async function initRecorte() {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(RECORTE_KEY) || 'null'); } catch (_) {}
    if (!saved) {
      let location = null;
      try { location = JSON.parse(localStorage.getItem('spptab-location-v1') || 'null'); } catch (_) {}
      if (location?.uf) saved = { uf: location.uf, municipio: location.municipalityCode || '', ano: FIRST_YEAR, meses: [] };
    }
    const uf = UFS[saved?.uf] ? saved.uf : 'PA';
    el.uf.innerHTML = Object.entries(UFS).sort((a, b) => a[1].localeCompare(b[1], 'pt-BR')).map(([code, name]) => `<option value="${code}">${escapeHtml(name)} · ${code}</option>`).join('');
    el.uf.value = uf;
    fillYears(saved?.ano);
    await loadMunicipalities(uf, saved?.municipio || (uf === 'PA' ? '150140' : ''));
    state.compare = saved?.comparar === 'uf' ? 'uf' : Array.isArray(saved?.comparar) ? saved.comparar : [];
    state.compareIncludeMain = saved?.incluir_principal !== false;
    updateCompareToggle();
    buildMonthPop(saved?.meses?.length ? saved.meses : [], null);
    state.panel.recorte = readRecorte();
  }
  async function fetchCatalog(baseId, recorte) {
    const catalog = await api('studio_catalog', { base: baseId, recorte: { ...recorte, meses: recorte.meses?.length ? recorte.meses : [1] } });
    state.catalogs[baseId] = catalog;
    return catalog;
  }
  // Catálogo de uma base usada por algum bloco (cores e rótulos); pede só uma vez.
  const catalogRequests = {};
  function ensureCatalog(baseId) {
    if (state.catalogs[baseId]) return Promise.resolve(state.catalogs[baseId]);
    const recorte = state.panel.recorte || readRecorte();
    const base = state.bases.find((b) => b.id === baseId);
    const year = Math.max(recorte.ano, base?.primeiro_ano || recorte.ano);
    catalogRequests[baseId] ||= fetchCatalog(baseId, { ...recorte, ano: year }).catch(() => null);
    return catalogRequests[baseId];
  }
  // Minúsculas no meio da frase, preservando siglas (SRAG, UTI, CID-10).
  function lowerLabel(text) {
    return String(text).split(' ').map((w) => ((w.match(/[A-ZÀ-Ý]/g) || []).length >= 2 || w.includes('$') ? w : w.toLowerCase())).join(' ');
  }
  async function refreshCatalog() {
    const recorte = readRecorte();
    el.recorteNote.textContent = 'Lendo o dicionário da base para este recorte…';
    try {
      state.catalog = await fetchCatalog(state.base, recorte);
      const published = state.catalog.meses_publicados;
      const all = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
      const pool = published || all;
      // Sem escolha manual (todos os meses que a base anterior tinha), a nova base vem com todos os seus.
      if (!state.lastPool) { try { state.lastPool = JSON.parse(localStorage.getItem('tabulastudio-meses-base') || 'null'); } catch (_) {} }
      const untouched = Array.isArray(state.lastPool) && recorte.meses.length === state.lastPool.length && recorte.meses.every((m) => state.lastPool.includes(m));
      const selected = recorte.meses.length && !untouched ? recorte.meses.filter((m) => pool.includes(m)) : pool;
      state.lastPool = pool.slice();
      try { localStorage.setItem('tabulastudio-meses-base', JSON.stringify(state.lastPool)); } catch (_) {}
      buildMonthPop(selected.length ? selected : pool, published);
      updateMonthToggle();
      el.recorteNote.textContent = published
        ? `${state.catalog.base.nome_curto} · com dados em ${recorte.ano}: ${monthRange(published) || 'nenhum mês'}. Os blocos seguem este recorte, a menos que o pedido cite outro município ou período.`
        : `${state.catalog.base.nome_curto}: na primeira vez a base é organizada por município (cerca de um minuto, no primeiro cálculo). Depois fica salva neste computador.`;
      el.baseHint.textContent = state.catalog.base.descricao;
      document.documentElement.style.setProperty('--base-color', state.catalog.base.cor || BASE_COLOR);
      renderSuggestions(state.catalog.sugestoes);
      if (!state.refining) el.askInput.placeholder = `Ex.: ${state.catalog.sugestoes?.[0] || 'cobertura da tríplice viral por mês'}`;
      renderTemplates();
    } catch (error) {
      el.recorteNote.textContent = `Não foi possível ler a base: ${error.message}`;
    }
  }
  async function loadBases() {
    try { state.bases = (await api('studio_bases')).bases; } catch (error) { state.bases = [{ id: 'pni-residentes', nome: 'PNI', nome_curto: 'PNI', primeiro_ano: 2026 }]; }
    let saved = null; try { saved = localStorage.getItem(BASE_KEY); } catch (_) {}
    state.base = state.bases.some((b) => b.id === saved) ? saved : state.bases[0].id;
    el.baseSelect.innerHTML = state.bases.map((b) => `<option value="${escapeHtml(b.id)}">${escapeHtml(b.categoria ? `${b.categoria} · ` : '')}${escapeHtml(b.nome)}</option>`).join('');
    el.baseSelect.value = state.base;
    syncBasePicker();
  }
  // A caixa de pergunta só aparece quando a pessoa vai criar ou ajustar um bloco: o resto do tempo o espaço é dos gráficos.
  function setSetup(open) {
    el.setupPanel.hidden = !open;
    el.setupAdd.setAttribute('aria-expanded', String(open));
    el.setupBar.classList.toggle('open', open);
  }
  function updateSetupSummary() {
    const base = state.bases.find((b) => b.id === state.base);
    el.setupBar.style.setProperty('--base-color', base?.cor || BASE_COLOR);
    el.compareToggle.closest('.ctx-seg')?.classList.toggle('is-set', el.compareToggle.textContent.trim() !== 'nenhum');
  }
  function syncBasePicker() {
    const base = state.bases.find((b) => b.id === state.base); if (!base) return;
    el.bpCat.textContent = base.categoria || 'Base';
    el.bpName.textContent = base.nome;
    el.basePicker.style.setProperty('--base-color', base.cor || BASE_COLOR);
    el.basePicker.title = `${base.nome} · clique para trocar de base`;
    updateSetupSummary();
  }
  const fold = (text) => String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  // Cartão da base: nome curto, uma frase só quando acrescenta algo e até onde vão os dados.
  function baseSubtitle(b) {
    const phrase = String(b.nome || '').split(' · ').slice(1).join(' · ') || String(b.nome || '');
    return phrase && !fold(b.nome_curto || '').includes(fold(phrase)) ? phrase : '';
  }
  function baseYears(b) {
    const now = new Date().getFullYear();
    if (!b.primeiro_ano) return '';
    return Number(b.primeiro_ano) >= now ? `dados de ${now}` : `dados de ${b.primeiro_ano} a ${now}`;
  }
  function renderBaseList() {
    const query = fold(el.baseSearch.value.trim());
    const groups = new Map();
    for (const base of state.bases) {
      if (query && !fold(`${base.nome} ${base.nome_curto} ${base.categoria} ${base.descricao}`).includes(query)) continue;
      const key = base.categoria || 'Outras';
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(base);
    }
    el.baseList.innerHTML = groups.size ? [...groups].map(([category, items]) => `<section class="bl-group"><h3>${escapeHtml(category)} <span>${items.length}</span></h3><div class="bl-grid">${items.map((b) => `
      <button type="button" class="base-card${b.id === state.base ? ' is-current' : ''}" data-pick-base="${escapeHtml(b.id)}" title="${escapeHtml(b.descricao || b.nome)}" style="--c:${escapeHtml(b.cor || BASE_COLOR)}" aria-pressed="${b.id === state.base}">
        <span class="bc-top"><span class="bc-dot" aria-hidden="true"></span><strong>${escapeHtml(b.nome_curto || b.nome)}</strong>${b.id === state.base ? '<span class="bc-current">em uso</span>' : ''}</span>
        ${baseSubtitle(b) ? `<span class="bc-name">${escapeHtml(baseSubtitle(b))}</span>` : ''}
        <span class="bc-foot">${escapeHtml(baseYears(b))}</span>
      </button>`).join('')}</div></section>`).join('') : '<p class="muted bl-empty">Nenhuma base com esse termo.</p>';
  }
  function openBaseDialog() {
    el.baseSearch.value = ''; renderBaseList();
    el.baseDialog.showModal();
    el.baseDialog.querySelector('.is-current')?.scrollIntoView({ block: 'nearest' });
    el.baseSearch.focus();
  }
  async function pickBase(baseId) {
    if (el.baseDialog.open) el.baseDialog.close();
    if (baseId === state.base) return;
    el.baseSelect.value = baseId;
    await changeBase(baseId);
  }
  async function changeBase(baseId) {
    state.base = baseId;
    syncBasePicker();
    try { localStorage.setItem(BASE_KEY, baseId); } catch (_) {}
    if (state.refining) setRefining(null);
    closeInterpretation();
    fillYears(el.ano.value);
    await refreshCatalog();
    state.panel.recorte = readRecorte();
    // Os meses podem ter mudado com a base nova: guarda o recorte já com eles.
    try { localStorage.setItem(RECORTE_KEY, JSON.stringify(state.panel.recorte)); } catch (_) {}
  }
  function applyRecorteChange() {
    const recorte = readRecorte();
    if (!recorte.meses.length) { toast('Escolha pelo menos um mês.'); return; }
    state.panel.recorte = recorte;
    try { localStorage.setItem(RECORTE_KEY, JSON.stringify(recorte)); } catch (_) {}
    for (const block of state.panel.blocos) {
      if (isText(block) || block.proprio) continue;
      keepOwnCompare(block, recorte);
      enqueue(block);
    }
    saveDraft();
  }

  // ---------------------------------------------------------------- assistente
  function renderSuggestions(items) {
    el.suggestions.innerHTML = (items || []).map((text) => `<button type="button" class="chip" data-suggest="${escapeHtml(text)}">${escapeHtml(text)}</button>`).join('');
  }
  async function interpret(text) {
    const recorte = state.panel.recorte || readRecorte();
    const refiningBlock = state.refining ? state.panel.blocos.find((b) => b.id === state.refining) : null;
    el.askButton.disabled = true; el.askButton.textContent = 'Interpretando…';
    try {
      const baseId = refiningBlock?.especificacao.base || state.base;
      const data = await api('studio_interpret', { base: baseId, texto: text, recorte, especificacao: refiningBlock?.especificacao || null, ajustar: Boolean(refiningBlock) });
      state.pending = data.ok ? { ...data, pedido: text, refining: refiningBlock?.id || null } : null;
      renderInterpretation(data, refiningBlock);
    } catch (error) {
      renderInterpretation({ ok: false, error: error.message, reconhecido: [], nao_entendido: [] }, refiningBlock);
    } finally {
      el.askButton.disabled = false; el.askButton.textContent = state.refining ? 'Ajustar' : 'Interpretar';
    }
  }
  function renderInterpretation(data, refiningBlock) {
    el.interp.hidden = false;
    const chips = (data.reconhecido || []).map((item) => `<span class="rec-chip t-${escapeHtml(item.tipo)}"><q>${escapeHtml(item.trecho)}</q><b>${escapeHtml(item.texto)}</b></span>`).join('');
    const leftovers = (data.nao_entendido || []).length ? `<p class="leftover">Não usei: ${data.nao_entendido.map((w) => `<s>${escapeHtml(w)}</s>`).join(' ')}</p>` : '';
    if (!data.ok) {
      el.interp.className = 'interp is-error';
      el.interp.innerHTML = `<div class="interp-main"><div class="interp-head"><strong>Não consegui montar este bloco</strong><button type="button" class="x" data-act="close-interp" aria-label="Fechar">×</button></div>
        <p class="interp-error">${escapeHtml(data.error || 'Pedido não reconhecido.')}</p>
        ${chips ? `<div class="rec-list">${chips}</div>` : ''}${leftovers}
        <p class="hint">O modo básico entende frases com termos da base: vacinas (tríplice viral, penta, influenza…), doses, idades (idosos, menores de 1 ano, 9 a 14 anos), sexo, meses e municípios. Experimente:</p>
        <div class="suggestions">${(data.sugestoes || state.catalog?.sugestoes || []).map((t) => `<button type="button" class="chip" data-suggest="${escapeHtml(t)}">${escapeHtml(t)}</button>`).join('')}</div>
        <div class="interp-actions"><button type="button" class="s-btn ghost" data-act="manual">Montar com cliques</button></div></div>`;
      return;
    }
    el.interp.className = 'interp';
    const card = (data.cartao || []).map((line) => `<div class="card-line"><span>${escapeHtml(line.rotulo)}</span><b>${escapeHtml(line.valor)}</b></div>`).join('');
    const assumptions = (data.suposicoes || []).map((s) => `<li>${escapeHtml(s)}</li>`).join('');
    el.interp.innerHTML = `<div class="interp-main">
      <div class="interp-head"><strong>${refiningBlock ? 'Ajuste entendido' : 'Entendi assim'}</strong><span class="interp-title">${escapeHtml(data.titulo || '')}</span><button type="button" class="x" data-act="close-interp" aria-label="Fechar">×</button></div>
      <div class="rec-list" aria-label="Termos reconhecidos">${chips}</div>${leftovers}
      <div class="interp-grid"><div class="card-lines">${card}</div>
        <div class="interp-side">${assumptions ? `<div class="assume"><strong>Suposições que fiz</strong><ul>${assumptions}</ul></div>` : ''}
          <details class="dsl-box"><summary>Ver na linguagem simplificada</summary><pre>${escapeHtml(data.dsl || '')}</pre></details></div></div>
      <div class="interp-actions"><button type="button" class="s-btn primary" data-act="create">${refiningBlock ? 'Aplicar ao bloco' : 'Criar bloco'}</button><button type="button" class="s-btn ghost" data-act="adjust">Ajustar nos menus</button><button type="button" class="s-btn ghost" data-act="close-interp">Descartar</button></div>
    </div>`;
  }
  function closeInterpretation() { el.interp.hidden = true; el.interp.innerHTML = ''; state.pending = null; }
  function setRefining(blockId) {
    state.refining = blockId;
    const block = state.panel.blocos.find((b) => b.id === blockId);
    if (block) setSetup(true);
    el.askForm.classList.toggle('refining', Boolean(block));
    el.askButton.textContent = block ? 'Ajustar' : 'Interpretar';
    el.askInput.placeholder = block ? 'Ex.: agora só mulheres · troca para faixa etária · em barras' : `Ex.: ${state.catalog?.sugestoes?.[0] || 'cobertura da tríplice viral por mês'}`;
    document.querySelectorAll('.block.is-refining').forEach((n) => n.classList.remove('is-refining'));
    let banner = el.askForm.querySelector('.refine-banner');
    if (block) {
      document.getElementById(`b-${block.id}`)?.classList.add('is-refining');
      if (!banner) { banner = document.createElement('div'); banner.className = 'refine-banner'; el.askForm.prepend(banner); }
      banner.innerHTML = `Ajustando: <b>${escapeHtml(block.titulo)}</b> <button type="button" data-act="stop-refine" aria-label="Parar de ajustar">×</button>`;
      el.askInput.focus();
    } else if (banner) banner.remove();
  }
  function acceptPending() {
    const pending = state.pending; if (!pending) return;
    const proprio = !sameRecorte(pending.especificacao.recorte, state.panel.recorte);
    if (pending.refining) {
      const block = state.panel.blocos.find((b) => b.id === pending.refining);
      if (block) { Object.assign(block, { especificacao: pending.especificacao, titulo: pending.titulo, pedido: `${block.pedido ? block.pedido + ' → ' : ''}${pending.pedido}`, proprio, compararProprio: ownCompare(pending.especificacao), resultado: null }); enqueue(block); }
      setRefining(null);
    } else {
      const block = { id: uid(), especificacao: pending.especificacao, titulo: pending.titulo, pedido: pending.pedido, largura: defaultWidth(pending.especificacao), proprio, compararProprio: ownCompare(pending.especificacao), vista: 'grafico' };
      state.panel.blocos.push(block); renderBlocks(); enqueue(block);
      requestAnimationFrame(() => {
        const node = document.getElementById(`b-${block.id}`); if (!node) return;
        node.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        node.classList.add('is-new'); setTimeout(() => node.classList.remove('is-new'), 1800);
      });
    }
    el.askInput.value = '';
    closeInterpretation(); saveDraft();
    setSetup(false);  // bloco criado: a caixa fecha e o painel volta a ter o espaço
  }

  // ---------------------------------------------------------------- filtros do painel (filtro cruzado)
  function panelFiltersFor(block) { return state.panelFilters.filter((f) => f.origem !== block.id).map(({ campo, valores, rotulo }) => ({ campo, valores, rotulo })); }
  function renderPanelFilters() {
    const chips = state.panelFilters.map((f, i) => {
      const fieldLabel = f.rotuloCampo || dimInfo(f.campo, f.base || state.base)?.rotulo || f.campo;
      return `<span class="pf-chip ${f.fixo ? 'fixed' : ''}" title="${f.fixo ? 'Filtro fixo: fica salvo com o painel' : 'Filtro por clique: Esc limpa'}"><i style="background:${colorFor(f.campo, f.valores[0], 0, f.base || state.base)}"></i>${f.fixo ? '<em>fixo</em>' : ''}${escapeHtml(fieldLabel)}: <b>${escapeHtml(f.rotulo)}</b><button type="button" data-pf-remove="${i}" aria-label="Remover filtro">×</button></span>`;
    }).join('');
    el.panelFilters.classList.toggle('active', state.panelFilters.length > 0);
    el.panelFilters.innerHTML = `${state.panelFilters.length ? '<strong>Filtros do painel</strong>' : ''}${chips}
      <button type="button" class="pf-add" data-pf-add="1">+ Filtro fixo</button>
      ${state.panelFilters.some((f) => !f.fixo) ? '<button type="button" class="pf-clear" data-pf-clear="1">Limpar cliques</button>' : ''}
      ${state.panelFilters.length ? '' : '<span class="pf-hint">Dica: clique numa barra, fatia, ponto ou item da legenda para filtrar os outros blocos.</span>'}`;
  }
  function refreshAfterFilters(sourceId = null) {
    for (const other of state.panel.blocos) {
      if (isText(other)) continue;
      const node = document.getElementById(`b-${other.id}`);
      if (other.id === sourceId) { if (node && other.resultado) drawBlock(node, other); }
      else enqueue(other);
    }
  }
  // Segmentador: escolhe um campo da base ativa e as categorias; vale para todos os blocos.
  let slicerEl = null;
  function closeSlicer() { slicerEl?.remove(); slicerEl = null; }
  function openSlicer(button) {
    closeSlicer();
    const catalog = state.catalog; if (!catalog) return;
    const dims = catalog.dimensoes.filter((d) => d.tipo !== 'intervalo' && (catalog.valores[d.id] || []).length);
    slicerEl = document.createElement('div');
    slicerEl.className = 'block-menu slicer';
    slicerEl.innerHTML = `<div class="menu-label">Filtro fixo · ${escapeHtml(catalog.base.nome_curto)}</div>
      <select class="slicer-dim">${dims.map((d) => `<option value="${d.id}">${escapeHtml(d.rotulo)}</option>`).join('')}</select>
      <input type="search" class="slicer-search" placeholder="Buscar…">
      <div class="slicer-values"></div>
      <div class="slicer-actions"><button type="button" class="s-btn ghost" data-slicer="cancel">Cancelar</button><button type="button" class="s-btn primary" data-slicer="apply">Aplicar</button></div>`;
    document.body.append(slicerEl);
    const fill = () => {
      const dim = slicerEl.querySelector('.slicer-dim').value;
      const current = state.panelFilters.find((f) => f.fixo && f.campo === dim)?.valores || [];
      slicerEl.querySelector('.slicer-values').innerHTML = (catalog.valores[dim] || []).map((v) => `<label class="opt" data-text="${escapeHtml((v.rotulo + ' ' + (v.detalhe || '')).toLowerCase())}"><input type="checkbox" value="${escapeHtml(v.id)}" ${current.includes(v.id) ? 'checked' : ''}><span>${escapeHtml(v.rotulo)}</span></label>`).join('');
    };
    slicerEl.querySelector('.slicer-dim').addEventListener('change', fill);
    slicerEl.querySelector('.slicer-search').addEventListener('input', (event) => {
      const q = event.target.value.trim().toLowerCase();
      slicerEl.querySelectorAll('.slicer-values .opt').forEach((opt) => { opt.hidden = q && !opt.dataset.text.includes(q); });
    });
    fill();
    const rect = button.getBoundingClientRect();
    slicerEl.style.left = `${Math.max(12, Math.min(window.innerWidth - 300, rect.left))}px`;
    slicerEl.style.top = `${rect.bottom + window.scrollY + 6}px`;
  }
  function applySlicer() {
    const dim = slicerEl.querySelector('.slicer-dim').value;
    const values = [...slicerEl.querySelectorAll('.slicer-values input:checked')].map((i) => i.value);
    const labels = (state.catalog.valores[dim] || []).filter((v) => values.includes(v.id)).map((v) => v.rotulo);
    state.panelFilters = state.panelFilters.filter((f) => f.campo !== dim);
    if (values.length) state.panelFilters.unshift({ campo: dim, valores: values, rotulo: labels.length > 3 ? `${labels.slice(0, 3).join(', ')} e mais ${labels.length - 3}` : labels.join(', '), rotuloCampo: dimInfo(dim, state.base)?.rotulo, origem: 'painel', base: state.base, fixo: true });
    closeSlicer(); renderPanelFilters(); refreshAfterFilters(); saveDraft();
  }
  function toggleCategoryFilter(block, dimension, code, label) {
    if (!dimension || code === '' || code === undefined) return;
    const dimLabel = dimInfo(dimension, block.especificacao.base)?.rotulo || dimension;
    const existing = state.panelFilters.findIndex((f) => f.campo === dimension);
    if (existing >= 0 && state.panelFilters[existing].valores[0] === code) state.panelFilters.splice(existing, 1);
    else {
      if (existing >= 0) state.panelFilters.splice(existing, 1);
      state.panelFilters.push({ campo: dimension, valores: [code], rotulo: label, rotuloCampo: dimLabel, origem: block.id, base: block.especificacao.base });
    }
    renderPanelFilters();
    refreshAfterFilters(block.id);
  }

  // ---------------------------------------------------------------- blocos
  function updatePanelMeta() {
    const n = state.panel.blocos.length; const pages = state.panel.paginas?.length || 1;
    el.panelMeta.textContent = n ? `${n} bloco${n > 1 ? 's' : ''}${pages > 1 ? ` em ${pages} páginas` : ''} · ${state.panel.id ? 'salvo na biblioteca' : 'rascunho não salvo'}` : '';
  }
  // ---------------------------------------------------------------- páginas (telas) do painel
  function ensurePages() {
    if (!Array.isArray(state.panel.paginas) || !state.panel.paginas.length) state.panel.paginas = [{ id: 'p1', nome: 'Página 1' }];
    const ids = new Set(state.panel.paginas.map((p) => p.id));
    if (!ids.has(state.page)) state.page = state.panel.paginas[0].id;
    for (const block of state.panel.blocos) {
      if (!block.pagina) block.pagina = state.page;            // bloco novo: vai para a página aberta
      else if (!ids.has(block.pagina)) block.pagina = state.panel.paginas[0].id;
    }
  }
  const onPage = (block) => block.pagina === state.page;
  function renderPageTabs() {
    ensurePages();
    const pages = state.panel.paginas;
    el.pageTabs.innerHTML = `<div class="pt-list" role="tablist">${pages.map((p) => {
      const n = state.panel.blocos.filter((b) => b.pagina === p.id).length; const on = p.id === state.page;
      return `<div class="pt-tab${on ? ' on' : ''}" data-page-tab="${escapeHtml(p.id)}"><button type="button" role="tab" aria-selected="${on}" class="pt-name" data-page="${escapeHtml(p.id)}" title="${on ? 'Clique duas vezes para renomear' : `Abrir ${escapeHtml(p.nome)}`}">${escapeHtml(p.nome)}<span class="pt-count">${n}</span></button>${on ? `<button type="button" class="pt-more" data-page-menu="${escapeHtml(p.id)}" aria-label="Opções da página" title="Renomear, duplicar, mover ou excluir">⋯</button>` : ''}</div>`;
    }).join('')}<button type="button" class="pt-add" data-page-add title="Nova página" ${pages.length >= 12 ? 'disabled' : ''}>+ Página</button></div>`;
  }
  function switchPage(id) {
    if (id === state.page) return;
    closeMenu(); closePanelMenu();
    state.page = id; renderPageTabs();
    el.blocks.innerHTML = ''; renderBlocks();
    state.panel.blocos.filter((b) => onPage(b) && !isText(b) && !b.resultado && !b.erro && !state.queue.includes(b)).forEach(enqueue);
    updateProgress();
  }
  function addPage() {
    if (state.panel.paginas.length >= 12) { toast('Use até 12 páginas por painel.'); return; }
    const used = new Set(state.panel.paginas.map((p) => p.nome)); let n = state.panel.paginas.length + 1;
    while (used.has(`Página ${n}`)) n += 1;
    const page = { id: uid(), nome: `Página ${n}` };
    state.panel.paginas.push(page); switchPage(page.id); saveDraft();
    setTimeout(() => renamePage(page.id), 30);
  }
  function renamePage(id) {
    const page = state.panel.paginas.find((p) => p.id === id); const button = el.pageTabs.querySelector(`[data-page="${CSS.escape(id)}"]`);
    if (!page || !button) return;
    const input = document.createElement('input'); input.className = 'pt-input'; input.value = page.nome; input.maxLength = 40; input.setAttribute('aria-label', 'Nome da página');
    button.replaceWith(input); input.focus(); input.select();
    let done = false;
    const finish = (save) => { if (done) return; done = true; if (save) { page.nome = input.value.trim() || page.nome; saveDraft(); } renderPageTabs(); };
    input.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); finish(true); } if (event.key === 'Escape') { event.stopPropagation(); finish(false); } });
    input.addEventListener('blur', () => finish(true));
  }
  function duplicatePage(id) {
    const page = state.panel.paginas.find((p) => p.id === id); if (!page) return;
    if (state.panel.paginas.length >= 12) { toast('Use até 12 páginas por painel.'); return; }
    const copy = { id: uid(), nome: `${page.nome} (cópia)`.slice(0, 40) };
    state.panel.paginas.splice(state.panel.paginas.indexOf(page) + 1, 0, copy);
    for (const block of state.panel.blocos.filter((b) => b.pagina === id)) {
      state.panel.blocos.push(isText(block) ? { ...stripBlock(block), id: uid(), pagina: copy.id } : { ...stripBlock(block), id: uid(), pagina: copy.id, especificacao: JSON.parse(JSON.stringify(block.especificacao)), resultado: block.resultado });
    }
    switchPage(copy.id); saveDraft(); toast(`Página “${page.nome}” duplicada.`);
  }
  function movePage(id, step) {
    const list = state.panel.paginas; const i = list.findIndex((p) => p.id === id); const j = i + step;
    if (i < 0 || j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]]; renderPageTabs(); saveDraft();
  }
  function deletePage(id) {
    const list = state.panel.paginas; const page = list.find((p) => p.id === id); if (!page) return;
    if (list.length === 1) { toast('O painel precisa de pelo menos uma página.'); return; }
    const n = state.panel.blocos.filter((b) => b.pagina === id).length;
    if (n && !confirm(`Excluir a página “${page.nome}” e ${n === 1 ? 'o bloco dela' : `os ${n} blocos dela`}?`)) return;
    const i = list.indexOf(page);
    state.panel.blocos = state.panel.blocos.filter((b) => b.pagina !== id);
    list.splice(i, 1);
    state.page = null; switchPage(list[Math.max(0, i - 1)].id); saveDraft();
  }
  function openPageMenu(button, id) {
    closePanelMenu();
    const list = state.panel.paginas; const i = list.findIndex((p) => p.id === id);
    panelMenuEl = document.createElement('div'); panelMenuEl.className = 'block-menu';
    panelMenuEl.innerHTML = `<button type="button" data-page-act="rename" data-id="${escapeHtml(id)}">Renomear</button><button type="button" data-page-act="duplicate" data-id="${escapeHtml(id)}">Duplicar página</button><div class="menu-sep"></div><button type="button" data-page-act="left" data-id="${escapeHtml(id)}" ${i === 0 ? 'disabled' : ''}>Mover para a esquerda</button><button type="button" data-page-act="right" data-id="${escapeHtml(id)}" ${i === list.length - 1 ? 'disabled' : ''}>Mover para a direita</button><div class="menu-sep"></div><button type="button" class="danger" data-page-act="delete" data-id="${escapeHtml(id)}" ${list.length === 1 ? 'disabled' : ''}>Excluir página</button>`;
    document.body.append(panelMenuEl);
    const rect = button.getBoundingClientRect();
    panelMenuEl.style.left = `${Math.max(12, Math.min(window.innerWidth - 240, rect.left))}px`;
    panelMenuEl.style.top = `${rect.bottom + window.scrollY + 4}px`;
  }
  function renderBlocks() {
    ensurePages();
    const visible = state.panel.blocos.filter(onPage);
    el.canvasEmpty.hidden = visible.length > 0;
    el.canvasEmpty.classList.toggle('page-empty', state.panel.blocos.length > 0);
    const emptyTitle = document.getElementById('emptyTitle');
    if (emptyTitle) emptyTitle.textContent = state.panel.blocos.length ? `“${state.panel.paginas.find((p) => p.id === state.page)?.nome || 'Página'}” ainda está vazia` : 'Painel vazio';
    const existing = new Map(Array.from(el.blocks.children).map((node) => [node.dataset.id, node]));
    const order = [];
    for (const block of visible) {
      block.largura = isText(block) ? (validSpan(block.largura) ? block.largura : 12) : normalizeWidth(block.largura, block.especificacao);
      block.altura = validHeight(block.altura);
      let node = existing.get(block.id);
      if (!node) {
        node = document.createElement('article');
        node.className = 'block'; node.id = `b-${block.id}`; node.dataset.id = block.id;
      }
      existing.delete(block.id);
      node.style.setProperty('--span', block.largura);
      node.dataset.span = block.largura;
      if (block.altura) { node.style.setProperty('--bh', `${block.altura}px`); node.dataset.h = '1'; } else { node.style.removeProperty('--bh'); delete node.dataset.h; }
      node.classList.toggle('kpi', !isText(block) && block.especificacao.visual.tipo === 'indicador' && block.vista !== 'tabela');
      node.classList.toggle('text-block', isText(block));
      drawBlock(node, block);
      order.push(node);
    }
    existing.forEach((node) => node.remove());
    order.forEach((node) => el.blocks.append(node));
    updatePanelMeta(); updateProgress(); renderPageTabs();
  }
  // Onde o bloco olha: município do painel, comparação ou município filtrado.
  function placeLabel(spec) {
    const recorte = spec.recorte; const name = (code) => state.municipalities.find((m) => m.code === code)?.name || code;
    const filtered = spec.filtros.find((f) => f.campo === 'municipio');
    if (filtered) return filtered.rotulo || filtered.valores.map(name).join(', ');
    const main = recorte.municipio_nome || name(recorte.municipio);
    if (![...spec.linhas, ...spec.colunas].includes('municipio') || !recorte.comparar) return main;
    if (recorte.comparar === 'uf') return `${main} + UF inteira`;
    const list = recorte.comparar.map(name);
    const shown = list.length > 3 ? `${list.slice(0, 3).join(', ')} e mais ${list.length - 3}` : list.join(', ');
    return recorte.incluir_principal === false ? `${shown} (sem ${main})` : `${main} + ${shown}`;
  }
  function baseTag(baseId) {
    const used = new Set(state.panel.blocos.filter((b) => !isText(b)).map((b) => b.especificacao.base));
    if (used.size < 2) return '';
    const base = state.bases.find((b) => b.id === baseId);
    return base ? `<em class="base-tag" style="--c:${escapeHtml(base.cor || BASE_COLOR)}">${escapeHtml(base.nome_curto)}</em>` : '';
  }
  // Texto simples: "# título", "- item", **negrito**; tudo escapado antes.
  function textHtml(raw) {
    const lines = String(raw || '').split(/\r?\n/); let html = ''; let list = false;
    const inline = (t) => escapeHtml(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
    for (const line of lines) {
      const t = line.trim();
      if (t.startsWith('- ')) { if (!list) { html += '<ul>'; list = true; } html += `<li>${inline(t.slice(2))}</li>`; continue; }
      if (list) { html += '</ul>'; list = false; }
      if (!t) continue;
      html += t.startsWith('# ') ? `<h4>${inline(t.slice(2))}</h4>` : `<p>${inline(t)}</p>`;
    }
    return html + (list ? '</ul>' : '');
  }
  function drawText(node, block) {
    const editing = block.editando;
    node.innerHTML = `<header class="block-head">
        <button type="button" class="grip" draggable="true" title="Arrastar para reorganizar" aria-label="Arrastar bloco">⠿</button>
        <div class="block-title">${editing ? '' : `<h3 class="section-title">${escapeHtml(block.titulo || '')}</h3>`}</div>
        <button type="button" class="more" data-act="menu" title="Opções do bloco" aria-haspopup="menu">⋯</button></header>
      <div class="text-body">${editing
        ? `<input class="text-title" type="text" maxlength="140" value="${escapeHtml(block.titulo || '')}" placeholder="Título da seção (opcional)">
           <textarea class="text-input" rows="5" maxlength="4000" placeholder="Escreva uma observação ou o contexto do painel. Use # para subtítulo, - para lista e **negrito**.">${escapeHtml(block.texto || '')}</textarea>
           <div class="text-actions"><button type="button" class="s-btn ghost" data-act="text-cancel">Cancelar</button><button type="button" class="s-btn primary" data-act="text-save">Salvar texto</button></div>`
        : (textHtml(block.texto) || '<p class="muted">Bloco de texto vazio. Use ⋯ → Editar texto.</p>')}</div>`;
    node.insertAdjacentHTML('beforeend', RESIZE_HANDLE);
    if (editing) node.querySelector('.text-input').focus();
  }
  // Esqueleto no formato do visual pedido: o usuário já vê onde o resultado vai aparecer.
  function skeletonHtml(kind) {
    const sh = (style = '') => `<i class="sk-shape" style="${style}"></i>`;
    let shape;
    if (kind === 'indicador') shape = `<div class="sk-kpi">${sh()}${sh()}</div>`;
    else if (kind === 'barras_horizontais') shape = `<div class="sk-hbars">${[78, 64, 52, 40, 28].map((w) => `<div>${sh()}${sh(`width:${w}%`)}</div>`).join('')}</div>`;
    else if (kind === 'rosca') shape = `<div class="sk-donut">${sh()}<div>${sh('width:80%')}${sh('width:64%')}${sh('width:72%')}${sh('width:50%')}</div></div>`;
    else if (kind === 'tabela') shape = `<div class="sk-table">${[100, 92, 96, 88, 94, 80].map((w) => sh(`width:${w}%`)).join('')}</div>`;
    else if (kind === 'linha' || kind === 'area' || kind === 'mapa') shape = `<div class="sk-line sk-shape"></div>`;
    else shape = `<div class="sk-bars">${[46, 72, 58, 88, 64, 78, 52, 68].map((h) => sh(`height:${h}%`)).join('')}</div>`;
    return `<div class="sk">${shape}<div class="sk-status queued"><b></b><span>Na fila: os blocos são calculados três por vez.</span></div></div>`;
  }
  // "Organizando VIOL 2025 · 100.000 de 737.540 fichas" -> 14%
  function stagePercent(text) {
    const m = String(text).match(/([\d.]+)\s+de\s+([\d.]+)/);
    if (!m) return null;
    const done = Number(m[1].replace(/\./g, '')); const total = Number(m[2].replace(/\./g, ''));
    return total > 0 && done <= total ? Math.round((100 * done) / total) : null;
  }
  function showStage(block, text) {
    block.etapa = text;
    const box = document.querySelector(`#b-${block.id} .sk-status`); if (!box) return;
    box.classList.remove('queued');
    const pct = stagePercent(text);
    box.querySelector('span').textContent = `${text}${pct === null ? '…' : ''}`;
    let bar = box.parentElement.querySelector('.sk-progress');
    if (pct !== null) {
      if (!bar) { bar = document.createElement('div'); bar.className = 'sk-progress'; bar.innerHTML = '<span></span>'; box.after(bar); }
      bar.firstElementChild.style.width = `${pct}%`;
    }
    updateProgress();
  }
  // Barra do painel: quantos blocos faltam e a etapa mais demorada no momento.
  function updateProgress() {
    if (!el.progress) return;
    const blocks = state.panel.blocos.filter((b) => !isText(b) && onPage(b));
    const pending = blocks.filter((b) => !b.resultado && !b.erro);
    if (!pending.length) { el.progress.hidden = true; return; }
    const done = blocks.length - pending.length;
    const running = pending.filter((b) => b.etapa);
    const stage = running.map((b) => b.etapa).find((t) => stagePercent(t) !== null) || running[0]?.etapa || 'Preparando o cálculo';
    const pct = stagePercent(stage);
    el.progress.hidden = false;
    el.ppTitle.textContent = `Calculando ${pending.length === 1 ? '1 bloco' : `${pending.length} blocos`}${done ? ` · ${done} de ${blocks.length} prontos` : ''}`;
    el.ppStage.textContent = pct === null ? `${stage}…` : `${stage} (${pct}%)`;
    const track = el.ppFill.parentElement;
    track.classList.toggle('indet', pct === null);
    el.ppFill.style.width = pct === null ? '' : `${pct}%`;
  }
  function accentOf(baseId) {
    return state.bases.find((b) => b.id === baseId)?.cor || state.catalogs[baseId]?.base?.cor || BASE_COLOR;
  }
  function drawBlock(node, block) {
    if (isText(block)) { drawText(node, block); return; }
    node.style.setProperty('--accent', accentOf(block.especificacao.base));
    const spec = block.especificacao;
    const recorte = spec.recorte;
    const status = block.erro ? 'error' : block.resultado ? 'ok' : 'loading';
    const panelInfo = block.resultado?.filtros_painel;
    const filterBadge = panelInfo?.aplicados?.length ? `<em class="pf-badge" title="Filtrado pelo painel">filtrado: ${escapeHtml(panelInfo.aplicados.map((f) => f.rotulo).join(', '))}</em>`
      : panelInfo?.ignorados?.length ? `<em class="pf-badge off" title="${escapeHtml(panelInfo.ignorados.map((f) => f.motivo).join(' '))}">filtro do painel não se aplica</em>` : '';
    node.innerHTML = `<header class="block-head">
        <button type="button" class="grip" draggable="true" title="Arrastar para reorganizar" aria-label="Arrastar bloco">⠿</button>
        <div class="block-title"><h3 title="${escapeHtml(block.pedido || block.titulo || '')}">${block.titulo ? escapeHtml(block.titulo) : '<i class="sk-shape sk-title" aria-label="Calculando"></i>'}</h3>
          <small>${block.drill?.length ? `<button type="button" class="drill-up" data-act="drill-up" title="Voltar ao nível anterior">◂ voltar</button><em class="drill-tag">detalhe: ${escapeHtml(block.drill.map((d) => d.rotulo).join(' › '))}</em>` : ''}${baseTag(spec.base)}${escapeHtml(placeLabel(spec))} · ${escapeHtml(periodText(recorte))}${block.proprio ? ' <em class="own">recorte próprio</em>' : ''}${filterBadge}</small></div>
        <button type="button" class="more" data-act="menu" title="Opções do bloco" aria-haspopup="menu">⋯</button></header>
      <div class="block-body" data-status="${status}"></div>
      ${block.resultado?.notas?.length ? `<details class="block-notes"><summary>Notas e fonte (${block.resultado.notas.length})</summary><ul>${block.resultado.notas.map((n) => `<li>${escapeHtml(n)}</li>`).join('')}</ul></details>` : ''}`;
    node.insertAdjacentHTML('beforeend', RESIZE_HANDLE);
    const body = node.querySelector('.block-body');
    if (status === 'loading') {
      body.innerHTML = skeletonHtml(block.vista === 'tabela' ? 'tabela' : spec.visual.tipo);
      if (block.etapa) showStage(block, block.etapa);
    }
    else if (status === 'error') body.innerHTML = `<div class="block-error"><strong>Não foi possível calcular</strong><p>${escapeHtml(block.erro)}</p><button type="button" class="s-btn ghost" data-act="retry">Tentar de novo</button></div>`;
    else renderResult(body, block);
  }
  function enqueue(block) {
    if (isText(block)) return;
    block.resultado = null; block.erro = null; block.etapa = null;
    if (block.pagina && !onPage(block)) { state.queue = state.queue.filter((b) => b.id !== block.id); return; }  // calcula ao abrir a página
    const node = document.getElementById(`b-${block.id}`); if (node) drawBlock(node, block);
    state.queue = state.queue.filter((b) => b.id !== block.id); state.queue.push(block);
    pump(); updateProgress();
  }
  // O cálculo roda num processo em segundo plano; aqui só se acompanha o andamento,
  // para não prender o servidor local, que atende um pedido por vez.
  async function runSpec(spec, onStage, panelFilters = []) {
    let data = await api('studio_run_start', { especificacao: spec, filtros_painel: panelFilters });
    const jobId = data.job_id;
    while (data.status === 'running') {
      if (onStage && data.stage) onStage(data.stage);
      await new Promise((resolve) => setTimeout(resolve, 1000));
      data = await api('studio_run_status', { job_id: jobId });
    }
    if (data.status === 'error') throw new Error(data.error);
    return data.result;
  }
  function pump() {
    while (state.running < 3 && state.queue.length) {
      const block = state.queue.shift(); state.running += 1;
      const filters = panelFiltersFor(block);
      const key = JSON.stringify([block.especificacao, filters]);
      showStage(block, 'Preparando o cálculo');
      const stage = (text) => showStage(block, text);
      runSpec(block.especificacao, stage, filters)
        .then((result) => { if (JSON.stringify([block.especificacao, panelFiltersFor(block)]) === key) { block.resultado = result; block.especificacao = result.especificacao; if (!block.titulo) block.titulo = result.titulo; block.drillPending = false; } })
        .catch((error) => {
          if (JSON.stringify([block.especificacao, panelFiltersFor(block)]) !== key) return;
          if (block.drillPending) {
            block.drillPending = false; const previous = block.drill.pop();
            block.especificacao = previous.especificacao; block.titulo = previous.titulo;
            toast(`Não dá para detalhar assim: ${error.message}`); setTimeout(() => enqueue(block), 0); return;
          }
          block.erro = error.message;
        })
        .finally(() => {
          state.running -= 1; block.etapa = null;
          const node = document.getElementById(`b-${block.id}`);
          if (node && state.panel.blocos.includes(block) && (block.resultado || block.erro)) drawBlock(node, block);
          pump(); updateProgress();
        });
    }
  }

  // ---------------------------------------------------------------- clique numa categoria: filtrar o painel ou detalhar o bloco
  let catMenuEl = null;
  const target0 = (event) => event.target.closest('button');
  function closeCategoryMenu() { catMenuEl?.remove(); catMenuEl = null; }
  function openCategoryMenu(event, block, dim, code, label) {
    closeCategoryMenu(); closeMenu();
    const spec = block.especificacao; const catalog = state.catalogs[spec.base];
    const active = state.panelFilters.some((f) => f.campo === dim && f.valores[0] === code && !f.fixo);
    const used = new Set([...spec.linhas, ...spec.colunas, ...spec.filtros.map((f) => f.campo), dim]);
    const options = (catalog?.dimensoes || []).filter((d) => d.agrupa && !used.has(d.id) && (d.id !== 'municipio' || spec.recorte.comparar));
    catMenuEl = document.createElement('div'); catMenuEl.className = 'block-menu cat-menu';
    catMenuEl.innerHTML = `<div class="menu-label">${escapeHtml(label)}</div>
      <button type="button" data-cat="filter" data-block="${block.id}" data-dim="${escapeHtml(dim)}" data-code="${escapeHtml(code)}" data-label="${escapeHtml(label)}">${active ? 'Remover filtro do painel' : 'Filtrar o painel por esta categoria'}</button>
      ${options.length ? `<div class="menu-sep"></div><div class="menu-label">Detalhar este bloco por</div>${options.map((d) => `<button type="button" data-cat="drill" data-block="${block.id}" data-dim="${escapeHtml(dim)}" data-code="${escapeHtml(code)}" data-label="${escapeHtml(label)}" data-to="${d.id}">${escapeHtml(d.rotulo)}</button>`).join('')}` : ''}`;
    document.body.append(catMenuEl);
    catMenuEl.style.left = `${Math.max(12, Math.min(window.innerWidth - 250, event.clientX + 6))}px`;
    catMenuEl.style.top = `${event.clientY + window.scrollY + 8}px`;
  }
  function handleCategoryAction(button) {
    const block = state.panel.blocos.find((b) => b.id === button.dataset.block); closeCategoryMenu();
    if (!block) return;
    const { dim, code, label } = button.dataset;
    if (button.dataset.cat === 'filter') { toggleCategoryFilter(block, dim, code, label); return; }
    const previous = JSON.parse(JSON.stringify(block.especificacao));
    block.drill = [...(block.drill || []), { especificacao: previous, titulo: block.titulo, rotulo: label }];
    const spec = JSON.parse(JSON.stringify(previous));
    spec.filtros = [...spec.filtros.filter((f) => f.campo !== dim), { campo: dim, valores: [code], rotulo: label }];
    spec.linhas = [button.dataset.to]; spec.colunas = []; spec.transformacao = '';
    spec.visual = { tipo: '', ordenar: '', limite: 0, destaque: previous.visual?.destaque || '' };
    block.especificacao = spec; block.titulo = ''; block.drillPending = true;
    enqueue(block); saveDraft();
  }
  function drillUp(block) {
    const previous = block.drill?.pop(); if (!previous) return;
    block.especificacao = previous.especificacao; block.titulo = previous.titulo;
    enqueue(block); saveDraft();
  }

  // ---------------------------------------------------------------- menu do bloco
  let menuEl = null;
  function closeMenu() { menuEl?.remove(); menuEl = null; }
  function openMenu(button, block) {
    closeMenu();
    menuEl = document.createElement('div');
    menuEl.className = 'block-menu'; menuEl.setAttribute('role', 'menu'); menuEl.dataset.block = block.id;
    const widths = `<div class="menu-label">Largura</div><div class="menu-widths">${WIDTHS.map((w) => `<button type="button" data-act="width" data-width="${w}" class="${block.largura === w ? 'on' : ''}">${WIDTH_LABELS[w]}</button>`).join('')}</div>`;
    if (isText(block)) {
      menuEl.innerHTML = `<button type="button" data-act="text-edit">Editar texto</button><div class="menu-sep"></div>${widths}<div class="menu-sep"></div>${moveTargets(block)}<button type="button" data-act="duplicate">Duplicar</button><button type="button" data-act="remove" class="danger">Remover</button>`;
      placeMenu(button); return;
    }
    const spec = block.especificacao; const canTable = spec.visual.tipo !== 'tabela';
    menuEl.innerHTML = `
      ${canTable ? `<button type="button" data-act="toggle-view">${block.vista === 'tabela' ? 'Ver gráfico' : 'Ver tabela'}</button>` : ''}
      <button type="button" data-act="refine">Ajustar com uma frase…</button>
      <button type="button" data-act="edit">Editar nos menus…</button>
      <button type="button" data-act="spec">Editar como texto (linguagem simplificada)…</button>
      <div class="menu-sep"></div>
      <div class="menu-label">Largura</div>
      <div class="menu-widths">${WIDTHS.map((w) => `<button type="button" data-act="width" data-width="${w}" class="${block.largura === w ? 'on' : ''}">${WIDTH_LABELS[w]}</button>`).join('')}</div>
      <div class="menu-sep"></div>
      <button type="button" data-act="csv" ${block.resultado ? '' : 'disabled'}>Baixar CSV</button>
      ${moveTargets(block)}<button type="button" data-act="duplicate">Duplicar</button>
      <button type="button" data-act="remove" class="danger">Remover</button>`;
    placeMenu(button);
  }
  function moveTargets(block) {
    const others = (state.panel.paginas || []).filter((p) => p.id !== block.pagina);
    return others.length ? `<div class="menu-label">Mover para</div>${others.map((p) => `<button type="button" data-act="move-page" data-page="${escapeHtml(p.id)}">${escapeHtml(p.nome)}</button>`).join('')}<div class="menu-sep"></div>` : '';
  }
  function placeMenu(button) {
    document.body.append(menuEl);
    const rect = button.getBoundingClientRect();
    const left = Math.min(window.innerWidth - menuEl.offsetWidth - 12, rect.right - menuEl.offsetWidth);
    menuEl.style.left = `${Math.max(12, left)}px`;
    menuEl.style.top = `${rect.bottom + window.scrollY + 4}px`;
  }

  // ---------------------------------------------------------------- arrastar para reorganizar
  let dragId = null;
  el.blocks.addEventListener('dragstart', (event) => {
    const grip = event.target.closest('.grip'); if (!grip) return;
    const node = grip.closest('.block'); dragId = node.dataset.id;
    node.classList.add('dragging');
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', dragId);
    event.dataTransfer.setDragImage(node, 24, 18);
  });
  // Onde o bloco vai cair. Ao soltar numa linha, ele se ajusta à largura que sobra nela;
  // se não sobra nada, a linha inteira é redividida (até 4 blocos lado a lado).
  const COLS = 12; const MIN_SPAN = 3;
  const visibleBlockNodes = () => [...el.blocks.children].filter((n) => n.classList.contains('block') && !n.hidden && n.offsetParent !== null);
  function dropTarget(event) {
    const node = event.target.closest('.block');
    if (node && el.blocks.contains(node)) {
      const rect = node.getBoundingClientRect();
      return { node, after: event.clientX > rect.left + rect.width / 2 };
    }
    // Espaço vazio do painel: vai para o fim da linha que está na altura do ponteiro (ou para o fim do painel).
    const nodes = visibleBlockNodes().filter((n) => n.dataset.id !== dragId); if (!nodes.length) return null;
    const row = nodes.filter((n) => { const r = n.getBoundingClientRect(); return event.clientY >= r.top && event.clientY <= r.bottom; });
    const left = row.filter((n) => n.getBoundingClientRect().right <= event.clientX);
    if (left.length) return { node: left.at(-1), after: true };
    if (row.length) return { node: row[0], after: false };
    return { node: nodes.at(-1), after: true };
  }
  function planDrop(target) {
    const order = visibleBlockNodes().map((n) => n.dataset.id).filter((id) => id !== dragId);
    const byId = new Map(state.panel.blocos.map((b) => [b.id, b]));
    const moving = byId.get(dragId);
    const index = order.indexOf(target.node.dataset.id) + (target.after ? 1 : 0);
    const plan = { index, spans: new Map(), hint: 'Cabe aqui' };
    // Em tela estreita o grade muda as larguras; aí só reordena.
    if (!moving || window.innerWidth <= 1180) return plan;
    // Linhas como o navegador monta (em ordem, sem pular buracos).
    const rows = []; let row = []; let used = 0;
    order.forEach((id) => {
      const span = byId.get(id)?.largura || 6;
      if (used + span > COLS && row.length) { rows.push(row); row = []; used = 0; }
      row.push(id); used += span;
    });
    if (row.length) rows.push(row);
    const rowOf = rows.find((r) => r.includes(target.node.dataset.id)) || rows.at(-1) || [];
    const others = rowOf.reduce((sum, id) => sum + (byId.get(id)?.largura || 6), 0);
    const free = COLS - others;
    if (moving.largura <= free) return plan;
    if (free >= MIN_SPAN) { plan.spans.set(moving.id, free); plan.hint = 'Ajusta a largura para caber'; return plan; }
    const members = [...rowOf]; members.splice(Math.max(0, members.indexOf(target.node.dataset.id) + (target.after ? 1 : 0)), 0, moving.id);
    if (members.length * MIN_SPAN > COLS) { plan.hint = 'Linha cheia: vai para baixo'; return plan; }
    // Redivide a linha proporcionalmente, cada bloco com pelo menos 1/4 da largura.
    const total = members.reduce((sum, id) => sum + (byId.get(id)?.largura || 6), 0);
    const spans = members.map((id) => Math.max(MIN_SPAN, Math.round(((byId.get(id)?.largura || 6) * COLS) / total)));
    let diff = COLS - spans.reduce((a, b) => a + b, 0);
    while (diff !== 0) {
      const pick = diff > 0 ? spans.indexOf(Math.min(...spans)) : spans.findIndex((v) => v === Math.max(...spans) && v > MIN_SPAN);
      if (pick < 0) break;
      spans[pick] += Math.sign(diff); diff -= Math.sign(diff);
    }
    members.forEach((id, i) => { if (spans[i] !== byId.get(id)?.largura) plan.spans.set(id, spans[i]); });
    plan.hint = 'Divide a linha para caber';
    return plan;
  }
  function clearDropMarks() {
    el.blocks.querySelectorAll('.drop-before,.drop-after').forEach((n) => { n.classList.remove('drop-before', 'drop-after'); delete n.dataset.dropHint; });
  }
  el.blocks.addEventListener('dragover', (event) => {
    if (!dragId) return;
    const target = dropTarget(event); if (!target || target.node.dataset.id === dragId) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    clearDropMarks();
    target.node.classList.add(target.after ? 'drop-after' : 'drop-before');
    target.node.dataset.dropHint = planDrop(target).hint;
  });
  el.blocks.addEventListener('drop', (event) => {
    if (!dragId) return;
    event.preventDefault();
    const target = dropTarget(event);
    // A alça arrastada é recriada ao redesenhar, então o "dragend" pode não chegar aqui: limpa já.
    clearDropMarks();
    el.blocks.querySelectorAll('.dragging').forEach((n) => n.classList.remove('dragging'));
    if (target && target.node.dataset.id !== dragId) {
      const plan = planDrop(target);
      const moving = state.panel.blocos.find((b) => b.id === dragId);
      plan.spans.forEach((span, id) => { const b = state.panel.blocos.find((x) => x.id === id); if (b) b.largura = span; });
      state.panel.blocos = state.panel.blocos.filter((b) => b.id !== dragId);
      const index = state.panel.blocos.findIndex((b) => b.id === target.node.dataset.id) + (target.after ? 1 : 0);
      state.panel.blocos.splice(index, 0, moving);
      renderBlocks(); saveDraft();
      if (plan.spans.size) toast(plan.hint === 'Divide a linha para caber' ? 'A linha foi redividida para o bloco caber.' : 'A largura do bloco foi ajustada ao espaço da linha.');
    }
    dragId = null;
  });
  el.blocks.addEventListener('dragend', () => {
    dragId = null;
    clearDropMarks();
    el.blocks.querySelectorAll('.dragging').forEach((n) => n.classList.remove('dragging'));
  });

  // ---------------------------------------------------------------- gráficos (SVG próprio, sem bibliotecas externas)
  function cellMap(result) {
    const map = new Map();
    for (const cell of result.celulas) map.set(`${cell.linha}|${cell.coluna}`, cell.valores);
    return map;
  }
  function seriesOf(result) {
    const map = cellMap(result); const measure = result.medidas[0]; const colDim = result.dimensoes.colunas;
    const cols = colDim ? result.colunas : [''];
    return cols.map((col, i) => ({
      key: col, name: colDim ? result.rotulos.colunas[col] : measure.label, color: colDim ? colorFor(colDim, col, i) : baseColor(),
      values: result.linhas.map((row) => (map.get(`${row}|${col}`) || {})[measure.id] ?? null)
    }));
  }
  function selectedCode(block, dimension) {
    const f = state.panelFilters.find((x) => x.origem === block.id && x.campo === dimension);
    return f ? f.valores[0] : null;
  }
  function renderResult(body, block) {
    const result = block.resultado; const spec = result.especificacao;
    drawBase = spec.base;
    if (!state.catalogs[spec.base]) ensureCatalog(spec.base).then(() => { const node = document.getElementById(`b-${block.id}`); if (node && block.resultado) drawBlock(node, block); });
    const kind = block.vista === 'tabela' ? 'tabela' : spec.visual.tipo;
    if (kind === 'indicador') { body.innerHTML = kpiHtml(result, block); return; }
    if (kind === 'tabela' || !result.linhas.length) { body.innerHTML = tableHtml(result); return; }
    if (kind === 'mapa') {
      const uf = spec.recorte.uf;
      if (!geoCache[uf]) {
        body.innerHTML = '<div class="skeleton"><span></span><p>Carregando a malha dos municípios (IBGE)…</p></div>';
        geoRequests[uf] ||= api('studio_geo', { uf }).then((geo) => { geoCache[uf] = geo; }).catch((error) => { geoCache[uf] = { erro: error.message }; });
        geoRequests[uf].then(() => { if (block.resultado === result && body.isConnected) renderResult(body, block); });
        return;
      }
      body.innerHTML = geoCache[uf].erro ? `<div class="block-error"><strong>Mapa indisponível</strong><p>${escapeHtml(geoCache[uf].erro)}</p></div>${tableHtml(result)}` : mapSvg(result, block, geoCache[uf]);
      return;
    }
    const draw = () => {
      const width = Math.max(240, body.clientWidth || 520);
      let tall = block.largura >= 8 ? 270 : 240;
      if (block.altura) tall = Math.max(110, block.altura - (body._legendH ?? 40) - 20);
      drawBase = spec.base;
      const draw = { linha: lineSvg, area: (r, w, h, b) => lineSvg(r, w, h, b, true), barras: barsSvg, barras_horizontais: hbarsSvg, rosca: donutSvg,
        barras_empilhadas: (r, w, h, b) => stackedSvg(r, w, h, b, false), barras_100: (r, w, h, b) => stackedSvg(r, w, h, b, true), combinado: comboSvg }[kind] || barsSvg;
      body.innerHTML = draw(result, width, tall, block) + legendHtml(result, kind, block);
      if (block.altura) {  // mede a legenda de verdade e acerta o gráfico para caber na altura pedida
        const legendH = Math.max(0, body.scrollHeight - (body.querySelector('svg.chart')?.getBoundingClientRect().height || tall) - 20);
        if (Math.abs(legendH - (body._legendH ?? 40)) > 6) { body._legendH = legendH; const fit = Math.max(110, block.altura - legendH - 20); body.innerHTML = draw(result, width, fit, block) + legendHtml(result, kind, block); }
      }
    };
    draw();
    if (!body._observer) {
      let last = body.clientWidth;
      body._observer = new ResizeObserver(() => { if (Math.abs(body.clientWidth - last) > 24 && block.resultado && body.isConnected) { last = body.clientWidth; draw(); } });
      body._observer.observe(body);
    }
  }
  const COMBO_BAR_COLORS = (i) => (i === 0 ? baseColor() : ['#5b6b8c', '#9fb1c4', '#14a391'][(i - 1) % 3]);
  function legendHtml(result, kind, block) {
    if (kind === 'rosca') return '';
    if (kind === 'combinado') {
      const bars = result.medidas.slice(0, -1); const m1 = result.medidas[result.medidas.length - 1];
      return `<div class="legend">${bars.map((m, k) => `<span class="lg"><i style="background:${COMBO_BAR_COLORS(k)}"></i>${escapeHtml(m.label)} (barras, eixo esquerdo)</span>`).join('')}<span class="lg line"><i style="background:#e08a2c"></i>${escapeHtml(m1.label)} (linha, eixo direito)</span>${result.meta?.valor ? `<span class="lg goal"><i></i>Meta ${result.meta.valor}%</span>` : ''}</div>`;
    }
    const series = seriesOf(result); const colDim = result.dimensoes.colunas;
    const selected = colDim ? selectedCode(block, colDim) : null;
    const goal = result.meta?.valor ? `<span class="lg goal"><i></i>Meta ${result.meta.valor}%</span>` : '';
    const gap = result.meses_incompletos?.length && result.dimensoes.linhas === 'mes' ? `<span class="lg gap"><i></i>${escapeHtml(gapLabel(result))}</span>` : '';
    const items = series.length > 1 ? series.map((s) => `<button type="button" class="lg ${selected && selected !== s.key ? 'dim' : ''}" data-dim="${escapeHtml(colDim)}" data-code="${escapeHtml(s.key)}" data-label="${escapeHtml(s.name)}"><i style="background:${s.color}"></i>${escapeHtml(s.name)}</button>`).join('') : '';
    if (!items && !goal && !gap) return '';
    return `<div class="legend">${items}${goal}${gap}</div>`;
  }
  function niceMax(value) {
    if (!value || value <= 0) return 1;
    const exp = Math.pow(10, Math.floor(Math.log10(value)));
    const f = value / exp;
    const step = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((s) => f <= s + 1e-9) || 10;
    return step * exp;
  }
  function axisMax(result, series) {
    let max = Math.max(0, ...series.flatMap((s) => s.values.filter((v) => v !== null)));
    if (result.meta?.valor) max = Math.max(max, result.meta.valor * 1.08);
    // Percentual que não passa de 100: o eixo para em 100%.
    const unit = result.medidas[0]?.unit; const raw = Math.max(0, ...series.flatMap((s) => s.values.filter((v) => v !== null)), result.meta?.valor || 0);
    if (unit === '%' && raw <= 100) return Math.min(100, niceMax(max * 1.05));
    return niceMax(max * 1.05);
  }
  function measureFmt(result) { const m = result.medidas[0]; return (v) => fmt(v, m.decimals, m.unit); }
  function gridLines(x0, x1, y0, h, max, unit) {
    let out = '';
    for (let i = 0; i <= 4; i += 1) {
      const y = y0 + h - (h * i) / 4; const v = (max * i) / 4;
      out += `<line x1="${x0}" x2="${x1}" y1="${y}" y2="${y}" class="grid${i === 0 ? ' base' : ''}"/><text x="${x0 - 7}" y="${y + 3}" class="tick" text-anchor="end">${compact(v, unit)}</text>`;
    }
    return out;
  }
  function goalLine(result, x0, x1, y0, h, max) {
    if (!result.meta?.valor) return '';
    const y = y0 + h - (h * result.meta.valor) / max;
    return `<line x1="${x0}" x2="${x1}" y1="${y}" y2="${y}" class="goal-line"/><rect x="${x0 + 4}" y="${y - 15}" width="52" height="13" rx="3" class="goal-tag"/><text x="${x0 + 30}" y="${y - 5.5}" class="goal-text" text-anchor="middle">meta ${result.meta.valor}%</text>`;
  }
  function lineSvg(result, width, H, block, area = false) {
    const series = seriesOf(result); const labels = result.linhas.map((r) => result.rotulos.linhas[r]);
    const top = 18, left = 48, right = 18, bottom = 26; const h = H - top - bottom; const w = width - left - right;
    const max = axisMax(result, series); const n = labels.length; const fmtv = measureFmt(result); const unit = result.medidas[0].unit;
    const x = (i) => left + (n === 1 ? w / 2 : (w * i) / (n - 1)); const y = (v) => top + h - (h * v) / max;
    const rowDim = result.dimensoes.linhas; const selected = selectedCode(block, rowDim);
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Gráfico de linha">`;
    // Meses sem denominador (SINASC incompleto): faixa hachurada.
    const gaps = result.linhas.map((code, i) => (rowDim === 'mes' && result.meses_incompletos?.includes(Number(code)) ? i : -1)).filter((i) => i >= 0);
    if (gaps.length) {
      const half = n > 1 ? w / (n - 1) / 2 : w / 2;
      const gx0 = Math.max(left, x(gaps[0]) - half); const gx1 = Math.min(width - right, x(gaps[gaps.length - 1]) + half);
      svg += `<defs><pattern id="hatch-${block.id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#dfe5e8" stroke-width="3"/></pattern></defs><rect x="${gx0}" y="${top}" width="${gx1 - gx0}" height="${h}" fill="url(#hatch-${block.id})"/><text x="${(gx0 + gx1) / 2}" y="${top + 12}" class="gap-text" text-anchor="middle">${escapeHtml(gapShort(result))}</text>`;
    }
    svg += gridLines(left, width - right, top, h, max, unit) + goalLine(result, left, width - right, top, h, max);
    const step = Math.ceil(n / Math.max(1, Math.floor(w / 46)));
    const axisLabel = (label) => (rowDim === 'mes' ? String(label).slice(0, 3).toLowerCase() : String(label).replace(/^SE\s*/, '').slice(0, 8));
    labels.forEach((label, i) => { if (i % step === 0) svg += `<text x="${x(i)}" y="${H - 8}" class="tick ${selected && selected !== result.linhas[i] ? 'dim' : ''}" text-anchor="middle">${escapeHtml(axisLabel(label))}</text>`; });
    if (rowDim === 'semana') svg += `<text x="${width - right}" y="${H - 8 + 0}" class="tick" text-anchor="end" dy="-12">SE</text>`;
    if (selected) { const si = result.linhas.indexOf(selected); if (si >= 0) svg += `<line x1="${x(si)}" x2="${x(si)}" y1="${top}" y2="${top + h}" class="sel-line"/>`; }
    for (const s of series) {
      let path = ''; let pen = false;
      s.values.forEach((v, i) => { if (v === null) { pen = false; return; } path += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`; pen = true; });
      if (area) {
        // Área: preenche cada trecho contínuo até a base do gráfico.
        let run = [];
        const flush = () => { if (run.length > 1) svg += `<path d="M${x(run[0])},${top + h}${run.map((i) => `L${x(i).toFixed(1)},${y(s.values[i]).toFixed(1)}`).join('')}L${x(run[run.length - 1])},${top + h}Z" fill="${s.color}" opacity="${series.length > 1 ? 0.12 : 0.18}"/>`; run = []; };
        s.values.forEach((v, i) => { if (v === null) flush(); else run.push(i); }); flush();
      }
      svg += `<path d="${path}" fill="none" stroke="${s.color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>`;
    }
    // Pontos clicáveis: filtram o painel pelo mês.
    for (const s of series) {
      s.values.forEach((v, i) => {
        if (v === null) return;
        svg += `<circle cx="${x(i)}" cy="${y(v)}" r="3.6" fill="#fff" stroke="${s.color}" stroke-width="2" class="hit" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(result.linhas[i])}" data-label="${escapeHtml(labels[i])}"><title>${escapeHtml(labels[i])} · ${escapeHtml(s.name)}: ${fmtv(v)}</title></circle>`;
      });
    }
    if (series.length === 1 && n <= 12) series[0].values.forEach((v, i) => { if (v !== null) svg += `<text x="${x(i)}" y="${y(v) - 9}" class="val" text-anchor="middle">${compact(v, unit)}</text>`; });
    return svg + '</svg>';
  }
  function gapLabel(result) { return result.rotulo_incompleto || 'SINASC incompleto'; }
  function gapShort(result) { return result.rotulo_incompleto && !/SINASC/.test(result.rotulo_incompleto) ? 'incompleto' : 'sem SINASC completo'; }
  // Meses incompletos em gráficos de colunas: faixa hachurada com aviso, atrás das barras.
  function gapBands(result, left, band, top, h, id) {
    if (result.dimensoes.linhas !== 'mes' || !result.meses_incompletos?.length) return '';
    let out = `<defs><pattern id="gh-${id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#e7ebee" stroke-width="3"/></pattern></defs>`;
    result.linhas.forEach((code, i) => {
      if (!result.meses_incompletos.includes(Number(code))) return;
      out += `<rect x="${left + band * i + 2}" y="${top}" width="${band - 4}" height="${h}" fill="url(#gh-${id})" rx="4"><title>${escapeHtml(gapLabel(result))}</title></rect><text x="${left + band * i + band / 2}" y="${top + h + 32}" class="gap-text" text-anchor="middle">${band > 54 ? 'incompleto' : '*'}</text>`;
    });
    return out;
  }
  function barsSvg(result, width, H, block) {
    const series = seriesOf(result); const labels = result.linhas.map((r) => result.rotulos.linhas[r]);
    const top = 18, left = 48, right = 10, bottom = 34; const h = H - top - bottom; const w = width - left - right;
    const max = axisMax(result, series); const n = labels.length; const fmtv = measureFmt(result); const unit = result.medidas[0].unit;
    const band = w / n; const inner = band * (series.length > 1 ? 0.78 : 0.62); const bw = inner / series.length;
    const rowDim = result.dimensoes.linhas; const colDim = result.dimensoes.colunas;
    const perBar = series.length === 1 && hasFixedColors(rowDim);
    const selRow = selectedCode(block, rowDim); const selCol = colDim ? selectedCode(block, colDim) : null;
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Gráfico de barras">${gridLines(left, width - right, top, h, max, unit)}${gapBands(result, left, band, top, h, block.id)}`;
    labels.forEach((label, i) => {
      const cx = left + band * i + band / 2; const rowCode = result.linhas[i];
      series.forEach((s, j) => {
        const v = s.values[i]; if (v === null) return;
        const bh = Math.max(1, (h * v) / max); const bx = left + band * i + (band - inner) / 2 + bw * j;
        const color = perBar ? colorFor(rowDim, rowCode, i) : s.color;
        const dim = (selRow && selRow !== rowCode) || (selCol && selCol !== s.key);
        const target = series.length > 1 ? `data-dim="${escapeHtml(colDim)}" data-code="${escapeHtml(s.key)}" data-label="${escapeHtml(s.name)}"` : `data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(rowCode)}" data-label="${escapeHtml(label)}"`;
        svg += `<rect x="${bx + 1}" y="${top + h - bh}" width="${Math.max(2, bw - 2)}" height="${bh}" rx="3" fill="${color}" class="hit ${dim ? 'dim' : ''}" ${target}><title>${escapeHtml(label)} · ${escapeHtml(s.name)}: ${fmtv(v)}</title></rect>`;
        if (series.length === 1 && bw > 30) {
          const inside = bh > 22;
          svg += `<text x="${bx + bw / 2}" y="${inside ? top + h - bh + 14 : top + h - bh - 5}" class="val ${inside ? 'in' : ''}" text-anchor="middle">${compact(v, unit)}</text>`;
        }
      });
      const maxChars = Math.max(4, Math.floor(band / 6.4));
      const short = String(label).length > maxChars ? String(label).slice(0, maxChars - 1) + '…' : label;
      svg += `<text x="${cx}" y="${H - 14}" class="tick ${selRow && selRow !== rowCode ? 'dim' : ''}" text-anchor="middle"><title>${escapeHtml(label)}</title>${escapeHtml(short)}</text>`;
    });
    return svg + goalLine(result, left, width - right, top, h, max) + '</svg>';
  }
  const geoCache = {}; const geoRequests = {};
  function mapSvg(result, block, geo) {
    const map = cellMap(result); const m = result.medidas[0]; const color = baseColor();
    const values = {}; for (const code of result.linhas) { const v = (map.get(`${code}|`) || {})[m.id]; if (typeof v === 'number') values[code] = v; }
    const nums = Object.values(values); const lo = Math.min(...nums); const hi = Math.max(...nums);
    const sel = selectedCode(block, 'municipio'); const main = result.especificacao.recorte.municipio;
    // Contagens: escala raiz quadrada, para um município muito grande não apagar a diferença entre os demais.
    const counts = !m.unit && lo >= 0; const tf = (v) => (counts ? Math.sqrt(v) : v);
    const fill = (v) => (typeof v !== 'number' ? '#eef1f3' : `color-mix(in srgb, ${color} ${Math.round(10 + (tf(hi) > tf(lo) ? (tf(v) - tf(lo)) / (tf(hi) - tf(lo)) : 0.5) * 82)}%, #f6f3fa)`);
    let paths = '';
    for (const [code, d] of Object.entries(geo.municipios)) {
      const v = values[code]; const name = result.rotulos.linhas[code] || code;
      const dim = sel && sel !== code;
      paths += `<path d="${d}" style="fill:${fill(v)}" class="town hit ${dim ? 'dim' : ''} ${code === main ? 'main' : ''} ${code === sel ? 'sel' : ''}" data-dim="municipio" data-code="${escapeHtml(code)}" data-label="${escapeHtml(name)}"><title>${escapeHtml(name)} · ${escapeHtml(m.label)}: ${fmt(v ?? null, m.decimals, m.unit)}</title></path>`;
    }
    const ranked = Object.entries(values).sort((a, b) => b[1] - a[1]);
    const item = ([code, v]) => `<li data-dim="municipio" data-code="${escapeHtml(code)}" data-label="${escapeHtml(result.rotulos.linhas[code] || code)}"><span>${escapeHtml(result.rotulos.linhas[code] || code)}</span><b>${fmt(v, m.decimals, m.unit)}</b></li>`;
    return `<div class="map-wrap"><svg class="chart map" viewBox="-6 -6 ${geo.largura + 12} ${geo.altura + 12}" role="img" aria-label="Mapa por município">${paths}</svg>
      <div class="map-side"><div class="map-legend"><span>${fmt(lo, m.decimals, m.unit)}</span><i style="background:linear-gradient(90deg, color-mix(in srgb, ${color} 10%, #f6f3fa), ${color})"></i><span>${fmt(hi, m.decimals, m.unit)}</span></div>
        <p class="map-note"><i></i>sem dado · contorno escuro: ${escapeHtml(result.especificacao.recorte.municipio_nome || 'município do painel')}</p>
        <h5>Maiores</h5><ol class="map-rank">${ranked.slice(0, 5).map(item).join('')}</ol>
        <h5>Menores</h5><ol class="map-rank">${ranked.slice(-5).reverse().map(item).join('')}</ol>
        <p class="map-note">${escapeHtml(geo.fonte || '')}</p></div></div>`;
  }
  function stackedSvg(result, width, H, block, percent) {
    const series = seriesOf(result); const labels = result.linhas.map((r) => result.rotulos.linhas[r]); const fmtv = measureFmt(result);
    const top = 16, left = 48, right = 10, bottom = 34; const h = H - top - bottom; const w = width - left - right;
    const totals = result.linhas.map((_, i) => series.reduce((a, s) => a + (s.values[i] || 0), 0));
    const max = percent ? 100 : niceMax(Math.max(1, ...totals) * 1.05);
    const n = labels.length; const band = w / n; const bw = Math.min(64, band * 0.62);
    const rowDim = result.dimensoes.linhas; const colDim = result.dimensoes.colunas;
    const selRow = selectedCode(block, rowDim); const selCol = colDim ? selectedCode(block, colDim) : null;
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Barras empilhadas">${gridLines(left, width - right, top, h, max, percent ? '%' : result.medidas[0].unit)}`;
    labels.forEach((label, i) => {
      const cx = left + band * i + band / 2; let acc = 0; const rowCode = result.linhas[i];
      series.forEach((s) => {
        const raw = s.values[i] || 0; if (!raw) return;
        const v = percent ? (totals[i] ? (100 * raw) / totals[i] : 0) : raw;
        const bh = (h * v) / max; const by = top + h - (h * (acc + v)) / max; acc += v;
        const dim = (selRow && selRow !== rowCode) || (selCol && selCol !== s.key);
        svg += `<rect x="${cx - bw / 2}" y="${by}" width="${bw}" height="${Math.max(0.5, bh - 1)}" fill="${s.color}" class="hit ${dim ? 'dim' : ''}" data-dim="${escapeHtml(colDim)}" data-code="${escapeHtml(s.key)}" data-label="${escapeHtml(s.name)}"><title>${escapeHtml(label)} · ${escapeHtml(s.name)}: ${fmtv(raw)}${percent ? ` (${fmt(v, 1)}%)` : ''}</title></rect>`;
        if (bh > 16 && bw > 30) svg += `<text x="${cx}" y="${by + bh / 2 + 3.5}" class="val in" text-anchor="middle">${percent ? `${fmt(v, 0)}%` : compact(raw)}</text>`;
      });
      if (!percent && totals[i]) svg += `<text x="${cx}" y="${top + h - (h * totals[i]) / max - 5}" class="val" text-anchor="middle">${compact(totals[i])}</text>`;
      const maxChars = Math.max(4, Math.floor(band / 6.4));
      svg += `<text x="${cx}" y="${H - 14}" class="tick hit-label ${selRow && selRow !== rowCode ? 'dim' : ''}" text-anchor="middle" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(rowCode)}" data-label="${escapeHtml(label)}"><title>${escapeHtml(label)}</title>${escapeHtml(String(label).length > maxChars ? String(label).slice(0, maxChars - 1) + '…' : label)}</text>`;
    });
    return svg + '</svg>';
  }
  function comboSvg(result, width, H, block) {
    // Várias medidas: as primeiras em barras lado a lado (eixo esquerdo), a última em linha (eixo direito).
    const map = cellMap(result); const bars = result.medidas.slice(0, -1); const m0 = bars[0]; const m1 = result.medidas[result.medidas.length - 1];
    const labels = result.linhas.map((r) => result.rotulos.linhas[r]);
    const vb = bars.map((m) => result.linhas.map((r) => (map.get(`${r}|`) || {})[m.id] ?? null)); const v0 = vb.flat();
    const v1 = result.linhas.map((r) => (map.get(`${r}|`) || {})[m1.id] ?? null);
    const top = 18, left = 48, right = 48, bottom = 34; const h = H - top - bottom; const w = width - left - right;
    const max0 = niceMax(Math.max(1, ...v0.filter((v) => v !== null)) * 1.08);
    let max1 = Math.max(1, ...v1.filter((v) => v !== null)); if (result.meta?.valor && m1.unit === '%') max1 = Math.max(max1, result.meta.valor * 1.08); max1 = (m1.unit === '%' && Math.max(0, ...v1.filter((v) => v !== null), result.meta?.valor || 0) <= 100) ? Math.min(100, niceMax(max1 * 1.05)) : niceMax(max1 * 1.05);
    const n = labels.length; const band = w / n; const bw = Math.min(46, band * 0.55) / bars.length;
    const x = (i) => left + band * i + band / 2; const y1 = (v) => top + h - (h * v) / max1;
    const rowDim = result.dimensoes.linhas; const sel = selectedCode(block, rowDim);
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Barras e linha">${gridLines(left, width - right, top, h, max0, m0.unit)}${gapBands(result, left, band, top, h, block.id)}`;
    for (let i = 0; i <= 4; i += 1) svg += `<text x="${width - right + 7}" y="${top + h - (h * i) / 4 + 3}" class="tick" text-anchor="start">${compact((max1 * i) / 4, m1.unit)}</text>`;
    if (result.meta?.valor && m1.unit === '%') { const gy = y1(result.meta.valor); svg += `<line x1="${left}" x2="${width - right}" y1="${gy}" y2="${gy}" class="goal-line"/>`; }
    labels.forEach((label, i) => {
      const code = result.linhas[i]; const dim = sel && sel !== code;
      bars.forEach((m, k) => {
        const v = vb[k][i]; if (v === null) return;
        const bh = (h * v) / max0; const bx = x(i) - (bw * bars.length) / 2 + bw * k;
        svg += `<rect x="${bx}" y="${top + h - bh}" width="${Math.max(1, bw - (bars.length > 1 ? 2 : 0))}" height="${bh}" rx="3" fill="${COMBO_BAR_COLORS(k)}" opacity=".85" class="hit ${dim ? 'dim' : ''}" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(code)}" data-label="${escapeHtml(label)}"><title>${escapeHtml(label)} · ${escapeHtml(m.label)}: ${fmt(v, m.decimals, m.unit)}</title></rect>`;
      });
      const maxChars = Math.max(4, Math.floor(band / 6.4));
      svg += `<text x="${x(i)}" y="${H - 14}" class="tick ${dim ? 'dim' : ''}" text-anchor="middle">${escapeHtml(String(label).length > maxChars ? String(label).slice(0, maxChars - 1) + '…' : label)}</text>`;
    });
    let path = ''; let pen = false;
    v1.forEach((v, i) => { if (v === null) { pen = false; return; } path += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y1(v).toFixed(1)}`; pen = true; });
    svg += `<path d="${path}" fill="none" stroke="#e08a2c" stroke-width="2.6" stroke-linejoin="round"/>`;
    v1.forEach((v, i) => { if (v !== null) svg += `<circle cx="${x(i)}" cy="${y1(v)}" r="3.6" fill="#fff" stroke="#e08a2c" stroke-width="2"><title>${escapeHtml(labels[i])} · ${escapeHtml(m1.label)}: ${fmt(v, m1.decimals, m1.unit)}</title></circle><text x="${x(i)}" y="${y1(v) - 8}" class="val" text-anchor="middle">${compact(v, m1.unit)}</text>`; });
    return svg + '</svg>';
  }
  function hbarsSvg(result, width, _H, block) {
    const series = seriesOf(result); const labels = result.linhas.map((r) => result.rotulos.linhas[r]); const fmtv = measureFmt(result);
    const rowDim = result.dimensoes.linhas; const colDim = result.dimensoes.colunas;
    const perBar = series.length === 1 && hasFixedColors(rowDim);
    const rowH = series.length > 1 ? Math.max(34, 12 * series.length + 12) : 34; const top = 6; const left = Math.min(width >= 640 ? 240 : 190, Math.max(104, width * 0.34)); const right = 74;
    const H = top + rowH * labels.length + 8; const w = width - left - right; const max = axisMax(result, series);
    const selRow = selectedCode(block, rowDim);
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Gráfico de barras horizontais">`;
    if (result.meta?.valor) { const gx = left + (w * result.meta.valor) / max; svg += `<line x1="${gx}" x2="${gx}" y1="0" y2="${H - 4}" class="goal-line"/><text x="${gx + 4}" y="${H - 4}" class="goal-text">meta ${result.meta.valor}%</text>`; }
    labels.forEach((label, i) => {
      const y0 = top + rowH * i; const rowCode = result.linhas[i];
      const detail = result.detalhes?.[rowCode] || '';
      const dimRow = selRow && selRow !== rowCode;
      const lines = wrapLabel(label, Math.floor((left - 12) / 6.1));
      const firstY = y0 + rowH / 2 + 4 - (lines.length - 1) * 6;
      svg += `<text x="${left - 9}" y="${firstY}" class="tick strong ${dimRow ? 'dim' : ''}" text-anchor="end"><title>${escapeHtml(detail || label)}</title>${lines.map((line, k) => `<tspan x="${left - 9}" ${k ? 'dy="12"' : ''}>${escapeHtml(line)}</tspan>`).join('')}</text>`;
      svg += `<rect x="${left}" y="${y0 + 3}" width="${w}" height="${rowH - 6}" rx="4" class="track"/>`;
      series.forEach((s, j) => {
        const v = s.values[i]; if (v === null) return;
        const bh = series.length > 1 ? 10 : 16; const by = y0 + (series.length > 1 ? 6 + j * 12 : (rowH - bh) / 2);
        const bw = Math.max(2, (w * v) / max);
        const color = perBar ? colorFor(rowDim, rowCode, i) : s.color;
        const target = series.length > 1 ? `data-dim="${escapeHtml(colDim)}" data-code="${escapeHtml(s.key)}" data-label="${escapeHtml(s.name)}"` : `data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(rowCode)}" data-label="${escapeHtml(label)}"`;
        svg += `<rect x="${left}" y="${by}" width="${bw}" height="${bh}" rx="3" fill="${color}" class="hit ${dimRow ? 'dim' : ''}" ${target}><title>${escapeHtml(label)} · ${escapeHtml(s.name)}: ${fmtv(v)}</title></rect><text x="${left + bw + 6}" y="${by + bh - 4}" class="val" text-anchor="start">${fmtv(v)}</text>`;
      });
    });
    return svg + '</svg>';
  }
  // Quebra o rótulo em até duas linhas no espaço disponível (só corta se não couber em duas).
  function wrapLabel(label, maxChars) {
    const text = String(label ?? ''); if (text.length <= maxChars) return [text];
    const words = text.split(' '); let first = '';
    while (words.length && (first + (first ? ' ' : '') + words[0]).length <= maxChars) first += (first ? ' ' : '') + words.shift();
    if (!first) { first = text.slice(0, maxChars); words.splice(0, words.length, text.slice(maxChars)); }
    let second = words.join(' ');
    if (second.length > maxChars) second = second.slice(0, maxChars - 1) + '…';
    return second ? [first, second] : [first];
  }
  function donutSvg(result, width, _H, block) {
    const series = seriesOf(result)[0]; const labels = result.linhas.map((r) => result.rotulos.linhas[r]); const fmtv = measureFmt(result);
    const rowDim = result.dimensoes.linhas; const selRow = selectedCode(block, rowDim);
    const total = series.values.reduce((a, v) => a + (v || 0), 0) || 1;
    const size = 180; const r = 70, cx = size / 2, cy = size / 2, sw = 28;
    let angle = -Math.PI / 2; let arcs = '';
    series.values.forEach((v, i) => {
      if (!v) return; const frac = v / total; const a2 = angle + frac * Math.PI * 2;
      const large = frac > 0.5 ? 1 : 0; const p1 = [cx + r * Math.cos(angle), cy + r * Math.sin(angle)]; const p2 = [cx + r * Math.cos(a2 - 1e-4), cy + r * Math.sin(a2 - 1e-4)];
      const code = result.linhas[i];
      arcs += `<path d="M${p1[0]},${p1[1]} A${r},${r} 0 ${large} 1 ${p2[0]},${p2[1]}" fill="none" stroke="${colorFor(rowDim, code, i)}" stroke-width="${sw}" class="hit ${selRow && selRow !== code ? 'dim' : ''}" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(code)}" data-label="${escapeHtml(labels[i])}"><title>${escapeHtml(labels[i])}: ${fmtv(v)} (${fmt(100 * frac, 1)}%)</title></path>`;
      angle = a2;
    });
    const legend = labels.map((label, i) => { const code = result.linhas[i]; return `<li><button type="button" class="${selRow && selRow !== code ? 'dim' : ''}" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(code)}" data-label="${escapeHtml(label)}"><i style="background:${colorFor(rowDim, code, i)}"></i><span>${escapeHtml(label)}</span><b>${fmtv(series.values[i])}</b><em>${fmt(100 * (series.values[i] || 0) / total, 1)}%</em></button></li>`; }).join('');
    return `<div class="donut"><svg viewBox="0 0 ${size} ${size}" width="${Math.min(size, Math.max(130, width * 0.42))}" role="img" aria-label="Gráfico de rosca">${arcs}<text x="${cx}" y="${cy + 2}" text-anchor="middle" class="donut-total">${compact(total)}</text><text x="${cx}" y="${cy + 18}" text-anchor="middle" class="tick">${escapeHtml(result.base?.unidade_contagem || 'total')}</text></svg><ul class="donut-legend">${legend}</ul></div>`;
  }
  function sparkline(result, accent) {
    const serie = (result.serie || []).slice();
    while (serie.length && serie[serie.length - 1].valor === null) serie.pop();  // meses sem SINASC no fim
    if (serie.length < 2) return '';
    const values = serie.map((p) => p.valor); const valid = values.filter((v) => v !== null);
    if (valid.length < 2) return '';
    const W = 220, H = 44, pad = 4; const goal = result.meta?.valor;
    const max = Math.max(...valid, goal || 0) * 1.08 || 1; const min = 0;
    const x = (i) => pad + ((W - 2 * pad) * i) / (serie.length - 1); const y = (v) => H - pad - ((H - 2 * pad) * (v - min)) / (max - min);
    let path = ''; let pen = false; let area = '';
    values.forEach((v, i) => { if (v === null) { pen = false; return; } path += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`; pen = true; });
    const firstValid = values.findIndex((v) => v !== null); let lastValid = values.length - 1; while (values[lastValid] === null) lastValid -= 1;
    if (values.slice(firstValid, lastValid + 1).every((v) => v !== null)) area = `${path}L${x(lastValid)},${H - pad}L${x(firstValid)},${H - pad}Z`;
    const goalY = goal ? y(goal) : null;
    return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${area ? `<path d="${area}" fill="${accent}" opacity=".1"/>` : ''}${goalY !== null ? `<line x1="0" x2="${W}" y1="${goalY}" y2="${goalY}" class="goal-line thin"/>` : ''}<path d="${path}" fill="none" stroke="${accent}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/><circle cx="${x(lastValid)}" cy="${y(values[lastValid])}" r="2.8" fill="${accent}"/></svg>
      <div class="spark-axis"><span>${MONTHS[serie[0].mes - 1]}</span><span>${MONTHS[serie[serie.length - 1].mes - 1]}</span></div>`;
  }
  function kpiHtml(result, block) {
    const grand = result.total_geral || {}; const m = result.medidas[0]; const v = grand[m.id];
    const colored = result.especificacao.filtros.find((f) => f.valores?.length === 1 && dimInfo(f.campo)?.cores?.[f.valores[0]]);
    const accent = colored ? colorFor(colored.campo, colored.valores[0]) : baseColor();
    const comp = result.componentes?.[m.id];
    let sub = '';
    if (comp) sub = `${fmt(comp.num)} ${comp.rotulo_num} ÷ ${fmt(comp.den)} ${comp.rotulo_den}`;
    else if (!m.unit) {
      // O período já está no cabeçalho; só repete quando é outro (ex.: fotografia do CNES em dez/2025).
      const shown = monthRange(result.meses_publicados); const asked = monthRange(result.especificacao.recorte.meses || []);
      sub = lowerLabel(m.label) + (shown && shown !== asked ? ` · ${shown}/${result.especificacao.recorte.ano}` : '');
    }
    const gaps = result.meses_incompletos || [];
    const gapNote = gaps.length ? `<small class="kpi-gap">${monthRange(gaps)}: ${escapeHtml(gapLabel(result))}</small>` : '';
    let goal = '';
    if (result.meta?.valor && m.unit === '%') {
      const ok = v !== null && v >= result.meta.valor;
      goal = `<div class="goal-bar ${ok ? 'ok' : 'low'}"><span style="width:${Math.min(100, (v || 0) / 1.2)}%;background:${ok ? '' : ''}"></span><i style="left:${result.meta.valor / 1.2}%"></i></div><span class="kpi-status ${ok ? 'ok' : 'low'}">${v === null ? 'sem cálculo no período' : ok ? `meta de ${result.meta.valor}% atingida` : `${fmt(result.meta.valor - v, 1)} p.p. abaixo da meta`}</span>`;
    }
    return `<div class="kpi-card" style="--accent:${accent}"><div class="kpi-value">${fmt(v, m.decimals, m.unit)}</div><div class="kpi-sub">${escapeHtml(sub)}</div>${goal}${sparkline(result, accent)}${gapNote}</div>`;
  }
  function tableHtml(result) {
    const map = cellMap(result); const measures = result.medidas; const dims = result.dimensoes;
    const highlight = result.especificacao.visual?.destaque || '';
    const ranges = {};
    if (highlight === 'calor') for (const m of measures) { const vals = result.celulas.map((c) => c.valores[m.id]).filter((v) => typeof v === 'number'); ranges[m.id] = [Math.min(...vals), Math.max(...vals)]; }
    const cellStyle = (m, v) => {
      if (typeof v !== 'number') return '';
      if (highlight === 'meta' && result.meta?.valor && m.unit === '%') return ` class="${v >= result.meta.valor ? 'hl-ok' : 'hl-low'}"`;
      if (highlight === 'calor' && ranges[m.id]) { const [lo, hi] = ranges[m.id]; const a = hi > lo ? (v - lo) / (hi - lo) : 0.5; return ` style="background:color-mix(in srgb, ${baseColor()} ${Math.round(6 + a * 46)}%, #fff);${a > 0.62 ? 'color:#fff;' : ''}"`; }
      return '';
    };
    const cols = dims.colunas ? result.colunas : [''];
    const showRowTotal = dims.colunas && measures.some((m) => m.id === 'doses' || m.id === 'pct_fora');
    const head1 = dims.colunas ? `<tr><th rowspan="2">${escapeHtml(dims.rotulo_linhas)}</th>${cols.map((c, i) => `<th colspan="${measures.length}"><i class="sw" style="background:${colorFor(dims.colunas, c, i)}"></i>${escapeHtml(result.rotulos.colunas[c])}</th>`).join('')}${showRowTotal ? `<th colspan="${measures.length}">Total</th>` : ''}</tr>` : '';
    const head2 = `<tr>${dims.colunas ? '' : `<th>${escapeHtml(dims.rotulo_linhas || 'Resultado')}</th>`}${cols.map(() => measures.map((m) => `<th>${escapeHtml(m.label)}</th>`).join('')).join('')}${showRowTotal ? measures.map((m) => `<th>${escapeHtml(m.label)}</th>`).join('') : ''}</tr>`;
    const rows = (dims.linhas ? result.linhas : ['']).map((row) => {
      const label = dims.linhas ? result.rotulos.linhas[row] : 'Total';
      const detail = result.detalhes?.[row];
      const gap = dims.linhas === 'mes' && result.meses_incompletos?.includes(Number(row));
      const cells = cols.map((col) => measures.map((m) => { const v = (map.get(`${row}|${col}`) || {})[m.id]; return `<td${cellStyle(m, v)}>${fmt(v, m.decimals, m.unit)}</td>`; }).join('')).join('');
      const totals = showRowTotal ? measures.map((m) => `<td class="tot">${fmt(result.totais_linha?.[row]?.[m.id], m.decimals, m.unit)}</td>`).join('') : '';
      return `<tr class="${gap ? 'gap' : ''}"><th scope="row" ${dims.linhas ? `data-dim="${escapeHtml(dims.linhas)}" data-code="${escapeHtml(row)}" data-label="${escapeHtml(label)}"` : ''}>${escapeHtml(label)}${gap ? ` <small class="gap-tag">${escapeHtml(gapShort(result))}</small>` : ''}${detail ? `<small>${escapeHtml(detail)}</small>` : ''}</th>${cells}${totals}</tr>`;
    }).join('');
    const showTotal = dims.linhas && measures.some((m) => result.total_geral?.[m.id] !== null && result.total_geral?.[m.id] !== undefined);
    const totalRow = showTotal ? `<tr class="grand"><th scope="row">Total</th>${dims.colunas ? cols.map(() => measures.map(() => '<td></td>').join('')).join('') : ''}${measures.map((m) => `<td>${fmt(result.total_geral[m.id], m.decimals, m.unit)}</td>`).join('')}</tr>` : '';
    return `<div class="table-wrap"><table class="s-table"><thead>${head1}${head2}</thead><tbody>${rows}${totalRow}</tbody></table></div>`;
  }

  // ---------------------------------------------------------------- exportar
  function downloadCsv(block) {
    const result = block.resultado; if (!result) return;
    const map = cellMap(result); const dims = result.dimensoes; const measures = result.medidas;
    const cols = dims.colunas ? result.colunas : [''];
    const num = (v, d) => (v === null || v === undefined ? '' : Number(v).toFixed(d).replace('.', ','));
    const quote = (s) => `"${String(s).replace(/"/g, '""')}"`;
    const header = [dims.rotulo_linhas || 'Resultado', ...cols.flatMap((c) => measures.map((m) => (dims.colunas ? `${result.rotulos.colunas[c]} · ${m.label}` : m.label)))];
    const lines = [header.map(quote).join(';')];
    for (const row of dims.linhas ? result.linhas : ['']) {
      lines.push([quote(dims.linhas ? result.rotulos.linhas[row] : 'Total'), ...cols.flatMap((c) => measures.map((m) => num((map.get(`${row}|${c}`) || {})[m.id], m.decimals)))].join(';'));
    }
    lines.push('', quote(`Fonte: ${block.titulo} · ${result.especificacao.recorte.municipio_nome} · ${periodText(result.especificacao.recorte)}`));
    const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `${(block.titulo || 'bloco').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 70).toLowerCase() || 'bloco'}.csv`;
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  }

  // ---------------------------------------------------------------- editor (montar com cliques)
  function blankSpec() {
    const catalog = state.catalog;
    const measure = catalog?.medidas.find((m) => m.tipo === 'soma')?.id || catalog?.medidas[0]?.id;
    return { versao_spec: 1, base: state.base, recorte: { ...(state.panel.recorte || readRecorte()) }, linhas: ['mes'], colunas: [], medidas: [measure], filtros: [], transformacao: '', visual: { tipo: 'linha', ordenar: '', limite: 0 } };
  }
  function optionList(name, items, selected, type = 'checkbox', searchable = false) {
    const list = items.map((item) => `<label class="opt" data-text="${escapeHtml((item.rotulo + ' ' + (item.detalhe || '')).toLowerCase())}"><input type="${type}" name="${name}" value="${escapeHtml(item.id)}" ${selected.includes(item.id) ? 'checked' : ''}><span>${escapeHtml(item.rotulo)}${item.detalhe ? `<small>${escapeHtml(item.detalhe)}</small>` : ''}</span></label>`).join('');
    return `${searchable ? `<input type="search" class="opt-search" data-for="${name}" placeholder="Buscar…">` : ''}<div class="opts ${searchable ? 'scroll' : ''}" data-name="${name}">${list}</div>`;
  }
  async function openEditor(blockId = null, spec = null) {
    const block = blockId ? state.panel.blocos.find((b) => b.id === blockId) : null;
    spec = JSON.parse(JSON.stringify(spec || block?.especificacao || blankSpec()));
    const c = await ensureCatalog(spec.base);
    if (!c) { toast('Aguarde o dicionário da base carregar.'); return; }
    state.editing = { blockId, base: spec.base };
    el.editorTitle.textContent = `${block ? 'Editar bloco' : 'Novo bloco'} · ${c.base.nome_curto}`;
    const grouping = c.dimensoes.filter((d) => d.agrupa);
    const filterValues = (field) => spec.filtros.find((f) => f.campo === field)?.valores || [];
    const dimSelect = (name, value) => `<select name="${name}"><option value="">— nenhum —</option>${grouping.map((d) => `<option value="${d.id}" ${value === d.id ? 'selected' : ''}>${escapeHtml(d.rotulo)}</option>`).join('')}</select>`;
    const filterDims = c.dimensoes.filter((d) => d.id !== 'mes' && d.tipo !== 'mes');
    const filterHtml = filterDims.map((d) => {
      if (d.tipo === 'intervalo') {
        const range = spec.filtros.find((f) => f.campo === d.id);
        return `<div class="ed-filter"><h4>${escapeHtml(d.rotulo)}</h4><div class="inline"><input type="number" name="int_min:${d.id}" min="0" max="120" placeholder="de" value="${range ? range.min : ''}"><input type="number" name="int_max:${d.id}" min="0" max="120" placeholder="até" value="${range && range.max < 200 ? range.max : ''}"></div></div>`;
      }
      const items = c.valores[d.id] || [];
      if (!items.length) return '';
      return `<div class="ed-filter ${items.length > 12 ? 'wide' : ''}"><h4>${escapeHtml(d.rotulo)}</h4>${optionList(d.id, items, filterValues(d.id), 'checkbox', items.length > 12)}</div>`;
    }).join('');
    el.editorBody.innerHTML = `
      <section class="ed-row four">
        <div><h4>Medidas</h4>${optionList('medidas', c.medidas, spec.medidas)}</div>
        <div><h4>Linhas</h4>${dimSelect('linhas', spec.linhas[0] || '')}<h4>Colunas / séries</h4>${dimSelect('colunas', spec.colunas[0] || '')}</div>
        <div><h4>Cálculo sobre a medida</h4><select name="transformacao">${c.transformacoes.map((t) => `<option value="${t.id}" ${(spec.transformacao || '') === t.id ? 'selected' : ''}>${escapeHtml(t.rotulo)}</option>`).join('')}</select>
          <p class="ed-hint">% do total e acumulado valem para contagens; variação e acumulado pedem linhas por mês.</p></div>
        <div><h4>Visual</h4><select name="visual">${c.visuais.map((v) => `<option value="${v.id}" ${spec.visual.tipo === v.id ? 'selected' : ''}>${escapeHtml(v.rotulo)}</option>`).join('')}</select>
          <h4>Destaque na tabela</h4><select name="destaque">${(c.destaques || []).map((d) => `<option value="${d.id}" ${(spec.visual.destaque || '') === d.id ? 'selected' : ''}>${escapeHtml(d.rotulo)}</option>`).join('')}</select>
          <h4>Ordem e limite</h4><div class="inline"><select name="ordenar"><option value="">natural</option><option value="desc" ${spec.visual.ordenar === 'desc' ? 'selected' : ''}>maiores primeiro</option><option value="asc" ${spec.visual.ordenar === 'asc' ? 'selected' : ''}>menores primeiro</option></select><input type="number" name="limite" min="0" max="50" value="${spec.visual.limite || 0}" title="0 = todas"></div></div>
      </section>
      <section class="ed-filters"><h3>Filtros</h3><div class="ed-filter-grid">${filterHtml}</div></section>`;
    el.editorBody.dataset.recorte = JSON.stringify(spec.recorte);
    el.editorBody.dataset.base = spec.base;
    // Guarda os nomes amigáveis ("Influenza (gripe)") para mantê-los se a seleção não mudar.
    el.editorBody.dataset.rotulos = JSON.stringify(spec.filtros.filter((f) => f.rotulo).map((f) => ({ campo: f.campo, valores: [...f.valores].sort(), rotulo: f.rotulo })));
    el.editorError.textContent = '';
    el.editorDialog.showModal();
  }
  function readEditor() {
    const form = el.editorForm; const get = (n) => Array.from(form.querySelectorAll(`input[name="${CSS.escape(n)}"]:checked`)).map((i) => i.value);
    const baseId = el.editorBody.dataset.base; const c = state.catalogs[baseId];
    const named = JSON.parse(el.editorBody.dataset.rotulos || '[]');
    const filtros = [];
    for (const d of c.dimensoes) {
      if (d.id === 'mes' || d.tipo === 'mes') continue;
      if (d.tipo === 'intervalo') {
        const min = form.querySelector(`[name="int_min:${d.id}"]`)?.value ?? ''; const max = form.querySelector(`[name="int_max:${d.id}"]`)?.value ?? '';
        if (min !== '' || max !== '') filtros.push({ campo: d.id, min: Number(min || 0), max: max === '' ? 200 : Number(max) });
        continue;
      }
      const v = get(d.id); if (!v.length) continue;
      const item = { campo: d.id, valores: v };
      const keep = named.find((n) => n.campo === d.id && JSON.stringify(n.valores) === JSON.stringify([...v].sort()));
      if (keep) item.rotulo = keep.rotulo;
      filtros.push(item);
    }
    const linhas = form.querySelector('[name="linhas"]').value; const colunas = form.querySelector('[name="colunas"]').value;
    return { versao_spec: 1, base: baseId, recorte: JSON.parse(el.editorBody.dataset.recorte), linhas: linhas ? [linhas] : [], colunas: colunas ? [colunas] : [], medidas: get('medidas'), filtros,
      transformacao: form.querySelector('[name="transformacao"]').value,
      visual: { tipo: form.querySelector('[name="visual"]').value, ordenar: form.querySelector('[name="ordenar"]').value, limite: Number(form.querySelector('[name="limite"]').value || 0), destaque: form.querySelector('[name="destaque"]')?.value || '' } };
  }
  async function applyEditor() {
    const spec = readEditor();
    const apply = $('editorApply'); apply.disabled = true; apply.textContent = 'Validando…'; el.editorError.textContent = '';
    try {
      const blockId = state.editing?.blockId;
      let block = blockId ? state.panel.blocos.find((b) => b.id === blockId) : null;
      const result = await runSpec(spec, () => { apply.textContent = 'Calculando…'; }, block ? panelFiltersFor(block) : state.panelFilters.map(({ campo, valores, rotulo }) => ({ campo, valores, rotulo })));
      if (block) Object.assign(block, { especificacao: result.especificacao, titulo: result.titulo, resultado: result, erro: null, proprio: !sameRecorte(result.especificacao.recorte, state.panel.recorte), compararProprio: ownCompare(result.especificacao) });
      else { block = { id: uid(), especificacao: result.especificacao, titulo: result.titulo, pedido: '', largura: defaultWidth(result.especificacao), resultado: result, vista: 'grafico', proprio: false }; state.panel.blocos.push(block); }
      el.editorDialog.close(); renderBlocks(); saveDraft(); closeInterpretation();
    } catch (error) {
      el.editorError.textContent = error.message;
    } finally { apply.disabled = false; apply.textContent = 'Aplicar'; }
  }

  // ---------------------------------------------------------------- modelos, painéis e especificação
  function templateCards() {
    return (state.catalog?.modelos || []).map((t) => `<button type="button" class="template-card" data-template="${escapeHtml(t.id)}" style="--c:${escapeHtml(state.catalog?.base?.cor || BASE_COLOR)}"><span class="tpl-head">${chartIconHtml(t.blocos.map((b) => b.visual?.tipo))}</span><strong>${escapeHtml(t.nome)}</strong><span>${escapeHtml(t.descricao)}</span><em>${t.blocos.length} blocos</em></button>`).join('');
  }
  function renderTemplates() { el.emptyTemplates.innerHTML = templateCards(); }
  function useTemplate(id) {
    const template = (state.catalog?.modelos || []).find((t) => t.id === id); if (!template) return;
    if (!state.panel.blocos.length) { state.panel.nome = template.nome; el.panelName.value = template.nome; }
    for (const part of template.blocos) {
      const spec = { versao_spec: 1, base: state.base, recorte: { ...state.panel.recorte }, linhas: part.linhas, colunas: part.colunas, medidas: part.medidas, filtros: part.filtros, transformacao: part.transformacao || '', visual: { tipo: part.visual.tipo, ordenar: part.visual.ordenar || '', limite: part.visual.limite || 0 } };
      state.panel.blocos.push({ id: uid(), especificacao: spec, titulo: '', pedido: `modelo: ${template.nome}`, largura: normalizeWidth(part.largura, spec), vista: 'grafico', proprio: false });
    }
    renderBlocks();
    state.panel.blocos.filter((b) => !b.resultado && !b.erro).forEach(enqueue);
    if (el.listDialog.open) el.listDialog.close();
    saveDraft();
  }
  function showTemplatesDialog() {
    el.listTitle.textContent = 'Modelos prontos';
    el.listSubtitle.textContent = 'Um relatório pronto vira um painel: cada bloco é uma especificação que você pode editar.';
    el.listBody.innerHTML = `<div class="template-cards">${templateCards()}</div>`;
    el.listDialog.showModal();
  }
  async function showPanelsDialog() {
    el.listTitle.textContent = 'Painéis salvos';
    el.listSubtitle.textContent = 'Ficam em uploads/.cache/studio/paineis, na biblioteca deste computador.';
    el.listBody.innerHTML = '<p class="muted">Carregando…</p>';
    el.listDialog.showModal();
    try {
      const data = await api('studio_panel_list');
      el.listBody.innerHTML = data.paineis.length ? `<ul class="panel-list">${data.paineis.map((p) => `<li><button type="button" data-open-panel="${escapeHtml(p.id)}"><strong>${escapeHtml(p.nome)}</strong><span>${p.blocos} blocos · ${escapeHtml(p.recorte?.municipio_nome || '')} · ${escapeHtml(periodText(p.recorte || { meses: [] }))} · ${new Date(p.atualizado_em * 1000).toLocaleString('pt-BR')}</span></button><button type="button" class="del" data-del-panel="${escapeHtml(p.id)}" title="Excluir painel">×</button></li>`).join('')}</ul>` : '<p class="muted">Nenhum painel salvo ainda.</p>';
    } catch (error) { el.listBody.innerHTML = `<p class="interp-error">${escapeHtml(error.message)}</p>`; }
  }
  // ---------------------------------------------------------------- tela inicial (Seus painéis)
  function ago(seconds) {
    const diff = Math.max(0, Date.now() / 1000 - Number(seconds || 0));
    if (diff < 60) return 'agora há pouco';
    if (diff < 3600) return `há ${Math.round(diff / 60)} min`;
    if (diff < 86400) return `há ${Math.round(diff / 3600)} h`;
    if (diff < 2 * 86400) return 'ontem';
    if (diff < 30 * 86400) return `há ${Math.round(diff / 86400)} dias`;
    return new Date(seconds * 1000).toLocaleDateString('pt-BR');
  }
  // Ícone do modelo pronto: o tipo de gráfico que mais aparece nele (sem contar indicadores e textos).
  const CHART_ICONS = {
    barras: '<path d="M4 20h16"/><rect x="5.5" y="11" width="3" height="7" rx="1"/><rect x="10.5" y="6" width="3" height="12" rx="1"/><rect x="15.5" y="9" width="3" height="9" rx="1"/>',
    barras_horizontais: '<path d="M4 4v16"/><rect x="6" y="5.5" width="12" height="3" rx="1"/><rect x="6" y="10.5" width="8" height="3" rx="1"/><rect x="6" y="15.5" width="10" height="3" rx="1"/>',
    combinado: '<path d="M4 20h16"/><rect x="5.5" y="12" width="3" height="6" rx="1"/><rect x="10.5" y="9" width="3" height="9" rx="1"/><rect x="15.5" y="11" width="3" height="7" rx="1"/><path d="m5 8 5-3 4 2 5-3"/>',
    linha: '<path d="M4 20h16M4 4v16"/><path d="m7 15 4-5 3 3 5-7"/>',
    rosca: '<circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="3.5"/><path d="M12 4.5V8.5M19.5 12h-4"/>',
    tabela: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 10h16M4 14.5h16M10 10v9"/>',
    mapa: '<path d="m9 5-5 2v12l5-2 6 2 5-2V5l-5 2-6-2zM9 5v12M15 7v12"/>',
    indicador: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M8 15v-3M12 15V9M16 15v-5"/>',
  };
  const ICON_OF = { barras_empilhadas: 'barras', area: 'linha', texto: 'indicador' };
  function chartIconHtml(types) {
    const counts = new Map();
    types.forEach((t) => { const key = ICON_OF[t] || t; if (key !== 'indicador' && CHART_ICONS[key]) counts.set(key, (counts.get(key) || 0) + 1); });
    const top = [...counts].sort((a, b) => b[1] - a[1])[0]?.[0] || 'indicador';
    return `<span class="tpl-icon" aria-hidden="true"><svg viewBox="0 0 24 24">${CHART_ICONS[top]}</svg></span>`;
  }
  function thumbHtml(layout) {
    return `<span class="tpl-thumb" aria-hidden="true">${(layout || []).slice(0, 12).map((b) => `<i style="--s:${b.largura || 6}" class="${escapeHtml(b.tipo || 'barras')}"></i>`).join('') || '<i style="--s:12" class="vazio"></i>'}</span>`;
  }
  function baseChips(ids) {
    return (ids || []).map((id) => { const b = state.bases.find((x) => x.id === id); return `<span class="base-chip" style="--c:${escapeHtml(b?.cor || BASE_COLOR)}">${escapeHtml(b?.nome_curto || id)}</span>`; }).join('');
  }
  function draftLayout() {
    const first = state.panel.paginas?.[0]?.id;
    return state.panel.blocos.filter((b) => !first || !b.pagina || b.pagina === first).map((b) => (isText(b) ? { largura: 12, tipo: 'texto' } : { largura: b.largura || defaultWidth(b.especificacao), tipo: b.vista === 'tabela' ? 'tabela' : b.especificacao.visual.tipo }));
  }
  let homeTplArea = '';
  let homePanelsCache = [];
  function drawHomePanels() {
    const query = fold(el.homeSearch.value.trim());
    const list = homePanelsCache.filter((p) => !query || fold(`${p.nome} ${p.recorte?.municipio_nome || ''}`).includes(query));
    el.homeCount.textContent = homePanelsCache.length ? String(homePanelsCache.length) : '';
    const cards = [];
    if (!query) {
      cards.push(`<button type="button" class="panel-card new-card" data-home="new"><span class="nc-plus" aria-hidden="true">+</span><strong>Painel em branco</strong><span>Comece pelo assistente, pelos menus ou por um modelo.</span></button>`);
      if (state.panel.blocos.length) {
        const saved = state.panel.id && homePanelsCache.find((p) => p.id === state.panel.id);
        const bases = [...new Set(state.panel.blocos.filter((b) => !isText(b)).map((b) => b.especificacao.base))];
        cards.push(`<article class="panel-card draft-card" style="--accent:${escapeHtml(accentOf(bases[0]))}">
          <button type="button" class="pc-open" data-home="draft">${thumbHtml(draftLayout())}
            <span class="pc-tag">${saved ? 'Em edição' : 'Rascunho não salvo'}</span>
            <strong>${escapeHtml(el.panelName.value || state.panel.nome)}</strong>
            <span class="pc-meta">${escapeHtml(state.panel.recorte?.municipio_nome || '')}${state.panel.recorte ? ` · ${escapeHtml(periodText(state.panel.recorte))}` : ''}</span>
            <span class="pc-bases">${baseChips(bases)}</span>
            <em>${state.panel.blocos.length} ${state.panel.blocos.length === 1 ? 'bloco' : 'blocos'} · continuar de onde parou</em>
          </button></article>`);
      }
    }
    for (const p of list) {
      cards.push(`<article class="panel-card" style="--accent:${escapeHtml(accentOf(p.bases?.[0]))}">
        <button type="button" class="pc-open" data-home-open="${escapeHtml(p.id)}" title="Abrir “${escapeHtml(p.nome)}”">${thumbHtml(p.layout)}
          <strong>${escapeHtml(p.nome)}</strong>
          <span class="pc-meta">${escapeHtml(p.recorte?.municipio_nome || '')}${p.recorte ? ` · ${escapeHtml(periodText(p.recorte))}` : ''}</span>
          <span class="pc-bases">${baseChips(p.bases)}</span>
          <em>${p.blocos} ${p.blocos === 1 ? 'bloco' : 'blocos'}${p.paginas > 1 ? ` · ${p.paginas} páginas` : ''} · salvo ${escapeHtml(ago(p.atualizado_em))}</em>
        </button>
        <div class="pc-actions"><button type="button" data-home-dup="${escapeHtml(p.id)}" title="Duplicar painel">Duplicar</button><button type="button" class="danger" data-home-del="${escapeHtml(p.id)}" title="Excluir painel">Excluir</button></div>
      </article>`);
    }
    if (query && !list.length) cards.push('<p class="muted home-empty">Nenhum painel com esse nome.</p>');
    else if (!homePanelsCache.length) cards.push('<div class="home-hint"><strong>Nenhum painel salvo ainda.</strong><span>Monte um painel e clique em “Salvar painel”: ele aparece aqui para você abrir, duplicar ou excluir.</span></div>');
    el.homePanels.innerHTML = cards.join('');
  }
  function drawHomeTemplates() {
    const areas = [...new Set(state.bases.filter((b) => b.modelos?.length).map((b) => b.categoria || 'Outras'))];
    el.homeTplFilter.innerHTML = ['', ...areas].map((a) => `<button type="button" role="tab" aria-selected="${a === homeTplArea}" data-tpl-area="${escapeHtml(a)}">${escapeHtml(a || 'Todas')}</button>`).join('');
    el.homeTemplates.innerHTML = state.bases.filter((b) => b.modelos?.length && (!homeTplArea || (b.categoria || 'Outras') === homeTplArea)).flatMap((b) => b.modelos.map((t) => `
      <button type="button" class="template-card" data-home-template="${escapeHtml(b.id)}|${escapeHtml(t.id)}" style="--c:${escapeHtml(b.cor || BASE_COLOR)}">
        <span class="tpl-head">${chartIconHtml((t.layout || []).map((x) => x.tipo))}<span class="base-chip" style="--c:${escapeHtml(b.cor || BASE_COLOR)}">${escapeHtml(b.nome_curto || b.nome)}</span></span>
        <strong>${escapeHtml(t.nome)}</strong><span>${escapeHtml(t.descricao)}</span><em>${t.blocos} blocos</em></button>`)).join('');
  }
  // Modelo pronto: antes de abrir, a pessoa escolhe o ano e os meses, só entre os que a base tem.
  const tpl = { base: null, id: null, year: null, available: [], published: null, selected: new Set(), request: 0 };
  async function openTemplateRecorte(baseId, tplId) {
    const base = state.bases.find((b) => b.id === baseId); const model = base?.modelos?.find((t) => t.id === tplId);
    if (!base || !model) return;
    const recorte = readRecorte();
    const thisYear = new Date().getFullYear(); const first = Math.min(thisYear, Number(base.primeiro_ano) || FIRST_YEAR);
    Object.assign(tpl, { base, id: tplId, selected: new Set() });
    $('tplTitle').textContent = model.nome;
    $('tplSub').textContent = `${base.nome_curto || base.nome} · ${model.blocos} blocos. Escolha o período que o painel vai mostrar.`;
    $('tplPlace').textContent = `${recorte.municipio_nome || 'Município do painel'} · ${recorte.uf}`;
    const years = Array.from({ length: thisYear - first + 1 }, (_, i) => thisYear - i);
    $('tplYear').innerHTML = years.map((y) => `<option>${y}</option>`).join('');
    $('tplYear').value = String(years.includes(recorte.ano) ? recorte.ano : thisYear);
    $('tplError').textContent = '';
    $('tplDialog').showModal();
    await loadTemplateMonths(recorte.ano === Number($('tplYear').value) ? recorte.meses : null);
  }
  async function loadTemplateMonths(keep) {
    const year = Number($('tplYear').value); const ticket = ++tpl.request;
    tpl.year = year;
    $('tplOpen').disabled = true; $('tplMonths').classList.add('is-loading');
    $('tplNote').textContent = 'Conferindo quais meses já têm dados…';
    drawTemplateMonths();
    let catalog = null;
    try { catalog = await fetchCatalog(tpl.base.id, { ...readRecorte(), ano: year }); } catch (_) { catalog = null; }
    if (ticket !== tpl.request) return;  // a pessoa trocou o ano no meio
    const now = new Date(); const thisYear = now.getFullYear();
    const all = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
    tpl.published = catalog?.meses_publicados || null;
    tpl.available = tpl.published ? tpl.published.slice() : all.filter((m) => year < thisYear || m <= now.getMonth() + 1);
    const wanted = (keep || []).filter((m) => tpl.available.includes(m));
    tpl.selected = new Set(wanted.length ? wanted : tpl.available);
    $('tplMonths').classList.remove('is-loading');
    $('tplNote').textContent = !tpl.available.length ? `Ainda não há dados de ${year} nesta base. Escolha outro ano.`
      : tpl.published ? `Com dados em ${year}: ${monthRange(tpl.published)}. Os meses sem dados ficam bloqueados.`
      : `Os meses com dados de ${year} aparecem depois do primeiro cálculo desta base; mês sem arquivo publicado entra como “não publicado”, nunca como zero.`;
    drawTemplateMonths();
  }
  function drawTemplateMonths() {
    $('tplMonths').innerHTML = MONTHS.map((m, i) => {
      const value = i + 1; const ok = tpl.available.includes(value); const on = ok && tpl.selected.has(value);
      return `<button type="button" class="tpl-month${on ? ' on' : ''}" data-tm="${value}" aria-pressed="${on}" ${ok ? '' : 'disabled title="Sem dados publicados neste mês"'}>${m}</button>`;
    }).join('');
    const n = tpl.selected.size;
    $('tplOpen').disabled = !n;
    $('tplOpen').textContent = n ? `Abrir modelo · ${monthRange([...tpl.selected].sort((a, b) => a - b))}/${tpl.year}` : 'Abrir modelo';
  }
  $('tplYear').addEventListener('change', () => loadTemplateMonths([...tpl.selected]));
  $('tplMonths').addEventListener('click', (event) => {
    const chip = event.target.closest('[data-tm]'); if (!chip || chip.disabled) return;
    const value = Number(chip.dataset.tm);
    if (tpl.selected.has(value)) tpl.selected.delete(value); else tpl.selected.add(value);
    drawTemplateMonths();
  });
  document.querySelector('.tpl-quick').addEventListener('click', (event) => {
    const q = event.target.closest('[data-tq]')?.dataset.tq; if (!q) return;
    const pick = { all: tpl.available, last3: tpl.available.slice(-3), s1: tpl.available.filter((m) => m <= 6), s2: tpl.available.filter((m) => m > 6), clear: [] }[q];
    tpl.selected = new Set(pick); drawTemplateMonths();
  });
  $('tplOpen').addEventListener('click', async () => {
    const months = [...tpl.selected].sort((a, b) => a - b);
    if (!months.length) { $('tplError').textContent = 'Escolha pelo menos um mês.'; return; }
    const { base, id, year, published } = tpl;
    $('tplDialog').close();
    startBlank();
    if (base.id !== state.base) { el.baseSelect.value = base.id; await changeBase(base.id); }
    fillYears(year);
    await refreshCatalog();
    buildMonthPop(months, published || state.catalog?.meses_publicados || null);
    updateMonthToggle();
    state.panel.recorte = readRecorte();
    try { localStorage.setItem(RECORTE_KEY, JSON.stringify(state.panel.recorte)); } catch (_) {}
    goEditor(); useTemplate(id);
  });
  async function renderHome() {
    drawHomeTemplates();
    drawHomePanels();
    try { homePanelsCache = (await api('studio_panel_list')).paineis; }
    catch (error) { homePanelsCache = []; toast(error.message); }
    drawHomePanels();
  }
  function route() {
    const editor = location.hash === '#painel';
    el.home.hidden = editor; el.editor.hidden = !editor;
    document.body.classList.toggle('studio-at-home', !editor);
    if (editor) {
      setSetup(!state.panel.blocos.length);
      if (state.deferred) { state.deferred = false; el.blocks.innerHTML = ''; renderBlocks(); state.panel.blocos.forEach(enqueue); }
      else renderBlocks();
    } else { closeMenu(); renderHome(); }
    window.scrollTo(0, 0);
  }
  function goEditor() { if (location.hash === '#painel') route(); else location.hash = '#painel'; }
  function goHome() { if (location.hash === '#inicio') route(); else location.hash = '#inicio'; }
  function draftIsUnsaved() { return state.panel.blocos.length > 0 && !state.panel.id; }
  function startBlank() {
    state.deferred = false;
    state.page = null;
    state.panel = { id: null, nome: 'Novo painel', recorte: state.panel.recorte, paginas: null, blocos: [] };
    state.panelFilters = []; renderPanelFilters(); setRefining(null); closeInterpretation();
    el.panelName.value = state.panel.nome; el.blocks.innerHTML = ''; renderBlocks(); saveDraft();
  }
  async function homeAction(target) {
    if (target.dataset.home === 'new') {
      if (draftIsUnsaved() && !confirm('O rascunho atual ainda não foi salvo e será substituído por um painel em branco. Continuar?')) return;
      startBlank(); goEditor(); setTimeout(() => el.askInput.focus(), 60); return;
    }
    if (target.dataset.home === 'draft') { goEditor(); return; }
    if (target.dataset.homeOpen) {
      if (draftIsUnsaved() && !confirm('O rascunho atual ainda não foi salvo e será substituído. Abrir este painel mesmo assim?')) return;
      state.deferred = false;
      await openPanel(target.dataset.homeOpen); goEditor(); return;
    }
    if (target.dataset.homeTemplate) {
      const [baseId, tplId] = target.dataset.homeTemplate.split('|');
      if (draftIsUnsaved() && !confirm('O rascunho atual ainda não foi salvo e será substituído pelo modelo. Continuar?')) return;
      openTemplateRecorte(baseId, tplId); return;
    }
    if (target.dataset.homeDup) {
      try {
        const { painel } = await api('studio_panel_get', { id: target.dataset.homeDup });
        await api('studio_panel_save', { painel: { ...painel, id: null, nome: `${painel.nome} (cópia)`.slice(0, 80) } });
        toast('Cópia criada.'); renderHome();
      } catch (error) { toast(error.message); }
      return;
    }
    if (target.dataset.homeDel) {
      const panel = homePanelsCache.find((p) => p.id === target.dataset.homeDel);
      if (!confirm(`Excluir o painel “${panel?.nome || ''}”? Esta ação não pode ser desfeita.`)) return;
      try {
        await api('studio_panel_delete', { id: target.dataset.homeDel });
        if (state.panel.id === target.dataset.homeDel) state.panel.id = null;
        toast('Painel excluído.'); renderHome();
      } catch (error) { toast(error.message); }
      return;
    }
    if (target.dataset.tplArea !== undefined) { homeTplArea = target.dataset.tplArea; drawHomeTemplates(); }
  }
  async function loadPanelData(painel, id = null) {
    state.panelFilters = (painel.filtros || []).map((f) => ({ ...f, fixo: true, origem: 'painel', base: f.base || state.base }));
    renderPanelFilters();
    state.page = null;
    state.panel = { id, nome: painel.nome || 'Painel importado', recorte: painel.recorte, paginas: painel.paginas, blocos: (painel.blocos || []).map((b) => (isText(b) ? { ...b } : { ...b, especificacao: { base: 'pni-residentes', transformacao: '', ...b.especificacao }, vista: 'grafico', proprio: !sameRecorte(b.especificacao.recorte, painel.recorte) })) };
    el.panelName.value = state.panel.nome;
    if (painel.recorte) {
      if (el.uf.value !== painel.recorte.uf) { el.uf.value = painel.recorte.uf; await loadMunicipalities(painel.recorte.uf, painel.recorte.municipio); }
      el.mun.value = painel.recorte.municipio; el.ano.value = String(painel.recorte.ano);
      buildMonthPop(painel.recorte.meses, state.catalog?.meses_publicados || null); updateMonthToggle();
    }
    if (el.listDialog.open) el.listDialog.close();
    el.blocks.innerHTML = ''; renderBlocks(); state.panel.blocos.forEach(enqueue); saveDraft();
  }
  async function openPanel(id) {
    try {
      const { painel } = await api('studio_panel_get', { id });
      await loadPanelData(painel, painel.id);
      toast(`Painel “${painel.nome}” aberto.`);
    } catch (error) { toast(error.message); }
  }
  function exportPanel() {
    const data = { formato: 'tabulastudio-painel', versao: 2, exportado_em: new Date().toISOString(), nome: el.panelName.value.trim() || 'Painel', recorte: state.panel.recorte, paginas: state.panel.paginas, blocos: state.panel.blocos.map(stripBlock), filtros: fixedFilters() };
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const link = document.createElement('a'); link.href = URL.createObjectURL(blob);
    link.download = `${(data.nome).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase() || 'painel'}.tabulastudio.json`;
    document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(link.href), 2000);
    toast('Arquivo do painel baixado. Quem receber pode importar no próprio TabulaStudio.');
  }
  async function importPanel(file) {
    try {
      if (file.size > 2 * 1024 * 1024) throw new Error('O arquivo é grande demais para um painel.');
      const data = JSON.parse(await file.text());
      if (data?.formato !== 'tabulastudio-painel' || !Array.isArray(data.blocos)) throw new Error('Este arquivo não é um painel do TabulaStudio.');
      if (state.panel.blocos.length && !confirm('Substituir o painel atual pelo painel importado?')) return;
      state.deferred = false;
      await loadPanelData(data, null); goEditor();
      toast(`Painel “${data.nome}” importado. Clique em Salvar para guardá-lo na biblioteca.`);
    } catch (error) { toast(error.message.startsWith('Unexpected') ? 'O arquivo não é um JSON válido.' : error.message); }
  }
  async function savePanel() {
    state.panel.nome = el.panelName.value.trim() || 'Painel sem nome';
    try {
      const { painel } = await api('studio_panel_save', { painel: { id: state.panel.id, nome: state.panel.nome, recorte: state.panel.recorte, filtros: fixedFilters(), paginas: state.panel.paginas,
        blocos: state.panel.blocos.map((b) => ({ ...(isText(b) ? { id: b.id, tipo: 'texto', titulo: b.titulo, texto: b.texto, largura: b.largura, pagina: b.pagina } : { id: b.id, especificacao: b.especificacao, titulo: b.titulo, pedido: b.pedido, largura: b.largura, pagina: b.pagina }), ...(validHeight(b.altura) ? { altura: b.altura } : {}) })) } });
      state.panel.id = painel.id; saveDraft(); toast('Painel salvo na biblioteca local.');
    } catch (error) { toast(error.message); }
  }
  function newPanel() {
    if (state.panel.blocos.length && !confirm('Começar um painel novo? O painel atual continua salvo se você já tiver clicado em Salvar.')) return;
    state.page = null;
    state.panel = { id: null, nome: 'Novo painel', recorte: state.panel.recorte, paginas: null, blocos: [] };
    state.panelFilters = []; renderPanelFilters(); setRefining(null); closeInterpretation();
    el.panelName.value = state.panel.nome; el.blocks.innerHTML = ''; renderBlocks(); saveDraft(); setSetup(true);
  }
  let specTarget = null;  // bloco sendo editado como texto (null = novo bloco)
  function showSpec(block) {
    specTarget = block?.id || null;
    const catalog = state.catalog;
    const template = `# Uma linha por item. Palavras: base, local, período, linhas, colunas, medidas, cálculo, filtro, visual.\nlinhas    Mês\nmedidas   ${catalog?.medidas.find((m) => m.tipo === 'soma')?.rotulo || ''}\nvisual    linha`;
    el.specDsl.value = block ? (block.resultado?.dsl || '') : template;
    el.specJson.textContent = block ? JSON.stringify(block.especificacao, null, 2) : '(o JSON aparece depois de aplicar)';
    el.specTitle.textContent = block ? 'Especificação do bloco' : 'Novo bloco em linguagem simplificada';
    el.specError.textContent = '';
    el.specDialog.showModal();
    el.specDsl.focus();
  }
  async function applySpecText() {
    const block = specTarget ? state.panel.blocos.find((b) => b.id === specTarget) : null;
    const button = $('specApply'); button.disabled = true; el.specError.textContent = '';
    try {
      const current = block?.especificacao || blankSpec();
      const data = await api('studio_parse_dsl', { texto: el.specDsl.value, especificacao: current, base: current.base, recorte: current.recorte });
      const spec = data.especificacao;
      if (block) { Object.assign(block, { especificacao: spec, titulo: data.titulo, proprio: !sameRecorte(spec.recorte, state.panel.recorte), compararProprio: ownCompare(spec) }); enqueue(block); renderBlocks(); }
      else { const created = { id: uid(), especificacao: spec, titulo: data.titulo, pedido: '', largura: defaultWidth(spec), vista: 'grafico', proprio: !sameRecorte(spec.recorte, state.panel.recorte), compararProprio: ownCompare(spec) }; state.panel.blocos.push(created); renderBlocks(); enqueue(created); }
      saveDraft(); el.specDialog.close();
      if (data.notas?.length) toast(data.notas[0]);
    } catch (error) { el.specError.textContent = error.message; }
    finally { button.disabled = false; }
  }
  function addTextBlock() {
    const block = { id: uid(), tipo: 'texto', titulo: 'Nova seção', texto: '', largura: 12, editando: true };
    state.panel.blocos.push(block); renderBlocks(); saveDraft();
    document.getElementById(`b-${block.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
  // Menu "Mais" do painel
  let panelMenuEl = null;
  function closePanelMenu() { panelMenuEl?.remove(); panelMenuEl = null; }
  function openPanelMenu(button) {
    closePanelMenu();
    panelMenuEl = document.createElement('div'); panelMenuEl.className = 'block-menu';
    panelMenuEl.innerHTML = `<button type="button" data-panel-act="print">Imprimir / salvar em PDF</button><button type="button" data-panel-act="export">Exportar arquivo do painel</button><button type="button" data-panel-act="import">Importar arquivo de painel…</button>`;
    document.body.append(panelMenuEl);
    const rect = button.getBoundingClientRect();
    panelMenuEl.style.left = `${Math.max(12, Math.min(window.innerWidth - 260, rect.right - 240))}px`;
    panelMenuEl.style.top = `${rect.bottom + window.scrollY + 4}px`;
  }

  // Redimensionar: a alça do canto mostra um contorno com o tamanho novo e aplica ao soltar.
  let resizing = null;
  el.blocks.addEventListener('pointerdown', (event) => {
    const handle = event.target.closest('.resize-handle'); if (!handle || event.button !== 0) return;
    const node = handle.closest('.block'); const block = state.panel.blocos.find((b) => b.id === node?.dataset.id); if (!block) return;
    event.preventDefault(); handle.setPointerCapture(event.pointerId);
    const gap = parseFloat(getComputedStyle(el.blocks).columnGap) || 16;
    const colW = (el.blocks.clientWidth - gap * 11) / 12;
    const rect = node.getBoundingClientRect(); const body = node.querySelector('.block-body,.text-body');
    const ghost = document.createElement('div'); ghost.className = 'resize-ghost'; ghost.innerHTML = '<span></span>';
    node.append(ghost); node.classList.add('is-resizing');
    resizing = { block, node, handle, ghost, gap, colW, x: event.clientX, y: event.clientY, rectW: rect.width, rectH: rect.height, bodyH: body ? body.getBoundingClientRect().height : rect.height, span: block.largura, height: null, moved: false };
    moveResize(event);
  });
  function moveResize(event) {
    const r = resizing; if (!r) return;
    const dx = event.clientX - r.x; const dy = event.clientY - r.y;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) r.moved = true;
    r.newSpan = Math.max(3, Math.min(12, Math.round((r.rectW + dx + r.gap) / (r.colW + r.gap))));
    r.height = Math.abs(dy) > 3 ? Math.max(MIN_HEIGHT, Math.min(MAX_HEIGHT, Math.round(r.bodyH + dy))) : null;
    const width = r.colW * r.newSpan + r.gap * (r.newSpan - 1);
    r.ghost.style.width = `${width}px`; r.ghost.style.height = `${Math.max(80, r.rectH + dy)}px`;
    r.ghost.firstChild.textContent = `${r.newSpan} de 12 colunas${r.height ? ` · ${r.height} px de altura` : ''}`;
  }
  document.addEventListener('pointermove', (event) => { if (resizing) moveResize(event); });
  function endResize(apply) {
    const r = resizing; if (!r) return; resizing = null;
    r.ghost.remove(); r.node.classList.remove('is-resizing');
    if (!apply || !r.moved) return;
    const changed = r.newSpan !== r.block.largura || (r.height && r.height !== r.block.altura);
    if (!changed) return;
    r.block.largura = r.newSpan; if (r.height) r.block.altura = r.height;
    renderBlocks(); saveDraft();
  }
  document.addEventListener('pointerup', () => endResize(true));
  document.addEventListener('pointercancel', () => endResize(false));
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && resizing) endResize(false); });
  el.blocks.addEventListener('dblclick', (event) => {
    if (!event.target.closest('.resize-handle')) return;
    const block = state.panel.blocos.find((b) => b.id === event.target.closest('.block')?.dataset.id);
    if (block?.altura) { delete block.altura; renderBlocks(); saveDraft(); }
  });

  // ---------------------------------------------------------------- eventos
  el.askForm.addEventListener('submit', (event) => { event.preventDefault(); const text = el.askInput.value.trim(); if (text) interpret(text); });
  el.manualButton.addEventListener('click', () => openEditor(null, state.pending?.especificacao || null));
  document.addEventListener('click', (event) => {
    // Clique numa categoria de gráfico/legenda/tabela: filtro cruzado.
    const category = event.target.closest('.block [data-code]');
    if (category && category.dataset.dim) {
      const node = category.closest('.block'); const block = state.panel.blocos.find((b) => b.id === node.dataset.id);
      if (block) openCategoryMenu(event, block, category.dataset.dim, category.dataset.code, category.dataset.label);
      return;
    }
    if (target0(event)?.dataset.cat) { handleCategoryAction(target0(event)); return; }
    if (!event.target.closest('.cat-menu')) closeCategoryMenu();
    const target = event.target.closest('button');
    if (!event.target.closest('.block-menu') && !target?.dataset.act?.startsWith('menu')) closeMenu();
    if (!event.target.closest('.slicer') && !target?.dataset.pfAdd) closeSlicer();
    // O menu ⋯ da página abre no mesmo clique que chega aqui: não pode ser fechado por ele.
    if (!target?.dataset.panelAct && !target?.dataset.pageAct && target?.id !== 'panelMore' && !event.target.closest('[data-page-menu]')) closePanelMenu();
    if (!target) return;
    if (target.dataset.panelAct) {
      const act = target.dataset.panelAct; closePanelMenu();
      if (act === 'print') window.print();
      if (act === 'export') exportPanel();
      if (act === 'import') $('importFile').click();
      return;
    }
    if (target.dataset.pfAdd) { if (slicerEl) closeSlicer(); else openSlicer(target); return; }
    if (target.dataset.slicer) { if (target.dataset.slicer === 'apply') applySlicer(); else closeSlicer(); return; }
    if (target.dataset.suggest) { el.askInput.value = target.dataset.suggest; interpret(target.dataset.suggest); return; }
    if (target.dataset.template) { useTemplate(target.dataset.template); return; }
    if (target.dataset.openPanel) { openPanel(target.dataset.openPanel); return; }
    if (target.dataset.delPanel) { if (confirm('Excluir este painel salvo? Esta ação não pode ser desfeita.')) api('studio_panel_delete', { id: target.dataset.delPanel }).then(showPanelsDialog).catch((e) => toast(e.message)); return; }
    if (target.dataset.pfRemove !== undefined) {
      const removed = state.panelFilters.splice(Number(target.dataset.pfRemove), 1)[0]; renderPanelFilters();
      refreshAfterFilters(removed?.origem);
      if (removed?.fixo) saveDraft();
      return;
    }
    if (target.dataset.pfClear) { clearPanelFilters(); return; }
    const act = target.dataset.act; if (!act) return;
    if (act === 'close-interp') { closeInterpretation(); return; }
    if (act === 'create') { acceptPending(); return; }
    if (act === 'adjust') { const spec = state.pending?.especificacao; const blockId = state.pending?.refining || null; closeInterpretation(); openEditor(blockId, spec); return; }
    if (act === 'manual') { closeInterpretation(); openEditor(); return; }
    if (act === 'stop-refine') { setRefining(null); return; }
    const owner = target.closest('.block-menu')?.dataset.block || target.closest('.block')?.dataset.id;
    const block = state.panel.blocos.find((b) => b.id === owner); if (!block) return;
    const node = document.getElementById(`b-${block.id}`);
    if (act === 'menu') { if (menuEl?.dataset.block === block.id) closeMenu(); else openMenu(target, block); return; }
    closeMenu();
    if (act === 'remove') { state.panel.blocos = state.panel.blocos.filter((b) => b !== block); state.panelFilters = state.panelFilters.filter((f) => f.origem !== block.id); renderPanelFilters(); if (state.refining === block.id) setRefining(null); renderBlocks(); saveDraft(); }
    else if (act === 'width') { block.largura = Number(target.dataset.width); renderBlocks(); saveDraft(); }
    else if (act === 'move-page') { const page = state.panel.paginas.find((p) => p.id === target.dataset.page); block.pagina = target.dataset.page; renderBlocks(); saveDraft(); toast(`Bloco movido para “${page?.nome || 'outra página'}”.`); }
    else if (act === 'toggle-view') { block.vista = block.vista === 'tabela' ? 'grafico' : 'tabela'; renderBlocks(); saveDraft(); }
    else if (act === 'edit') openEditor(block.id);
    else if (act === 'refine') { setRefining(block.id); window.scrollTo({ top: el.askForm.getBoundingClientRect().top + window.scrollY - 90, behavior: 'smooth' }); }
    else if (act === 'spec') showSpec(block);
    else if (act === 'csv') downloadCsv(block);
    else if (act === 'duplicate') { const copy = isText(block) ? { ...stripBlock(block), id: uid() } : { ...stripBlock(block), id: uid(), especificacao: JSON.parse(JSON.stringify(block.especificacao)), resultado: block.resultado }; state.panel.blocos.splice(state.panel.blocos.indexOf(block) + 1, 0, copy); renderBlocks(); saveDraft(); }
    else if (act === 'text-edit') { block.editando = true; drawBlock(node, block); }
    else if (act === 'text-cancel') { block.editando = false; drawBlock(node, block); }
    else if (act === 'text-save') { block.titulo = node.querySelector('.text-title').value.trim(); block.texto = node.querySelector('.text-input').value; block.editando = false; drawBlock(node, block); saveDraft(); }
    else if (act === 'retry' && node) enqueue(block);
    else if (act === 'drill-up') drillUp(block);
  });
  function clearPanelFilters() {
    if (!state.panelFilters.some((f) => !f.fixo)) return;
    state.panelFilters = state.panelFilters.filter((f) => f.fixo); renderPanelFilters(); refreshAfterFilters();
  }
  el.editorForm.addEventListener('submit', (event) => { if (event.submitter?.value === 'apply') { event.preventDefault(); applyEditor(); } });
  el.editorForm.addEventListener('input', (event) => {
    if (!event.target.classList.contains('opt-search')) return;
    const query = event.target.value.trim().toLowerCase();
    el.editorForm.querySelectorAll(`.opts[data-name="${event.target.dataset.for}"] .opt`).forEach((opt) => { opt.hidden = query && !opt.dataset.text.includes(query); });
  });
  $('openTemplates').addEventListener('click', showTemplatesDialog);
  $('openPanels').addEventListener('click', goHome);
  $('homeNew').addEventListener('click', () => homeAction({ dataset: { home: 'new' } }));
  $('homeImport').addEventListener('click', () => $('importFile').click());
  el.home.addEventListener('click', (event) => {
    const target = event.target.closest('[data-home],[data-home-open],[data-home-template],[data-home-dup],[data-home-del],[data-tpl-area]');
    if (target) homeAction(target);
  });
  el.homeSearch.addEventListener('input', drawHomePanels);
  el.basePicker.addEventListener('click', openBaseDialog);
  el.baseSearch.addEventListener('input', renderBaseList);
  el.baseSearch.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); el.baseList.querySelector('[data-pick-base]')?.click(); } });
  el.baseList.addEventListener('click', (event) => { const card = event.target.closest('[data-pick-base]'); if (card) pickBase(card.dataset.pickBase); });
  window.addEventListener('hashchange', route);
  el.setupAdd.addEventListener('click', () => {
    if (!el.setupPanel.hidden && !state.refining) { setSetup(false); return; }
    setSetup(true); el.askInput.focus();
  });
  $('composerClose').addEventListener('click', () => { if (state.refining) setRefining(null); closeInterpretation(); setSetup(false); });
  el.askInput.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !el.askInput.value && !state.pending && !state.refining) { event.stopPropagation(); setSetup(false); el.setupAdd.focus(); }
  });
  el.pageTabs.addEventListener('click', (event) => {
    const add = event.target.closest('[data-page-add]'); if (add) { addPage(); return; }
    const more = event.target.closest('[data-page-menu]'); if (more) { if (panelMenuEl) closePanelMenu(); else openPageMenu(more, more.dataset.pageMenu); return; }
    const tab = event.target.closest('[data-page]'); if (tab) switchPage(tab.dataset.page);
  });
  // Arrastar um bloco até a aba de outra página move o bloco para lá.
  el.pageTabs.addEventListener('dragover', (event) => {
    const tab = event.target.closest('[data-page-tab]'); if (!dragId || !tab || tab.dataset.pageTab === state.page) return;
    event.preventDefault(); el.pageTabs.querySelectorAll('.drop-on').forEach((n) => n.classList.remove('drop-on')); tab.classList.add('drop-on');
  });
  el.pageTabs.addEventListener('dragleave', (event) => { event.target.closest('[data-page-tab]')?.classList.remove('drop-on'); });
  el.pageTabs.addEventListener('drop', (event) => {
    const tab = event.target.closest('[data-page-tab]'); if (!dragId || !tab) return;
    event.preventDefault();
    const block = state.panel.blocos.find((b) => b.id === dragId); dragId = null;
    el.blocks.querySelectorAll('.dragging,.drop-before,.drop-after').forEach((n) => n.classList.remove('dragging', 'drop-before', 'drop-after'));
    if (!block || tab.dataset.pageTab === block.pagina) { renderPageTabs(); return; }
    block.pagina = tab.dataset.pageTab; renderBlocks(); saveDraft();
    toast(`Bloco movido para “${state.panel.paginas.find((p) => p.id === block.pagina)?.nome}”.`);
  });
  el.pageTabs.addEventListener('dblclick', (event) => { const tab = event.target.closest('[data-page]'); if (tab && tab.dataset.page === state.page) renamePage(tab.dataset.page); });
  document.addEventListener('click', (event) => {
    const item = event.target.closest('[data-page-act]'); if (!item) return;
    const id = item.dataset.id; const act = item.dataset.pageAct; closePanelMenu();
    if (act === 'rename') renamePage(id); else if (act === 'duplicate') duplicatePage(id); else if (act === 'left') movePage(id, -1); else if (act === 'right') movePage(id, 1); else if (act === 'delete') deletePage(id);
  });
  $('savePanel').addEventListener('click', savePanel);
  $('newPanel').addEventListener('click', newPanel);
  $('panelMore').addEventListener('click', (event) => { if (panelMenuEl) closePanelMenu(); else openPanelMenu(event.currentTarget); });
  $('undoPanel').addEventListener('click', undo);
  $('redoPanel').addEventListener('click', redo);
  $('addTextBlock').addEventListener('click', addTextBlock);
  $('writeSpec').addEventListener('click', () => showSpec(null));
  $('specApply').addEventListener('click', applySpecText);
  $('importFile').addEventListener('change', (event) => { const file = event.target.files?.[0]; event.target.value = ''; if (file) importPanel(file); });
  el.panelName.addEventListener('change', () => { state.panel.nome = el.panelName.value; saveDraft(); });
  el.baseSelect.addEventListener('change', () => changeBase(el.baseSelect.value));
  el.uf.addEventListener('change', async () => { await loadMunicipalities(el.uf.value, ''); state.compare = []; updateCompareToggle(); await refreshCatalog(); applyRecorteChange(); });
  el.mun.addEventListener('change', async () => { updateCompareToggle(); await refreshCatalog(); applyRecorteChange(); });
  el.ano.addEventListener('change', async () => { await refreshCatalog(); applyRecorteChange(); });
  el.compareToggle.addEventListener('click', () => { const open = el.comparePop.hidden; if (open) buildComparePop(); el.comparePop.hidden = !open; el.compareToggle.setAttribute('aria-expanded', String(open)); });
  el.comparePop.addEventListener('input', (event) => {
    if (event.target.classList.contains('compare-search')) {
      const q = event.target.value.trim().toLowerCase();
      el.comparePop.querySelectorAll('.compare-list .opt').forEach((opt) => { opt.hidden = q && !opt.dataset.text.includes(q); });
    }
  });
  el.comparePop.addEventListener('change', (event) => {
    if (event.target.value === 'uf' && event.target.checked) el.comparePop.querySelectorAll('.compare-list input').forEach((i) => { i.checked = false; });
    else if (event.target.closest('.compare-list')) {
      el.comparePop.querySelector('.uf-all input').checked = false;
      const picked = el.comparePop.querySelectorAll('.compare-list input:checked');
      if (picked.length > 10) { event.target.checked = false; toast('Escolha até 10 municípios para comparar (ou a UF inteira, no SINASC).'); }
    }
  });
  el.comparePop.addEventListener('click', (event) => {
    const q = event.target.dataset?.cq; if (!q) return;
    if (q === 'clear') { el.comparePop.querySelectorAll('.compare-list input, .uf-all input').forEach((i) => { i.checked = false; }); el.comparePop.querySelector('.include-main input').checked = true; return; }
    state.compare = el.comparePop.querySelector('.uf-all input').checked ? 'uf' : [...el.comparePop.querySelectorAll('.compare-list input:checked')].map((i) => i.value);
    state.compareIncludeMain = el.comparePop.querySelector('.include-main input').checked;
    if (state.compareIncludeMain === false && state.compare !== 'uf' && state.compare.length < 2) toast('Sem o município do painel, escolha pelo menos 2 municípios para comparar.');
    el.comparePop.hidden = true; updateCompareToggle(); applyRecorteChange();
  });
  el.monthToggle.addEventListener('click', () => { const open = el.monthPop.hidden; el.monthPop.hidden = !open; el.monthToggle.setAttribute('aria-expanded', String(open)); });
  el.monthPop.addEventListener('change', updateMonthToggle);
  el.monthPop.addEventListener('click', (event) => {
    const q = event.target.dataset?.q; if (!q) return;
    const published = state.catalog?.meses_publicados || [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
    const pick = (list) => el.monthPop.querySelectorAll('input').forEach((i) => { i.checked = list.includes(Number(i.value)); });
    if (q === 'pub') pick(published);
    if (q === 's1') pick([1, 2, 3, 4, 5, 6]);
    if (q === 's2') pick([7, 8, 9, 10, 11, 12]);
    updateMonthToggle();
    if (q === 'ok') { el.monthPop.hidden = true; el.monthToggle.setAttribute('aria-expanded', 'false'); applyRecorteChange(); }
  });
  document.addEventListener('keydown', (event) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName);
    if (event.key === '/' && !typing && !event.ctrlKey && !event.metaKey && !document.querySelector('dialog[open]')) {
      event.preventDefault();
      if (el.editor.hidden) el.homeSearch.focus(); else { setSetup(true); el.askInput.focus(); el.askInput.select(); }
      return;
    }
    if ((event.ctrlKey || event.metaKey) && !typing && !document.querySelector('dialog[open]')) {
      const key = event.key.toLowerCase();
      if (key === 'z' && !event.shiftKey) { event.preventDefault(); undo(); return; }
      if (key === 'y' || (key === 'z' && event.shiftKey)) { event.preventDefault(); redo(); return; }
    }
    if (event.key !== 'Escape') return;
    closeSlicer(); closePanelMenu(); closeCategoryMenu();
    if (!el.monthPop.hidden) el.monthPop.hidden = true;
    if (!el.comparePop.hidden) el.comparePop.hidden = true;
    if (menuEl) closeMenu();
    else if (!document.querySelector('dialog[open]')) clearPanelFilters();
  });
  window.addEventListener('resize', () => { closeMenu(); closeSlicer(); closePanelMenu(); });
  const tip = document.createElement('div'); tip.className = 'chart-tip'; tip.hidden = true; document.body.append(tip);
  el.blocks.addEventListener('mouseover', (event) => {
    const target = event.target.closest('.block-body [data-tip], .block-body svg :is(rect,circle,path,text)');
    if (!target) return;
    const title = target.querySelector(':scope > title');
    if (title) { target.dataset.tip = title.textContent; title.remove(); }
    if (!target.dataset.tip) return;
    const [head, ...rest] = target.dataset.tip.split(' · ');
    tip.innerHTML = `<b>${escapeHtml(head)}</b>${rest.length ? `<span>${escapeHtml(rest.join(' · '))}</span>` : ''}${target.dataset.code !== undefined && target.dataset.dim ? '<small>clique para filtrar o painel ou detalhar</small>' : ''}`;
    tip.hidden = false;
  });
  el.blocks.addEventListener('mousemove', (event) => {
    if (tip.hidden) return;
    const x = Math.min(window.innerWidth - tip.offsetWidth - 12, event.clientX + 14);
    tip.style.left = `${x}px`; tip.style.top = `${event.clientY + window.scrollY + 16}px`;
  });
  el.blocks.addEventListener('mouseout', (event) => { if (!event.relatedTarget || !event.relatedTarget.closest?.('[data-tip]')) tip.hidden = true; });

  // ---------------------------------------------------------------- início
  (async () => {
    renderPanelFilters();
    await loadBases();
    await initRecorte();
    await refreshCatalog();
    state.panel.recorte = readRecorte();
    let draft = null;
    try { draft = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null'); } catch (_) {}
    if (draft?.blocos?.length) {
      state.panel = { id: draft.id || null, nome: draft.nome || 'Novo painel', recorte: state.panel.recorte, paginas: draft.paginas, blocos: draft.blocos.map((b) => (isText(b) ? { ...b } : { ...b, especificacao: { base: 'pni-residentes', transformacao: '', ...b.especificacao }, resultado: null, erro: null })) };
      state.panelFilters = (draft.filtros || []).map((f) => ({ ...f, fixo: true, origem: 'painel' }));
      renderPanelFilters();
      el.panelName.value = state.panel.nome;
      for (const block of state.panel.blocos) {
        if (isText(block) || block.proprio) continue;
        keepOwnCompare(block, state.panel.recorte);
      }
      state.deferred = true;
    }
    history.last = snapshot(); updateUndoButtons();
    route();
  })();
})();
