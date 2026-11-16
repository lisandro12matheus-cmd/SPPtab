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
  const WIDTH_LABELS = { 3: '¼', 4: '⅓', 6: '½', 8: '⅔', 12: 'inteiro' };
  const FIRST_YEAR = 2026;
  const RECORTE_KEY = 'spptab-studio-recorte-v1';
  const BASE_KEY = 'spptab-studio-base-v1';
  const DRAFT_KEY = 'spptab-studio-draft-v1';

  const $ = (id) => document.getElementById(id);
  const el = {
    panelName: $('panelName'), uf: $('recUf'), mun: $('recMun'), ano: $('recAno'), monthToggle: $('monthToggle'), monthPop: $('monthPop'),
    recorteNote: $('recorteNote'), askForm: $('askForm'), askInput: $('askInput'), askButton: $('askButton'), manualButton: $('manualButton'),
    suggestions: $('suggestions'), interp: $('interp'), blocks: $('blocks'), canvasEmpty: $('canvasEmpty'), emptyTemplates: $('emptyTemplates'),
    panelFilters: $('panelFilters'), panelMeta: $('panelMeta'), baseSelect: $('baseSelect'), baseHint: $('baseHint'),
    editorDialog: $('editorDialog'), editorForm: $('editorForm'), editorBody: $('editorBody'), editorError: $('editorError'), editorTitle: $('editorTitle'),
    listDialog: $('listDialog'), listTitle: $('listTitle'), listSubtitle: $('listSubtitle'), listBody: $('listBody'),
    specDialog: $('specDialog'), specDsl: $('specDsl'), specJson: $('specJson'), toast: $('toast')
  };

  const state = {
    catalog: null,      // catálogo da base ativa (a do seletor)
    catalogs: {},       // catálogos já lidos, por base
    bases: [],
    base: 'pni-residentes',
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
    return Number(value).toLocaleString('pt-BR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) + (unit === '%' ? '%' : '');
  }
  function compact(value, unit = '') {
    if (value === null || value === undefined) return '';
    const abs = Math.abs(value); const suffix = unit === '%' ? '%' : '';
    if (abs >= 1e6) return (value / 1e6).toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + ' mi';
    if (abs >= 1e4) return (value / 1e3).toLocaleString('pt-BR', { maximumFractionDigits: 0 }) + ' mil';
    return value.toLocaleString('pt-BR', { maximumFractionDigits: unit === '%' ? 1 : 0 }) + suffix;
  }
  function monthRange(list) {
    if (!list?.length) return '';
    const contiguous = list.every((v, i) => i === 0 || v === list[i - 1] + 1);
    if (list.length === 1) return MONTHS[list[0] - 1];
    return contiguous ? `${MONTHS[list[0] - 1]}–${MONTHS[list[list.length - 1] - 1]}` : list.map((v) => MONTHS[v - 1]).join(', ');
  }
  function periodText(recorte) { const m = recorte.meses || []; return m.length ? `${monthRange(m)}/${recorte.ano}` : ''; }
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
    try { localStorage.setItem(DRAFT_KEY, JSON.stringify({ ...state.panel, blocos: state.panel.blocos.map(stripBlock) })); } catch (_) {}
    updatePanelMeta();
  }
  function stripBlock(block) { return { id: block.id, especificacao: block.especificacao, titulo: block.titulo, pedido: block.pedido, largura: block.largura, proprio: block.proprio, vista: block.vista }; }
  function normalizeWidth(value, spec) {
    if (WIDTHS.includes(value)) return value;
    if (value === 2) return 12;
    return defaultWidth(spec);
  }
  function defaultWidth(spec) {
    const kind = spec.visual?.tipo; const row = spec.linhas?.[0];
    if (kind === 'indicador') return 3;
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
    return { uf: el.uf.value, municipio: el.mun.value, municipio_nome: option ? option.dataset.name || option.textContent : '', ano: Number(el.ano.value), meses };
  }
  function updateMonthToggle() {
    const r = readRecorte();
    el.monthToggle.textContent = r.meses.length ? monthRange(r.meses) : 'nenhum mês';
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
  async function refreshCatalog() {
    const recorte = readRecorte();
    el.recorteNote.textContent = 'Lendo o dicionário da base para este recorte…';
    try {
      state.catalog = await fetchCatalog(state.base, recorte);
      const published = state.catalog.meses_publicados;
      const all = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
      const pool = published || all;
      const selected = recorte.meses.length ? recorte.meses.filter((m) => pool.includes(m)) : pool;
      buildMonthPop(selected.length ? selected : pool, published);
      updateMonthToggle();
      el.recorteNote.textContent = published
        ? `${state.catalog.base.nome_curto} · com dados em ${recorte.ano}: ${monthRange(published) || 'nenhum mês'}. Os blocos seguem este recorte, a menos que o pedido cite outro município ou período.`
        : `${state.catalog.base.nome_curto}: na primeira vez a base é organizada por município (cerca de um minuto, no primeiro cálculo). Depois fica salva neste computador.`;
      el.baseHint.textContent = state.catalog.base.descricao;
      document.documentElement.style.setProperty('--base-color', state.catalog.base.cor || BASE_COLOR);
      renderSuggestions(state.catalog.sugestoes);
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
  }
  async function changeBase(baseId) {
    state.base = baseId;
    try { localStorage.setItem(BASE_KEY, baseId); } catch (_) {}
    if (state.refining) setRefining(null);
    closeInterpretation();
    fillYears(el.ano.value);
    await refreshCatalog();
    state.panel.recorte = readRecorte();
  }
  function applyRecorteChange() {
    const recorte = readRecorte();
    if (!recorte.meses.length) { toast('Escolha pelo menos um mês.'); return; }
    state.panel.recorte = recorte;
    try { localStorage.setItem(RECORTE_KEY, JSON.stringify(recorte)); } catch (_) {}
    for (const block of state.panel.blocos) {
      if (block.proprio) continue;
      block.especificacao.recorte = { ...recorte };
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
    el.askForm.classList.toggle('refining', Boolean(block));
    el.askButton.textContent = block ? 'Ajustar' : 'Interpretar';
    el.askInput.placeholder = block ? 'Ex.: agora só mulheres · troca para faixa etária · em barras' : 'Ex.: cobertura da tríplice viral por mês';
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
      if (block) { Object.assign(block, { especificacao: pending.especificacao, titulo: pending.titulo, pedido: `${block.pedido ? block.pedido + ' → ' : ''}${pending.pedido}`, proprio, resultado: null }); enqueue(block); }
      setRefining(null);
    } else {
      const block = { id: uid(), especificacao: pending.especificacao, titulo: pending.titulo, pedido: pending.pedido, largura: defaultWidth(pending.especificacao), proprio, vista: 'grafico' };
      state.panel.blocos.push(block); renderBlocks(); enqueue(block);
      requestAnimationFrame(() => document.getElementById(`b-${block.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }));
    }
    el.askInput.value = '';
    closeInterpretation(); saveDraft();
  }

  // ---------------------------------------------------------------- filtros do painel (filtro cruzado)
  function panelFiltersFor(block) { return state.panelFilters.filter((f) => f.origem !== block.id).map(({ campo, valores, rotulo }) => ({ campo, valores, rotulo })); }
  function renderPanelFilters() {
    if (!state.panelFilters.length) {
      el.panelFilters.innerHTML = '<span class="pf-hint">Dica: clique numa barra, fatia, ponto ou item da legenda para filtrar os outros blocos do painel.</span>';
      el.panelFilters.classList.remove('active');
      return;
    }
    el.panelFilters.classList.add('active');
    el.panelFilters.innerHTML = `<strong>Filtro do painel</strong>${state.panelFilters.map((f, i) => `<span class="pf-chip"><i style="background:${colorFor(f.campo, f.valores[0], 0, f.base)}"></i>${escapeHtml(f.rotuloCampo)}: <b>${escapeHtml(f.rotulo)}</b><button type="button" data-pf-remove="${i}" aria-label="Remover filtro">×</button></span>`).join('')}<button type="button" class="pf-clear" data-pf-clear="1">Limpar</button>`;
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
    for (const other of state.panel.blocos) {
      const node = document.getElementById(`b-${other.id}`);
      if (other.id === block.id) { if (node && other.resultado) drawBlock(node, other); }
      else enqueue(other);
    }
  }

  // ---------------------------------------------------------------- blocos
  function updatePanelMeta() {
    const n = state.panel.blocos.length;
    el.panelMeta.textContent = n ? `${n} bloco${n > 1 ? 's' : ''} · ${state.panel.id ? 'salvo na biblioteca' : 'rascunho não salvo'}` : '';
  }
  function renderBlocks() {
    el.canvasEmpty.hidden = state.panel.blocos.length > 0;
    const existing = new Map(Array.from(el.blocks.children).map((node) => [node.dataset.id, node]));
    const order = [];
    for (const block of state.panel.blocos) {
      block.largura = normalizeWidth(block.largura, block.especificacao);
      let node = existing.get(block.id);
      if (!node) {
        node = document.createElement('article');
        node.className = 'block'; node.id = `b-${block.id}`; node.dataset.id = block.id;
      }
      existing.delete(block.id);
      node.style.setProperty('--span', block.largura);
      node.dataset.span = block.largura;
      node.classList.toggle('kpi', block.especificacao.visual.tipo === 'indicador' && block.vista !== 'tabela');
      drawBlock(node, block);
      order.push(node);
    }
    existing.forEach((node) => node.remove());
    order.forEach((node) => el.blocks.append(node));
    updatePanelMeta();
  }
  function baseTag(baseId) {
    if (state.bases.length < 2) return '';
    const base = state.bases.find((b) => b.id === baseId);
    return base ? `<em class="base-tag" style="--c:${escapeHtml(base.cor || BASE_COLOR)}">${escapeHtml(base.nome_curto)}</em>` : '';
  }
  function drawBlock(node, block) {
    const spec = block.especificacao;
    const recorte = spec.recorte;
    const status = block.erro ? 'error' : block.resultado ? 'ok' : 'loading';
    const panelInfo = block.resultado?.filtros_painel;
    const filterBadge = panelInfo?.aplicados?.length ? `<em class="pf-badge" title="Filtrado pelo painel">filtrado: ${escapeHtml(panelInfo.aplicados.map((f) => f.rotulo).join(', '))}</em>`
      : panelInfo?.ignorados?.length ? `<em class="pf-badge off" title="${escapeHtml(panelInfo.ignorados.map((f) => f.motivo).join(' '))}">filtro do painel não se aplica</em>` : '';
    node.innerHTML = `<header class="block-head">
        <button type="button" class="grip" draggable="true" title="Arrastar para reorganizar" aria-label="Arrastar bloco">⠿</button>
        <div class="block-title"><h3 title="${escapeHtml(block.pedido || block.titulo || '')}">${escapeHtml(block.titulo || 'Calculando…')}</h3>
          <small>${baseTag(spec.base)}${escapeHtml(recorte.municipio_nome || recorte.municipio)} · ${escapeHtml(periodText(recorte))}${block.proprio ? ' <em class="own">recorte próprio</em>' : ''}${filterBadge}</small></div>
        <button type="button" class="more" data-act="menu" title="Opções do bloco" aria-haspopup="menu">⋯</button></header>
      <div class="block-body" data-status="${status}"></div>
      ${block.resultado?.notas?.length ? `<details class="block-notes"><summary>Notas e fonte (${block.resultado.notas.length})</summary><ul>${block.resultado.notas.map((n) => `<li>${escapeHtml(n)}</li>`).join('')}</ul></details>` : ''}`;
    const body = node.querySelector('.block-body');
    if (status === 'loading') body.innerHTML = `<div class="skeleton"><span></span><p>Preparando o cálculo…</p></div>`;
    else if (status === 'error') body.innerHTML = `<div class="block-error"><strong>Não foi possível calcular</strong><p>${escapeHtml(block.erro)}</p><button type="button" class="s-btn ghost" data-act="retry">Tentar de novo</button></div>`;
    else renderResult(body, block);
  }
  function enqueue(block) {
    block.resultado = null; block.erro = null;
    const node = document.getElementById(`b-${block.id}`); if (node) drawBlock(node, block);
    state.queue = state.queue.filter((b) => b.id !== block.id); state.queue.push(block);
    pump();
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
      const stage = (text) => { const p = document.querySelector(`#b-${block.id} .skeleton p`); if (p) p.textContent = `${text}…`; };
      runSpec(block.especificacao, stage, filters)
        .then((result) => { if (JSON.stringify([block.especificacao, panelFiltersFor(block)]) === key) { block.resultado = result; block.especificacao = result.especificacao; if (!block.titulo) block.titulo = result.titulo; } })
        .catch((error) => { if (JSON.stringify([block.especificacao, panelFiltersFor(block)]) === key) block.erro = error.message; })
        .finally(() => {
          state.running -= 1;
          const node = document.getElementById(`b-${block.id}`);
          if (node && state.panel.blocos.includes(block) && (block.resultado || block.erro)) drawBlock(node, block);
          pump();
        });
    }
  }

  // ---------------------------------------------------------------- menu do bloco
  let menuEl = null;
  function closeMenu() { menuEl?.remove(); menuEl = null; }
  function openMenu(button, block) {
    closeMenu();
    const spec = block.especificacao; const canTable = spec.visual.tipo !== 'tabela';
    menuEl = document.createElement('div');
    menuEl.className = 'block-menu'; menuEl.setAttribute('role', 'menu'); menuEl.dataset.block = block.id;
    menuEl.innerHTML = `
      ${canTable ? `<button type="button" data-act="toggle-view">${block.vista === 'tabela' ? 'Ver gráfico' : 'Ver tabela'}</button>` : ''}
      <button type="button" data-act="refine">Ajustar com uma frase…</button>
      <button type="button" data-act="edit">Editar nos menus…</button>
      <button type="button" data-act="spec">Ver especificação</button>
      <div class="menu-sep"></div>
      <div class="menu-label">Largura</div>
      <div class="menu-widths">${WIDTHS.map((w) => `<button type="button" data-act="width" data-width="${w}" class="${block.largura === w ? 'on' : ''}">${WIDTH_LABELS[w]}</button>`).join('')}</div>
      <div class="menu-sep"></div>
      <button type="button" data-act="csv" ${block.resultado ? '' : 'disabled'}>Baixar CSV</button>
      <button type="button" data-act="duplicate">Duplicar</button>
      <button type="button" data-act="remove" class="danger">Remover</button>`;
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
  el.blocks.addEventListener('dragover', (event) => {
    if (!dragId) return;
    const node = event.target.closest('.block'); if (!node || node.dataset.id === dragId) return;
    event.preventDefault();
    const rect = node.getBoundingClientRect();
    const after = event.clientX > rect.left + rect.width / 2;
    el.blocks.querySelectorAll('.drop-before,.drop-after').forEach((n) => n.classList.remove('drop-before', 'drop-after'));
    node.classList.add(after ? 'drop-after' : 'drop-before');
  });
  el.blocks.addEventListener('drop', (event) => {
    if (!dragId) return;
    event.preventDefault();
    const node = event.target.closest('.block');
    const after = node?.classList.contains('drop-after');
    // A alça arrastada é recriada ao redesenhar, então o "dragend" pode não chegar aqui: limpa já.
    el.blocks.querySelectorAll('.dragging,.drop-before,.drop-after').forEach((n) => n.classList.remove('dragging', 'drop-before', 'drop-after'));
    if (node && node.dataset.id !== dragId) {
      const moving = state.panel.blocos.find((b) => b.id === dragId);
      state.panel.blocos = state.panel.blocos.filter((b) => b.id !== dragId);
      const index = state.panel.blocos.findIndex((b) => b.id === node.dataset.id) + (after ? 1 : 0);
      state.panel.blocos.splice(index, 0, moving);
      renderBlocks(); saveDraft();
    }
    dragId = null;
  });
  el.blocks.addEventListener('dragend', () => {
    dragId = null;
    el.blocks.querySelectorAll('.dragging,.drop-before,.drop-after').forEach((n) => n.classList.remove('dragging', 'drop-before', 'drop-after'));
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
    const draw = () => {
      const width = Math.max(240, body.clientWidth || 520);
      const tall = block.largura >= 8 ? 270 : 240;
      drawBase = spec.base;
      body.innerHTML = { linha: lineSvg, barras: barsSvg, barras_horizontais: hbarsSvg, rosca: donutSvg }[kind](result, width, tall, block) + legendHtml(result, kind, block);
    };
    draw();
    if (!body._observer) {
      let last = body.clientWidth;
      body._observer = new ResizeObserver(() => { if (Math.abs(body.clientWidth - last) > 24 && block.resultado && body.isConnected) { last = body.clientWidth; draw(); } });
      body._observer.observe(body);
    }
  }
  function legendHtml(result, kind, block) {
    if (kind === 'rosca') return '';
    const series = seriesOf(result); const colDim = result.dimensoes.colunas;
    const selected = colDim ? selectedCode(block, colDim) : null;
    const goal = result.meta?.valor ? `<span class="lg goal"><i></i>Meta ${result.meta.valor}%</span>` : '';
    const gap = result.meses_incompletos?.length && result.dimensoes.linhas === 'mes' ? '<span class="lg gap"><i></i>SINASC incompleto</span>' : '';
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
  function lineSvg(result, width, H, block) {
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
      svg += `<defs><pattern id="hatch-${block.id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#dfe5e8" stroke-width="3"/></pattern></defs><rect x="${gx0}" y="${top}" width="${gx1 - gx0}" height="${h}" fill="url(#hatch-${block.id})"/><text x="${(gx0 + gx1) / 2}" y="${top + 12}" class="gap-text" text-anchor="middle">sem SINASC completo</text>`;
    }
    svg += gridLines(left, width - right, top, h, max, unit) + goalLine(result, left, width - right, top, h, max);
    const step = Math.ceil(n / Math.max(1, Math.floor(w / 46)));
    labels.forEach((label, i) => { if (i % step === 0) svg += `<text x="${x(i)}" y="${H - 8}" class="tick ${selected && selected !== result.linhas[i] ? 'dim' : ''}" text-anchor="middle">${escapeHtml(String(label).slice(0, 3).toLowerCase())}</text>`; });
    if (selected) { const si = result.linhas.indexOf(selected); if (si >= 0) svg += `<line x1="${x(si)}" x2="${x(si)}" y1="${top}" y2="${top + h}" class="sel-line"/>`; }
    for (const s of series) {
      let path = ''; let pen = false;
      s.values.forEach((v, i) => { if (v === null) { pen = false; return; } path += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`; pen = true; });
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
  function barsSvg(result, width, H, block) {
    const series = seriesOf(result); const labels = result.linhas.map((r) => result.rotulos.linhas[r]);
    const top = 18, left = 48, right = 10, bottom = 34; const h = H - top - bottom; const w = width - left - right;
    const max = axisMax(result, series); const n = labels.length; const fmtv = measureFmt(result); const unit = result.medidas[0].unit;
    const band = w / n; const inner = band * (series.length > 1 ? 0.78 : 0.62); const bw = inner / series.length;
    const rowDim = result.dimensoes.linhas; const colDim = result.dimensoes.colunas;
    const perBar = series.length === 1 && hasFixedColors(rowDim);
    const selRow = selectedCode(block, rowDim); const selCol = colDim ? selectedCode(block, colDim) : null;
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Gráfico de barras">${gridLines(left, width - right, top, h, max, unit)}`;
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
  function hbarsSvg(result, width, _H, block) {
    const series = seriesOf(result); const labels = result.linhas.map((r) => result.rotulos.linhas[r]); const fmtv = measureFmt(result);
    const rowDim = result.dimensoes.linhas; const colDim = result.dimensoes.colunas;
    const perBar = series.length === 1 && hasFixedColors(rowDim);
    const rowH = series.length > 1 ? 12 * series.length + 12 : 28; const top = 6; const left = Math.min(180, Math.max(96, width * 0.32)); const right = 70;
    const H = top + rowH * labels.length + 8; const w = width - left - right; const max = axisMax(result, series);
    const selRow = selectedCode(block, rowDim);
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Gráfico de barras horizontais">`;
    if (result.meta?.valor) { const gx = left + (w * result.meta.valor) / max; svg += `<line x1="${gx}" x2="${gx}" y1="0" y2="${H - 4}" class="goal-line"/><text x="${gx + 4}" y="${H - 4}" class="goal-text">meta ${result.meta.valor}%</text>`; }
    labels.forEach((label, i) => {
      const y0 = top + rowH * i; const rowCode = result.linhas[i];
      const detail = result.detalhes?.[rowCode] || '';
      const dimRow = selRow && selRow !== rowCode;
      const maxChars = Math.floor((left - 10) / 6.3);
      svg += `<text x="${left - 9}" y="${y0 + rowH / 2 + 4}" class="tick strong ${dimRow ? 'dim' : ''}" text-anchor="end"><title>${escapeHtml(detail || label)}</title>${escapeHtml(String(label).length > maxChars ? String(label).slice(0, maxChars - 1) + '…' : label)}</text>`;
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
    else if (!m.unit) sub = `${result.base?.unidade_contagem || ''} em ${result.meses_publicados.length} ${result.meses_publicados.length === 1 ? 'mês' : 'meses'}`;
    const gaps = result.meses_incompletos || [];
    const gapNote = gaps.length ? `<small class="kpi-gap">sem ${monthRange(gaps)}: SINASC incompleto</small>` : '';
    let goal = '';
    if (result.meta?.valor && m.unit === '%') {
      const ok = v !== null && v >= result.meta.valor;
      goal = `<div class="goal-bar ${ok ? 'ok' : 'low'}"><span style="width:${Math.min(100, (v || 0) / 1.2)}%;background:${ok ? '' : ''}"></span><i style="left:${result.meta.valor / 1.2}%"></i></div><span class="kpi-status ${ok ? 'ok' : 'low'}">${v === null ? 'sem cálculo no período' : ok ? `meta de ${result.meta.valor}% atingida` : `${fmt(result.meta.valor - v, 1)} p.p. abaixo da meta`}</span>`;
    }
    return `<div class="kpi-card" style="--accent:${accent}"><div class="kpi-value">${fmt(v, m.decimals, m.unit)}</div><div class="kpi-sub">${escapeHtml(sub)}</div>${goal}${sparkline(result, accent)}${gapNote}</div>`;
  }
  function tableHtml(result) {
    const map = cellMap(result); const measures = result.medidas; const dims = result.dimensoes;
    const cols = dims.colunas ? result.colunas : [''];
    const showRowTotal = dims.colunas && measures.some((m) => m.id === 'doses' || m.id === 'pct_fora');
    const head1 = dims.colunas ? `<tr><th rowspan="2">${escapeHtml(dims.rotulo_linhas)}</th>${cols.map((c, i) => `<th colspan="${measures.length}"><i class="sw" style="background:${colorFor(dims.colunas, c, i)}"></i>${escapeHtml(result.rotulos.colunas[c])}</th>`).join('')}${showRowTotal ? `<th colspan="${measures.length}">Total</th>` : ''}</tr>` : '';
    const head2 = `<tr>${dims.colunas ? '' : `<th>${escapeHtml(dims.rotulo_linhas || 'Resultado')}</th>`}${cols.map(() => measures.map((m) => `<th>${escapeHtml(m.label)}</th>`).join('')).join('')}${showRowTotal ? measures.map((m) => `<th>${escapeHtml(m.label)}</th>`).join('') : ''}</tr>`;
    const rows = (dims.linhas ? result.linhas : ['']).map((row) => {
      const label = dims.linhas ? result.rotulos.linhas[row] : 'Total';
      const detail = result.detalhes?.[row];
      const gap = dims.linhas === 'mes' && result.meses_incompletos?.includes(Number(row));
      const cells = cols.map((col) => measures.map((m) => `<td>${fmt((map.get(`${row}|${col}`) || {})[m.id], m.decimals, m.unit)}</td>`).join('')).join('');
      const totals = showRowTotal ? measures.map((m) => `<td class="tot">${fmt(result.totais_linha?.[row]?.[m.id], m.decimals, m.unit)}</td>`).join('') : '';
      return `<tr class="${gap ? 'gap' : ''}"><th scope="row" ${dims.linhas ? `data-dim="${escapeHtml(dims.linhas)}" data-code="${escapeHtml(row)}" data-label="${escapeHtml(label)}"` : ''}>${escapeHtml(label)}${gap ? ' <small class="gap-tag">SINASC incompleto</small>' : ''}${detail ? `<small>${escapeHtml(detail)}</small>` : ''}</th>${cells}${totals}</tr>`;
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
      visual: { tipo: form.querySelector('[name="visual"]').value, ordenar: form.querySelector('[name="ordenar"]').value, limite: Number(form.querySelector('[name="limite"]').value || 0) } };
  }
  async function applyEditor() {
    const spec = readEditor();
    const apply = $('editorApply'); apply.disabled = true; apply.textContent = 'Validando…'; el.editorError.textContent = '';
    try {
      const blockId = state.editing?.blockId;
      let block = blockId ? state.panel.blocos.find((b) => b.id === blockId) : null;
      const result = await runSpec(spec, () => { apply.textContent = 'Calculando…'; }, block ? panelFiltersFor(block) : state.panelFilters.map(({ campo, valores, rotulo }) => ({ campo, valores, rotulo })));
      if (block) Object.assign(block, { especificacao: result.especificacao, titulo: result.titulo, resultado: result, erro: null, proprio: !sameRecorte(result.especificacao.recorte, state.panel.recorte) });
      else { block = { id: uid(), especificacao: result.especificacao, titulo: result.titulo, pedido: '', largura: defaultWidth(result.especificacao), resultado: result, vista: 'grafico', proprio: false }; state.panel.blocos.push(block); }
      el.editorDialog.close(); renderBlocks(); saveDraft(); closeInterpretation();
    } catch (error) {
      el.editorError.textContent = error.message;
    } finally { apply.disabled = false; apply.textContent = 'Aplicar'; }
  }

  // ---------------------------------------------------------------- modelos, painéis e especificação
  function templateCards() {
    return (state.catalog?.modelos || []).map((t) => `<button type="button" class="template-card" data-template="${escapeHtml(t.id)}"><span class="tpl-thumb" aria-hidden="true">${t.blocos.map((b) => `<i style="--s:${b.largura || 6}" class="${b.visual.tipo}"></i>`).join('')}</span><strong>${escapeHtml(t.nome)}</strong><span>${escapeHtml(t.descricao)}</span><em>${t.blocos.length} blocos</em></button>`).join('');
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
  async function openPanel(id) {
    try {
      const { painel } = await api('studio_panel_get', { id });
      state.panelFilters = []; renderPanelFilters();
      state.panel = { id: painel.id, nome: painel.nome, recorte: painel.recorte, blocos: painel.blocos.map((b) => ({ ...b, vista: 'grafico', proprio: !sameRecorte(b.especificacao.recorte, painel.recorte) })) };
      el.panelName.value = painel.nome;
      if (el.uf.value !== painel.recorte.uf) { el.uf.value = painel.recorte.uf; await loadMunicipalities(painel.recorte.uf, painel.recorte.municipio); }
      el.mun.value = painel.recorte.municipio; el.ano.value = String(painel.recorte.ano);
      buildMonthPop(painel.recorte.meses, state.catalog?.meses_publicados || null); updateMonthToggle();
      el.listDialog.close(); el.blocks.innerHTML = ''; renderBlocks(); state.panel.blocos.forEach(enqueue); saveDraft();
      toast(`Painel “${painel.nome}” aberto.`);
    } catch (error) { toast(error.message); }
  }
  async function savePanel() {
    state.panel.nome = el.panelName.value.trim() || 'Painel sem nome';
    try {
      const { painel } = await api('studio_panel_save', { painel: { id: state.panel.id, nome: state.panel.nome, recorte: state.panel.recorte, blocos: state.panel.blocos.map((b) => ({ id: b.id, especificacao: b.especificacao, titulo: b.titulo, pedido: b.pedido, largura: b.largura })) } });
      state.panel.id = painel.id; saveDraft(); toast('Painel salvo na biblioteca local.');
    } catch (error) { toast(error.message); }
  }
  function newPanel() {
    if (state.panel.blocos.length && !confirm('Começar um painel novo? O painel atual continua salvo se você já tiver clicado em Salvar.')) return;
    state.panel = { id: null, nome: 'Novo painel', recorte: state.panel.recorte, blocos: [] };
    state.panelFilters = []; renderPanelFilters(); setRefining(null); closeInterpretation();
    el.panelName.value = state.panel.nome; renderBlocks(); saveDraft();
  }
  function showSpec(block) {
    el.specDsl.textContent = block.resultado?.dsl || '(calculando…)';
    el.specJson.textContent = JSON.stringify(block.especificacao, null, 2);
    el.specDialog.showModal();
  }

  // ---------------------------------------------------------------- eventos
  el.askForm.addEventListener('submit', (event) => { event.preventDefault(); const text = el.askInput.value.trim(); if (text) interpret(text); });
  el.manualButton.addEventListener('click', () => openEditor(null, state.pending?.especificacao || null));
  document.addEventListener('click', (event) => {
    // Clique numa categoria de gráfico/legenda/tabela: filtro cruzado.
    const category = event.target.closest('.block [data-code]');
    if (category && category.dataset.dim) {
      const node = category.closest('.block'); const block = state.panel.blocos.find((b) => b.id === node.dataset.id);
      if (block) toggleCategoryFilter(block, category.dataset.dim, category.dataset.code, category.dataset.label);
      return;
    }
    const target = event.target.closest('button');
    if (!event.target.closest('.block-menu') && !target?.dataset.act?.startsWith('menu')) closeMenu();
    if (!target) return;
    if (target.dataset.suggest) { el.askInput.value = target.dataset.suggest; interpret(target.dataset.suggest); return; }
    if (target.dataset.template) { useTemplate(target.dataset.template); return; }
    if (target.dataset.openPanel) { openPanel(target.dataset.openPanel); return; }
    if (target.dataset.delPanel) { if (confirm('Excluir este painel salvo? Esta ação não pode ser desfeita.')) api('studio_panel_delete', { id: target.dataset.delPanel }).then(showPanelsDialog).catch((e) => toast(e.message)); return; }
    if (target.dataset.pfRemove !== undefined) {
      const removed = state.panelFilters.splice(Number(target.dataset.pfRemove), 1)[0]; renderPanelFilters();
      state.panel.blocos.forEach((b) => { if (b.id === removed?.origem) { const n = document.getElementById(`b-${b.id}`); if (n && b.resultado) drawBlock(n, b); } else enqueue(b); });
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
    else if (act === 'toggle-view') { block.vista = block.vista === 'tabela' ? 'grafico' : 'tabela'; renderBlocks(); saveDraft(); }
    else if (act === 'edit') openEditor(block.id);
    else if (act === 'refine') { setRefining(block.id); window.scrollTo({ top: el.askForm.getBoundingClientRect().top + window.scrollY - 90, behavior: 'smooth' }); }
    else if (act === 'spec') showSpec(block);
    else if (act === 'csv') downloadCsv(block);
    else if (act === 'duplicate') { const copy = { ...stripBlock(block), id: uid(), especificacao: JSON.parse(JSON.stringify(block.especificacao)), resultado: block.resultado }; state.panel.blocos.splice(state.panel.blocos.indexOf(block) + 1, 0, copy); renderBlocks(); saveDraft(); }
    else if (act === 'retry' && node) enqueue(block);
  });
  function clearPanelFilters() {
    if (!state.panelFilters.length) return;
    state.panelFilters = []; renderPanelFilters(); state.panel.blocos.forEach(enqueue);
  }
  el.editorForm.addEventListener('submit', (event) => { if (event.submitter?.value === 'apply') { event.preventDefault(); applyEditor(); } });
  el.editorForm.addEventListener('input', (event) => {
    if (!event.target.classList.contains('opt-search')) return;
    const query = event.target.value.trim().toLowerCase();
    el.editorForm.querySelectorAll(`.opts[data-name="${event.target.dataset.for}"] .opt`).forEach((opt) => { opt.hidden = query && !opt.dataset.text.includes(query); });
  });
  $('openTemplates').addEventListener('click', showTemplatesDialog);
  $('openPanels').addEventListener('click', showPanelsDialog);
  $('savePanel').addEventListener('click', savePanel);
  $('newPanel').addEventListener('click', newPanel);
  $('printPanel').addEventListener('click', () => window.print());
  el.panelName.addEventListener('change', () => { state.panel.nome = el.panelName.value; saveDraft(); });
  el.baseSelect.addEventListener('change', () => changeBase(el.baseSelect.value));
  el.uf.addEventListener('change', async () => { await loadMunicipalities(el.uf.value, ''); await refreshCatalog(); applyRecorteChange(); });
  el.mun.addEventListener('change', async () => { await refreshCatalog(); applyRecorteChange(); });
  el.ano.addEventListener('change', async () => { await refreshCatalog(); applyRecorteChange(); });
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
    if (event.key !== 'Escape') return;
    if (!el.monthPop.hidden) el.monthPop.hidden = true;
    if (menuEl) closeMenu();
    else if (!document.querySelector('dialog[open]')) clearPanelFilters();
  });
  window.addEventListener('resize', closeMenu);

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
      state.panel = { id: draft.id || null, nome: draft.nome || 'Novo painel', recorte: state.panel.recorte, blocos: draft.blocos.map((b) => ({ ...b, especificacao: { base: 'pni-residentes', transformacao: '', ...b.especificacao }, resultado: null, erro: null })) };
      el.panelName.value = state.panel.nome;
      for (const block of state.panel.blocos) if (!block.proprio) block.especificacao.recorte = { ...state.panel.recorte };
      renderBlocks(); state.panel.blocos.forEach(enqueue);
    } else renderBlocks();
  })();
})();
