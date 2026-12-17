(() => {
  'use strict';

  // TabulaStudio (protótipo). Fluxo: pedido -> interpretador por regras (servidor) ->
  // cartão "Entendi assim" -> bloco com especificação -> motor -> gráfico/tabela.
  // Painel em grade de 12 colunas; clicar numa categoria filtra os outros blocos.
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const UFS = { AC:'Acre', AL:'Alagoas', AP:'Amapá', AM:'Amazonas', BA:'Bahia', CE:'Ceará', DF:'Distrito Federal', ES:'Espírito Santo', GO:'Goiás', MA:'Maranhão', MT:'Mato Grosso', MS:'Mato Grosso do Sul', MG:'Minas Gerais', PA:'Pará', PB:'Paraíba', PR:'Paraná', PE:'Pernambuco', PI:'Piauí', RJ:'Rio de Janeiro', RN:'Rio Grande do Norte', RS:'Rio Grande do Sul', RO:'Rondônia', RR:'Roraima', SC:'Santa Catarina', SP:'São Paulo', SE:'Sergipe', TO:'Tocantins' };
  const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
  const PALETTE = ['#6493ca', '#81b5ad', '#a194be', '#c6aa7a', '#be929f', '#859bb2', '#a9b783', '#7eafc4', '#b8a18a', '#86ab93'];
  const TABULA_BLUE_PALETTE = ['#2467b2', '#397dca', '#5592d5', '#70a6df', '#8bb9e8', '#a7cbef', '#c2dcf4', '#4b88cb'];
  // Cores por categoria vêm do dicionário de cada base (a mesma vacina tem a mesma cor em
  // todos os blocos); dimensões ordenadas (faixas, consultas) usam uma escala sequencial.
  const SEQUENTIAL = ['#e7eff8', '#d0e0f2', '#b6cde7', '#98b8dc', '#7ca2cf', '#648bbd', '#4d73a4', '#375d8c'];
  const IGNORED_CODES = new Set(['9', 'ign', '', 'I']);
  const BASE_COLOR = '#6493ca';
  let drawBase = null;  // base do bloco que está sendo desenhado
  let drawAppearance = null;
  const validSpan = (value) => Number.isInteger(value) && value >= 3 && value <= 12;
  const MIN_HEIGHT = 120; const MAX_HEIGHT = 1000;
  const validHeight = (value) => (Number.isFinite(value) && value >= MIN_HEIGHT && value <= MAX_HEIGHT ? Math.max(MIN_HEIGHT, Math.min(Math.floor(MAX_HEIGHT / GRID_SIZE) * GRID_SIZE, Math.round(value / GRID_SIZE) * GRID_SIZE)) : undefined);
  const DEFAULT_BOARD_WIDTH = 1200; const MIN_BOARD_WIDTH = 600; const MAX_BOARD_WIDTH = 3600;
  const MIN_BOARD_HEIGHT = 600; const MAX_BOARD_HEIGHT = 19992; const GRID_SIZE = 12; const MIN_WIDTH = 240;
  const MAX_PANEL_FILTERS = 12; const MAX_PANEL_FILTER_VALUES = 20;
  const boardWidth = () => Math.max(MIN_BOARD_WIDTH, Math.min(MAX_BOARD_WIDTH, state.panel?.prancheta?.largura_px || DEFAULT_BOARD_WIDTH));
  const validWidthPx = (value) => Number.isInteger(value) && value >= MIN_WIDTH && value <= MAX_BOARD_WIDTH;
  const validCoord = (value, max) => Number.isInteger(value) && value >= 0 && value <= max;
  const RESIZE_HANDLE = ['n','e','s','w','ne','nw','se','sw'].map((edge) => `<span class="resize-handle edge-${edge}" data-edge="${edge}" title="Arraste esta borda para redimensionar" aria-hidden="true"></span>`).join('');
  const FIRST_YEAR = 2026;
  const RECORTE_KEY = 'spptab-studio-recorte-v1';
  const BASE_KEY = 'spptab-studio-base-v1';
  const DRAFT_KEY = 'spptab-studio-draft-v1';
  const PREVIEW_PARAM = new URLSearchParams(location.search).get('visualizar');
  const PREVIEW_KEY = 'spptab-studio-preview:';

  const $ = (id) => document.getElementById(id);
  const el = {
    panelName: $('panelName'), uf: $('recUf'), mun: $('recMun'), ano: $('recAno'), monthToggle: $('monthToggle'), monthPop: $('monthPop'),
    recorteNote: $('recorteNote'), compareToggle: $('compareToggle'), comparePop: $('comparePop'), askForm: $('askForm'), askInput: $('askInput'), askButton: $('askButton'), manualButton: $('manualButton'),
    suggestions: $('suggestions'), interp: $('interp'), blocks: $('blocks'),
    panelFilters: $('panelFilters'), panelFiltersMenu: $('panelFiltersMenu'), panelFilterToggle: $('panelFilterToggle'), panelFilterCount: $('panelFilterCount'), panelMeta: $('panelMeta'), baseSelect: $('baseSelect'), baseHint: $('baseHint'),
    editorDialog: $('editorDialog'), editorForm: $('editorForm'), editorBody: $('editorBody'), editorError: $('editorError'), editorTitle: $('editorTitle'),
    listDialog: $('listDialog'), listTitle: $('listTitle'), listSubtitle: $('listSubtitle'), listBody: $('listBody'),
    specDialog: $('specDialog'), specDsl: $('specDsl'), specJson: $('specJson'), specTitle: $('specTitle'), specError: $('specError'), toast: $('toast'),
    progress: $('panelProgress'), ppTitle: $('ppTitle'), ppStage: $('ppStage'), ppFill: $('ppFill'),
    home: $('studioHome'), editor: $('studioEditor'), homePanels: $('homePanels'), homePanelPagination: $('homePanelPagination'), homeTemplates: $('homeTemplates'), homeTplFilter: $('homeTplFilter'), homeTplPagination: $('homeTplPagination'),
    homeSearch: $('homeSearch'), homePanelTabs: $('homePanelTabs'), savedCount: $('savedCount'), draftCount: $('draftCount'), renameDialog: $('renamePanelDialog'), renameForm: $('renamePanelForm'), renameInput: $('renamePanelInput'), renameError: $('renamePanelError'), renameTitle: $('renamePanelTitle'), basePicker: $('basePicker'), bpCat: $('bpCat'), bpName: $('bpName'),
    baseDialog: $('baseDialog'), baseList: $('baseList'), baseSearch: $('baseSearch'),
    setupBar: $('setupBar'), setupPanel: $('setupPanel'), pageTabs: $('pageTabs'), previewFilters: $('previewFilters')
  };

  const state = {
    catalog: null,      // catálogo da base ativa (a do seletor)
    catalogs: {},       // catálogos já lidos, por base
    bases: [],
    base: 'pni-residentes',
    baseConfirmed: false,
    compare: [],        // municípios para comparar (ou 'uf')
    compareIncludeMain: true,  // o município do painel entra na comparação?
    municipalities: [],
    panel: { id: null, nome: 'Novo painel', recorte: null, prancheta: { largura_px: DEFAULT_BOARD_WIDTH, altura_px: 0 }, blocos: [] },
    panelFilters: [],   // [{ campo, valores, rotulo, origem }]
    filterFocusId: null,
    preview: false,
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
  // Preserve category hues while reducing saturation and contrast with white.
  function softenChartColor(color) {
    if (!/^#[0-9a-f]{6}$/i.test(color)) return color;
    const channels = [1, 3, 5].map((offset) => {
      const channel = parseInt(color.slice(offset, offset + 2), 16);
      return Math.round(channel * 0.72 + 255 * 0.28).toString(16).padStart(2, '0');
    });
    return '#' + channels.join('');
  }
  function colorFor(dimension, code, index = 0, baseId = drawBase) {
    const info = dimInfo(dimension, baseId);
    if (drawAppearance?.seriesColors?.[index]) return drawAppearance.seriesColors[index];
    if (drawAppearance?.palette === 'azuis' && !info?.sequencial) return TABULA_BLUE_PALETTE[index % TABULA_BLUE_PALETTE.length];
    if (drawAppearance?.palette !== 'azuis' && info?.cores?.[code]) return softenChartColor(info.cores[code]);
    if (info?.sequencial) {
      if (IGNORED_CODES.has(code)) return '#c9d1d7';
      const order = (state.catalogs[baseId]?.valores[dimension] || []).map((v) => v.id).filter((c) => !IGNORED_CODES.has(c));
      const pos = Math.max(0, order.indexOf(code));
      return SEQUENTIAL[Math.round((pos / Math.max(1, order.length - 1)) * (SEQUENTIAL.length - 2)) + 1] || SEQUENTIAL[pos % SEQUENTIAL.length];
    }
    return PALETTE[index % PALETTE.length];
  }
  function contrastLabelClass(color) {
    if (!/^#[0-9a-f]{6}$/i.test(color || '')) return 'contrast-dark';
    const rgb = [1, 3, 5].map((offset) => parseInt(color.slice(offset, offset + 2), 16) / 255).map((channel) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
    const luminance = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
    return luminance < 0.43 ? 'contrast-light' : 'contrast-dark';
  }
  function hasFixedColors(dimension) { const info = dimInfo(dimension); return Boolean(info && (Object.keys(info.cores || {}).length || info.sequencial)); }
  function baseColor() { return drawAppearance?.seriesColors?.[0] || (drawAppearance?.palette === 'azuis' ? TABULA_BLUE_PALETTE[0] : BASE_COLOR); }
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
    if (state.preview) return;
    state.panel.prancheta = normalizedBoard(state.panel.prancheta);
    try { localStorage.setItem(DRAFT_KEY, JSON.stringify({ ...state.panel, blocos: state.panel.blocos.map(stripBlock), filtros: fixedFilters() })); } catch (_) {}
    updatePanelMeta();
    recordHistory();
  }
  function cleanGeometry(block) {
    const geometry = {};
    if (validCoord(block.x_px, boardWidth())) geometry.x_px = block.x_px;
    if (validCoord(block.y_px, MAX_BOARD_HEIGHT)) geometry.y_px = block.y_px;
    if (validWidthPx(block.largura_px)) geometry.largura_px = block.largura_px;
    return geometry;
  }
  function stripBlock(block) {
    const appearance = appearanceOf(block);
    if (block.tipo === 'texto') return { id: block.id, tipo: 'texto', titulo: block.titulo, texto: block.texto, texto_html: block.texto_html || '', aparencia: appearance, largura: block.largura, pagina: block.pagina, ...cleanGeometry(block), ...(validHeight(block.altura) ? { altura: block.altura } : {}) };
    if (isFilter(block)) return { id: block.id, tipo: 'filtro', titulo: block.titulo, base: block.base, campo: block.campo, controle: block.controle, selecionados: block.selecionados || [], aparencia: appearance, largura: block.largura, pagina: block.pagina, ...cleanGeometry(block), ...(validHeight(block.altura) ? { altura: block.altura } : {}) };
    return { id: block.id, especificacao: block.especificacao, titulo: block.titulo, pedido: block.pedido, aparencia: appearance, largura: block.largura, proprio: block.proprio, vista: block.vista, pagina: block.pagina, ...cleanGeometry(block), ...(validHeight(block.altura) ? { altura: block.altura } : {}), ...(block.compararProprio ? { compararProprio: true } : {}), ...(block.drill?.length ? { drill: block.drill } : {}), ...(block.vazio_visual ? { vazio_visual: true } : {}) };
  }
  const isText = (block) => block?.tipo === 'texto';
  const isFilter = (block) => block?.tipo === 'filtro';
  const isBlankVisual = (block) => !isText(block) && !isFilter(block) && Boolean(block?.vazio_visual);
  const isKpiVisual = (block) => !isText(block) && !isFilter(block) && block?.especificacao?.visual?.tipo === 'indicador' && block?.vista !== 'tabela';
  const APPEARANCE_DEFAULTS = {
    palette: 'azuis', theme: 'light', cardMode: 'solid', cardColor: '#ffffff', textColor: '#173f70',
    showTitle: true, showContext: true, showBase: true, showFilters: true, showDescription: true, showNotes: true, showLegend: true, showLabels: true,
    seriesColors: [], hiddenItems: [], hiddenParts: [], partColors: {}, partScales: {},
    table: { theme: 'azul', headBg: '#eaf2fb', headColor: '#254f7c', rowBg: '#f4f8fd', rowColor: '#294c70', cellBg: '#ffffff', cellColor: '#29435f', headAlign: 'center', rowAlign: 'left', valueAlign: 'right', orientation: 'horizontal' }
  };
  function hexColor(value, fallback) { value = String(value || ''); return /^#[0-9a-f]{6}$/i.test(value) ? value : fallback; }
  const APPEARANCE_PART_KEYS = ['title','context','base','filters','notes','legend','description','value','chart','tableHead','tableRows','tableValues','textBody','filterControl'];
  function appearanceOf(block) {
    const raw = block.aparencia && typeof block.aparencia === 'object' ? block.aparencia : {};
    const table = raw.table && typeof raw.table === 'object' ? raw.table : {};
    const partColorsRaw = raw.partColors && typeof raw.partColors === 'object' ? raw.partColors : {};
    const partScalesRaw = raw.partScales && typeof raw.partScales === 'object' ? raw.partScales : {};
    const palette = ['azuis', 'suave'].includes(raw.palette) ? raw.palette : APPEARANCE_DEFAULTS.palette;
    const theme = ['light', 'dark'].includes(raw.theme) ? raw.theme : APPEARANCE_DEFAULTS.theme;
    block.aparencia = {
      palette, theme, cardMode: raw.cardMode === 'transparent' || (!raw.cardMode && isText(block)) ? 'transparent' : 'solid',
      cardColor: hexColor(raw.cardColor, theme === 'dark' ? '#132f54' : APPEARANCE_DEFAULTS.cardColor),
      textColor: hexColor(raw.textColor, theme === 'dark' ? '#e8f1fb' : APPEARANCE_DEFAULTS.textColor),
      seriesColors: Array.isArray(raw.seriesColors) ? raw.seriesColors.slice(0, 40).map((color) => hexColor(color, '')).filter(Boolean) : [],
      hiddenItems: Array.isArray(raw.hiddenItems) ? raw.hiddenItems.slice(0, 100).map(String) : [],
      hiddenParts: Array.isArray(raw.hiddenParts) ? raw.hiddenParts.filter((key) => APPEARANCE_PART_KEYS.includes(key)) : [],
      partColors: Object.fromEntries(APPEARANCE_PART_KEYS.map((key) => [key, hexColor(partColorsRaw[key], '')]).filter(([, color]) => color)),
      partScales: Object.fromEntries(APPEARANCE_PART_KEYS.map((key) => { const scale = Number(partScalesRaw[key]); return [key, Number.isFinite(scale) ? Math.min(1.5, Math.max(.75, scale)) : null]; }).filter(([, scale]) => scale !== null)),
      showTitle: raw.showTitle !== false, showContext: isKpiVisual(block) ? false : raw.showContext !== false, contextCustomized: raw.contextCustomized === true, showBase: raw.showBase !== false,
      showFilters: raw.showFilters !== false, showDescription: raw.showDescription !== false, showNotes: raw.showNotes !== false,
      showLegend: raw.showLegend !== false, showLabels: raw.showLabels !== false,
      table: {
        theme: ['azul', 'claro', 'escuro', 'personalizado'].includes(table.theme) ? table.theme : 'azul',
        headBg: hexColor(table.headBg, APPEARANCE_DEFAULTS.table.headBg), headColor: hexColor(table.headColor, APPEARANCE_DEFAULTS.table.headColor),
        rowBg: hexColor(table.rowBg, APPEARANCE_DEFAULTS.table.rowBg), rowColor: hexColor(table.rowColor, APPEARANCE_DEFAULTS.table.rowColor),
        cellBg: hexColor(table.cellBg, APPEARANCE_DEFAULTS.table.cellBg), cellColor: hexColor(table.cellColor, APPEARANCE_DEFAULTS.table.cellColor),
        headAlign: ['left', 'center', 'right'].includes(table.headAlign) ? table.headAlign : 'center',
        rowAlign: ['left', 'center', 'right', 'justify'].includes(table.rowAlign) ? table.rowAlign : 'left',
        valueAlign: ['left', 'center', 'right'].includes(table.valueAlign) ? table.valueAlign : 'right',
        orientation: table.orientation === 'vertical' ? 'vertical' : 'horizontal'
      }
    };
    return block.aparencia;
  }
  function applyBlockAppearance(node, block) {
    const a = appearanceOf(block);
    node.classList.toggle('theme-dark', a.theme === 'dark');
    node.classList.toggle('card-transparent', a.cardMode === 'transparent');
    for (const [key, visible] of Object.entries({ title: a.showTitle, context: a.showContext, base: a.showBase, filters: a.showFilters, description: a.showDescription, notes: a.showNotes, legend: a.showLegend, labels: a.showLabels })) node.classList.toggle(`hide-${key}`, !visible);
    node.style.setProperty('--block-bg', a.cardColor);
    node.style.setProperty('--appearance-text', a.textColor);
    node.style.setProperty('--table-head-bg', a.table.headBg); node.style.setProperty('--table-head-color', a.table.headColor);
    node.style.setProperty('--table-row-bg', a.table.rowBg); node.style.setProperty('--table-row-color', a.table.rowColor);
    node.style.setProperty('--table-cell-bg', a.table.cellBg); node.style.setProperty('--table-cell-color', a.table.cellColor);
    node.style.setProperty('--table-head-align', a.table.headAlign); node.style.setProperty('--table-row-align', a.table.rowAlign);
    node.style.setProperty('--table-value-align', a.table.valueAlign); node.dataset.tableOrientation = a.table.orientation;
  }
  function applyPartAppearance(node, block) {
    const a = appearanceOf(block); const hidden = new Set(a.hiddenParts);
    for (const key of APPEARANCE_PART_KEYS) node.classList.toggle(`hide-part-${key}`, hidden.has(key));
    const targets = {
      title: '.block-title h3', context: '.block-context', base: '.base-tag', filters: '.pf-badge,.block-filter-origin',
      notes: '.block-notes', legend: '.legend,.donut-legend', description: '.kpi-sub,.text-body,.donut svg text.tick',
      value: '.kpi-value,.donut-total', chart: '.chart,.donut', tableHead: '.s-table thead th', tableRows: '.s-table tbody th', tableValues: '.s-table tbody td',
      textBody: '.text-body', filterControl: '.filter-control-wrap,.filter-select'
    };
    const fontBases = { title: 13.5, context: 10.5, base: 10, filters: 10, notes: 10.5, legend: 10.5, description: 12.5, value: 32, tableHead: 9.5, tableRows: 11, tableValues: 11, textBody: 12.5, filterControl: 11 };
    for (const key of APPEARANCE_PART_KEYS) {
      const color = a.partColors[key]; const scale = a.partScales[key];
      if (!color && !scale) continue;
      node.querySelectorAll(targets[key]).forEach((target) => {
        if (color) { target.style.setProperty('color', color, 'important'); target.style.setProperty('fill', color, 'important'); }
        let baseSize = fontBases[key];
        if (key === 'title' && node.classList.contains('kpi')) baseSize = 10.5;
        if (key === 'value' && target.matches('.donut-total')) baseSize = 18;
        if (key === 'description' && target.matches('.kpi-sub,.donut svg text.tick')) baseSize = 10.5;
        if (scale && baseSize) target.style.setProperty('font-size', `${(baseSize * scale).toFixed(1)}px`, 'important');
      });
    }
    const chartScale = a.partScales.chart;
    if (chartScale) node.querySelectorAll('.chart,.donut').forEach((target) => { target.style.setProperty('transform', `scale(${chartScale})`); target.style.setProperty('transform-origin', 'center'); });
  }
  function fixedFilters() { return state.panelFilters.filter((f) => f.fixo).map(({ campo, valores, rotulo, rotuloCampo, base }) => ({ campo, valores, rotulo, rotuloCampo, base })); }

  // Desfazer/refazer: fotografias da estrutura do painel (blocos, nome e filtros fixos).
  const history = { past: [], future: [], last: null, restoring: false };
  function snapshot() { return JSON.stringify({ nome: state.panel.nome, paginas: state.panel.paginas, prancheta: state.panel.prancheta, blocos: state.panel.blocos.map(stripBlock), filtros: fixedFilters() }); }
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
    const filterBlockState = (blocks) => blocks.filter(isFilter).map((block) => [block.id, block.base, block.campo, block.selecionados || []]);
    const filtersChanged = JSON.stringify(data.filtros) !== JSON.stringify(fixedFilters())
      || JSON.stringify(filterBlockState(data.blocos)) !== JSON.stringify(filterBlockState(state.panel.blocos));
    state.panel.nome = data.nome; el.panelName.value = data.nome;
    if (data.paginas) state.panel.paginas = data.paginas;
    if (data.prancheta) state.panel.prancheta = normalizedBoard(data.prancheta);
    state.panel.blocos = data.blocos.map((b) => {
      const previous = old.get(b.id);
      if (isText(b) || isFilter(b)) return { ...b };
      const same = previous && JSON.stringify(previous.especificacao) === JSON.stringify(b.especificacao);
      return { ...b, resultado: same && !filtersChanged ? previous.resultado : null, erro: null };
    });
    const filterIds = new Set(state.panel.blocos.filter(isFilter).map((block) => block.id));
    state.panelFilters = [...data.filtros.map((f) => ({ ...f, fixo: true, origem: 'painel' })), ...state.panelFilters.filter((f) => !f.fixo && !filterIds.has(f.origem)), ...filterBlockEntries()];
    syncFilterFocus();
    renderPanelFilters(); renderBlocks(); renderPageTabs();
    state.panel.blocos.filter((b) => !isText(b) && !isFilter(b) && !b.resultado).forEach(enqueue);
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
    el.monthPop.innerHTML = `<div class="month-pop-head"><strong>Competência</strong><span>Selecione os meses de referência</span></div><div class="month-grid">${MONTHS.map((m, i) => {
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
      renderVisualPicker();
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
  // O pedido fica visível. A expansão mostra sugestões e opções de criação.
  function setSetup(open) {
    el.setupPanel.classList.toggle("expanded", open);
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
    state.baseConfirmed = true;
    $('sidebarBaseGuide').hidden = true;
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
      if (isText(block) || isFilter(block) || block.proprio) continue;
      keepOwnCompare(block, recorte);
      enqueue(block);
    }
    saveDraft();
  }

  // ---------------------------------------------------------------- assistente
  function renderSuggestions(items) {
    el.suggestions.innerHTML = (items || []).map((text) => `<button type="button" class="chip" data-suggest="${escapeHtml(text)}">${escapeHtml(text)}</button>`).join('');
  }
  function setAskButtonLabel(text) {
    const label = el.askButton.querySelector('.ask-button-label');
    if (label) label.textContent = text;
    else el.askButton.textContent = text;
  }
  async function interpret(text) {
    const recorte = state.panel.recorte || readRecorte();
    const refiningBlock = state.refining ? state.panel.blocos.find((b) => b.id === state.refining) : null;
    el.askButton.disabled = true; el.askButton.setAttribute('aria-busy', 'true'); setAskButtonLabel('Analisando…');
    try {
      const baseId = refiningBlock?.especificacao.base || state.base;
      let currentSpec = refiningBlock?.especificacao ? JSON.parse(JSON.stringify(refiningBlock.especificacao)) : null;
      if (isBlankVisual(refiningBlock) && currentSpec) {
        const kind = currentSpec.visual?.tipo;
        if (kind === 'mapa' && state.catalogs[baseId]?.base?.uf_inteira) {
          currentSpec.linhas = ['municipio']; currentSpec.colunas = [];
          currentSpec.recorte.comparar = 'uf';
        } else if (!['indicador', 'tabela'].includes(kind)) currentSpec.linhas = ['mes'];
      }
      const data = await api('studio_interpret', { base: baseId, texto: text, recorte, especificacao: currentSpec, ajustar: Boolean(refiningBlock) });
      state.pending = data.ok ? { ...data, pedido: text, refining: refiningBlock?.id || null } : null;
      renderInterpretation(data, refiningBlock);
    } catch (error) {
      renderInterpretation({ ok: false, error: error.message, reconhecido: [], nao_entendido: [] }, refiningBlock);
    } finally {
      const activeBlock = state.refining ? state.panel.blocos.find((block) => block.id === state.refining) : null;
      el.askButton.removeAttribute('aria-busy'); setAskButtonLabel(activeBlock && !isBlankVisual(activeBlock) ? 'Enviar ajuste' : 'Enviar pedido'); el.askButton.disabled = !el.askInput.value.trim();
    }
  }
  function renderInterpretation(data, refiningBlock) {
    el.interp.hidden = false;
    const configuringVisual = isBlankVisual(refiningBlock);
    const chips = (data.reconhecido || []).map((item) => `<span class="rec-chip t-${escapeHtml(item.tipo)}"><q>${escapeHtml(item.trecho)}</q><b>${escapeHtml(item.texto)}</b></span>`).join('');
    const leftovers = (data.nao_entendido || []).length ? `<p class="leftover">Não usei: ${data.nao_entendido.map((w) => `<s>${escapeHtml(w)}</s>`).join(' ')}</p>` : '';
    if (!data.ok) {
      el.interp.className = 'interp is-error';
      el.interp.innerHTML = `<div class="interp-main"><div class="interp-head"><strong>${configuringVisual ? 'Não consegui configurar este visual' : 'Não consegui montar este bloco'}</strong><button type="button" class="x" data-act="close-interp" aria-label="Fechar">×</button></div>
        <p class="interp-error">${escapeHtml(data.error || 'Pedido não reconhecido.')}</p>
        ${chips ? `<div class="rec-list">${chips}</div>` : ''}${leftovers}
        ${data.base_alternativa ? `<p class="hint">O pedido combina melhor com ${escapeHtml(data.base_alternativa.nome)}.</p><button type="button" class="s-btn ghost" data-switch-base="${escapeHtml(data.base_alternativa.id)}">Usar ${escapeHtml(data.base_alternativa.nome_curto)} e analisar novamente</button>` : '<p class="hint">Confira a base escolhida. Cada fonte oferece medidas, dimensões e períodos próprios. Experimente:</p>'}
        <div class="suggestions">${(data.sugestoes || state.catalog?.sugestoes || []).map((t) => `<button type="button" class="chip" data-suggest="${escapeHtml(t)}">${escapeHtml(t)}</button>`).join('')}</div>
        <div class="interp-actions"><button type="button" class="s-btn ghost" data-act="manual">Montar com cliques</button></div></div>`;
      return;
    }
    el.interp.className = 'interp';
    const card = (data.cartao || []).map((line) => `<div class="card-line"><span>${escapeHtml(line.rotulo)}</span><b>${escapeHtml(line.valor)}</b></div>`).join('');
    const assumptions = (data.suposicoes || []).map((s) => `<li>${escapeHtml(s)}</li>`).join('');
    const source = data.conhecimento || {};
    const knowledge = `<details class="studio-knowledge"><summary>Como o visual e a fonte funcionam</summary>
      <p><strong>Visual:</strong> ${escapeHtml(data.explicacao_visual || '')}</p>
      <p><strong>Arquivo:</strong> ${escapeHtml(source.fonte || '')}</p>
      <p><strong>Local:</strong> ${escapeHtml(source.local || '')} · <strong>Tempo:</strong> ${escapeHtml(source.tempo || '')}</p>
      ${(source.notas || []).map((note) => `<p>${escapeHtml(note)}</p>`).join('')}</details>`;
    el.interp.innerHTML = `<div class="interp-main">
      <div class="interp-head"><strong>${configuringVisual ? 'Visual configurado' : refiningBlock ? 'Ajuste entendido' : 'Entendi assim'}</strong><span class="interp-title">${escapeHtml(data.titulo || '')}</span><button type="button" class="x" data-act="close-interp" aria-label="Fechar">×</button></div>
      <div class="rec-list" aria-label="Termos reconhecidos">${chips}</div>${leftovers}
      <div class="interp-grid"><div class="card-lines">${card}</div>
        <div class="interp-side">${assumptions ? `<div class="assume"><strong>Suposições que fiz</strong><ul>${assumptions}</ul></div>` : ''}
          ${knowledge}
          <details class="dsl-box"><summary>Ver na linguagem simplificada</summary><pre>${escapeHtml(data.dsl || '')}</pre></details></div></div>
      <div class="interp-actions"><button type="button" class="s-btn primary" data-act="create">${configuringVisual ? 'Criar visual' : refiningBlock ? 'Aplicar ao bloco' : 'Criar bloco'}</button><button type="button" class="s-btn ghost" data-act="adjust">Ajustar nos menus</button><button type="button" class="s-btn ghost" data-act="close-interp">Descartar</button></div>
    </div>`;
  }
  function closeInterpretation() { el.interp.hidden = true; el.interp.innerHTML = ''; state.pending = null; }
  function setRefining(blockId) {
    state.refining = blockId;
    const block = state.panel.blocos.find((b) => b.id === blockId);
    const configuringVisual = isBlankVisual(block);
    if (block) setSetup(true);
    el.askForm.classList.toggle('refining', Boolean(block) && !configuringVisual);
    el.askForm.classList.toggle('configuring-visual', configuringVisual);
    setAskButtonLabel(block && !configuringVisual ? 'Enviar ajuste' : 'Enviar pedido');
    if (el.askButton.getAttribute('aria-busy') !== 'true') el.askButton.disabled = !el.askInput.value.trim();
    el.askInput.placeholder = configuringVisual ? 'Ex.: leitos existentes por tipo de leito' : block ? 'Ex.: agora só mulheres · troca para faixa etária · em barras' : `Ex.: ${state.catalog?.sugestoes?.[0] || 'cobertura da tríplice viral por mês'}`;
    document.querySelectorAll('.block.is-refining').forEach((n) => n.classList.remove('is-refining'));
    let banner = el.askForm.querySelector('.refine-banner');
    if (block) {
      document.getElementById(`b-${block.id}`)?.classList.add('is-refining');
      if (!banner) { banner = document.createElement('div'); banner.className = 'refine-banner'; el.askForm.prepend(banner); }
      banner.innerHTML = `${configuringVisual ? 'Configurando visual' : 'Ajustando'}: <b>${escapeHtml(configuringVisual ? visualLabel(block) : block.titulo)}</b> <button type="button" data-act="stop-refine" aria-label="Parar de ajustar">×</button>`;
      el.askInput.focus();
    } else if (banner) banner.remove();
  }
  function acceptPending() {
    const pending = state.pending; if (!pending) return;
    const proprio = !sameRecorte(pending.especificacao.recorte, state.panel.recorte);
    if (pending.refining) {
      const block = state.panel.blocos.find((b) => b.id === pending.refining);
      if (block) {
        const wasEmpty = isBlankVisual(block);
        Object.assign(block, { especificacao: pending.especificacao, titulo: pending.titulo, pedido: `${block.pedido && !wasEmpty ? block.pedido + ' → ' : ''}${pending.pedido}`, proprio, compararProprio: ownCompare(pending.especificacao), resultado: null, vazio_visual: false });
        if (wasEmpty) { block.largura = defaultWidth(pending.especificacao); delete block.largura_px; delete block.altura; }
        renderBlocks(); enqueue(block);
      }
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
    el.askInput.value = ''; el.askButton.disabled = true;
    closeInterpretation(); saveDraft();
    setSetup(false);  // bloco criado: a caixa fecha e o painel volta a ter o espaço
  }

  // ---------------------------------------------------------------- filtros do painel (filtro cruzado)
  function syncFilterFocus(preferred = state.filterFocusId) {
    const origins = state.panelFilters.filter((filter) => !filter.fixo).map((filter) => filter.origem);
    state.filterFocusId = preferred && origins.includes(preferred) ? preferred : origins.at(-1) || null;
  }
  function panelFiltersFor(block) {
    const filters = state.panelFilters.filter((filter) => filter.origem !== block.id);
    const fixed = filters.filter((filter) => filter.fixo).map(({ campo, valores, rotulo, base }) => ({ campo, valores, rotulo, base }));
    const clicks = new Map();
    for (const filter of filters.filter((item) => !item.fixo)) {
      const key = `${filter.base || ''}:${filter.campo}`;
      const current = clicks.get(key) || { campo: filter.campo, base: filter.base, valores: [], rotulos: [] };
      filter.valores.forEach((value, index) => {
        const code = String(value);
        if (current.valores.includes(code)) return;
        current.valores.push(code);
        const label = filter.rotulos?.[index] || (filter.valores.length === 1 ? filter.rotulo : code);
        if (label) current.rotulos.push(label);
      });
      clicks.set(key, current);
    }
    const selected = [...clicks.values()].map((filter) => ({
      campo: filter.campo,
      base: filter.base,
      valores: filter.valores,
      rotulo: filter.rotulos.length > 3 ? `${filter.rotulos.slice(0, 3).join(', ')} e mais ${filter.rotulos.length - 3}` : filter.rotulos.join(', ')
    }));
    return [...fixed, ...selected];
  }
  function renderPanelFilters() {
    const chips = state.panelFilters.map((f, i) => {
      const fieldLabel = f.rotuloCampo || dimInfo(f.campo, f.base || state.base)?.rotulo || f.campo;
      return `<span class="pf-chip ${f.fixo ? 'fixed' : ''}" title="${f.fixo ? 'Filtro fixo: fica salvo com o painel' : 'Filtro por clique: Esc limpa'}"><i style="background:${colorFor(f.campo, f.valores[0], 0, f.base || state.base)}"></i>${f.fixo ? '<em>fixo</em>' : ''}${escapeHtml(fieldLabel)}: <b>${escapeHtml(f.rotulo)}</b><button type="button" data-pf-remove="${i}" aria-label="Remover filtro">×</button></span>`;
    }).join('');
    el.panelFilterCount.textContent = state.panelFilters.length;
    el.panelFilterCount.hidden = state.panelFilters.length === 0;
    el.panelFilterToggle.classList.toggle('has-filters', state.panelFilters.length > 0);
    el.panelFilterToggle.setAttribute('aria-label', state.panelFilters.length
      ? `Filtros gerais do painel, ${state.panelFilters.length} ativo${state.panelFilters.length === 1 ? '' : 's'}`
      : 'Filtros gerais do painel');
    el.panelFilters.classList.toggle('active', state.panelFilters.length > 0);
    el.panelFilters.innerHTML = `${state.panelFilters.length ? `<div class="pf-list">${chips}</div>` : ''}
      <div class="pf-controls"><button type="button" class="pf-add" data-pf-add="1">+ Adicionar filtro fixo</button>
      ${state.panelFilters.some((f) => !f.fixo) ? '<button type="button" class="pf-clear" data-pf-clear="1">Limpar filtros de clique</button>' : ''}</div>
      ${state.panelFilters.length ? '' : '<span class="pf-hint">Filtros por clique em barras, fatias e legendas também aparecem aqui.</span>'}`;
    if (el.previewFilters) el.previewFilters.innerHTML = state.panelFilters.length
      ? `${chips}<button type="button" class="preview-clear-filters" data-pf-clear="1">Limpar filtros</button>`
      : '<span class="preview-no-filters">Sem filtros ativos</span>';
  }
  function refreshAfterFilters(sourceId = null) {
    for (const other of state.panel.blocos) {
      if (isText(other) || isFilter(other)) {
        if (other.id === sourceId && isFilter(other)) { const filterNode = document.getElementById(`b-${other.id}`); if (filterNode) drawBlock(filterNode, other); }
        continue;
      }
      const node = document.getElementById(`b-${other.id}`);
      if (other.id === sourceId) { if (node && other.resultado) drawBlock(node, other); }
      else enqueue(other);
    }
  }
  // Segmentador: escolhe um campo da base ativa e as categorias; vale para todos os blocos.
  let slicerEl = null;
  function closeSlicer() {
    slicerEl?.remove(); slicerEl = null;
    el.panelFilters.hidden = false;
  }
  function openSlicer() {
    closeSlicer();
    const catalog = state.catalog; if (!catalog) return;
    const dims = catalog.dimensoes.filter((d) => d.tipo !== 'intervalo' && (catalog.valores[d.id] || []).length);
    slicerEl = document.createElement('div');
    slicerEl.className = 'block-menu slicer global-filter-slicer';
    slicerEl.innerHTML = `<div class="slicer-head"><div><strong>Adicionar filtro fixo</strong><span>${escapeHtml(catalog.base.nome_curto)} · aplicado aos gráficos</span></div></div>
      <select class="slicer-dim">${dims.map((d) => `<option value="${d.id}">${escapeHtml(d.rotulo)}</option>`).join('')}</select>
      <input type="search" class="slicer-search" placeholder="Buscar…">
      <div class="slicer-values"></div>
      <div class="slicer-actions"><button type="button" class="s-btn ghost" data-slicer="cancel">Cancelar</button><button type="button" class="s-btn primary" data-slicer="apply">Aplicar</button></div>`;
    el.panelFilters.hidden = true;
    el.panelFilters.after(slicerEl);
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
  }
  function applySlicer() {
    const dim = slicerEl.querySelector('.slicer-dim').value;
    const values = [...slicerEl.querySelectorAll('.slicer-values input:checked')].map((i) => i.value);
    const labels = (state.catalog.valores[dim] || []).filter((v) => values.includes(v.id)).map((v) => v.rotulo);
    state.panelFilters = state.panelFilters.filter((f) => f.campo !== dim);
    if (values.length) state.panelFilters.unshift({ campo: dim, valores: values, rotulo: labels.length > 3 ? `${labels.slice(0, 3).join(', ')} e mais ${labels.length - 3}` : labels.join(', '), rotuloCampo: dimInfo(dim, state.base)?.rotulo, origem: 'painel', base: state.base, fixo: true });
    syncFilterFocus(); closeSlicer(); renderPanelFilters(); refreshAfterFilters(); saveDraft();
  }
  function toggleCategoryFilter(block, dimension, code, label) {
    if (!dimension || code === '' || code === undefined) return;
    const dimLabel = dimInfo(dimension, block.especificacao.base)?.rotulo || dimension;
    // Filtros de gráficos diferentes podem coexistir. Valores da mesma dimensão
    // são combinados como alternativas; filtros fixos seguem como restrições próprias.
    const existing = state.panelFilters.findIndex((f) => !f.fixo && f.campo === dimension && f.origem === block.id);
    const node = document.getElementById(`b-${block.id}`);
    if (existing >= 0) {
      const active = state.panelFilters[existing];
      const value = String(code);
      const index = active.valores.findIndex((item) => String(item) === value);
      const labels = active.rotulos || (active.valores.length === 1 ? [active.rotulo] : active.valores.map(String));
      if (index >= 0) {
        active.valores.splice(index, 1); labels.splice(index, 1);
        if (!active.valores.length) state.panelFilters.splice(existing, 1);
        else {
          active.rotulos = labels;
          active.rotulo = labels.length > 3 ? `${labels.slice(0, 3).join(', ')} e mais ${labels.length - 3}` : labels.join(', ');
        }
      } else {
        const dimensionValues = new Set(state.panelFilters.filter((filter) => !filter.fixo && filter.campo === dimension).flatMap((filter) => filter.valores.map(String)));
        if (!dimensionValues.has(value) && dimensionValues.size >= MAX_PANEL_FILTER_VALUES) { toast(`Este campo já tem ${MAX_PANEL_FILTER_VALUES} categorias selecionadas no painel.`); return; }
        active.valores.push(value); labels.push(label);
        active.rotulos = labels;
        active.rotulo = labels.length > 3 ? `${labels.slice(0, 3).join(', ')} e mais ${labels.length - 3}` : labels.join(', ');
      }
    } else {
      const dimensionValues = new Set(state.panelFilters.filter((filter) => !filter.fixo && filter.campo === dimension).flatMap((filter) => filter.valores.map(String)));
      if (!dimensionValues.has(String(code)) && dimensionValues.size >= MAX_PANEL_FILTER_VALUES) { toast(`Este campo já tem ${MAX_PANEL_FILTER_VALUES} categorias selecionadas no painel.`); return; }
      if (state.panelFilters.length >= MAX_PANEL_FILTERS) { toast(`Você pode manter até ${MAX_PANEL_FILTERS} filtros no painel.`); return; }
    state.panelFilters.push({ campo: dimension, valores: [String(code)], rotulos: [label], rotulo: label, rotuloCampo: dimLabel, origem: block.id, base: block.especificacao.base });
    }
    syncFilterFocus(block.id);
    renderPanelFilters();
    refreshAfterFilters(block.id);
    node?.focus({ preventScroll: true });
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
    if (state.preview) return;
    if (state.panel.paginas.length >= 12) { toast('Use até 12 páginas por painel.'); return; }
    const used = new Set(state.panel.paginas.map((p) => p.nome)); let n = state.panel.paginas.length + 1;
    while (used.has(`Página ${n}`)) n += 1;
    const page = { id: uid(), nome: `Página ${n}` };
    state.panel.paginas.push(page); switchPage(page.id); saveDraft();
    setTimeout(() => renamePage(page.id), 30);
  }
  function renamePage(id) {
    if (state.preview) return;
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
    if (state.preview) return;
    const page = state.panel.paginas.find((p) => p.id === id); if (!page) return;
    if (state.panel.paginas.length >= 12) { toast('Use até 12 páginas por painel.'); return; }
    const copy = { id: uid(), nome: `${page.nome} (cópia)`.slice(0, 40) };
    state.panel.paginas.splice(state.panel.paginas.indexOf(page) + 1, 0, copy);
    for (const block of state.panel.blocos.filter((b) => b.pagina === id)) {
      const duplicate = isText(block) || isFilter(block) ? { ...stripBlock(block), id: uid(), pagina: copy.id } : { ...stripBlock(block), id: uid(), pagina: copy.id, especificacao: JSON.parse(JSON.stringify(block.especificacao)), resultado: block.resultado };
      state.panel.blocos.push(duplicate);
      if (isFilter(duplicate) && duplicate.selecionados.length) state.panelFilters.push(...filterBlockEntries([duplicate]));
    }
    switchPage(copy.id); saveDraft(); toast(`Página “${page.nome}” duplicada.`);
  }
  function movePage(id, step) {
    if (state.preview) return;
    const list = state.panel.paginas; const i = list.findIndex((p) => p.id === id); const j = i + step;
    if (i < 0 || j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]]; renderPageTabs(); saveDraft();
  }
  function deletePage(id) {
    if (state.preview) return;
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
  // A prancheta tem medidas próprias; o enquadramento visual acompanha a largura,
  // enquanto novas linhas crescem dentro da área rolável, sem encolher os gráficos.
  let boardScale = 1;
  let boardZoomMode = 'fit';
  let manualBoardScale = 1;
  const MIN_BOARD_SCALE = 0.25;
  const MAX_BOARD_SCALE = 2.5;
  const BOARD_ZOOM_STEP = 0.1;
  let boardFrame = null;
  function snap(value) { return Math.round(value / GRID_SIZE) * GRID_SIZE; }
  function normalizedBoard(value = state.panel?.prancheta) {
    const width = Number.isFinite(Number(value?.largura_px)) ? Number(value.largura_px) : DEFAULT_BOARD_WIDTH;
    const height = Number.isFinite(Number(value?.altura_px)) ? Number(value.altura_px) : 0;
    return {
      largura_px: Math.max(MIN_BOARD_WIDTH, Math.min(MAX_BOARD_WIDTH, snap(width))),
      altura_px: height <= 0 ? 0 : Math.max(MIN_BOARD_HEIGHT, Math.min(MAX_BOARD_HEIGHT, snap(height)))
    };
  }
  function requiredBoardWidth() {
    return Math.min(MAX_BOARD_WIDTH, Math.max(MIN_BOARD_WIDTH, ...state.panel.blocos.map((block) => (validCoord(block.x_px, MAX_BOARD_WIDTH) ? block.x_px : 0) + blockWidthPx(block))));
  }
  function requiredBoardHeight() {
    return Math.min(MAX_BOARD_HEIGHT, Math.max(MIN_BOARD_HEIGHT, ...state.panel.blocos.filter((block) => validCoord(block.y_px, MAX_BOARD_HEIGHT)).map((block) => block.y_px + blockHeightPx(block) + GRID_SIZE * 4)));
  }
  function applyBoardSize(width, height, persist = true) {
    const nextWidth = Math.max(requiredBoardWidth(), MIN_BOARD_WIDTH, Math.min(MAX_BOARD_WIDTH, snap(Number(width) || boardWidth())));
    const nextHeight = Math.max(requiredBoardHeight(), MIN_BOARD_HEIGHT, Math.min(MAX_BOARD_HEIGHT, snap(Number(height) || MIN_BOARD_HEIGHT)));
    state.panel.prancheta = { largura_px: nextWidth, altura_px: nextHeight };
    renderBlocks();
    if (persist) saveDraft();
  }
  function widthFromSpan(span) {
    const width = boardWidth();
    const col = (width - GRID_SIZE * 11) / 12;
    return Math.max(MIN_WIDTH, Math.min(width, Math.floor((col * span + GRID_SIZE * (span - 1)) / GRID_SIZE) * GRID_SIZE));
  }
  function defaultBlockHeight(block) {
    if (isText(block)) return 240;
    if (isFilter(block)) return 250;
    const kind = block.especificacao?.visual?.tipo;
    if (kind === 'indicador') return 168;
    if (kind === 'tabela' || block.vista === 'tabela') return 408;
    if (kind === 'mapa') return 372;
    if (kind === 'barras_horizontais') return 360;
    if (kind === 'rosca') return 324;
    return 312;
  }
  function blockWidthPx(block) {
    if (validWidthPx(block.largura_px)) return Math.max(MIN_WIDTH, Math.min(boardWidth(), snap(block.largura_px)));
    const span = isText(block) ? (validSpan(block.largura) ? block.largura : 12) : isFilter(block) ? (validSpan(block.largura) ? block.largura : 4) : normalizeWidth(block.largura, block.especificacao);
    return widthFromSpan(span);
  }
  function blockHeightPx(block) { return validHeight(block.altura) || defaultBlockHeight(block); }
  function layoutMissingBlocks(visible) {
    const missing = visible.filter((block) => !validCoord(block.x_px, boardWidth()) || !validCoord(block.y_px, MAX_BOARD_HEIGHT));
    if (!missing.length) return;
    const positioned = visible.filter((block) => !missing.includes(block));
    if (!positioned.length) {
      let x = 0; let y = 0; let rowHeight = 0;
      for (const block of visible) {
        const width = blockWidthPx(block); const height = blockHeightPx(block);
        if (x > 0 && x + width > boardWidth()) { x = 0; y += rowHeight + GRID_SIZE; rowHeight = 0; }
        block.x_px = x; block.y_px = y; block.largura_px = width; block.altura = height;
        x += width + GRID_SIZE; rowHeight = Math.max(rowHeight, height);
      }
      return;
    }
    let y = Math.max(...positioned.map((block) => block.y_px + blockHeightPx(block))) + GRID_SIZE;
    for (const block of missing) { block.x_px = 0; block.y_px = snap(y); block.largura_px = blockWidthPx(block); block.altura = blockHeightPx(block); y = block.y_px + block.altura + GRID_SIZE; }
  }
  function fitBoard() {
    cancelAnimationFrame(boardFrame);
    boardFrame = requestAnimationFrame(() => {
      const viewport = $('boardViewport');
      const height = Math.min(MAX_BOARD_HEIGHT, Math.max(MIN_BOARD_HEIGHT, normalizedBoard().altura_px, ...Array.from(el.blocks.children, (node) => {
        const block = state.panel.blocos.find((item) => item.id === node.dataset.id);
        return block && validCoord(block.y_px, MAX_BOARD_HEIGHT) ? block.y_px + blockHeightPx(block) + GRID_SIZE * 4 : 0;
      })));
      const width = Math.min(MAX_BOARD_WIDTH, Math.max(boardWidth(), requiredBoardWidth()));
      state.panel.prancheta = { ...normalizedBoard(), largura_px: width };
      $('boardWidthInput').value = width;
      $('boardHeightInput').value = height;
      if (viewport.clientWidth) {
        const availableWidth = Math.max(1, viewport.clientWidth - (state.preview ? 32 : 2));
        const widthScale = Math.max(0.1, availableWidth / Math.max(width, 1));
        const fitScale = state.preview ? widthScale : Math.min(widthScale, 1);
        boardScale = state.preview || boardZoomMode === 'fit' ? fitScale : manualBoardScale;
      }
      $('boardZoomLevel').textContent = `${Math.round(boardScale * 100)}%`;
      $('boardZoomOut').disabled = boardScale <= MIN_BOARD_SCALE;
      $('boardZoomIn').disabled = boardScale >= MAX_BOARD_SCALE;
      $('boardZoomFit').setAttribute('aria-pressed', String(boardZoomMode === 'fit'));
      if (!viewport.clientWidth) return;
      const surface = $('boardSurface');
      const frame = $('boardSurfaceFrame');
      frame.style.width = `${width * boardScale}px`;
      frame.style.height = `${height * boardScale}px`;
      surface.style.width = `${width}px`;
      surface.style.height = `${height}px`;
      surface.style.transform = `scale(${boardScale})`;
      el.blocks.style.width = `${width}px`;
      el.blocks.style.height = `${height}px`;
      const ruler = $('boardRulerX');
      ruler.innerHTML = Array.from({ length: 5 }, (_, index) => `<span>${Math.round(width * index / 4).toLocaleString('pt-BR')} px</span>`).join('');
      ruler.style.width = `${width * boardScale}px`;
      ruler.style.left = `${26 - viewport.scrollLeft}px`;
      ruler.style.right = 'auto';
    });
  }
  function setBoardZoom(delta) {
    const base = boardZoomMode === 'fit' ? boardScale : manualBoardScale;
    manualBoardScale = Math.max(MIN_BOARD_SCALE, Math.min(MAX_BOARD_SCALE, Math.round((base + delta) * 100) / 100));
    boardZoomMode = 'manual';
    fitBoard();
  }
  function fitBoardToViewport() {
    boardZoomMode = 'fit';
    fitBoard();
  }
  const boardObserver = new ResizeObserver(fitBoard);
  boardObserver.observe($('boardViewport'));
  boardObserver.observe(el.blocks);
  $('boardViewport').addEventListener('scroll', fitBoard, { passive: true });
  function renderBlocks() {
    ensurePages();
    const visible = state.panel.blocos.filter(onPage);
    $('canvasBoard').hidden = false;
    $('sidebarBaseGuide').hidden = state.baseConfirmed || state.panel.blocos.length > 0 || state.preview;
    layoutMissingBlocks(visible);
    const existing = new Map(Array.from(el.blocks.children).map((node) => [node.dataset.id, node]));
    const order = [];
    for (const block of visible) {
      block.largura = isText(block) ? (validSpan(block.largura) ? block.largura : 12) : isFilter(block) ? (validSpan(block.largura) ? block.largura : 4) : normalizeWidth(block.largura, block.especificacao);
      block.altura = validHeight(block.altura);
      block.largura_px = blockWidthPx(block);
      block.altura = blockHeightPx(block);
      block.x_px = snap(Math.max(0, Math.min(boardWidth() - block.largura_px, block.x_px)));
      block.y_px = snap(Math.max(0, Math.min(MAX_BOARD_HEIGHT - block.altura, block.y_px)));
      let node = existing.get(block.id);
      if (!node) {
        node = document.createElement('article');
        node.className = 'block'; node.id = `b-${block.id}`; node.dataset.id = block.id;
        node.tabIndex = -1;
      }
      existing.delete(block.id);
      node.style.left = `${block.x_px}px`; node.style.top = `${block.y_px}px`;
      node.style.width = `${block.largura_px}px`; node.style.height = `${block.altura}px`;
      node.dataset.width = block.largura_px; node.dataset.height = block.altura;
      node.dataset.h = '1';
      node.classList.toggle('kpi', !isText(block) && !isFilter(block) && block.especificacao.visual.tipo === 'indicador' && block.vista !== 'tabela');
      node.classList.toggle('text-block', isText(block));
      node.classList.toggle('visual-empty', isBlankVisual(block));
      drawBlock(node, block);
      order.push(node);
    }
    existing.forEach((node) => node.remove());
    order.forEach((node) => el.blocks.append(node));
    updatePanelMeta(); updateProgress(); renderPageTabs(); fitBoard();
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
    const used = new Set(state.panel.blocos.filter((b) => !isText(b)).map((b) => isFilter(b) ? b.base : b.especificacao?.base).filter(Boolean));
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
  function sanitizeRichHtml(raw) {
    const doc = new DOMParser().parseFromString(String(raw || ''), 'text/html');
    const allowed = new Set(['p', 'div', 'h2', 'h3', 'h4', 'b', 'strong', 'i', 'em', 'u', 'br', 'ul', 'ol', 'li', 'span']);
    const clean = (node) => {
      if (node.nodeType === Node.TEXT_NODE) return escapeHtml(node.nodeValue);
      if (node.nodeType !== Node.ELEMENT_NODE) return '';
      const tag = node.tagName.toLowerCase();
      if (['script', 'style', 'iframe', 'object', 'svg', 'math'].includes(tag)) return '';
      const children = [...node.childNodes].map(clean).join('');
      if (!allowed.has(tag)) return children;
      const styles = [];
      const color = node.style?.color?.trim();
      if (color && (/^#[0-9a-f]{3,8}$/i.test(color) || /^rgba?\([\d.,%\s]+\)$/i.test(color))) styles.push(`color:${color}`);
      const size = Number.parseFloat(node.style?.fontSize || '');
      if (Number.isFinite(size) && size >= 10 && size <= 48) styles.push(`font-size:${size}px`);
      const align = node.style?.textAlign?.trim().toLowerCase();
      if (['left', 'center', 'right', 'justify'].includes(align)) styles.push(`text-align:${align}`);
      const attr = styles.length ? ` style="${escapeHtml(styles.join(';'))}"` : '';
      return tag === 'br' ? '<br>' : `<${tag}${attr}>${children}</${tag}>`;
    };
    return [...doc.body.childNodes].map(clean).join('');
  }
  function alignIcon(align) {
    const paths = {
      left: '<path d="M4 6h16M4 10h11M4 14h16M4 18h11"/>',
      center: '<path d="M4 6h16M7 10h10M4 14h16M7 18h10"/>',
      right: '<path d="M4 6h16M9 10h11M4 14h16M9 18h11"/>',
      justify: '<path d="M4 6h16M4 10h16M4 14h16M4 18h16"/>'
    };
    return `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[align]}</svg>`;
  }
  function drawText(node, block) {
    const editing = block.editando;
    const rich = sanitizeRichHtml(block.texto_html || '') || textHtml(block.texto);
    node.innerHTML = `<header class="block-head">
        <button type="button" class="grip" draggable="true" title="Arrastar para reorganizar" aria-label="Arrastar bloco">⠿</button>
        <div class="block-title">${editing ? '' : `<h3 class="section-title">${escapeHtml(block.titulo || '')}</h3>`}</div>
        <button type="button" class="appearance-btn" data-act="appearance" title="Aparência do bloco" aria-label="Configurar aparência"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14.4 6.1 3.5 3.5M4 20l4.3-1 10.6-10.6a2.5 2.5 0 0 0-3.5-3.5L4.8 15.5 4 20Z"/><path d="M3.5 20.5h17"/></svg></button>
        <button type="button" class="more" data-act="menu" title="Opções do bloco" aria-haspopup="menu">⋯</button></header>
      <div class="text-body">${editing
        ? `<input class="text-title" type="text" maxlength="140" value="${escapeHtml(block.titulo || '')}" placeholder="Título da seção (opcional)">
           <div class="rich-tools" role="toolbar" aria-label="Formatação do texto">
             <div class="rich-tool-group"><button class="rich-tool-kind" type="button" data-rich-action="block-h2" title="Transformar seleção em título" aria-label="Título">Título</button><button class="rich-tool-kind" type="button" data-rich-action="paragraph" title="Transformar seleção em descrição" aria-label="Descrição">Descrição</button></div>
             <div class="rich-tool-group"><button type="button" data-rich-action="size-down" title="Diminuir fonte" aria-label="Diminuir fonte">A−</button><button type="button" data-rich-action="size-up" title="Aumentar fonte" aria-label="Aumentar fonte">A+</button><button type="button" data-rich-action="bold" title="Negrito" aria-label="Negrito"><b>B</b></button><button type="button" data-rich-action="italic" title="Itálico" aria-label="Itálico"><i>I</i></button></div>
             <div class="rich-tool-group rich-align-group">${['left','center','justify','right'].map((a) => `<button type="button" data-rich-action="align-${a}" title="${({left:'Alinhar à esquerda',center:'Centralizar',justify:'Justificar',right:'Alinhar à direita'})[a]}" aria-label="${({left:'Alinhar à esquerda',center:'Centralizar',justify:'Justificar',right:'Alinhar à direita'})[a]}">${alignIcon(a)}</button>`).join('')}</div>
             <label class="rich-color" title="Cor do texto" aria-label="Cor do texto"><span>Cor</span><input type="color" data-rich-color value="#245f9e"></label>
             <button type="button" data-rich-action="line-break" title="Inserir quebra de linha" aria-label="Inserir quebra de linha">↵</button>
           </div>
           <div class="text-rich-editor" contenteditable="true" role="textbox" aria-multiline="true" data-placeholder="Escreva aqui. Selecione um trecho para formatar como título, descrição, negrito, itálico ou cor.">${rich}</div>
           <div class="text-actions"><button type="button" class="s-btn ghost" data-act="text-cancel">Cancelar</button><button type="button" class="s-btn primary" data-act="text-save">Salvar texto</button></div>`
        : (rich || '<p class="muted">Bloco de texto vazio. Use ⋯ → Editar texto.</p>')}</div>`;
    node.insertAdjacentHTML('beforeend', RESIZE_HANDLE);
    if (editing) node.querySelector('.text-rich-editor').focus();
  }
  let savedRichRange = null;
  function rememberRichRange(editor) {
    const selection = window.getSelection();
    if (selection?.rangeCount && editor.contains(selection.getRangeAt(0).commonAncestorContainer)) savedRichRange = selection.getRangeAt(0).cloneRange();
  }
  document.addEventListener('selectionchange', () => {
    const selection = window.getSelection(); const anchor = selection?.anchorNode;
    const editor = anchor && (anchor.nodeType === Node.ELEMENT_NODE ? anchor : anchor.parentElement)?.closest('.text-rich-editor');
    if (editor) rememberRichRange(editor);
  });
  function restoreRichRange(editor) {
    editor.focus();
    if (!savedRichRange || !editor.contains(savedRichRange.commonAncestorContainer)) return null;
    const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(savedRichRange);
    return selection.getRangeAt(0);
  }
  function formatRichSelection(editor, style, value) {
    const range = restoreRichRange(editor);
    if (!range || range.collapsed) { toast('Selecione um trecho do texto para aplicar esta formatação.'); return; }
    const span = document.createElement('span'); span.style[style] = value;
    span.appendChild(range.extractContents()); range.insertNode(span);
    const selection = window.getSelection(); const next = document.createRange(); next.selectNodeContents(span); selection.removeAllRanges(); selection.addRange(next);
    savedRichRange = next.cloneRange();
  }
  function applyRichAction(target) {
    const node = target.closest('.block'); const editor = node?.querySelector('.text-rich-editor');
    if (!node || !editor) return;
    const action = target.dataset.richAction;
    if (action === 'size-up' || action === 'size-down') {
      const range = restoreRichRange(editor);
      if (!range || range.collapsed) { toast('Selecione um trecho para alterar o tamanho da fonte.'); return; }
      const parent = range.startContainer.nodeType === Node.TEXT_NODE ? range.startContainer.parentElement : range.startContainer;
      const current = Number.parseFloat(getComputedStyle(parent).fontSize) || 14;
      formatRichSelection(editor, 'fontSize', `${Math.max(10, Math.min(48, current + (action === 'size-up' ? 2 : -2)))}px`);
      return;
    }
    if (action === 'block-h2' || action === 'paragraph') {
      restoreRichRange(editor); document.execCommand('formatBlock', false, action === 'block-h2' ? 'h2' : 'p'); rememberRichRange(editor); return;
    }
    if (action === 'bold' || action === 'italic') {
      restoreRichRange(editor); document.execCommand(action === 'bold' ? 'bold' : 'italic'); rememberRichRange(editor); return;
    }
    if (action?.startsWith('align-')) {
      restoreRichRange(editor); document.execCommand(({ left: 'justifyLeft', center: 'justifyCenter', right: 'justifyRight', justify: 'justifyFull' })[action.slice(6)]); rememberRichRange(editor); return;
    }
    if (action === 'line-break') { restoreRichRange(editor); document.execCommand('insertHTML', false, '<br><br>'); rememberRichRange(editor); }
  }
  el.blocks.addEventListener('mousedown', (event) => {
    const button = event.target.closest('.rich-tools button');
    if (button) event.preventDefault();
  });
  el.blocks.addEventListener('pointerdown', (event) => {
    const color = event.target.closest('[data-rich-color]');
    if (color) rememberRichRange(color.closest('.block').querySelector('.text-rich-editor'));
  });
  el.blocks.addEventListener('input', (event) => {
    const color = event.target.closest('[data-rich-color]');
    if (color) formatRichSelection(color.closest('.block').querySelector('.text-rich-editor'), 'color', color.value);
  });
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
    const blocks = state.panel.blocos.filter((b) => !isText(b) && !isFilter(b) && !isBlankVisual(b) && onPage(b));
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
  const FILTER_DIMENSION_ORDER = ['estabelecimento', 'municipio', 'gestor_producao', 'gestor', 'gestao', 'natureza', 'natureza_grupo', 'natureza_juridica', 'tipo_unidade', 'sexo', 'faixa_etaria', 'idade'];
  function recommendedFilterDimensions(catalog) {
    const available = (catalog?.dimensoes || []).filter((d) => d.tipo !== 'intervalo' && (catalog.valores[d.id] || []).length);
    const priority = new Map(FILTER_DIMENSION_ORDER.map((id, index) => [id, index]));
    return available.sort((a, b) => (priority.get(a.id) ?? 100) - (priority.get(b.id) ?? 100) || a.rotulo.localeCompare(b.rotulo, 'pt-BR'));
  }
  function filterBlockValues(block) {
    return state.catalogs[block.base]?.valores?.[block.campo] || [];
  }
  function filterBlockSelection(block) {
    const active = state.panelFilters.find((filter) => !filter.fixo && filter.origem === block.id && filter.campo === block.campo);
    return active?.valores?.map(String) || (block.selecionados || []).map(String);
  }
  function setFilterBlockSelection(block, values) {
    const available = new Set(filterBlockValues(block).map((item) => String(item.id)));
    const selected = [...new Set((values || []).map(String).filter((value) => available.has(value)))];
    if (selected.length > MAX_PANEL_FILTER_VALUES) { toast(`Selecione até ${MAX_PANEL_FILTER_VALUES} opções neste filtro.`); return; }
    const activeGroups = state.panelFilters.filter((filter) => filter.origem !== block.id).length;
    if (selected.length && activeGroups >= MAX_PANEL_FILTERS) { toast(`Você pode manter até ${MAX_PANEL_FILTERS} filtros ativos no painel.`); return; }
    block.selecionados = selected;
    state.panelFilters = state.panelFilters.filter((filter) => filter.origem !== block.id);
    if (selected.length) {
      const catalog = state.catalogs[block.base];
      const labels = (catalog?.valores?.[block.campo] || []).filter((item) => selected.includes(String(item.id))).map((item) => item.rotulo);
      const rotuloCampo = catalog?.dimensoes?.find((dimension) => dimension.id === block.campo)?.rotulo || block.campo;
      state.panelFilters.push({ campo: block.campo, valores: selected, rotulos: labels, rotulo: labels.length > 3 ? `${labels.slice(0, 3).join(', ')} e mais ${labels.length - 3}` : labels.join(', '), rotuloCampo, origem: block.id, base: block.base });
    }
    syncFilterFocus(block.id);
    renderPanelFilters(); refreshAfterFilters(block.id); saveDraft();
  }
  function filterBlockEntries(blocks = state.panel.blocos) {
    return blocks.filter(isFilter).filter((block) => block.selecionados?.length).map((block) => {
      const catalog = state.catalogs[block.base];
      const selected = block.selecionados.map(String);
      const labels = (catalog?.valores?.[block.campo] || []).filter((item) => selected.includes(String(item.id))).map((item) => item.rotulo);
      const rotuloCampo = catalog?.dimensoes?.find((item) => item.id === block.campo)?.rotulo || block.campo;
      return { campo: block.campo, valores: selected, rotulos: labels, rotulo: labels.length ? (labels.length > 3 ? `${labels.slice(0, 3).join(', ')} e mais ${labels.length - 3}` : labels.join(', ')) : selected.join(', '), rotuloCampo, origem: block.id, base: block.base };
    });
  }
  function drawFilterBlock(node, block) {
    const catalog = state.catalogs[block.base];
    if (!catalog) {
      node.innerHTML = `<header class="block-head"><div class="block-title"><h3>${escapeHtml(block.titulo || 'Filtro')}</h3><small>Carregando opções da base…</small></div><button type="button" class="appearance-btn" data-act="appearance" title="Configurar visual" aria-label="Configurar aparência do filtro">✎</button><button type="button" class="more" data-act="menu" title="Opções do bloco">⋯</button></header><div class="block-body filter-block-body"><span class="filter-loading">Preparando filtro…</span></div>`;
      ensureCatalog(block.base).then(() => { const current = document.getElementById(`b-${block.id}`); if (current) drawBlock(current, block); });
      return;
    }
    const dimension = catalog.dimensoes.find((item) => item.id === block.campo);
    if (!dimension) {
      node.innerHTML = `<header class="block-head"><div class="block-title"><h3>${escapeHtml(block.titulo || 'Filtro')}</h3><small>Escolha uma dimensão para este filtro.</small></div><button type="button" class="appearance-btn" data-act="appearance" title="Configurar visual" aria-label="Configurar aparência do filtro">✎</button><button type="button" class="more" data-act="menu" title="Opções do bloco">⋯</button></header><div class="block-body filter-block-body"><button type="button" class="filter-config-empty" data-act="filter-config">Configurar filtro</button></div>`;
      return;
    }
    const values = catalog.valores[block.campo] || [];
    const selected = filterBlockSelection(block);
    const options = values.map((item) => {
      const code = escapeHtml(item.id); const label = escapeHtml(item.rotulo); const checked = selected.includes(String(item.id));
      const searchText = escapeHtml(String(item.rotulo).toLocaleLowerCase('pt-BR'));
      if (block.controle === 'buttons') return `<button type="button" class="filter-choice ${checked ? 'selected' : ''}" data-filter-text="${searchText}" data-filter-choice="${code}" aria-pressed="${checked}">${label}</button>`;
      return `<label class="filter-option" data-filter-text="${searchText}"><input data-filter-value type="${block.controle === 'radio' ? 'radio' : 'checkbox'}" name="filter-${escapeHtml(block.id)}" value="${code}" ${checked ? 'checked' : ''}><span>${label}</span></label>`;
    }).join('');
    const control = block.controle === 'select'
      ? `<select class="filter-select" data-filter-select><option value="">Todos</option>${values.map((item) => `<option value="${escapeHtml(item.id)}" ${selected.includes(String(item.id)) ? 'selected' : ''}>${escapeHtml(item.rotulo)}</option>`).join('')}</select>`
      : `<div class="filter-control-wrap">${values.length > 8 ? '<input type="search" class="filter-search" placeholder="Buscar opção…" aria-label="Buscar opções do filtro">' : ''}<div class="filter-options ${block.controle === 'buttons' ? 'as-buttons' : ''} ${['checkbox','radio'].includes(block.controle) ? 'scroll-options' : ''}">${options || '<span class="filter-empty">Sem opções para esta dimensão no recorte.</span>'}</div></div>`;
    const sourceFilters = state.panelFilters.filter((filter) => !filter.fixo && filter.origem === block.id);
    node.classList.toggle('is-filter-source', sourceFilters.length > 0);
    node.classList.toggle('is-filter-focus', sourceFilters.length > 0 && state.filterFocusId === block.id);
    node.innerHTML = `<header class="block-head">
        <button type="button" class="grip" draggable="true" title="Arrastar para reorganizar" aria-label="Arrastar bloco">⠿</button>
        <div class="block-title"><h3 title="${escapeHtml(dimension.rotulo)}">${escapeHtml(block.titulo || dimension.rotulo)}</h3><small>${baseTag(block.base)}<span class="block-context">${escapeHtml(dimension.rotulo)}</span></small></div>
        <button type="button" class="appearance-btn" data-act="appearance" title="Configurar visual" aria-label="Configurar aparência do filtro"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14.4 6.1 3.5 3.5M4 20l4.3-1 10.6-10.6a2.5 2.5 0 0 0-3.5-3.5L4.8 15.5 4 20Z"/><path d="M3.5 20.5h17"/></svg></button>
        <button type="button" class="more" data-act="menu" title="Opções do bloco" aria-haspopup="menu">⋯</button></header>
      ${sourceFilters.length ? `<div class="block-filter-origin"><span>Filtro aplicado aos gráficos</span><button type="button" data-pf-source-clear="${escapeHtml(block.id)}" title="Limpar este filtro" aria-label="Limpar este filtro"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2.5 3.5h15l-5.7 6.4v4.3l-3.6 2V9.9z"/><path d="m12.4 12.2 4.5 4.5m0-4.5-4.5 4.5"/></svg></button></div>` : ''}
      <div class="block-body filter-block-body">${control}</div>`;
    node.insertAdjacentHTML('beforeend', RESIZE_HANDLE);
  }
  function drawBlock(node, block) {
    applyBlockAppearance(node, block);
    if (isText(block)) { drawText(node, block); applyPartAppearance(node, block); return; }
    if (isFilter(block)) { node.classList.add('filter-block'); drawFilterBlock(node, block); applyPartAppearance(node, block); return; }
    node.classList.remove('filter-block');
    node.style.setProperty('--accent', accentOf(block.especificacao.base));
    const sourceFilters = state.panelFilters.filter((filter) => !filter.fixo && filter.origem === block.id);
    node.classList.toggle('is-filter-source', sourceFilters.length > 0);
    node.classList.toggle('is-filter-focus', sourceFilters.length > 0 && state.filterFocusId === block.id);
    const spec = block.especificacao;
    const recorte = spec.recorte;
    const emptyVisual = isBlankVisual(block);
    const status = emptyVisual ? 'empty' : block.erro ? 'error' : block.resultado ? 'ok' : 'loading';
    const title = emptyVisual ? `Novo visual · ${visualLabel(block)}` : block.titulo;
    const appearanceActionLabel = spec.visual.tipo === 'rosca' ? 'Editar categorias e aparência da rosca' : 'Configurar aparência do visual';
    const panelInfo = block.resultado?.filtros_painel;
    const filterBadge = panelInfo?.aplicados?.length ? `<em class="pf-badge" title="Filtros aplicados: ${escapeHtml(panelInfo.aplicados.map((f) => f.rotulo).join(', '))}">${panelInfo.aplicados.length} filtro${panelInfo.aplicados.length === 1 ? '' : 's'}</em>`
      : panelInfo?.ignorados?.length ? `<em class="pf-badge off" title="${escapeHtml(panelInfo.ignorados.map((f) => f.motivo).join(' '))}">filtro incompatível</em>` : '';
    node.innerHTML = `<header class="block-head">
        <button type="button" class="grip" draggable="true" title="Arrastar para reorganizar" aria-label="Arrastar bloco">⠿</button>
        <div class="block-title"><h3 title="${escapeHtml(title || block.pedido || '')}">${title ? escapeHtml(title) : '<i class="sk-shape sk-title" aria-label="Calculando"></i>'}</h3>
          <small>${block.drill?.length ? `<button type="button" class="drill-up" data-act="drill-up" title="Voltar ao nível anterior">◂ voltar</button><em class="drill-tag">detalhe: ${escapeHtml(block.drill.map((d) => d.rotulo).join(' › '))}</em>` : ''}${baseTag(spec.base)}<span class="block-context" title="${escapeHtml(placeLabel(spec))} · ${escapeHtml(periodText(recorte))}">${escapeHtml(placeLabel(spec))} · ${escapeHtml(periodText(recorte))}</span>${block.proprio ? ' <em class="own">recorte próprio</em>' : ''}${filterBadge}</small></div>
        <button type="button" class="appearance-btn" data-act="appearance" title="${escapeHtml(appearanceActionLabel)}" aria-label="${escapeHtml(appearanceActionLabel)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14.4 6.1 3.5 3.5M4 20l4.3-1 10.6-10.6a2.5 2.5 0 0 0-3.5-3.5L4.8 15.5 4 20Z"/><path d="M3.5 20.5h17"/></svg></button>
        <button type="button" class="more" data-act="menu" title="Opções do bloco" aria-haspopup="menu">⋯</button></header>
      ${sourceFilters.length ? `<div class="block-filter-origin"><span>Filtrando outros gráficos</span><button type="button" data-pf-source-clear="${escapeHtml(block.id)}" title="Remover ${sourceFilters.length === 1 ? 'filtro' : 'filtros'} deste gráfico" aria-label="Remover ${sourceFilters.length === 1 ? 'filtro' : 'filtros'} originados neste gráfico"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2.5 3.5h15l-5.7 6.4v4.3l-3.6 2V9.9z"/><path d="m12.4 12.2 4.5 4.5m0-4.5-4.5 4.5"/></svg>${sourceFilters.length > 1 ? `<b>${sourceFilters.length}</b>` : ''}</button></div>` : ''}
      <div class="block-body" data-status="${status}"></div>
      ${block.resultado?.notas?.length ? `<details class="block-notes"><summary>Notas e fonte (${block.resultado.notas.length})</summary><ul>${block.resultado.notas.map((n) => `<li>${escapeHtml(n)}</li>`).join('')}</ul></details>` : ''}`;
    const appearance = appearanceOf(block);
    const hasOtherHeaderInfo = (appearance.showBase && node.querySelector('.base-tag'))
      || (appearance.showFilters && node.querySelector('.pf-badge')) || block.proprio || block.drill?.length;
    node.classList.toggle('hide-context-row', isKpiVisual(block) && !appearance.showContext && !hasOtherHeaderInfo);
    node.insertAdjacentHTML('beforeend', RESIZE_HANDLE);
    const body = node.querySelector('.block-body');
    if (status === 'empty') {
      body.innerHTML = `<div class="visual-empty-state"><span class="visual-empty-icon">${visualPickerIconHtml(spec.visual.tipo)}</span><div><strong>${escapeHtml(visualLabel(block))} pronto para configurar</strong><p>Escreva o que deseja analisar no campo acima.</p></div><button type="button" class="s-btn ghost" data-act="define-visual">Escrever pedido</button></div>`;
    } else if (status === 'loading') {
      body.innerHTML = skeletonHtml(block.vista === 'tabela' ? 'tabela' : spec.visual.tipo);
      if (block.etapa) showStage(block, block.etapa);
    }
    else if (status === 'error') body.innerHTML = `<div class="block-error"><strong>Não foi possível calcular</strong><p>${escapeHtml(block.erro)}</p><button type="button" class="s-btn ghost" data-act="retry">Tentar de novo</button></div>`;
    else renderResult(body, block);
    applyPartAppearance(node, block);
  }
  function enqueue(block) {
    if (isText(block) || isFilter(block) || isBlankVisual(block)) return;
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
    if (state.preview && (isText(block) || isFilter(block))) return;
    menuEl = document.createElement('div');
    menuEl.className = 'block-menu'; menuEl.setAttribute('role', 'menu'); menuEl.dataset.block = block.id;
    const sizes = '<div class="menu-size-fields"><label>Largura (px) <input type="number" name="block-width" min="240" max="' + boardWidth() + '" step="12" value="' + block.largura_px + '"><small>encaixe de 12 px</small></label><label>Altura (px) <input type="number" name="block-height" min="120" max="1000" step="12" value="' + block.altura + '"><small>encaixe de 12 px</small></label></div><button type="button" data-act="apply-size">Aplicar medidas</button>';
    const widths = sizes;
    if (isText(block)) {
      menuEl.innerHTML = `<button type="button" data-act="text-edit">Editar texto</button><div class="menu-sep"></div>${widths}<div class="menu-sep"></div>${moveTargets(block)}<button type="button" data-act="duplicate">Duplicar</button><button type="button" data-act="remove" class="danger">Remover</button>`;
      placeMenu(button); return;
    }
    if (isFilter(block)) {
      menuEl.innerHTML = `<button type="button" data-act="filter-config">Configurar filtro…</button><div class="menu-sep"></div>${widths}<div class="menu-sep"></div>${moveTargets(block)}<button type="button" data-act="duplicate">Duplicar</button><button type="button" data-act="remove" class="danger">Remover</button>`;
      placeMenu(button); return;
    }
    const spec = block.especificacao; const canTable = spec.visual.tipo !== 'tabela';
    if (state.preview) {
      menuEl.innerHTML = `${canTable ? `<button type="button" data-act="toggle-view">${block.vista === 'tabela' ? 'Ver gráfico' : 'Ver tabela'}</button>` : ''}<button type="button" data-act="csv" ${block.resultado ? '' : 'disabled'}>Baixar CSV deste visual</button>`;
      placeMenu(button); return;
    }
    menuEl.innerHTML = `
      ${canTable ? `<button type="button" data-act="toggle-view">${block.vista === 'tabela' ? 'Ver gráfico' : 'Ver tabela'}</button>` : ''}
      <button type="button" data-act="${isBlankVisual(block) ? 'define-visual' : 'refine'}">${isBlankVisual(block) ? 'Descrever este visual…' : 'Ajustar com uma frase…'}</button>
      <button type="button" data-act="edit">Editar nos menus…</button>
      <button type="button" data-act="spec">Editar como texto (linguagem simplificada)…</button>
      <div class="menu-sep"></div>
      ${sizes}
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
  function appearanceColorSlots(block) {
    const result = block.resultado;
    if (!result) return [];
    const kind = block.especificacao?.visual?.tipo;
    if (kind === 'combinado') return result.medidas.slice(0, 40).map((measure) => ({ key: measure.id, label: measure.label }));
    if (kind === 'rosca' || (['barras','barras_horizontais','barras_empilhadas','barras_100'].includes(kind) && (!result.dimensoes?.colunas || result.colunas.length === 1))) return result.linhas.slice(0, 40).map((code) => ({ key: String(code), label: result.rotulos.linhas[code], dimension: result.dimensoes.linhas }));
    if (result.dimensoes?.colunas) return result.colunas.slice(0, 40).map((code) => ({ key: String(code), label: result.rotulos.colunas[code], dimension: result.dimensoes.colunas }));
    return result.medidas.slice(0, 40).map((measure) => ({ key: measure.id, label: measure.label }));
  }
  function appearanceSeriesColor(block, appearance, slot, index) {
    if (appearance.seriesColors[index]) return appearance.seriesColors[index];
    if (slot.dimension) {
      const previousAppearance = drawAppearance; const previousBase = drawBase;
      drawAppearance = appearance; drawBase = block.especificacao?.base;
      const color = colorFor(slot.dimension, slot.key, index);
      drawAppearance = previousAppearance; drawBase = previousBase;
      return color;
    }
    return appearance.palette === 'azuis' ? TABULA_BLUE_PALETTE[index % TABULA_BLUE_PALETTE.length] : PALETTE[index % PALETTE.length];
  }
  let appearancePreviewTarget = null; let appearanceDraft = null; let selectedAppearancePart = null;
  function tagAppearancePreview(node, block) {
    const mark = (target, key, label, extra = {}) => {
      if (!target) return;
      target.dataset.appearancePart = key; target.dataset.appearanceLabel = label;
      Object.entries(extra).forEach(([name, value]) => { target.dataset[name] = String(value); });
      const selected = selectedAppearancePart?.key === key && (extra.appearanceCode != null
        ? selectedAppearancePart.code === extra.appearanceCode
        : extra.appearanceSeriesIndex != null ? selectedAppearancePart.index === Number(extra.appearanceSeriesIndex) : selectedAppearancePart.code == null);
      if (selected) target.classList.add('appearance-part-selected');
    };
    mark(node, 'card', 'Cartão');
    node.querySelectorAll('.block-title h3').forEach((target) => mark(target, 'title', 'Título'));
    node.querySelectorAll('.block-context').forEach((target) => mark(target, 'context', 'Local e período'));
    node.querySelectorAll('.base-tag').forEach((target) => mark(target, 'base', 'Base de dados'));
    node.querySelectorAll('.pf-badge,.block-filter-origin').forEach((target) => mark(target, 'filters', 'Filtros aplicados'));
    node.querySelectorAll('.block-notes').forEach((target) => mark(target, 'notes', 'Notas e fonte'));
    node.querySelectorAll('.kpi-value').forEach((target) => mark(target, 'value', 'Valor principal'));
    node.querySelectorAll('.kpi-sub').forEach((target) => mark(target, 'description', 'Descrição do indicador'));
    node.querySelectorAll('.text-body').forEach((target) => mark(target, 'textBody', 'Texto'));
    node.querySelectorAll('.filter-control-wrap,.filter-select').forEach((target) => mark(target, 'filterControl', 'Controle do filtro'));
    node.querySelectorAll('.chart,.donut').forEach((target) => mark(target, 'chart', 'Área do gráfico'));
    node.querySelectorAll('.donut svg text.donut-total').forEach((target) => mark(target, 'value', 'Total no centro'));
    node.querySelectorAll('.donut svg text.tick').forEach((target) => mark(target, 'description', 'Unidade do total'));
    node.querySelectorAll('.legend').forEach((target) => mark(target, 'legend', 'Legenda'));
    node.querySelectorAll('.legend .lg').forEach((target, index) => mark(target, 'series', target.textContent.trim() || `Série ${index + 1}`, { appearanceSeriesIndex: index }));
    node.querySelectorAll('.s-table thead th').forEach((target) => mark(target, 'tableHead', 'Cabeçalho da tabela'));
    node.querySelectorAll('.s-table tbody th').forEach((target) => mark(target, 'tableRows', 'Cabeçalho das linhas'));
    node.querySelectorAll('.s-table tbody td').forEach((target) => mark(target, 'tableValues', 'Valores da tabela'));
    if (block.especificacao?.visual?.tipo === 'rosca' && block.resultado) {
      const categories = block.resultado.linhas.map(String);
      node.querySelectorAll('.donut path[data-code],.donut-legend button[data-code]').forEach((target) => {
        const code = String(target.dataset.code); const index = categories.indexOf(code);
        const label = target.dataset.label || block.resultado.rotulos.linhas[code] || code;
        mark(target, 'donutCategory', label, { appearanceCode: code, appearanceSeriesIndex: index });
      });
    }
    const filterToggle = node.querySelector('.filter-select');
    if (filterToggle) mark(filterToggle, 'filterControl', 'Controle do filtro');
  }
  function renderSelectedAppearanceControls() {
    const panel = $('appearanceSelectionPanel'); if (!panel) return;
    const selected = selectedAppearancePart;
    if (!selected) {
      const hiddenLabels = { value: 'Valor principal', chart: 'Gráfico', description: 'Unidade ou descrição', tableHead: 'Cabeçalho da tabela', tableRows: 'Cabeçalhos das linhas', tableValues: 'Valores da tabela', textBody: 'Texto', filterControl: 'Controle do filtro' };
      const hidden = (appearanceDraft?.hiddenParts || []).filter((key) => hiddenLabels[key]);
      panel.innerHTML = `<section class="appearance-section appearance-selection-empty"><strong>Edite direto pela prévia</strong><span>Clique no título, no gráfico, numa categoria, numa tabela ou em outra parte para ver os ajustes disponíveis.</span>${hidden.length ? `<div class="appearance-hidden-parts"><b>Áreas ocultas</b>${hidden.map((key) => `<label><input type="checkbox" data-restore-hidden-part="${key}"><span>Mostrar ${hiddenLabels[key]}</span></label>`).join('')}</div>` : ''}</section>`;
      return;
    }
    const block = appearancePreviewTarget; const appearance = block ? readAppearanceForm(block) : APPEARANCE_DEFAULTS;
    const key = selected.key; const category = key === 'donutCategory'; const series = key === 'series';
    const sourceSeries = (index) => [...$('appearanceBody').querySelectorAll('[data-series-color]')].find((input) => Number(input.dataset.seriesColor) === Number(index));
    const sourceCategory = (code) => [...$('appearanceBody').querySelectorAll('[data-category-visible]')].find((input) => input.dataset.categoryVisible === String(code));
    const source = category || series ? sourceSeries(selected.index) : null;
    const flags = { title: 'showTitle', context: 'showContext', base: 'showBase', filters: 'showFilters', notes: 'showNotes', legend: 'showLegend', description: 'showDescription' };
    const tableColors = { tableHead: [['table.headBg','Fundo'],['table.headColor','Texto']], tableRows: [['table.rowBg','Fundo'],['table.rowColor','Texto']], tableValues: [['table.cellBg','Fundo'],['table.cellColor','Texto']] };
    const colorFields = category || series ? [{ field: `series.${selected.index}`, label: 'Cor da categoria', value: source?.value || '#397dca' }]
      : key === 'card' ? [{ field: 'ap.cardColor', label: 'Fundo do cartão', value: $('appearanceBody').querySelector('[data-ap="cardColor"]')?.value || appearance.cardColor }]
        : tableColors[key] ? tableColors[key].map(([field, text]) => ({ field: `ap.${field}`, label: text, value: $('appearanceBody').querySelector(`[data-ap="${field}"]`)?.value || appearance.table[field.split('.')[1]] }))
          : ['title','context','base','filters','notes','legend','description','value','textBody','filterControl'].includes(key) ? [{ field: `part.${key}`, label: 'Cor', value: appearance.partColors[key] || (['title','value','legend','textBody'].includes(key) ? appearance.textColor : appearance.theme === 'dark' ? '#b8cbe0' : '#71869e') }] : [];
    let visibility = '';
    if (category) {
      const input = sourceCategory(selected.code);
      visibility = `<label class="appearance-selection-toggle"><input type="checkbox" data-selected-visible="category" ${input?.checked ? 'checked' : ''}><span>Exibir esta categoria</span></label>`;
    } else if (!series && flags[key] && $('appearanceBody').querySelector(`[data-ap="${flags[key]}"]`)) {
      const input = $('appearanceBody').querySelector(`[data-ap="${flags[key]}"]`);
      visibility = `<label class="appearance-selection-toggle"><input type="checkbox" data-selected-visible="flag" ${input ? (input.checked ? 'checked' : '') : (appearance[flags[key]] ? 'checked' : '')}><span>Exibir esta área</span></label>`;
    } else if (!series && key !== 'card') {
      const hidden = appearanceDraft?.hiddenParts?.includes(key);
      visibility = `<label class="appearance-selection-toggle"><input type="checkbox" data-selected-visible="part" ${hidden ? '' : 'checked'}><span>Exibir esta área</span></label>`;
    }
    const colors = colorFields.map((field) => `<label class="appearance-selection-color"><span>${field.label}</span><input type="color" data-selected-color="${field.field}" value="${field.value}"></label>`).join('');
    const scalable = !category && !series && key !== 'card';
    const scale = scalable ? (appearance.partScales[key] || 1) : null;
    const scaleControl = scalable ? `<label class="appearance-selection-scale"><span>Tamanho <output data-selected-scale-label>${Math.round(scale * 100)}%</output></span><input type="range" min="75" max="150" step="5" data-selected-scale="${key}" value="${Math.round(scale * 100)}"></label>` : '';
    const cardMode = key === 'card' ? `<label class="appearance-field"><span>Fundo</span><select data-selected-card-mode><option value="solid" ${appearance.cardMode === 'solid' ? 'selected' : ''}>Com fundo</option><option value="transparent" ${appearance.cardMode === 'transparent' ? 'selected' : ''}>Sem fundo</option></select></label>` : '';
    panel.innerHTML = `<section class="appearance-section appearance-selection-editor"><header><strong>${escapeHtml(selected.label)}</strong><span>Ajuste esta parte da prévia; o painel acompanha em tempo real.</span></header><div class="appearance-selection-fields">${visibility}${colors}${scaleControl}${cardMode}</div></section>`;
  }
  function selectAppearanceTarget(target) {
    const key = target.dataset.appearancePart;
    const index = Number(target.dataset.appearanceSeriesIndex);
    selectedAppearancePart = { key, label: target.dataset.appearanceLabel || 'Área selecionada', index: Number.isFinite(index) ? index : -1, code: target.dataset.appearanceCode || null };
    if (key === 'donutCategory') selectedAppearancePart.index = Number(target.dataset.appearanceSeriesIndex);
    renderSelectedAppearanceControls();
    $('appearancePreviewBlock')?.querySelectorAll('.appearance-part-selected').forEach((item) => item.classList.remove('appearance-part-selected'));
    target.classList.add('appearance-part-selected');
  }
  function syncSelectedAppearanceInput(target) {
    if (target.dataset.selectedColor) {
      const field = target.dataset.selectedColor;
      if (field.startsWith('series.')) {
        const input = [...$('appearanceBody').querySelectorAll('[data-series-color]')].find((item) => Number(item.dataset.seriesColor) === Number(field.split('.')[1]));
        if (input) input.value = target.value;
      } else if (field.startsWith('ap.')) {
        const apKey = field.slice(3); const input = $('appearanceBody').querySelector(`[data-ap="${apKey}"]`); if (input) input.value = target.value;
        if (apKey.startsWith('table.')) { const theme = $('appearanceBody').querySelector('[data-ap="table.theme"]'); if (theme) theme.value = 'personalizado'; }
      } else if (field.startsWith('part.')) {
        appearanceDraft.partColors[field.slice(5)] = target.value;
      }
    }
    if (target.dataset.selectedVisible) {
      const type = target.dataset.selectedVisible; const selected = selectedAppearancePart;
      if (type === 'category') {
        const input = [...$('appearanceBody').querySelectorAll('[data-category-visible]')].find((item) => item.dataset.categoryVisible === selected?.code); if (input) input.checked = target.checked;
      } else if (type === 'flag') {
        const key = { title: 'showTitle', context: 'showContext', base: 'showBase', filters: 'showFilters', notes: 'showNotes', legend: 'showLegend', description: 'showDescription' }[selected?.key];
        const input = key && $('appearanceBody').querySelector(`[data-ap="${key}"]`); if (input) input.checked = target.checked;
      } else if (type === 'part') {
        const parts = new Set(appearanceDraft.hiddenParts || []); if (target.checked) parts.delete(selected?.key); else parts.add(selected?.key); appearanceDraft.hiddenParts = [...parts];
      }
    }
    if (target.dataset.selectedScale) {
      const scale = Number(target.value) / 100; appearanceDraft.partScales[target.dataset.selectedScale] = scale;
      const output = $('appearanceBody').querySelector('[data-selected-scale-label]'); if (output) output.textContent = `${target.value}%`;
    }
    if (target.matches('[data-selected-card-mode]')) {
      const input = $('appearanceBody').querySelector('[data-ap="cardMode"]'); if (input) input.value = target.value;
    }
    if (target.dataset.restoreHiddenPart) {
      appearanceDraft.hiddenParts = (appearanceDraft.hiddenParts || []).filter((key) => key !== target.dataset.restoreHiddenPart);
      renderSelectedAppearanceControls();
    }
  }
  function updateAppearancePreview() {
    const target = appearancePreviewTarget; const stage = $('appearancePreviewStage');
    if (!target || !stage || !$('appearanceDialog').open) return;
    $('appearanceBody').querySelectorAll('[data-category-visible]').forEach((input) => {
      const status = input.closest('.appearance-category-item')?.querySelector('small');
      if (status) status.textContent = input.checked ? 'Visível' : 'Oculto';
    });
    const preview = { ...target, id: `appearance-preview-${target.id}`, aparencia: readAppearanceForm(target), editando: false };
    const node = document.createElement('article');
    node.id = 'appearancePreviewBlock'; node.dataset.id = preview.id; node.className = 'block appearance-preview-block';
    node.classList.toggle('text-block', isText(preview)); node.classList.toggle('filter-block', isFilter(preview));
    node.classList.toggle('kpi', isKpiVisual(preview));
    stage.replaceChildren(node);
    drawBlock(node, preview);
    tagAppearancePreview(node, preview);
  }
  function openAppearance(block) {
    if (state.preview) return;
    const appearance = appearanceOf(block); const dialog = $('appearanceDialog'); const body = $('appearanceBody');
    const kind = isText(block) ? 'texto' : isFilter(block) ? 'filtro' : block.vista === 'tabela' ? 'tabela' : (block.especificacao?.visual?.tipo || 'visual');
    const tableView = kind === 'tabela'; const donutView = kind === 'rosca'; const kpiView = isKpiVisual(block);
    const kindLabels = { texto: 'Bloco de texto', filtro: 'Controle de filtro', tabela: 'Tabela', rosca: 'Gráfico de rosca', indicador: 'Indicador', barras: 'Gráfico de barras', barras_horizontais: 'Gráfico de barras', barras_empilhadas: 'Gráfico empilhado', barras_100: 'Gráfico empilhado', linha: 'Gráfico de linhas', area: 'Gráfico de área', combinado: 'Gráfico combinado', mapa: 'Mapa' };
    const label = kindLabels[kind] || 'Visual';
    dialog.querySelector('.eyebrow').innerHTML = `<span class="eyebrow-line"></span> APARÊNCIA · ${escapeHtml(label.toLocaleUpperCase('pt-BR'))}`;
    $('appearanceTitle').textContent = `Aparência · ${label}`;
    dialog.querySelector('.editor > header p').textContent = `Ajuste somente as opções que se aplicam a este ${label.toLocaleLowerCase('pt-BR')}. A prévia acompanha as alterações.`;
    const color = (key, text) => `<label class="appearance-color"><span>${text}</span><input type="color" data-ap="table.${key}" value="${appearance.table[key]}"></label>`;
    const select = (key, text, options, value) => `<label class="appearance-field"><span>${text}</span><select data-ap="${key}">${options.map(([v, option]) => `<option value="${v}" ${v === value ? 'selected' : ''}>${option}</option>`).join('')}</select></label>`;
    const check = (key, text) => `<label class="appearance-check"><input type="checkbox" data-ap="${key}" ${appearance[key] ? 'checked' : ''}><span>${text}</span></label>`;
    const slots = isText(block) || isFilter(block) || tableView ? [] : appearanceColorSlots(block);
    const seriesColors = slots.length && !donutView ? `<section class="appearance-section"><header><strong>Cores das séries</strong><span>Escolha uma cor para cada medida ou categoria deste visual.</span></header><div class="appearance-series">${slots.map((slot, index) => `<label class="appearance-series-item"><span title="${escapeHtml(slot.label || slot.key)}">${escapeHtml(slot.label || slot.key)}</span><input type="color" data-series-color="${index}" value="${appearanceSeriesColor(block, appearance, slot, index)}"></label>`).join('')}</div></section>` : '';
    const result = block.resultado;
    const categories = donutView && result ? `<section class="appearance-section"><header><strong>Resultados da rosca</strong><span>Ative as categorias e ajuste cada cor. Estas opções ficam guardadas neste gráfico.</span></header><div class="appearance-categories">${result.linhas.map((code, index) => {
      const key = String(code); const title = result.rotulos.linhas[code] || key; const visible = !appearance.hiddenItems.includes(key);
      const slot = { key, label: title, dimension: result.dimensoes.linhas };
      return `<div class="appearance-category-item"><input id="appearance-category-${index}" type="checkbox" data-category-visible="${escapeHtml(key)}" ${visible ? 'checked' : ''}><label for="appearance-category-${index}" title="${escapeHtml(title)}">${escapeHtml(title)}</label><input type="color" data-series-color="${index}" value="${appearanceSeriesColor(block, appearance, slot, index)}" aria-label="Cor de ${escapeHtml(title)}"><small>${visible ? 'Visível' : 'Oculto'}</small></div>`;
    }).join('')}</div></section>` : '';
    let visibility = [];
    if (isText(block)) visibility = [['showTitle','Título do bloco']];
    else if (isFilter(block)) visibility = [['showTitle','Título'],['showBase','Base de dados'],['showContext','Dimensão do filtro'],['showFilters','Indicação de filtro aplicado']];
    else if (tableView) visibility = [['showTitle','Título'],['showContext','Local e período'],['showBase','Identificação da base'],['showFilters','Filtros aplicados'],['showNotes','Notas e fonte']];
    else if (kpiView) visibility = [['showTitle','Título'],['showBase','Identificação da base'],['showFilters','Filtros aplicados'],['showDescription','Descrição do indicador'],['showNotes','Notas e fonte']];
    else visibility = [['showTitle','Título'],['showContext','Local e período'],['showBase','Identificação da base'],['showFilters','Filtros aplicados'],['showNotes','Notas e fonte'],['showLegend','Legenda'],['showLabels','Rótulos e valores']];
    const visibleSection = visibility.length ? `<section class="appearance-section"><header><strong>Informações exibidas</strong><span>Escolha o que aparece junto ao elemento.</span></header><div class="appearance-checks">${visibility.map(([key, text]) => check(key, text)).join('')}</div></section>` : '';
    const identity = `<section class="appearance-section"><header><strong>Cartão e cores</strong><span>${isText(block) || isFilter(block) ? 'Ajuste a superfície e o texto deste componente.' : 'Use a paleta TabulaSUS e ajuste o fundo deste visual.'}</span></header><div class="appearance-grid">
      ${!isText(block) && !isFilter(block) ? select('palette','Paleta do gráfico',[['azuis','Azuis TabulaSUS'],['suave','Azul e cores suaves']],appearance.palette) : ''}
      ${select('theme','Tema',[['light','Claro'],['dark','Escuro']],appearance.theme)}
      ${select('cardMode','Fundo do cartão',[['solid','Com fundo'],['transparent','Sem fundo']],appearance.cardMode)}
      <label class="appearance-color"><span>Cor do cartão</span><input type="color" data-ap="cardColor" value="${appearance.cardColor}"></label>
      <label class="appearance-color"><span>Cor principal do texto</span><input type="color" data-ap="textColor" value="${appearance.textColor}"></label>
    </div></section>`;
    const tableOptions = tableView ? `<section class="appearance-section appearance-table-settings"><header><strong>Estilo da tabela</strong><span>Os ajustes estão agrupados pela parte que alteram na tabela.</span></header>
      <div class="appearance-table-layout">
        <div class="appearance-table-theme-row"><div>${select('table.theme','Tema da tabela',[['azul','Azul TabulaSUS'],['claro','Claro'],['escuro','Escuro'],['personalizado','Personalizado']],appearance.table.theme)}</div><p>O tema aplica uma combinação inicial. Personalize as cores abaixo quando quiser.</p></div>
        <section class="appearance-table-group"><header><b>01</b><div><strong>Cabeçalho das colunas</strong><span>Nomes das medidas e colunas.</span></div></header><div class="appearance-table-pair">${color('headBg','Fundo')}${color('headColor','Texto')}</div><div class="appearance-table-alignment">${select('table.headAlign','Alinhamento do texto',[['left','Esquerda'],['center','Centralizado'],['right','Direita']],appearance.table.headAlign)}${select('table.orientation','Orientação',[['horizontal','Horizontal'],['vertical','Vertical']],appearance.table.orientation)}</div></section>
        <section class="appearance-table-group"><header><b>02</b><div><strong>Cabeçalho das linhas</strong><span>Rótulos que identificam cada linha.</span></div></header><div class="appearance-table-pair">${color('rowBg','Fundo')}${color('rowColor','Texto')}</div><div class="appearance-table-alignment">${select('table.rowAlign','Alinhamento do texto',[['left','Esquerda'],['center','Centralizado'],['right','Direita'],['justify','Justificado']],appearance.table.rowAlign)}</div></section>
        <section class="appearance-table-group"><header><b>03</b><div><strong>Área dos valores</strong><span>Células que exibem os resultados.</span></div></header><div class="appearance-table-pair">${color('cellBg','Fundo')}${color('cellColor','Texto')}</div><div class="appearance-table-alignment">${select('table.valueAlign','Alinhamento dos valores',[['left','Esquerda'],['center','Centralizado'],['right','Direita']],appearance.table.valueAlign)}</div></section>
      </div>
    </section>` : '';
    body.innerHTML = `<div class="appearance-layout"><aside class="appearance-preview-panel"><div class="appearance-preview-heading"><strong>Prévia interativa</strong><span>${escapeHtml(label)}</span></div><div class="appearance-preview-stage" id="appearancePreviewStage"></div><p>Clique numa área do visual para editar cor, visibilidade ou tamanho. As mudanças só entram no painel ao aplicar.</p></aside><div class="appearance-controls"><div id="appearanceSelectionPanel"></div>${identity}${visibleSection}${categories}${seriesColors}${tableOptions}</div></div>`;
    dialog.dataset.block = block.id; appearancePreviewTarget = block; selectedAppearancePart = null;
    appearanceDraft = { hiddenParts: [...appearance.hiddenParts], partColors: { ...appearance.partColors }, partScales: { ...appearance.partScales } };
    renderSelectedAppearanceControls(); dialog.showModal(); updateAppearancePreview();
  }
  function readAppearanceForm(block, commit = false) {
    const dialog = $('appearanceDialog'); const get = (key) => dialog.querySelector(`[data-ap="${key}"]`); const value = (key) => get(key)?.value;
    const old = appearanceOf(block); const theme = value('theme') || old.theme;
    const table = { ...old.table };
    for (const key of ['headBg', 'headColor', 'rowBg', 'rowColor', 'cellBg', 'cellColor']) table[key] = hexColor(value(`table.${key}`), old.table[key]);
    table.theme = ['azul','claro','escuro','personalizado'].includes(value('table.theme')) ? value('table.theme') : old.table.theme;
    for (const key of ['headAlign', 'rowAlign', 'valueAlign', 'orientation']) table[key] = value(`table.${key}`) || old.table[key];
    const seriesInputs = dialog.querySelectorAll('[data-series-color]');
    const categoryInputs = dialog.querySelectorAll('[data-category-visible]');
    const next = {
      ...old,
      palette: value('palette') || old.palette, theme, cardMode: value('cardMode') || old.cardMode,
      cardColor: hexColor(value('cardColor'), theme === 'dark' ? '#132f54' : '#ffffff'),
      textColor: hexColor(value('textColor'), theme === 'dark' ? '#e8f1fb' : '#173f70'),
      contextCustomized: false,
      seriesColors: seriesInputs.length ? [...seriesInputs].map((input) => hexColor(input.value, '#397dca')) : old.seriesColors,
      hiddenItems: categoryInputs.length ? [...categoryInputs].filter((input) => !input.checked).map((input) => input.dataset.categoryVisible) : old.hiddenItems,
      hiddenParts: [...(appearanceDraft?.hiddenParts || old.hiddenParts)],
      partColors: { ...(appearanceDraft?.partColors || old.partColors) },
      partScales: { ...(appearanceDraft?.partScales || old.partScales) },
      table
    };
    for (const key of ['showTitle','showContext','showBase','showFilters','showDescription','showNotes','showLegend','showLabels']) {
      const input = get(key);
      next[key] = key === 'showContext' && isKpiVisual(block) ? false : input ? input.checked : old[key];
    }
    if (commit) block.aparencia = next;
    return next;
  }
  $('appearanceBody').addEventListener('input', (event) => {
    if (event.target.matches('[data-selected-color],[data-selected-visible],[data-selected-scale],[data-selected-card-mode]')) syncSelectedAppearanceInput(event.target);
    if (event.target.matches('[data-restore-hidden-part]')) syncSelectedAppearanceInput(event.target);
    updateAppearancePreview();
  });
  $('appearanceBody').addEventListener('change', (event) => {
    if (event.target.matches('[data-selected-color],[data-selected-visible],[data-selected-scale],[data-selected-card-mode]')) syncSelectedAppearanceInput(event.target);
    if (event.target.dataset.ap?.startsWith('table.') && event.target.type === 'color') $('appearanceBody').querySelector('[data-ap="table.theme"]').value = 'personalizado';
    if (event.target.dataset.ap === 'palette' && appearancePreviewTarget) {
      const saved = appearanceOf(appearancePreviewTarget).seriesColors;
      const colors = event.target.value === 'azuis' ? TABULA_BLUE_PALETTE : PALETTE;
      const inputs = [...$('appearanceBody').querySelectorAll('[data-series-color]')];
      inputs.forEach((input, index) => { if (!saved[index]) input.value = colors[index % colors.length]; });
    }
    if (event.target.dataset.ap === 'theme') {
      $('appearanceBody').querySelector('[data-ap="cardColor"]').value = event.target.value === 'dark' ? '#132f54' : '#ffffff';
      $('appearanceBody').querySelector('[data-ap="textColor"]').value = event.target.value === 'dark' ? '#e8f1fb' : '#173f70';
    }
    if (event.target.dataset.ap === 'table.theme') {
      const presets = {
        azul: ['#eaf2fb','#254f7c','#f4f8fd','#294c70','#ffffff','#29435f'],
        claro: ['#f1f4f8','#40566e','#f7f9fb','#40566e','#ffffff','#34495e'],
        escuro: ['#1c3b5e','#e8f1fb','#173456','#d4e3f3','#132f54','#e8f1fb']
      };
      const colors = presets[event.target.value];
      if (colors) ['headBg','headColor','rowBg','rowColor','cellBg','cellColor'].forEach((key, index) => { const input = $('appearanceBody').querySelector(`[data-ap="table.${key}"]`); if (input) input.value = colors[index]; });
    }
    updateAppearancePreview();
  });
  $('appearanceBody').addEventListener('click', (event) => {
    const target = event.target.closest('#appearancePreviewBlock [data-appearance-part]');
    if (!target) return;
    event.preventDefault(); event.stopPropagation(); selectAppearanceTarget(target);
  });
  $('appearanceDialog').addEventListener('close', () => { appearancePreviewTarget = null; appearanceDraft = null; selectedAppearancePart = null; $('appearancePreviewStage')?.replaceChildren(); });
  $('appearanceDialog').addEventListener('click', (event) => {
    const action = event.target.closest('[data-appearance-action]')?.dataset.appearanceAction;
    if (!action) return;
    if (action === 'close') { $('appearanceDialog').close(); return; }
    const block = state.panel.blocos.find((item) => item.id === $('appearanceDialog').dataset.block);
    if (!block) { $('appearanceDialog').close(); return; }
    readAppearanceForm(block, true); $('appearanceDialog').close(); renderBlocks(); saveDraft();
  });

  // ---------------------------------------------------------------- arrastar para reorganizar
  let dragId = null;
  let dragOffset = { x: 0, y: 0 };
  el.blocks.addEventListener('dragstart', (event) => {
    const grip = event.target.closest('.grip'); if (!grip) return;
    const node = grip.closest('.block'); dragId = node.dataset.id;
    const rect = node.getBoundingClientRect();
    dragOffset = { x: (event.clientX - rect.left) / boardScale, y: (event.clientY - rect.top) / boardScale };
    node.classList.add('dragging');
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', dragId);
    event.dataTransfer.setDragImage(node, event.clientX - rect.left, event.clientY - rect.top);
  });
  function positionFromDrop(event, block) {
    const viewport = $('boardViewport'); const rect = viewport.getBoundingClientRect();
    const border = parseFloat(getComputedStyle(viewport).borderLeftWidth) || 0;
    const x = (event.clientX - rect.left - border + viewport.scrollLeft) / boardScale - dragOffset.x;
    const y = (event.clientY - rect.top - border + viewport.scrollTop) / boardScale - dragOffset.y;
    return {
      x: Math.max(0, Math.min(boardWidth() - block.largura_px, snap(x))),
      y: Math.max(0, Math.min(MAX_BOARD_HEIGHT - block.altura, snap(y)))
    };
  }
  el.blocks.addEventListener('dragover', (event) => {
    if (!dragId) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
  });
  el.blocks.addEventListener('drop', (event) => {
    if (!dragId) return;
    event.preventDefault();
    const moving = state.panel.blocos.find((block) => block.id === dragId);
    if (moving) { const pos = positionFromDrop(event, moving); moving.x_px = pos.x; moving.y_px = pos.y; renderBlocks(); saveDraft(); }
    el.blocks.querySelectorAll('.dragging').forEach((n) => n.classList.remove('dragging'));
    dragId = null;
  });
  el.blocks.addEventListener('dragend', () => {
    dragId = null;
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
    return f ? f.valores.map(String) : [];
  }
  function isSelected(selection, code) { return selection.includes(String(code)); }
  function isDimmed(selection, code) { return selection.length > 0 && !selection.includes(String(code)); }
  function renderResult(body, block) {
    const result = block.resultado; const spec = result.especificacao;
    drawBase = spec.base;
    drawAppearance = appearanceOf(block);
    if (!state.catalogs[spec.base]) ensureCatalog(spec.base).then(() => { const node = document.getElementById(`b-${block.id}`); if (node && block.resultado) drawBlock(node, block); });
    const kind = block.vista === 'tabela' ? 'tabela' : spec.visual.tipo;
    if (kind === 'indicador') { body.innerHTML = kpiHtml(result, block); drawAppearance = null; return; }
    if (kind === 'tabela' || !result.linhas.length) { body.innerHTML = tableHtml(result, block); drawAppearance = null; return; }
    if (kind === 'mapa') {
      const uf = spec.recorte.uf;
      if (!geoCache[uf]) {
        body.innerHTML = '<div class="skeleton"><span></span><p>Carregando a malha dos municípios (IBGE)…</p></div>';
        geoRequests[uf] ||= api('studio_geo', { uf }).then((geo) => { geoCache[uf] = geo; }).catch((error) => { geoCache[uf] = { erro: error.message }; });
        geoRequests[uf].then(() => { if (block.resultado === result && body.isConnected) renderResult(body, block); });
        drawAppearance = null;
        return;
      }
      body.innerHTML = geoCache[uf].erro ? `<div class="block-error"><strong>Mapa indisponível</strong><p>${escapeHtml(geoCache[uf].erro)}</p></div>${tableHtml(result, block)}` : mapSvg(result, block, geoCache[uf]);
      drawAppearance = null;
      return;
    }
    const draw = () => {
      const width = Math.max(240, body.clientWidth || 520);
      drawAppearance = appearanceOf(block);
      const chrome = 102 + (result.notas?.length ? 30 : 0);
      let tall = Math.max(140, blockHeightPx(block) - chrome - (body._legendH ?? 0));
      drawBase = spec.base;
      const draw = { linha: lineSvg, area: (r, w, h, b) => lineSvg(r, w, h, b, true), barras: barsSvg, barras_horizontais: hbarsSvg, rosca: donutSvg,
        barras_empilhadas: (r, w, h, b) => stackedSvg(r, w, h, b, false), barras_100: (r, w, h, b) => stackedSvg(r, w, h, b, true), combinado: comboSvg }[kind] || barsSvg;
      body.innerHTML = draw(result, width, tall, block) + legendHtml(result, kind, block);
      if (block.altura) {  // reserva espaço real para título, rodapé e legenda dentro do tamanho escolhido
        const legendH = Math.max(0, body.scrollHeight - (body.querySelector('svg.chart')?.clientHeight || tall) - 20);
        if (Math.abs(legendH - (body._legendH ?? 0)) > 6) { body._legendH = legendH; const fit = Math.max(140, blockHeightPx(block) - chrome - legendH); body.innerHTML = draw(result, width, fit, block) + legendHtml(result, kind, block); }
      }
      drawAppearance = null;
    };
    draw();
    if (!body._observer) {
      let last = body.clientWidth;
      body._observer = new ResizeObserver(() => { if (Math.abs(body.clientWidth - last) > 24 && block.resultado && body.isConnected) { last = body.clientWidth; draw(); } });
      body._observer.observe(body);
    }
  }
  const COMBO_BAR_COLORS = (i) => drawAppearance?.seriesColors?.[i] || (drawAppearance?.palette === 'azuis' ? TABULA_BLUE_PALETTE[i % TABULA_BLUE_PALETTE.length] : (i === 0 ? baseColor() : ['#8da4be', '#b4c7df', '#81b5ad'][(i - 1) % 3]));
  const COMBO_LINE_COLOR = () => { const colors = drawAppearance?.seriesColors || []; return colors[colors.length - 1] || (drawAppearance?.palette === 'azuis' ? '#174a80' : '#71849b'); };
  function legendHtml(result, kind, block) {
    if (kind === 'rosca') return '';
    if (kind === 'combinado') {
      const bars = result.medidas.slice(0, -1); const m1 = result.medidas[result.medidas.length - 1];
      return `<div class="legend">${bars.map((m, k) => `<span class="lg"><i style="background:${COMBO_BAR_COLORS(k)}"></i>${escapeHtml(m.label)} (barras, eixo esquerdo)</span>`).join('')}<span class="lg line"><i style="background:${COMBO_LINE_COLOR()}"></i>${escapeHtml(m1.label)} (linha, eixo direito)</span>${result.meta?.valor ? `<span class="lg goal"><i></i>Meta ${result.meta.valor}%</span>` : ''}</div>`;
    }
    const series = seriesOf(result); const colDim = result.dimensoes.colunas;
    const selected = colDim ? selectedCode(block, colDim) : [];
    const goal = result.meta?.valor ? `<span class="lg goal"><i></i>Meta ${result.meta.valor}%</span>` : '';
    const gap = result.meses_incompletos?.length && result.dimensoes.linhas === 'mes' ? `<span class="lg gap"><i></i>${escapeHtml(gapLabel(result))}</span>` : '';
    const items = series.length > 1 ? series.map((s) => `<button type="button" class="lg ${isDimmed(selected, s.key) ? 'dim' : ''} ${isSelected(selected, s.key) ? 'sel' : ''}" data-dim="${escapeHtml(colDim)}" data-code="${escapeHtml(s.key)}" data-label="${escapeHtml(s.name)}"><i style="background:${s.color}"></i>${escapeHtml(s.name)}</button>`).join('') : '';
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
    labels.forEach((label, i) => { if (i % step === 0) svg += `<text x="${x(i)}" y="${H - 8}" class="tick ${isDimmed(selected, result.linhas[i]) ? 'dim' : ''} ${isSelected(selected, result.linhas[i]) ? 'sel-label' : ''}" text-anchor="middle">${escapeHtml(axisLabel(label))}</text>`; });
    if (rowDim === 'semana') svg += `<text x="${width - right}" y="${H - 8 + 0}" class="tick" text-anchor="end" dy="-12">SE</text>`;
    selected.forEach((code) => { const si = result.linhas.indexOf(code); if (si >= 0) svg += `<line x1="${x(si)}" x2="${x(si)}" y1="${top}" y2="${top + h}" class="sel-line"/>`; });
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
        svg += `<circle cx="${x(i)}" cy="${y(v)}" r="3.6" fill="#fff" stroke="${s.color}" stroke-width="2" class="hit ${isSelected(selected, result.linhas[i]) ? 'sel' : ''}" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(result.linhas[i])}" data-label="${escapeHtml(labels[i])}"><title>${escapeHtml(labels[i])} · ${escapeHtml(s.name)}: ${fmtv(v)}</title></circle>`;
      });
    }
    if (series.length === 1 && n <= 6) series[0].values.forEach((v, i) => { if (v !== null) svg += `<text x="${x(i)}" y="${y(v) - 9}" class="val" text-anchor="middle">${compact(v, unit)}</text>`; });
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
    const selRow = selectedCode(block, rowDim); const selCol = colDim ? selectedCode(block, colDim) : [];
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Gráfico de barras">${gridLines(left, width - right, top, h, max, unit)}${gapBands(result, left, band, top, h, block.id)}`;
    labels.forEach((label, i) => {
      const cx = left + band * i + band / 2; const rowCode = result.linhas[i];
      series.forEach((s, j) => {
        const v = s.values[i]; if (v === null) return;
        const bh = Math.max(1, (h * v) / max); const bx = left + band * i + (band - inner) / 2 + bw * j;
        const color = perBar ? colorFor(rowDim, rowCode, i) : s.color;
        const dim = isDimmed(selRow, rowCode) || isDimmed(selCol, s.key);
        const target = series.length > 1 ? `data-dim="${escapeHtml(colDim)}" data-code="${escapeHtml(s.key)}" data-label="${escapeHtml(s.name)}"` : `data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(rowCode)}" data-label="${escapeHtml(label)}"`;
        const selectedDatum = series.length > 1 ? isSelected(selCol, s.key) : isSelected(selRow, rowCode);
        svg += `<rect x="${bx + 1}" y="${top + h - bh}" width="${Math.max(2, bw - 2)}" height="${bh}" rx="3" fill="${color}" class="hit ${dim ? 'dim' : ''} ${selectedDatum ? 'sel' : ''}" ${target}><title>${escapeHtml(label)} · ${escapeHtml(s.name)}: ${fmtv(v)}</title></rect>`;
        if (series.length === 1 && n <= 6 && bw > 40) {
          const inside = bh > 22;
          svg += `<text x="${bx + bw / 2}" y="${inside ? top + h - bh + 14 : top + h - bh - 5}" class="val ${inside ? `in ${contrastLabelClass(color)}` : ''}" text-anchor="middle">${compact(v, unit)}</text>`;
        }
      });
      const maxChars = Math.max(4, Math.floor(band / 6.4));
      const short = String(label).length > maxChars ? String(label).slice(0, maxChars - 1) + '…' : label;
      svg += `<text x="${cx}" y="${H - 14}" class="tick ${isDimmed(selRow, rowCode) ? 'dim' : ''} ${isSelected(selRow, rowCode) ? 'sel-label' : ''}" text-anchor="middle"><title>${escapeHtml(label)}</title>${escapeHtml(short)}</text>`;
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
      const dim = isDimmed(sel, code);
      paths += `<path d="${d}" style="fill:${fill(v)}" class="town hit ${dim ? 'dim' : ''} ${sel.includes(String(code)) ? 'sel' : ''} ${code === main ? 'main' : ''}" data-dim="municipio" data-code="${escapeHtml(code)}" data-label="${escapeHtml(name)}"><title>${escapeHtml(name)} · ${escapeHtml(m.label)}: ${fmt(v ?? null, m.decimals, m.unit)}</title></path>`;
    }
    const ranked = Object.entries(values).sort((a, b) => b[1] - a[1]);
    const item = ([code, v]) => `<li class="${isDimmed(sel, code) ? 'dim' : ''} ${isSelected(sel, code) ? 'sel' : ''}" data-dim="municipio" data-code="${escapeHtml(code)}" data-label="${escapeHtml(result.rotulos.linhas[code] || code)}"><span>${escapeHtml(result.rotulos.linhas[code] || code)}</span><b>${fmt(v, m.decimals, m.unit)}</b></li>`;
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
    const selRow = selectedCode(block, rowDim); const selCol = colDim ? selectedCode(block, colDim) : [];
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Barras empilhadas">${gridLines(left, width - right, top, h, max, percent ? '%' : result.medidas[0].unit)}`;
    labels.forEach((label, i) => {
      const cx = left + band * i + band / 2; let acc = 0; const rowCode = result.linhas[i];
      series.forEach((s) => {
        const raw = s.values[i] || 0; if (!raw) return;
        const v = percent ? (totals[i] ? (100 * raw) / totals[i] : 0) : raw;
        const bh = (h * v) / max; const by = top + h - (h * (acc + v)) / max; acc += v;
        const dim = isDimmed(selRow, rowCode) || isDimmed(selCol, s.key);
        const selectedDatum = isSelected(selRow, rowCode) || (colDim && isSelected(selCol, s.key));
        svg += `<rect x="${cx - bw / 2}" y="${by}" width="${bw}" height="${Math.max(0.5, bh - 1)}" fill="${s.color}" class="hit ${dim ? 'dim' : ''} ${selectedDatum ? 'sel' : ''}" data-dim="${escapeHtml(colDim)}" data-code="${escapeHtml(s.key)}" data-label="${escapeHtml(s.name)}"><title>${escapeHtml(label)} · ${escapeHtml(s.name)}: ${fmtv(raw)}${percent ? ` (${fmt(v, 1)}%)` : ''}</title></rect>`;
        if (bh > 16 && bw > 30) svg += `<text x="${cx}" y="${by + bh / 2 + 3.5}" class="val in ${contrastLabelClass(s.color)}" text-anchor="middle">${percent ? `${fmt(v, 0)}%` : compact(raw)}</text>`;
      });
      if (!percent && totals[i]) svg += `<text x="${cx}" y="${top + h - (h * totals[i]) / max - 5}" class="val" text-anchor="middle">${compact(totals[i])}</text>`;
      const maxChars = Math.max(4, Math.floor(band / 6.4));
      svg += `<text x="${cx}" y="${H - 14}" class="tick hit-label ${isDimmed(selRow, rowCode) ? 'dim' : ''} ${isSelected(selRow, rowCode) ? 'sel-label' : ''}" text-anchor="middle" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(rowCode)}" data-label="${escapeHtml(label)}"><title>${escapeHtml(label)}</title>${escapeHtml(String(label).length > maxChars ? String(label).slice(0, maxChars - 1) + '…' : label)}</text>`;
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
      const code = result.linhas[i]; const dim = isDimmed(sel, code);
      bars.forEach((m, k) => {
        const v = vb[k][i]; if (v === null) return;
        const bh = (h * v) / max0; const bx = x(i) - (bw * bars.length) / 2 + bw * k;
        svg += `<rect x="${bx}" y="${top + h - bh}" width="${Math.max(1, bw - (bars.length > 1 ? 2 : 0))}" height="${bh}" rx="3" fill="${COMBO_BAR_COLORS(k)}" opacity=".85" class="hit ${dim ? 'dim' : ''} ${isSelected(sel, code) ? 'sel' : ''}" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(code)}" data-label="${escapeHtml(label)}"><title>${escapeHtml(label)} · ${escapeHtml(m.label)}: ${fmt(v, m.decimals, m.unit)}</title></rect>`;
      });
      const maxChars = Math.max(4, Math.floor(band / 6.4));
      svg += `<text x="${x(i)}" y="${H - 14}" class="tick ${dim ? 'dim' : ''} ${isSelected(sel, code) ? 'sel-label' : ''}" text-anchor="middle">${escapeHtml(String(label).length > maxChars ? String(label).slice(0, maxChars - 1) + '…' : label)}</text>`;
    });
    let path = ''; let pen = false;
    v1.forEach((v, i) => { if (v === null) { pen = false; return; } path += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y1(v).toFixed(1)}`; pen = true; });
    svg += `<path d="${path}" fill="none" stroke="${COMBO_LINE_COLOR()}" stroke-width="2.6" stroke-linejoin="round"/>`;
    v1.forEach((v, i) => { if (v !== null) svg += `<circle cx="${x(i)}" cy="${y1(v)}" r="3.6" fill="#fff" stroke="${COMBO_LINE_COLOR()}" stroke-width="2" class="hit ${isSelected(sel, result.linhas[i]) ? 'sel' : ''}" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(result.linhas[i])}" data-label="${escapeHtml(labels[i])}"><title>${escapeHtml(labels[i])} · ${escapeHtml(m1.label)}: ${fmt(v, m1.decimals, m1.unit)}</title></circle><text x="${x(i)}" y="${y1(v) - 8}" class="val" text-anchor="middle">${compact(v, m1.unit)}</text>`; });
    return svg + '</svg>';
  }
  function hbarsSvg(result, width, _H, block) {
    const series = seriesOf(result); const labels = result.linhas.map((r) => result.rotulos.linhas[r]); const fmtv = measureFmt(result);
    const rowDim = result.dimensoes.linhas; const colDim = result.dimensoes.colunas;
    const perBar = series.length === 1 && hasFixedColors(rowDim);
    const rowH = series.length > 1 ? Math.max(34, 12 * series.length + 12) : 34; const top = 6; const left = Math.min(width >= 640 ? 240 : 190, Math.max(104, width * 0.34)); const right = 74;
    const H = top + rowH * labels.length + 8; const w = width - left - right; const max = axisMax(result, series);
    const selRow = selectedCode(block, rowDim); const selCol = colDim ? selectedCode(block, colDim) : [];
    let svg = `<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="Gráfico de barras horizontais">`;
    if (result.meta?.valor) { const gx = left + (w * result.meta.valor) / max; svg += `<line x1="${gx}" x2="${gx}" y1="0" y2="${H - 4}" class="goal-line"/><text x="${gx + 4}" y="${H - 4}" class="goal-text">meta ${result.meta.valor}%</text>`; }
    labels.forEach((label, i) => {
      const y0 = top + rowH * i; const rowCode = result.linhas[i];
      const detail = result.detalhes?.[rowCode] || '';
      const dimRow = isDimmed(selRow, rowCode);
      const lines = wrapLabel(label, Math.floor((left - 12) / 6.1));
      const firstY = y0 + rowH / 2 + 4 - (lines.length - 1) * 6;
      svg += `<text x="${left - 9}" y="${firstY}" class="tick strong ${dimRow ? 'dim' : ''} ${isSelected(selRow, rowCode) ? 'sel-label' : ''}" text-anchor="end"><title>${escapeHtml(detail || label)}</title>${lines.map((line, k) => `<tspan x="${left - 9}" ${k ? 'dy="12"' : ''}>${escapeHtml(line)}</tspan>`).join('')}</text>`;
      svg += `<rect x="${left}" y="${y0 + 3}" width="${w}" height="${rowH - 6}" rx="4" class="track"/>`;
      series.forEach((s, j) => {
        const v = s.values[i]; if (v === null) return;
        const bh = series.length > 1 ? 10 : 16; const by = y0 + (series.length > 1 ? 6 + j * 12 : (rowH - bh) / 2);
        const bw = Math.max(2, (w * v) / max);
        const color = perBar ? colorFor(rowDim, rowCode, i) : s.color;
        const target = series.length > 1 ? `data-dim="${escapeHtml(colDim)}" data-code="${escapeHtml(s.key)}" data-label="${escapeHtml(s.name)}"` : `data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(rowCode)}" data-label="${escapeHtml(label)}"`;
        const dimDatum = dimRow || isDimmed(selCol, s.key);
        const selectedDatum = isSelected(selRow, rowCode) || isSelected(selCol, s.key);
        svg += `<rect x="${left}" y="${by}" width="${bw}" height="${bh}" rx="3" fill="${color}" class="hit ${dimDatum ? 'dim' : ''} ${selectedDatum ? 'sel' : ''}" ${target}><title>${escapeHtml(label)} · ${escapeHtml(s.name)}: ${fmtv(v)}</title></rect><text x="${left + bw + 6}" y="${by + bh - 4}" class="val" text-anchor="start">${fmtv(v)}</text>`;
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
    const hidden = new Set(appearanceOf(block).hiddenItems || []);
    const visible = result.linhas.map((code, index) => ({ code: String(code), index, value: series.values[index] || 0 })).filter((item) => !hidden.has(item.code));
    if (!visible.length) return '<div class="donut-empty">Nenhum resultado selecionado.<br>Abra a aparência para exibir categorias.</div>';
    const totalValue = visible.reduce((sum, item) => sum + item.value, 0); const total = totalValue || 1;
    const size = 180; const r = 70, cx = size / 2, cy = size / 2, sw = 28;
    let angle = -Math.PI / 2; let arcs = '';
    visible.forEach(({ value: v, index: i, code }) => {
      if (!v) return; const frac = v / total; const a2 = angle + frac * Math.PI * 2;
      const large = frac > 0.5 ? 1 : 0; const p1 = [cx + r * Math.cos(angle), cy + r * Math.sin(angle)]; const p2 = [cx + r * Math.cos(a2 - 1e-4), cy + r * Math.sin(a2 - 1e-4)];
      arcs += `<path d="M${p1[0]},${p1[1]} A${r},${r} 0 ${large} 1 ${p2[0]},${p2[1]}" fill="none" stroke="${colorFor(rowDim, code, i)}" stroke-width="${sw}" class="hit ${isDimmed(selRow, code) ? 'dim' : ''} ${isSelected(selRow, code) ? 'sel' : ''}" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(code)}" data-label="${escapeHtml(labels[i])}"><title>${escapeHtml(labels[i])}: ${fmtv(v)} (${fmt(100 * frac, 1)}%)</title></path>`;
      angle = a2;
    });
    const legend = visible.map(({ code, index: i, value }) => { const label = labels[i]; return `<li><button type="button" class="${isDimmed(selRow, code) ? 'dim' : ''} ${isSelected(selRow, code) ? 'sel' : ''}" data-dim="${escapeHtml(rowDim)}" data-code="${escapeHtml(code)}" data-label="${escapeHtml(label)}"><i style="background:${colorFor(rowDim, code, i)}"></i><span>${escapeHtml(label)}</span><b title="Valor: ${escapeHtml(fmtv(value))}">${fmt(100 * value / total, 1)}%</b></button></li>`; }).join('');
    return `<div class="donut"><svg viewBox="0 0 ${size} ${size}" width="${Math.min(size, Math.max(130, width * 0.42))}" role="img" aria-label="Gráfico de rosca">${arcs}<text x="${cx}" y="${cy + 2}" text-anchor="middle" class="donut-total">${compact(totalValue)}</text><text x="${cx}" y="${cy + 18}" text-anchor="middle" class="tick">${escapeHtml(result.base?.unidade_contagem || 'total')}</text></svg><ul class="donut-legend">${legend}</ul></div>`;
  }
  function sparkline(result, accent, block) {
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
    const goalY = goal ? y(goal) : null; const selected = selectedCode(block, 'mes');
    const points = serie.map((point, i) => point.valor === null ? '' : `<circle cx="${x(i)}" cy="${y(point.valor)}" r="${isSelected(selected, point.mes) ? 4.2 : 2.8}" fill="${accent}" class="spark-point hit ${isSelected(selected, point.mes) ? 'sel' : ''}" data-dim="mes" data-code="${point.mes}" data-label="${MONTHS[point.mes - 1]}" aria-label="${MONTHS[point.mes - 1]}: ${fmt(point.valor, result.medidas[0].decimals, result.medidas[0].unit)}"><title>${MONTHS[point.mes - 1]}: ${fmt(point.valor, result.medidas[0].decimals, result.medidas[0].unit)}</title></circle>`).join('');
    return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Série mensal; clique em um ponto para filtrar os demais gráficos">${area ? `<path d="${area}" fill="${accent}" opacity=".1"/>` : ''}${goalY !== null ? `<line x1="0" x2="${W}" y1="${goalY}" y2="${goalY}" class="goal-line thin"/>` : ''}<path d="${path}" fill="none" stroke="${accent}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>${points}</svg>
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
    return `<div class="kpi-card" style="--accent:${accent}"><div class="kpi-value">${fmt(v, m.decimals, m.unit)}</div><div class="kpi-sub">${escapeHtml(sub)}</div>${goal}${sparkline(result, accent, block)}${gapNote}</div>`;
  }
  function tableHtml(result, block) {
    const map = cellMap(result); const measures = result.medidas; const dims = result.dimensoes;
    const tableAppearance = appearanceOf(block).table;
    const selectedRows = dims.linhas ? selectedCode(block, dims.linhas) : [];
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
      const rowClass = [gap ? 'gap' : '', isDimmed(selectedRows, row) ? 'dim' : '', isSelected(selectedRows, row) ? 'sel' : ''].filter(Boolean).join(' ');
      return `<tr class="${rowClass}"><th scope="row" ${dims.linhas ? `data-dim="${escapeHtml(dims.linhas)}" data-code="${escapeHtml(row)}" data-label="${escapeHtml(label)}"` : ''}>${escapeHtml(label)}${gap ? ` <small class="gap-tag">${escapeHtml(gapShort(result))}</small>` : ''}${detail ? `<small>${escapeHtml(detail)}</small>` : ''}</th>${cells}${totals}</tr>`;
    }).join('');
    const showTotal = dims.linhas && measures.some((m) => result.total_geral?.[m.id] !== null && result.total_geral?.[m.id] !== undefined);
    const totalRow = showTotal ? `<tr class="grand"><th scope="row">Total</th>${dims.colunas ? cols.map(() => measures.map(() => '<td></td>').join('')).join('') : ''}${measures.map((m) => `<td>${fmt(result.total_geral[m.id], m.decimals, m.unit)}</td>`).join('')}</tr>` : '';
    return `<div class="table-wrap" data-head-align="${tableAppearance.headAlign}" data-row-align="${tableAppearance.rowAlign}" data-value-align="${tableAppearance.valueAlign}" data-orientation="${tableAppearance.orientation}"><table class="s-table"><thead>${head1}${head2}</thead><tbody>${rows}${totalRow}</tbody></table></div>`;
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

  function downloadPageCsv() {
    const blocks = state.panel.blocos.filter((block) => onPage(block) && block.resultado && !isText(block) && !isFilter(block));
    if (!blocks.length) { toast('Ainda não há dados calculados nesta página para exportar.'); return; }
    const quote = (value) => `"${String(value ?? '').replace(/"/g, '""')}"`;
    const number = (value, decimals) => value === null || value === undefined ? '' : Number(value).toFixed(decimals).replace('.', ',');
    const lines = [];
    for (const block of blocks) {
      const result = block.resultado; const map = cellMap(result); const dims = result.dimensoes; const measures = result.medidas;
      const cols = dims.colunas ? result.colunas : [''];
      if (lines.length) lines.push('');
      lines.push(quote(block.titulo || 'Visual'));
      const header = [dims.rotulo_linhas || 'Resultado', ...cols.flatMap((column) => measures.map((measure) => dims.colunas ? `${result.rotulos.colunas[column]} · ${measure.label}` : measure.label))];
      lines.push(header.map(quote).join(';'));
      for (const row of dims.linhas ? result.linhas : ['']) {
        lines.push([quote(dims.linhas ? result.rotulos.linhas[row] : 'Total'), ...cols.flatMap((column) => measures.map((measure) => number((map.get(`${row}|${column}`) || {})[measure.id], measure.decimals)))].join(';'));
      }
      const recorte = result.especificacao?.recorte || {};
      lines.push(quote(`Fonte: ${block.titulo || 'Visual'} · ${recorte.municipio_nome || ''} · ${periodText(recorte)}`));
    }
    const pageName = state.panel.paginas?.find((page) => page.id === state.page)?.nome || 'pagina';
    const filename = `${state.panel.nome}-${pageName}`.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 70).toLowerCase() || 'painel';
    const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a'); link.href = URL.createObjectURL(blob); link.download = `${filename}.csv`;
    document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(link.href), 2000);
    toast(`CSV da página “${pageName}” exportado.`);
  }

  // ---------------------------------------------------------------- editor (montar com cliques)
  function blankSpec() {
    const catalog = state.catalog;
    const measure = catalog?.medidas.find((m) => m.tipo === 'soma')?.id || catalog?.medidas[0]?.id;
    return { versao_spec: 1, base: state.base, recorte: { ...(state.panel.recorte || readRecorte()) }, linhas: ['mes'], colunas: [], medidas: [measure], filtros: [], transformacao: '', visual: { tipo: 'linha', ordenar: '', limite: 0 } };
  }
  function visualLabel(block) {
    const id = block?.especificacao?.visual?.tipo;
    return state.catalogs[block?.especificacao?.base]?.visuais?.find((visual) => visual.id === id)?.rotulo
      || state.catalog?.visuais?.find((visual) => visual.id === id)?.rotulo
      || ({ indicador: 'Indicador', linha: 'Linha', barras: 'Barras verticais', barras_horizontais: 'Barras horizontais', rosca: 'Rosca', tabela: 'Tabela', barras_empilhadas: 'Barras empilhadas', barras_100: 'Barras 100% empilhadas', area: 'Área', combinado: 'Barras + linha', mapa: 'Mapa' }[id] || 'Visual');
  }
  function closeVisualPicker() {
    const popover = $('visualPickerPopover'); const trigger = $('visualPickerToggle');
    if (popover) popover.hidden = true;
    trigger?.setAttribute('aria-expanded', 'false');
  }
  function addEmptyVisual(visualId) {
    const visual = state.catalog?.visuais?.find((item) => item.id === visualId);
    if (!visual) { toast('Os tipos de visual desta base ainda estão carregando.'); return; }
    closeVisualPicker(); closeInterpretation();
    if (state.refining) setRefining(null);
    const spec = blankSpec();
    spec.linhas = []; spec.colunas = []; spec.medidas = []; spec.filtros = [];
    spec.visual = { tipo: visual.id, ordenar: '', limite: 0 };
    const block = { id: uid(), especificacao: spec, titulo: '', pedido: '', largura: defaultWidth(spec), vista: 'grafico', proprio: false, vazio_visual: true };
    state.panel.blocos.push(block);
    renderBlocks(); saveDraft(); setRefining(block.id);
    requestAnimationFrame(() => {
      el.askInput.focus();
      const end = el.askInput.value.length; el.askInput.setSelectionRange(end, end);
      el.askForm.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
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
        return `<article class="ed-filter ed-filter-range"><div class="ed-filter-head"><h4>${escapeHtml(d.rotulo)}</h4><span class="ed-filter-count">Faixa</span></div><p class="ed-filter-help">Informe o intervalo desejado.</p><div class="ed-range-fields"><label><span>De</span><input type="number" name="int_min:${d.id}" min="0" max="120" placeholder="Mínimo" value="${range ? range.min : ''}"></label><label><span>Até</span><input type="number" name="int_max:${d.id}" min="0" max="120" placeholder="Máximo" value="${range && range.max < 200 ? range.max : ''}"></label></div></article>`;
      }
      const items = c.valores[d.id] || [];
      if (!items.length) return '';
      const selected = filterValues(d.id);
      const searchable = items.length > 8;
      return `<article class="ed-filter" data-filter-field="${escapeHtml(d.id)}"><div class="ed-filter-head"><h4>${escapeHtml(d.rotulo)}</h4><span class="ed-filter-count" data-filter-count="${escapeHtml(d.id)}">${selected.length ? `${selected.length} selecionado${selected.length === 1 ? '' : 's'}` : `${items.length} opções`}</span></div>${optionList(d.id, items, selected, 'checkbox', searchable)}</article>`;
    }).join('');
    el.editorBody.innerHTML = `
      <section class="ed-config-section" aria-labelledby="edConfigTitle">
        <div class="ed-section-heading"><span class="ed-kicker">ETAPA 1 · CONFIGURAÇÃO</span><h3 id="edConfigTitle">Monte seu visual</h3><p>Escolha os dados e defina como eles serão apresentados.</p></div>
        <div class="ed-config-grid">
          <article class="ed-config-card">
            <div class="ed-config-card-head"><span class="ed-config-index">01</span><div><h4>Dados do gráfico</h4><p>O que medir e como organizar os dados.</p></div></div>
            <div class="ed-config-fields ed-data-fields">
              <div class="ed-field ed-field-measures"><h5>Medidas <small>Selecione uma ou mais</small></h5>${optionList('medidas', c.medidas, spec.medidas)}</div>
              <div class="ed-field"><h5>Linhas</h5>${dimSelect('linhas', spec.linhas[0] || '')}</div>
              <div class="ed-field"><h5>Colunas ou séries</h5>${dimSelect('colunas', spec.colunas[0] || '')}</div>
            </div>
          </article>
          <article class="ed-config-card">
            <div class="ed-config-card-head"><span class="ed-config-index">02</span><div><h4>Apresentação</h4><p>Escolha o formato e o destaque dos resultados.</p></div></div>
            <div class="ed-config-fields ed-presentation-fields">
              <div class="ed-field"><h5>Visual</h5><select name="visual">${c.visuais.map((v) => `<option value="${v.id}" ${spec.visual.tipo === v.id ? 'selected' : ''}>${escapeHtml(v.rotulo)}</option>`).join('')}</select></div>
              <div class="ed-field"><h5>Cálculo sobre a medida</h5><select name="transformacao">${c.transformacoes.map((t) => `<option value="${t.id}" ${(spec.transformacao || '') === t.id ? 'selected' : ''}>${escapeHtml(t.rotulo)}</option>`).join('')}</select><p class="ed-hint">Percentuais e acumulados dependem da medida e do período.</p></div>
              <div class="ed-field"><h5>Destaque na tabela</h5><select name="destaque">${(c.destaques || []).map((d) => `<option value="${d.id}" ${(spec.visual.destaque || '') === d.id ? 'selected' : ''}>${escapeHtml(d.rotulo)}</option>`).join('')}</select></div>
              <div class="ed-field"><h5>Ordem e limite</h5><div class="inline"><select name="ordenar"><option value="">Ordem natural</option><option value="desc" ${spec.visual.ordenar === 'desc' ? 'selected' : ''}>Maiores primeiro</option><option value="asc" ${spec.visual.ordenar === 'asc' ? 'selected' : ''}>Menores primeiro</option></select><input type="number" name="limite" min="0" max="50" value="${spec.visual.limite || 0}" title="0 = todas" aria-label="Limite de resultados"></div><p class="ed-hint">Limite 0 mostra todos os resultados.</p></div>
            </div>
          </article>
        </div>
      </section>
      <section class="ed-filters" aria-labelledby="edFiltersTitle"><div class="ed-section-heading ed-filter-heading"><span class="ed-kicker">ETAPA 2 · REFINAMENTO</span><h3 id="edFiltersTitle">Filtros deste bloco</h3><p>Refine os resultados sem alterar os outros gráficos do painel.</p></div><div class="ed-filter-grid">${filterHtml}</div></section>`;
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
      if (block) {
        const wasEmpty = isBlankVisual(block);
        Object.assign(block, { especificacao: result.especificacao, titulo: result.titulo, resultado: result, erro: null, vazio_visual: false, proprio: !sameRecorte(result.especificacao.recorte, state.panel.recorte), compararProprio: ownCompare(result.especificacao) });
        if (wasEmpty) { block.largura = defaultWidth(result.especificacao); delete block.largura_px; delete block.altura; }
      }
      else { block = { id: uid(), especificacao: result.especificacao, titulo: result.titulo, pedido: '', largura: defaultWidth(result.especificacao), resultado: result, vista: 'grafico', proprio: false }; state.panel.blocos.push(block); }
      el.editorDialog.close(); renderBlocks(); saveDraft(); closeInterpretation();
      if (blockId && state.refining === blockId) setRefining(null);
    } catch (error) {
      el.editorError.textContent = error.message;
    } finally { apply.disabled = false; apply.textContent = 'Aplicar'; }
  }

  // ---------------------------------------------------------------- modelos, painéis e especificação
  function templateCards() {
    return (state.catalog?.modelos || []).map((t) => `<button type="button" class="template-card" data-template="${escapeHtml(t.id)}" style="--c:${escapeHtml(state.catalog?.base?.cor || BASE_COLOR)}"><span class="tpl-head">${chartIconHtml()}</span><strong>${escapeHtml(t.nome)}</strong><span>${escapeHtml(templateSummary(t))}</span></button>`).join('');
  }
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
  // Resumos curtos deixam os cartões de modelo mais fáceis de percorrer.
  const TEMPLATE_SUMMARIES = {
    rede: 'Estabelecimentos por tipo, gestão e atendimento ao SUS.',
    leitos: 'Leitos e UTIs por tipo de estabelecimento.',
    profissionais: 'Profissionais do SUS por categoria e vínculo.',
    indicador4: 'Cobertura vacinal do indicador 4 do PQA-VS.',
    panorama: 'Doses por vacina, faixa etária e local de aplicação.',
    ambulatorial: 'Produção e valores por procedimento e unidade.',
    internacoes: 'Internações, diagnósticos e perfil hospitalar.',
    mortalidade: 'Óbitos, causas e evolução mensal.',
    arboviroses: 'Notificações, óbitos e evolução semanal.',
    chagas: 'Casos agudos e crônicos por forma de transmissão.',
    hanseniase: 'Casos novos, contatos examinados e perfil clínico.',
    sifilis: 'Sífilis gestacional e congênita por perfil.',
    tuberculose: 'Casos, acompanhamento e perfil da tuberculose.',
    violencia: 'Notificações por tipo e perfil das vítimas.',
    'saude-materno-infantil': 'Partos, pré-natal e indicadores do nascimento.',
    agua: 'Análises, abastecimento e qualidade da água.',
    srag: 'Casos, internações, óbitos e vacinação.'
  };
  function templateSummary(template) { return TEMPLATE_SUMMARIES[template.id] || template.descricao; }
  function chartIconHtml() {
    return `<span class="tpl-icon" aria-hidden="true"><span class="brand-icon-grid"><i></i><i></i><i></i><i></i></span></span>`;
  }
  const VISUAL_PICKER_INFO = {
    indicador: ['Valor em destaque', 'Número principal'], linha: ['Tendência no tempo', 'Série temporal'],
    barras: ['Comparar categorias', 'Colunas verticais'], barras_horizontais: ['Comparar categorias', 'Barras horizontais'],
    rosca: ['Ver participação', 'Partes do total'], tabela: ['Consultar detalhes', 'Linhas e colunas'],
    barras_empilhadas: ['Comparar composição', 'Séries empilhadas'], barras_100: ['Comparar proporções', 'Barras em 100%'],
    area: ['Evolução acumulada', 'Área no tempo'], combinado: ['Cruzar duas medidas', 'Barras e linha'], mapa: ['Distribuição geográfica', 'Mapa por município'],
    texto: ['Título e descrição', 'Caixa de texto formatável'], filtro: ['Filtrar todos os gráficos', 'Escolha dimensão e formato do filtro']
  };
  function visualPickerIconHtml(kind) {
    const glyphs = {
      indicador: '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><path d="M7 9h10M7 13h5"/><path d="M15 17h3"/>',
      linha: '<path d="M3 18.5h18M4.5 15l5-5 3.2 2.7L19.5 6"/><circle cx="4.5" cy="15" r="1"/><circle cx="9.5" cy="10" r="1"/><circle cx="12.7" cy="12.7" r="1"/><circle cx="19.5" cy="6" r="1"/>',
      barras: '<path d="M3 20h18"/><rect x="5" y="12" width="3.5" height="8" rx="1"/><rect x="10.3" y="6" width="3.5" height="14" rx="1"/><rect x="15.6" y="9" width="3.5" height="11" rx="1"/>',
      barras_horizontais: '<path d="M4 4v16"/><rect x="4" y="6" width="13" height="3.5" rx="1"/><rect x="4" y="11" width="17" height="3.5" rx="1"/><rect x="4" y="16" width="9" height="3.5" rx="1"/>',
      rosca: '<circle cx="12" cy="12" r="8"/><path d="M12 4v8l6.9 4"/>',
      tabela: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M9 4v16M15 4v16"/>',
      barras_empilhadas: '<path d="M3 20h18"/><rect x="5" y="13" width="4" height="7" rx=".8"/><rect x="5" y="8" width="4" height="5" rx=".8"/><rect x="11" y="10" width="4" height="10" rx=".8"/><rect x="11" y="5" width="4" height="5" rx=".8"/><rect x="17" y="14" width="3" height="6" rx=".8"/><rect x="17" y="8" width="3" height="6" rx=".8"/>',
      barras_100: '<path d="M3 20h18"/><rect x="5" y="6" width="4" height="14" rx=".8"/><path d="M5 11h4M5 15h4"/><rect x="11" y="6" width="4" height="14" rx=".8"/><path d="M11 10h4M11 16h4"/><rect x="17" y="6" width="3" height="14" rx=".8"/><path d="M17 12h3M17 17h3"/>',
      area: '<path d="M3 20h18M4 16l5-5 4 2 6-8v15H4Z"/><path d="m4 16 5-5 4 2 6-8"/>',
      combinado: '<path d="M3 20h18"/><rect x="5" y="12" width="3" height="8" rx=".8"/><rect x="10" y="8" width="3" height="12" rx=".8"/><path d="m14 12 3-3 3 1"/><circle cx="14" cy="12" r=".8"/><circle cx="17" cy="9" r=".8"/><circle cx="20" cy="10" r=".8"/>',
      mapa: '<path d="m3 6 5-2 8 2 5-2v14l-5 2-8-2-5 2Z"/><path d="M8 4v14M16 6v14M4 12h3m4-5h3m4 9h3"/>',
      texto: '<path d="M4 6h16M12 6v13M8 19h8"/><path d="M7 10h10"/>',
      filtro: '<path d="M4 5h16l-6.2 7v5.2l-3.6 1.8V12L4 5Z"/><path d="M7 8h10"/>'
    };
    return `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${glyphs[kind] || glyphs.barras}</svg>`;
  }
  function renderVisualPicker() {
    const grid = $('visualPickerGrid'); const trigger = $('visualPickerToggle');
    if (!grid || !trigger) return;
    const visuals = state.catalog?.visuais || [];
    trigger.disabled = false;
    grid.innerHTML = [...visuals.filter((visual) => visual.id !== 'texto'), { id: 'filtro', rotulo: 'Filtro' }, { id: 'texto', rotulo: 'Caixa de texto' }].map((visual) => {
      const [description] = VISUAL_PICKER_INFO[visual.id] || ['Adicionar visual ao painel'];
      return `<button type="button" class="visual-picker-option" data-add-visual="${escapeHtml(visual.id)}" title="${escapeHtml(description)}"><span class="visual-picker-icon">${visualPickerIconHtml(visual.id)}</span><span class="visual-picker-copy"><strong>${escapeHtml(visual.rotulo)}</strong><small>${escapeHtml(description)}</small></span><span class="visual-picker-arrow" aria-hidden="true">+</span></button>`;
    }).join('');
  }
  async function fillFilterDimensions(baseId, selected = '') {
    const catalog = await ensureCatalog(baseId);
    const select = $('filterDimension');
    if (!select || !catalog || $('filterBase').value !== baseId) return;
    const dimensions = recommendedFilterDimensions(catalog);
    select.innerHTML = dimensions.map((dimension) => `<option value="${escapeHtml(dimension.id)}" ${dimension.id === selected ? 'selected' : ''}>${escapeHtml(dimension.rotulo)}</option>`).join('');
    if (!select.value && dimensions.length) select.value = dimensions[0].id;
    $('filterDimensionHint').textContent = dimensions.length ? `${dimensions.length} dimensões disponíveis nesta base. As dimensões mais úteis aparecem primeiro.` : 'Esta base não tem dimensões disponíveis para filtrar.';
  }
  async function openFilterConfig(block) {
    if (state.preview) return;
    const dialog = $('filterDialog');
    dialog.dataset.block = block.id;
    $('filterBase').innerHTML = state.bases.map((base) => `<option value="${escapeHtml(base.id)}" ${base.id === block.base ? 'selected' : ''}>${escapeHtml(base.nome_curto)}</option>`).join('');
    $('filterControl').value = ['buttons','checkbox','select','radio'].includes(block.controle) ? block.controle : 'checkbox';
    await fillFilterDimensions(block.base, block.campo);
    dialog.showModal();
  }
  async function addFilterBlock() {
    closeVisualPicker(); closeInterpretation();
    if (state.refining) setRefining(null);
    const baseId = state.base;
    const catalog = await ensureCatalog(baseId);
    const dimension = recommendedFilterDimensions(catalog)[0];
    if (!catalog || !dimension) { toast('Esta base ainda não oferece dimensões para montar um filtro.'); return; }
    const block = { id: uid(), tipo: 'filtro', titulo: dimension.rotulo, base: baseId, campo: dimension.id, controle: 'checkbox', selecionados: [], largura: 4, pagina: state.page };
    state.panel.blocos.push(block); renderBlocks(); saveDraft(); setSetup(false);
    requestAnimationFrame(() => { document.getElementById(`b-${block.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); openFilterConfig(block); });
  }
  function baseChips(ids) {
    return (ids || []).map((id) => { const b = state.bases.find((x) => x.id === id); return `<span class="base-chip" style="--c:${escapeHtml(b?.cor || BASE_COLOR)}">${escapeHtml(b?.nome_curto || id)}</span>`; }).join('');
  }
  let homeTplArea = '';
  let homeTplPage = 1;
  const HOME_TEMPLATES_PER_PAGE = 8;
  let homePanelPage = 1;
  let homePanelMode = 'saved';
  const HOME_PANELS_PER_PAGE = 8;
  let homePanelsCache = [];
  function panelMenuHtml(type, id, name) {
    const safeId = escapeHtml(id);
    const safeName = escapeHtml(name || 'este painel');
    const actions = type === 'draft'
      ? `<button type="button" role="menuitem" data-draft-rename="true">Renomear</button><button type="button" role="menuitem" data-draft-dup="true">Duplicar para Salvos</button><button type="button" role="menuitem" class="danger" data-draft-del="true">Excluir rascunho</button>`
      : `<button type="button" role="menuitem" data-home-rename="${safeId}">Renomear</button><button type="button" role="menuitem" data-home-dup="${safeId}">Duplicar</button><button type="button" role="menuitem" class="danger" data-home-del="${safeId}">Excluir</button>`;
    return `<details class="pc-menu"><summary class="pc-more" aria-label="Mais ações para ${safeName}"><span aria-hidden="true">⋯</span></summary><div class="pc-menu-popover" role="menu">${actions}</div></details>`;
  }
  let renameTarget = null;
  function beginPanelRename(type, id = '') {
    const panel = type === 'draft' ? state.panel : homePanelsCache.find((p) => p.id === id);
    if (!panel) return;
    renameTarget = { type, id };
    el.renameTitle.textContent = type === 'draft' ? 'Renomear rascunho' : 'Renomear painel';
    el.renameInput.value = type === 'draft' ? (el.panelName.value || state.panel.nome || '') : (panel.nome || '');
    el.renameError.textContent = '';
    el.renameDialog.showModal();
    requestAnimationFrame(() => { el.renameInput.focus(); el.renameInput.select(); });
  }
  function drawHomePanels() {
    const query = fold(el.homeSearch.value.trim());
    const isDraft = homePanelMode === 'drafts';
    const hasDraft = state.panel.blocos.length > 0;
    const activeTab = isDraft ? 'draftPanelsTab' : 'savedPanelsTab';
    el.savedCount.textContent = String(homePanelsCache.length);
    el.draftCount.textContent = hasDraft ? '1' : '0';
    el.homePanels.setAttribute('aria-labelledby', activeTab);
    el.homeSearch.setAttribute('aria-label', isDraft ? 'Buscar rascunhos' : 'Buscar painéis salvos');
    el.homePanelPagination.setAttribute('aria-label', isDraft ? 'Páginas de rascunhos' : 'Páginas de painéis salvos');
    el.homePanelTabs.querySelectorAll('[data-panel-mode]').forEach((tab) => {
      const selected = tab.dataset.panelMode === homePanelMode;
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
    });

    const cards = [];
    if (!isDraft) {
      const list = homePanelsCache.filter((p) => !query || fold(`${p.nome} ${p.recorte?.municipio_nome || ''}`).includes(query));
      for (const p of list) {
        cards.push(`<article class="panel-card" style="--accent:${escapeHtml(accentOf(p.bases?.[0]))}">
          <button type="button" class="pc-open" data-home-open="${escapeHtml(p.id)}" title="Abrir “${escapeHtml(p.nome)}”"><span class="pc-icon-head">${chartIconHtml()}</span>
            <strong>${escapeHtml(p.nome)}</strong>
            <span class="pc-meta">${escapeHtml(p.recorte?.municipio_nome || '')}${p.recorte ? ` · ${escapeHtml(periodText(p.recorte))}` : ''}</span>
            <span class="pc-bases">${baseChips(p.bases)}</span>
            <em>${p.blocos} ${p.blocos === 1 ? 'bloco' : 'blocos'}${p.paginas > 1 ? ` · ${p.paginas} páginas` : ''} · salvo ${escapeHtml(ago(p.atualizado_em))}</em>
          </button>
          ${panelMenuHtml('saved', p.id, p.nome)}
        </article>`);
      }
      if (!list.length) cards.push(query
        ? '<p class="muted home-empty">Nenhum painel salvo com esse nome.</p>'
        : '<div class="home-hint home-hint-empty"><strong>Nenhum painel salvo ainda.</strong><span>Salve um painel para encontrá-lo aqui. Seus rascunhos ficam na aba ao lado.</span></div>');
    } else if (hasDraft) {
      const draftName = el.panelName.value || state.panel.nome || 'Rascunho';
      const draftSearch = fold(`${draftName} ${state.panel.recorte?.municipio_nome || ''}`);
      if (!query || draftSearch.includes(query)) {
        const saved = state.panel.id && homePanelsCache.find((p) => p.id === state.panel.id);
        const bases = [...new Set(state.panel.blocos.filter((b) => !isText(b)).map((b) => isFilter(b) ? b.base : b.especificacao?.base).filter(Boolean))];
        cards.push(`<article class="panel-card" style="--accent:${escapeHtml(accentOf(bases[0]))}">
          <button type="button" class="pc-open" data-home="draft" title="Continuar “${escapeHtml(draftName)}”"><span class="pc-icon-head">${chartIconHtml()}</span>
            <span class="pc-tag">${saved ? 'Em edição' : 'Rascunho não salvo'}</span>
            <strong>${escapeHtml(draftName)}</strong>
            <span class="pc-meta">${escapeHtml(state.panel.recorte?.municipio_nome || '')}${state.panel.recorte ? ` · ${escapeHtml(periodText(state.panel.recorte))}` : ''}</span>
            <span class="pc-bases">${baseChips(bases)}</span>
            <em>${state.panel.blocos.length} ${state.panel.blocos.length === 1 ? 'bloco' : 'blocos'} · continuar de onde parou</em>
          </button>
          ${panelMenuHtml('draft', '', draftName)}
        </article>`);
      } else cards.push('<p class="muted home-empty">Nenhum rascunho com esse nome.</p>');
    } else cards.push(query
      ? '<p class="muted home-empty">Nenhum rascunho com esse nome.</p>'
      : '<div class="home-hint home-hint-empty"><strong>Nenhum rascunho em andamento.</strong><span>Enquanto você monta um painel, seu trabalho aparece nesta aba automaticamente.</span></div>');

    const pageCount = Math.max(1, Math.ceil(cards.length / HOME_PANELS_PER_PAGE));
    homePanelPage = Math.min(homePanelPage, pageCount);
    const first = (homePanelPage - 1) * HOME_PANELS_PER_PAGE;
    el.homePanels.innerHTML = cards.slice(first, first + HOME_PANELS_PER_PAGE).join('');
    el.homePanelPagination.hidden = pageCount <= 1;
    el.homePanelPagination.innerHTML = pageCount <= 1 ? '' : `
      <button type="button" class="tpl-page-step" data-home-page="previous" aria-label="Página anterior" ${homePanelPage === 1 ? 'disabled' : ''}>‹</button>
      <span class="tpl-page-status" aria-live="polite">Página ${homePanelPage} de ${pageCount}</span>
      <div class="tpl-page-numbers">${Array.from({ length: pageCount }, (_, i) => i + 1).map((page) => `<button type="button" data-home-page="${page}" aria-label="Página ${page}"${page === homePanelPage ? ' aria-current="page"' : ''}>${page}</button>`).join('')}</div>
      <button type="button" class="tpl-page-step" data-home-page="next" aria-label="Próxima página" ${homePanelPage === pageCount ? 'disabled' : ''}>›</button>`;
  }
  function drawHomeTemplates() {
    const areas = [...new Set(state.bases.filter((b) => b.modelos?.length).map((b) => b.categoria || 'Outras'))];
    el.homeTplFilter.innerHTML = ['', ...areas].map((a) => `<button type="button" role="tab" aria-selected="${a === homeTplArea}" data-tpl-area="${escapeHtml(a)}">${escapeHtml(a || 'Todas')}</button>`).join('');
    const models = state.bases.filter((b) => b.modelos?.length && (!homeTplArea || (b.categoria || 'Outras') === homeTplArea)).flatMap((base) => base.modelos.map((template) => ({ base, template })));
    const pageCount = Math.max(1, Math.ceil(models.length / HOME_TEMPLATES_PER_PAGE));
    homeTplPage = Math.min(homeTplPage, pageCount);
    const first = (homeTplPage - 1) * HOME_TEMPLATES_PER_PAGE;
    el.homeTemplates.innerHTML = models.slice(first, first + HOME_TEMPLATES_PER_PAGE).map(({ base: b, template: t }) => `
      <button type="button" class="template-card" data-category="${escapeHtml(b.categoria || '')}" data-home-template="${escapeHtml(b.id)}|${escapeHtml(t.id)}" style="--c:${escapeHtml(b.cor || BASE_COLOR)}">
        <span class="tpl-head">${chartIconHtml()}</span>
        <strong>${escapeHtml(t.nome)}</strong><span>${escapeHtml(templateSummary(t))}</span>
        <span class="tpl-foot"><small title="De onde vêm os dados">Fonte: ${escapeHtml(b.nome_curto || b.nome)}</small></span></button>`).join('');
    el.homeTplPagination.hidden = pageCount <= 1;
    el.homeTplPagination.innerHTML = pageCount <= 1 ? '' : `
      <button type="button" class="tpl-page-step" data-tpl-page="previous" aria-label="Página anterior" ${homeTplPage === 1 ? 'disabled' : ''}>‹</button>
      <span class="tpl-page-status" aria-live="polite">Página ${homeTplPage} de ${pageCount}</span>
      <div class="tpl-page-numbers">${Array.from({ length: pageCount }, (_, i) => i + 1).map((page) => `<button type="button" data-tpl-page="${page}" aria-label="Página ${page}"${page === homeTplPage ? ' aria-current="page"' : ''}>${page}</button>`).join('')}</div>
      <button type="button" class="tpl-page-step" data-tpl-page="next" aria-label="Próxima página" ${homeTplPage === pageCount ? 'disabled' : ''}>›</button>`;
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
    const editor = state.preview || location.hash === '#painel';
    el.home.hidden = editor; el.editor.hidden = !editor;
    document.body.classList.toggle('studio-at-home', !editor);
    document.body.classList.toggle('preview-mode', state.preview);
    $('previewBar').hidden = !state.preview;
    if (editor) {
      setSetup(state.preview ? false : !state.panel.blocos.length);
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
    state.baseConfirmed = false;
    state.panel = { id: null, nome: 'Novo painel', recorte: state.panel.recorte, prancheta: { largura_px: DEFAULT_BOARD_WIDTH, altura_px: 0 }, paginas: null, blocos: [] };
    state.panelFilters = []; syncFilterFocus(null); renderPanelFilters(); setRefining(null); closeInterpretation();
    el.panelName.value = state.panel.nome; el.blocks.innerHTML = ''; renderBlocks(); saveDraft();
  }
  async function homeAction(target) {
    if (target.dataset.homePage !== undefined) {
      if (target.dataset.homePage === 'previous') homePanelPage--;
      else if (target.dataset.homePage === 'next') homePanelPage++;
      else homePanelPage = Number(target.dataset.homePage) || 1;
      drawHomePanels(); return;
    }
    if (target.dataset.panelMode !== undefined) {
      homePanelMode = target.dataset.panelMode === 'drafts' ? 'drafts' : 'saved';
      homePanelPage = 1; drawHomePanels(); return;
    }
    if (target.matches('[role="menuitem"]')) target.closest('.pc-menu')?.removeAttribute('open');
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
    if (target.dataset.homeRename) { beginPanelRename('saved', target.dataset.homeRename); return; }
    if (target.dataset.draftRename) { beginPanelRename('draft'); return; }
    if (target.dataset.draftDup) {
      try {
        const nome = `${state.panel.nome || 'Rascunho'} (cópia)`.slice(0, 80);
        const painel = { id: null, nome, recorte: state.panel.recorte, prancheta: state.panel.prancheta, filtros: fixedFilters(), paginas: state.panel.paginas, blocos: state.panel.blocos.map(stripBlock) };
        await api('studio_panel_save', { painel });
        toast('Cópia salva na aba Salvos.'); homePanelMode = 'saved'; homePanelPage = 1; await renderHome();
      } catch (error) { toast(error.message); }
      return;
    }
    if (target.dataset.draftDel) {
      const message = state.panel.id
        ? 'Excluir este rascunho local? O painel salvo continuará na aba Salvos.'
        : 'Excluir este rascunho local?';
      if (!confirm(message)) return;
      startBlank(); homePanelMode = 'drafts'; homePanelPage = 1; drawHomePanels();
      toast('Rascunho excluído.'); return;
    }
    if (target.dataset.homeDup) {
      try {
        const { painel } = await api('studio_panel_get', { id: target.dataset.homeDup });
        await api('studio_panel_save', { painel: { ...painel, id: null, nome: `${painel.nome} (cópia)`.slice(0, 80) } });
        toast('Cópia criada.'); await renderHome();
      } catch (error) { toast(error.message); }
      return;
    }
    if (target.dataset.homeDel) {
      const panel = homePanelsCache.find((p) => p.id === target.dataset.homeDel);
      if (!confirm(`Excluir o painel “${panel?.nome || ''}”? Esta ação não pode ser desfeita.`)) return;
      try {
        await api('studio_panel_delete', { id: target.dataset.homeDel });
        if (state.panel.id === target.dataset.homeDel) state.panel.id = null;
        toast('Painel excluído.'); await renderHome();
      } catch (error) { toast(error.message); }
      return;
    }
    if (target.dataset.tplPage !== undefined) {
      if (target.dataset.tplPage === 'previous') homeTplPage--;
      else if (target.dataset.tplPage === 'next') homeTplPage++;
      else homeTplPage = Number(target.dataset.tplPage) || 1;
      drawHomeTemplates(); return;
    }
    if (target.dataset.tplArea !== undefined) { homeTplArea = target.dataset.tplArea; homeTplPage = 1; drawHomeTemplates(); }
  }
  async function loadPanelData(painel, id = null) {
    state.page = null;
    state.panel = { id, nome: painel.nome || 'Painel importado', recorte: painel.recorte, prancheta: normalizedBoard(painel.prancheta), paginas: painel.paginas, blocos: (painel.blocos || []).map((b) => {
      if (isText(b)) return { ...b };
      if (isFilter(b)) return { ...b, selecionados: Array.isArray(b.selecionados) ? b.selecionados.map(String).slice(0, MAX_PANEL_FILTER_VALUES) : [], controle: ['buttons','checkbox','select','radio'].includes(b.controle) ? b.controle : 'checkbox', largura: validSpan(b.largura) ? b.largura : 4 };
      return { ...b, especificacao: { base: 'pni-residentes', transformacao: '', ...b.especificacao }, vista: 'grafico', proprio: !sameRecorte(b.especificacao.recorte, painel.recorte) };
    }) };
    await Promise.all([...new Set(state.panel.blocos.filter(isFilter).map((b) => b.base).filter(Boolean))].map(ensureCatalog));
    state.panelFilters = [
      ...(painel.filtros || []).map((f) => ({ ...f, fixo: true, origem: 'painel', base: f.base || state.base })),
      ...filterBlockEntries()
    ];
    syncFilterFocus(null); renderPanelFilters();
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
    const data = { formato: 'tabulastudio-painel', versao: 2, exportado_em: new Date().toISOString(), nome: el.panelName.value.trim() || 'Painel', recorte: state.panel.recorte, prancheta: state.panel.prancheta, paginas: state.panel.paginas, blocos: state.panel.blocos.map(stripBlock), filtros: fixedFilters() };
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
    if (state.preview) return;
    state.panel.nome = el.panelName.value.trim() || 'Painel sem nome';
    try {
      const { painel } = await api('studio_panel_save', { painel: { id: state.panel.id, nome: state.panel.nome, recorte: state.panel.recorte, prancheta: state.panel.prancheta, filtros: fixedFilters(), paginas: state.panel.paginas, blocos: state.panel.blocos.map(stripBlock) } });
      state.panel.id = painel.id; saveDraft(); toast('Painel salvo na biblioteca local.');
    } catch (error) { toast(error.message); }
  }
  function openPreview() {
    if (state.preview) return;
    const name = el.panelName.value.trim() || 'Painel';
    const filterBlockIds = new Set(state.panel.blocos.filter(isFilter).map((block) => block.id));
    const preview = {
      painel: { nome: name, recorte: state.panel.recorte, prancheta: state.panel.prancheta, paginas: state.panel.paginas, blocos: state.panel.blocos.map(stripBlock), filtros: fixedFilters() },
      filtrosAtivos: state.panelFilters.filter((filter) => !filter.fixo && !filterBlockIds.has(filter.origem)).map(({ campo, valores, rotulo, rotuloCampo, origem, base, rotulos }) => ({ campo, valores, rotulo, rotuloCampo, origem, base, rotulos }))
    };
    const token = `${uid()}${uid()}`;
    try { localStorage.setItem(PREVIEW_KEY + token, JSON.stringify(preview)); }
    catch (_) { toast('Não foi possível abrir a visualização neste navegador.'); return; }
    window.open(`studio.php?visualizar=${encodeURIComponent(token)}#painel`, '_blank', 'noopener');
  }
  function newPanel() {
    if (state.panel.blocos.length && !confirm('Começar um painel novo? O painel atual continua salvo se você já tiver clicado em Salvar.')) return;
    state.page = null;
    state.baseConfirmed = false;
    state.panel = { id: null, nome: 'Novo painel', recorte: state.panel.recorte, prancheta: { largura_px: DEFAULT_BOARD_WIDTH, altura_px: 0 }, paginas: null, blocos: [] };
    state.panelFilters = []; syncFilterFocus(null); renderPanelFilters(); setRefining(null); closeInterpretation();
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
    closeVisualPicker();
    const block = { id: uid(), tipo: 'texto', titulo: 'Nova seção', texto: '', largura: 12, editando: true };
    state.panel.blocos.push(block); renderBlocks(); saveDraft();
    document.getElementById(`b-${block.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    requestAnimationFrame(() => document.querySelector(`#b-${block.id} .text-rich-editor`)?.focus());
  }
  // Menu contextual de páginas
  let panelMenuEl = null;
  function closePanelMenu() { panelMenuEl?.remove(); panelMenuEl = null; }

  // Redimensionar: as quatro bordas e os cantos ajustam o quadro em passos da grade.
  let resizing = null;
  let boardResizing = null;
  $('boardZoomOut').addEventListener('click', () => setBoardZoom(-BOARD_ZOOM_STEP));
  $('boardZoomIn').addEventListener('click', () => setBoardZoom(BOARD_ZOOM_STEP));
  $('boardZoomFit').addEventListener('click', fitBoardToViewport);
  $('boardWidthInput').addEventListener('change', () => applyBoardSize($('boardWidthInput').value, $('boardHeightInput').value));
  $('boardHeightInput').addEventListener('change', () => applyBoardSize($('boardWidthInput').value, $('boardHeightInput').value));
  $('boardResizeGrip').addEventListener('pointerdown', (event) => {
    if (event.button !== 0) return;
    event.preventDefault(); $('boardResizeGrip').setPointerCapture(event.pointerId);
    boardResizing = { x: event.clientX, y: event.clientY, width: boardWidth(), height: Number($('boardHeightInput').value) || MIN_BOARD_HEIGHT };
  });
  document.addEventListener('pointermove', (event) => {
    if (!boardResizing) return;
    const width = Math.max(requiredBoardWidth(), Math.min(MAX_BOARD_WIDTH, snap(boardResizing.width + (event.clientX - boardResizing.x) / boardScale)));
    const height = Math.max(requiredBoardHeight(), Math.min(MAX_BOARD_HEIGHT, snap(boardResizing.height + (event.clientY - boardResizing.y) / boardScale)));
    state.panel.prancheta = { largura_px: width, altura_px: height };
    fitBoard();
  });
  document.addEventListener('pointerup', () => { if (boardResizing) { boardResizing = null; saveDraft(); } });
  document.addEventListener('pointercancel', () => { if (boardResizing) { boardResizing = null; saveDraft(); } });
  el.blocks.addEventListener('pointerdown', (event) => {
    const handle = event.target.closest('.resize-handle'); if (!handle || event.button !== 0) return;
    const node = handle.closest('.block'); const block = state.panel.blocos.find((b) => b.id === node?.dataset.id); if (!block) return;
    event.preventDefault(); handle.setPointerCapture(event.pointerId);
    const rect = node.getBoundingClientRect();
    const ghost = document.createElement('div'); ghost.className = 'resize-ghost'; ghost.innerHTML = '<span></span>';
    node.append(ghost); node.classList.add('is-resizing');
    resizing = { block, node, handle, ghost, edge: handle.dataset.edge, x: event.clientX, y: event.clientY, left: block.x_px, top: block.y_px, width: block.largura_px, height: block.altura, moved: false };
    moveResize(event);
  });
  function moveResize(event) {
    const r = resizing; if (!r) return;
    const dx = snap((event.clientX - r.x) / boardScale); const dy = snap((event.clientY - r.y) / boardScale);
    if (Math.abs(dx) >= GRID_SIZE || Math.abs(dy) >= GRID_SIZE) r.moved = true;
    let left = r.left; let top = r.top; let width = r.width; let height = r.height;
    if (r.edge.includes('e')) width = Math.max(MIN_WIDTH, Math.min(boardWidth() - r.left, snap(r.width + dx)));
    if (r.edge.includes('w')) { left = Math.max(0, Math.min(r.left + r.width - MIN_WIDTH, snap(r.left + dx))); width = r.left + r.width - left; }
    if (r.edge.includes('s')) height = Math.max(MIN_HEIGHT, Math.min(MAX_HEIGHT, snap(r.height + dy)));
    if (r.edge.includes('n')) { top = Math.max(0, Math.min(r.top + r.height - MIN_HEIGHT, snap(r.top + dy))); height = r.top + r.height - top; }
    r.next = { left, top, width, height };
    r.ghost.style.left = `${left - r.left}px`; r.ghost.style.top = `${top - r.top}px`;
    r.ghost.style.width = `${width}px`; r.ghost.style.height = `${height}px`;
    r.ghost.firstChild.textContent = `${width.toLocaleString('pt-BR')} × ${height.toLocaleString('pt-BR')} px`;
  }
  document.addEventListener('pointermove', (event) => { if (resizing) moveResize(event); });
  function endResize(apply) {
    const r = resizing; if (!r) return; resizing = null;
    r.ghost.remove(); r.node.classList.remove('is-resizing');
    if (!apply || !r.moved || !r.next) return;
    const { left, top, width, height } = r.next;
    const changed = left !== r.block.x_px || top !== r.block.y_px || width !== r.block.largura_px || height !== r.block.altura;
    if (!changed) return;
    r.block.x_px = left; r.block.y_px = top; r.block.largura_px = width; r.block.altura = height;
    r.block.largura = Math.max(3, Math.min(12, Math.round(width / 100)));
    renderBlocks(); saveDraft();
  }
  document.addEventListener('pointerup', () => endResize(true));
  document.addEventListener('pointercancel', () => endResize(false));
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && resizing) endResize(false); });

  // ---------------------------------------------------------------- eventos
  $('visualPickerToggle').addEventListener('click', () => {
    const popover = $('visualPickerPopover'); const open = popover.hidden;
    popover.hidden = !open; $('visualPickerToggle').setAttribute('aria-expanded', String(open));
    if (open) $('visualPickerGrid').querySelector('button')?.focus();
  });
  $('visualPickerGrid').addEventListener('click', (event) => {
    const option = event.target.closest('[data-add-visual]');
    if (option?.dataset.addVisual === 'filtro') addFilterBlock();
    else if (option?.dataset.addVisual === 'texto') addTextBlock();
    else if (option) addEmptyVisual(option.dataset.addVisual);
  });
  $('visualPickerPopover').addEventListener('click', (event) => {
    if (event.target.closest('[data-visual-picker-close]')) { closeVisualPicker(); $('visualPickerToggle').focus(); }
  });
  $('filterBase').addEventListener('change', (event) => fillFilterDimensions(event.target.value));
  $('filterDialog').addEventListener('click', (event) => {
    const action = event.target.closest('[data-filter-dialog-action]')?.dataset.filterDialogAction;
    if (!action) return;
    if (action === 'cancel') { $('filterDialog').close(); return; }
    const block = state.panel.blocos.find((item) => item.id === $('filterDialog').dataset.block);
    const base = $('filterBase').value; const dimension = $('filterDimension').value;
    if (!block || !dimension) return;
    block.base = base; block.campo = dimension; block.controle = $('filterControl').value;
    block.titulo = state.catalogs[base]?.dimensoes?.find((item) => item.id === dimension)?.rotulo || dimension;
    block.selecionados = [];
    state.panelFilters = state.panelFilters.filter((filter) => filter.origem !== block.id);
    syncFilterFocus(); $('filterDialog').close(); renderPanelFilters(); renderBlocks(); refreshAfterFilters(); saveDraft();
  });
  el.blocks.addEventListener('click', (event) => {
    const option = event.target.closest('[data-filter-choice]');
    if (!option) return;
    const block = state.panel.blocos.find((item) => item.id === option.closest('.block')?.dataset.id);
    if (!block || !isFilter(block)) return;
    const values = filterBlockSelection(block); const code = String(option.dataset.filterChoice);
    setFilterBlockSelection(block, values.includes(code) ? values.filter((value) => value !== code) : [...values, code]);
  });
  el.blocks.addEventListener('change', (event) => {
    const node = event.target.closest('.block');
    const block = state.panel.blocos.find((item) => item.id === node?.dataset.id);
    if (!block || !isFilter(block)) return;
    if (event.target.matches('[data-filter-select]')) {
      setFilterBlockSelection(block, event.target.value ? [event.target.value] : []); return;
    }
    if (event.target.matches('[data-filter-value]')) {
      const values = [...node.querySelectorAll('[data-filter-value]:checked')].map((input) => input.value);
      setFilterBlockSelection(block, values);
    }
  });
  el.blocks.addEventListener('input', (event) => {
    const search = event.target.closest('.filter-search'); if (!search) return;
    const query = search.value.trim().toLocaleLowerCase('pt-BR');
    search.closest('.filter-control-wrap')?.querySelectorAll('[data-filter-text]').forEach((option) => { option.hidden = query && !option.dataset.filterText.includes(query); });
  });
  el.askForm.addEventListener('submit', (event) => { event.preventDefault(); const text = el.askInput.value.trim(); if (text) interpret(text); });
  el.askInput.addEventListener('input', () => { if (el.askButton.getAttribute('aria-busy') !== 'true') el.askButton.disabled = !el.askInput.value.trim(); });
  el.manualButton.addEventListener('click', () => {
    $('composerOptions').open = false;
    const target = state.refining ? state.panel.blocos.find((block) => block.id === state.refining) : null;
    openEditor(target?.id || null, state.pending?.especificacao || target?.especificacao || null);
  });
  document.addEventListener('click', (event) => {
    if (!event.target.closest('#composerOptions')) $('composerOptions').open = false;
    if (!event.target.closest('#visualPicker')) closeVisualPicker();
    const richAction = event.target.closest('[data-rich-action]');
    if (richAction) { event.preventDefault(); applyRichAction(richAction); return; }
    // Clique numa categoria de gráfico/legenda/tabela: filtro cruzado.
    const category = event.target.closest('.block [data-code]');
    if (category && category.dataset.dim) {
      const node = category.closest('.block'); const block = state.panel.blocos.find((b) => b.id === node.dataset.id);
      if (block) {
        closeCategoryMenu(); closeMenu();
        toggleCategoryFilter(block, category.dataset.dim, category.dataset.code, category.dataset.label);
      }
      return;
    }
    if (target0(event)?.dataset.cat) { handleCategoryAction(target0(event)); return; }
    if (!event.target.closest('.cat-menu')) closeCategoryMenu();
    const target = event.target.closest('button');
    if (state.preview && (target?.dataset.panelAct || target?.dataset.pageAct || target?.dataset.home)) return;
    if (!event.target.closest('.block-menu') && !target?.dataset.act?.startsWith('menu')) closeMenu();
    if (!event.target.closest('.slicer') && !target?.dataset.pfAdd) closeSlicer();
    // O menu ⋯ da página abre no mesmo clique que chega aqui: não pode ser fechado por ele.
    if (!target?.dataset.panelAct && !target?.dataset.pageAct && !event.target.closest('[data-page-menu]')) closePanelMenu();
    if (!target) return;
    if (target.dataset.panelAct) {
      const act = target.dataset.panelAct; closePanelMenu();
      if (act === 'print') window.print();
      if (act === 'export') exportPanel();
      if (act === 'import') $('importFile').click();
      return;
    }
    if (target.dataset.pfMenuClose !== undefined) { closeSlicer(); el.panelFiltersMenu.open = false; el.panelFilterToggle.focus(); return; }
    if (target.dataset.pfAdd) { openSlicer(); return; }
    if (target.dataset.slicer) { if (target.dataset.slicer === 'apply') applySlicer(); else closeSlicer(); return; }
    if (target.dataset.suggest) { $('composerOptions').open = false; el.askInput.value = target.dataset.suggest; interpret(target.dataset.suggest); return; }
    if (target.dataset.switchBase) { changeBase(target.dataset.switchBase).then(() => interpret(el.askInput.value.trim())); return; }
    if (target.dataset.template) { useTemplate(target.dataset.template); return; }
    if (target.dataset.openPanel) { openPanel(target.dataset.openPanel); return; }
    if (target.dataset.delPanel) { if (confirm('Excluir este painel salvo? Esta ação não pode ser desfeita.')) api('studio_panel_delete', { id: target.dataset.delPanel }).then(showPanelsDialog).catch((e) => toast(e.message)); return; }
    if (target.dataset.pfRemove !== undefined) {
      const removed = state.panelFilters.splice(Number(target.dataset.pfRemove), 1)[0];
      const owner = state.panel.blocos.find((block) => block.id === removed?.origem);
      if (owner && isFilter(owner)) owner.selecionados = [];
      renderPanelFilters();
      syncFilterFocus();
      refreshAfterFilters(removed?.origem);
      if (removed?.fixo || owner && isFilter(owner)) saveDraft();
      return;
    }
    if (target.dataset.pfSourceClear) {
      const sourceId = target.dataset.pfSourceClear;
      state.panelFilters = state.panelFilters.filter((filter) => filter.fixo || filter.origem !== sourceId);
      const source = state.panel.blocos.find((block) => block.id === sourceId);
      if (source && isFilter(source)) source.selecionados = [];
      syncFilterFocus(); renderPanelFilters(); refreshAfterFilters(sourceId);
      saveDraft();
      return;
    }
    if (target.dataset.pfClear) { clearPanelFilters(); return; }
    const act = target.dataset.act; if (!act) return;
    if (state.preview) {
      const owner = target.closest('.block-menu')?.dataset.block || target.closest('.block')?.dataset.id;
      const block = state.panel.blocos.find((item) => item.id === owner);
      if (!block) return;
      if (act === 'menu') openMenu(target, block);
      else if (act === 'toggle-view') { block.vista = block.vista === 'tabela' ? 'grafico' : 'tabela'; renderBlocks(); }
      else if (act === 'csv') downloadCsv(block);
      return;
    }
    if (act === 'close-interp') { closeInterpretation(); return; }
    if (act === 'create') { acceptPending(); return; }
    if (act === 'adjust') { const spec = state.pending?.especificacao; const blockId = state.pending?.refining || null; closeInterpretation(); openEditor(blockId, spec); return; }
    if (act === 'manual') { const target = state.refining ? state.panel.blocos.find((b) => b.id === state.refining) : null; const spec = state.pending?.especificacao || target?.especificacao || null; closeInterpretation(); openEditor(target?.id || null, spec); return; }
    if (act === 'stop-refine') { setRefining(null); return; }
    const owner = target.closest('.block-menu')?.dataset.block || target.closest('.block')?.dataset.id;
    const block = state.panel.blocos.find((b) => b.id === owner); if (!block) return;
    const node = document.getElementById(`b-${block.id}`);
    if (act === 'menu') { if (menuEl?.dataset.block === block.id) closeMenu(); else openMenu(target, block); return; }
    const sizeValues = act === 'apply-size' ? {
      width: menuEl?.querySelector('[name="block-width"]')?.value,
      height: menuEl?.querySelector('[name="block-height"]')?.value
    } : null;
    closeMenu();
    if (act === 'appearance') { openAppearance(block); return; }
    if (act === 'remove') { state.panel.blocos = state.panel.blocos.filter((b) => b !== block); state.panelFilters = state.panelFilters.filter((f) => f.origem !== block.id); syncFilterFocus(); renderPanelFilters(); if (state.refining === block.id) setRefining(null); renderBlocks(); refreshAfterFilters(); saveDraft(); }
    else if (act === 'width') { block.largura = Number(target.dataset.width); renderBlocks(); saveDraft(); }
    else if (act === 'apply-size') {
      const width = snap(Number(sizeValues?.width));
      const height = snap(Number(sizeValues?.height));
      if (!validWidthPx(width) || width > boardWidth() || !validHeight(height)) { toast(`Use largura de 240 a ${boardWidth().toLocaleString('pt-BR')} px e altura de 120 a 1.000 px.`); return; }
      block.largura_px = width; block.altura = validHeight(height);
      block.x_px = Math.min(block.x_px, boardWidth() - width);
      block.largura = Math.max(3, Math.min(12, Math.round(width / 100)));
      renderBlocks(); saveDraft();
    }
    else if (act === 'move-page') { const page = state.panel.paginas.find((p) => p.id === target.dataset.page); block.pagina = target.dataset.page; renderBlocks(); saveDraft(); toast(`Bloco movido para “${page?.nome || 'outra página'}”.`); }
    else if (act === 'toggle-view') { block.vista = block.vista === 'tabela' ? 'grafico' : 'tabela'; renderBlocks(); saveDraft(); }
    else if (act === 'edit') openEditor(block.id);
    else if (act === 'filter-config') openFilterConfig(block);
    else if (act === 'define-visual') { closeInterpretation(); setRefining(block.id); window.scrollTo({ top: el.askForm.getBoundingClientRect().top + window.scrollY - 90, behavior: 'smooth' }); }
    else if (act === 'refine') { setRefining(block.id); window.scrollTo({ top: el.askForm.getBoundingClientRect().top + window.scrollY - 90, behavior: 'smooth' }); }
    else if (act === 'spec') showSpec(block);
    else if (act === 'csv') downloadCsv(block);
    else if (act === 'duplicate') { const copy = isText(block) || isFilter(block) ? { ...stripBlock(block), id: uid() } : { ...stripBlock(block), id: uid(), especificacao: JSON.parse(JSON.stringify(block.especificacao)), resultado: block.resultado }; state.panel.blocos.splice(state.panel.blocos.indexOf(block) + 1, 0, copy); if (isFilter(copy) && copy.selecionados.length) state.panelFilters.push(...filterBlockEntries([copy])); renderPanelFilters(); renderBlocks(); saveDraft(); }
    else if (act === 'text-edit') { block.editando = true; drawBlock(node, block); }
    else if (act === 'text-cancel') { block.editando = false; drawBlock(node, block); }
    else if (act === 'text-save') {
      const editor = node.querySelector('.text-rich-editor'); const plain = (editor.innerText || '').replace(/\u00a0/g, ' ').slice(0, 4000);
      if ((editor.innerText || '').length > 4000) toast('O texto foi limitado a 4.000 caracteres.');
      block.titulo = node.querySelector('.text-title').value.trim(); block.texto = plain; block.texto_html = sanitizeRichHtml(editor.innerHTML);
      block.editando = false; drawBlock(node, block); saveDraft();
    }
    else if (act === 'retry' && node) enqueue(block);
    else if (act === 'drill-up') drillUp(block);
  });
  function clearPanelFilters() {
    if (!state.panelFilters.some((f) => !f.fixo)) return;
    for (const block of state.panel.blocos.filter(isFilter)) block.selecionados = [];
    state.panelFilters = state.panelFilters.filter((f) => f.fixo); syncFilterFocus(null); renderPanelFilters(); refreshAfterFilters(); saveDraft();
  }
  el.editorForm.addEventListener('submit', (event) => { if (event.submitter?.value === 'apply') { event.preventDefault(); applyEditor(); } });
  el.editorForm.addEventListener('input', (event) => {
    if (!event.target.classList.contains('opt-search')) return;
    const query = event.target.value.trim().toLowerCase();
    el.editorForm.querySelectorAll(`.opts[data-name="${event.target.dataset.for}"] .opt`).forEach((opt) => { opt.hidden = query && !opt.dataset.text.includes(query); });
  });
  el.editorForm.addEventListener('change', (event) => {
    const list = event.target.closest('.opts[data-name]');
    if (!list) return;
    const count = list.querySelectorAll('input:checked').length;
    const badge = el.editorBody.querySelector(`[data-filter-count="${CSS.escape(list.dataset.name)}"]`);
    if (badge) badge.textContent = count ? `${count} selecionado${count === 1 ? '' : 's'}` : `${list.querySelectorAll('.opt').length} opções`;
  });
  $('openTemplates').addEventListener('click', showTemplatesDialog);
  $('openPanels').addEventListener('click', goHome);
  el.home.addEventListener('click', (event) => {
    const target = event.target.closest('[data-home],[data-home-open],[data-home-template],[data-home-dup],[data-home-del],[data-home-rename],[data-draft-rename],[data-draft-dup],[data-draft-del],[data-panel-mode],[data-home-page],[data-tpl-area],[data-tpl-page]');
    if (target) homeAction(target);
  });
  el.homeSearch.addEventListener('input', () => { homePanelPage = 1; drawHomePanels(); });
  el.homePanelTabs.addEventListener('keydown', (event) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const tabs = [...el.homePanelTabs.querySelectorAll('[role="tab"]')];
    const current = tabs.indexOf(document.activeElement);
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (current + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    tabs[next].focus(); tabs[next].click();
  });
  el.renameInput.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter') return;
    event.preventDefault(); el.renameForm.querySelector('[value="save"]').click();
  });
  el.renameDialog.addEventListener('close', () => { renameTarget = null; });
  el.renameForm.addEventListener('submit', async (event) => {
    const action = event.submitter?.value;
    if (action === 'cancel') { event.preventDefault(); el.renameDialog.close(); return; }
    event.preventDefault();
    if (action !== 'save' || !renameTarget) return;
    const nome = el.renameInput.value.trim();
    if (!nome) { el.renameError.textContent = 'Digite um nome para o painel.'; el.renameInput.focus(); return; }
    const saveButton = el.renameForm.querySelector('[value="save"]');
    saveButton.disabled = true; el.renameError.textContent = '';
    try {
      if (renameTarget.type === 'draft') {
        state.panel.nome = nome; el.panelName.value = nome; saveDraft();
        el.renameDialog.close(); drawHomePanels(); toast('Rascunho renomeado.');
      } else {
        const { painel } = await api('studio_panel_get', { id: renameTarget.id });
        await api('studio_panel_save', { painel: { ...painel, nome } });
        if (state.panel.id === renameTarget.id && state.panel.blocos.length) {
          state.panel.nome = nome; el.panelName.value = nome; saveDraft();
        }
        el.renameDialog.close(); toast('Painel renomeado.'); await renderHome();
      }
    } catch (error) { el.renameError.textContent = error.message; }
    finally { saveButton.disabled = false; }
  });
  el.basePicker.addEventListener('click', openBaseDialog);
  $('sidebarChooseBase').addEventListener('click', openBaseDialog);
  el.baseSearch.addEventListener('input', renderBaseList);
  el.baseSearch.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); el.baseList.querySelector('[data-pick-base]')?.click(); } });
  el.baseList.addEventListener('click', (event) => { const card = event.target.closest('[data-pick-base]'); if (card) pickBase(card.dataset.pickBase); });
  window.addEventListener('hashchange', route);
  const composerOptions = $('composerOptions');
  composerOptions.addEventListener('click', (event) => {
    if (event.target.closest('button')) composerOptions.open = false;
  });
  document.addEventListener('click', (event) => {
    if (!composerOptions.contains(event.target)) composerOptions.open = false;
  });
  document.addEventListener('click', (event) => {
    if (!event.composedPath().includes(el.panelFiltersMenu)) { closeSlicer(); el.panelFiltersMenu.open = false; }
  });
  composerOptions.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      event.preventDefault(); event.stopPropagation();
      composerOptions.open = false;
      composerOptions.querySelector('summary').focus();
    }
  });
  const sidebarToggle = $('sidebarToggle');
  const sidebarContent = $('sidebarContent');
  function setSidebarCollapsed(collapsed) {
    $('editorLayout').classList.toggle('sidebar-collapsed', collapsed);
    document.body.classList.toggle('studio-sidebar-collapsed', collapsed);
    sidebarContent.hidden = collapsed;
    sidebarToggle.setAttribute('aria-expanded', String(!collapsed));
    sidebarToggle.title = collapsed ? 'Abrir dados e filtros' : 'Recolher dados e filtros';
    sidebarToggle.setAttribute('aria-label', sidebarToggle.title);
    try { localStorage.setItem('tabulastudio-sidebar-collapsed', String(collapsed)); } catch (_) {}
    window.dispatchEvent(new Event('resize'));
  }
  let sidebarCollapsed = false;
  try { sidebarCollapsed = localStorage.getItem('tabulastudio-sidebar-collapsed') === 'true'; } catch (_) {}
  setSidebarCollapsed(sidebarCollapsed);
  sidebarToggle.addEventListener('click', () => {
    setSidebarCollapsed(sidebarToggle.getAttribute('aria-expanded') === 'true');
  });
  document.querySelector('.editor-navigation').addEventListener('click', (event) => {
    if (event.target.closest('button, a')) event.currentTarget.removeAttribute('open');
  });
  $('composerClose').addEventListener('click', () => { if (state.refining) setRefining(null); closeInterpretation(); setSetup(false); });
  el.askInput.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !el.askInput.value && !state.pending && !state.refining) { event.stopPropagation(); setSetup(false); $('composerOptions').querySelector('summary').focus(); }
  });
  el.pageTabs.addEventListener('click', (event) => {
    const add = event.target.closest('[data-page-add]'); if (add) { if (!state.preview) addPage(); return; }
    const more = event.target.closest('[data-page-menu]'); if (more) { if (!state.preview) { if (panelMenuEl) closePanelMenu(); else openPageMenu(more, more.dataset.pageMenu); } return; }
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
  el.pageTabs.addEventListener('dblclick', (event) => { if (state.preview) return; const tab = event.target.closest('[data-page]'); if (tab && tab.dataset.page === state.page) renamePage(tab.dataset.page); });
  document.addEventListener('click', (event) => {
    const item = event.target.closest('[data-page-act]'); if (!item || state.preview) return;
    const id = item.dataset.id; const act = item.dataset.pageAct; closePanelMenu();
    if (act === 'rename') renamePage(id); else if (act === 'duplicate') duplicatePage(id); else if (act === 'left') movePage(id, -1); else if (act === 'right') movePage(id, 1); else if (act === 'delete') deletePage(id);
  });
  $('savePanel').addEventListener('click', savePanel);
  $('previewPanel').addEventListener('click', openPreview);
  $('previewCsv').addEventListener('click', downloadPageCsv);
  const previewFullscreenButton = $('previewFullscreen');
  function updateFullscreenButton() {
    const active = document.fullscreenElement === $('studioEditor');
    previewFullscreenButton.setAttribute('aria-pressed', String(active));
    previewFullscreenButton.title = active ? 'Sair da tela cheia' : 'Abrir a visualização em tela cheia';
    previewFullscreenButton.querySelector('span').textContent = active ? 'Sair da tela cheia' : 'Tela cheia';
  }
  previewFullscreenButton.addEventListener('click', async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await $('studioEditor').requestFullscreen();
    } catch (_) { toast('A tela cheia não está disponível neste navegador.'); }
  });
  document.addEventListener('fullscreenchange', updateFullscreenButton);
  $('newPanel').addEventListener('click', newPanel);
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
    if (state.preview && event.key !== 'Escape') return;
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
    if (!$('visualPickerPopover').hidden) { closeVisualPicker(); $('visualPickerToggle').focus(); return; }
    if (el.panelFiltersMenu.open) { closeSlicer(); el.panelFiltersMenu.open = false; el.panelFilterToggle.focus(); return; }
    if ($('composerOptions').open) { $('composerOptions').open = false; $('composerOptions').querySelector('summary').focus(); return; }
    closeSlicer(); closePanelMenu(); closeCategoryMenu();
    if (!el.monthPop.hidden) el.monthPop.hidden = true;
    if (!el.comparePop.hidden) el.comparePop.hidden = true;
    if (menuEl) closeMenu();
    else if (!document.querySelector('dialog[open]')) clearPanelFilters();
  });
  window.addEventListener('resize', () => { closeMenu(); closeSlicer(); closePanelMenu(); el.panelFiltersMenu.open = false; });
  const tip = document.createElement('div'); tip.className = 'chart-tip'; tip.hidden = true; document.body.append(tip);
  el.blocks.addEventListener('mouseover', (event) => {
    const target = event.target.closest('.block-body [data-tip], .block-body svg :is(rect,circle,path,text)');
    if (!target) return;
    const title = target.querySelector(':scope > title');
    if (title) { target.dataset.tip = title.textContent; title.remove(); }
    if (!target.dataset.tip) return;
    const [head, ...rest] = target.dataset.tip.split(' · ');
    tip.innerHTML = `<b>${escapeHtml(head)}</b>${rest.length ? `<span>${escapeHtml(rest.join(' · '))}</span>` : ''}${target.dataset.code !== undefined && target.dataset.dim ? '<small>clique para filtrar os demais gráficos</small>' : ''}`;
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
    let previewRecord = null;
    if (PREVIEW_PARAM && /^[a-f0-9]{24}$/.test(PREVIEW_PARAM)) {
      try { previewRecord = JSON.parse(localStorage.getItem(PREVIEW_KEY + PREVIEW_PARAM) || 'null'); } catch (_) {}
    }
    if (previewRecord?.painel && Array.isArray(previewRecord.painel.blocos)) {
      const painel = previewRecord.painel;
      state.preview = true;
      state.panel = { id: null, nome: painel.nome || 'Visualização do painel', recorte: painel.recorte || state.panel.recorte, prancheta: normalizedBoard(painel.prancheta), paginas: painel.paginas, blocos: painel.blocos.map((b) => {
        if (isText(b)) return { ...b };
        if (isFilter(b)) return { ...b, selecionados: Array.isArray(b.selecionados) ? b.selecionados.map(String).slice(0, MAX_PANEL_FILTER_VALUES) : [], controle: ['buttons','checkbox','select','radio'].includes(b.controle) ? b.controle : 'checkbox', largura: validSpan(b.largura) ? b.largura : 4 };
        return { ...b, especificacao: { base: 'pni-residentes', transformacao: '', ...b.especificacao }, resultado: null, erro: null };
      }) };
      await Promise.all([...new Set(state.panel.blocos.filter(isFilter).map((b) => b.base).filter(Boolean))].map(ensureCatalog));
      state.panelFilters = [
        ...(painel.filtros || []).map((f) => ({ ...f, fixo: true, origem: 'painel', base: f.base || state.base })),
        ...(previewRecord.filtrosAtivos || []).map((f) => ({ ...f, fixo: false })),
        ...filterBlockEntries()
      ];
      el.panelName.value = state.panel.nome;
      $('previewTitle').textContent = state.panel.nome;
      document.title = `${state.panel.nome} · TabulaStudio`;
      syncFilterFocus(); renderPanelFilters();
      state.deferred = true;
    } else if (PREVIEW_PARAM) {
      state.preview = true;
      state.panel = { id: null, nome: 'Visualização indisponível', recorte: state.panel.recorte, prancheta: normalizedBoard(), paginas: [{ id: 'p1', nome: 'Página 1' }], blocos: [] };
      $('previewTitle').textContent = 'Visualização indisponível';
      document.title = 'Visualização · TabulaStudio';
      syncFilterFocus(null); renderPanelFilters();
      toast('Não foi possível carregar a visualização deste painel.');
    } else {
      let draft = null;
      try { draft = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null'); } catch (_) {}
      if (draft?.blocos?.length) {
        state.panel = { id: draft.id || null, nome: draft.nome || 'Novo painel', recorte: draft.recorte || state.panel.recorte, prancheta: normalizedBoard(draft.prancheta), paginas: draft.paginas, blocos: draft.blocos.map((b) => {
          if (isText(b) || isFilter(b)) return { ...b };
          return { ...b, especificacao: { base: 'pni-residentes', transformacao: '', ...b.especificacao }, resultado: null, erro: null };
        }) };
        await Promise.all([...new Set(state.panel.blocos.filter(isFilter).map((b) => b.base).filter(Boolean))].map(ensureCatalog));
        state.panelFilters = [
          ...(draft.filtros || []).map((f) => ({ ...f, fixo: true, origem: 'painel', base: f.base || state.base })),
          ...filterBlockEntries()
        ];
        syncFilterFocus(null); renderPanelFilters(); el.panelName.value = state.panel.nome;
        for (const block of state.panel.blocos) {
          if (isText(block) || isFilter(block) || block.proprio) continue;
          keepOwnCompare(block, state.panel.recorte);
        }
        state.deferred = true;
      }
    }
    history.last = snapshot(); updateUndoButtons();
    route();
  })();
})();
