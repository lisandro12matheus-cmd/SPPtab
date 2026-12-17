<?php declare(strict_types=1); require_once __DIR__ . '/security.php'; tabwin2_page_security(); ?><!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#f4f7f8"><meta name="csrf-token" content="<?= htmlspecialchars(tabwin2_csrf_token(), ENT_QUOTES, 'UTF-8') ?>"><title>Tabulação · TabulaSUS</title><link rel="stylesheet" href="assets/app.css?v=26"><link rel="stylesheet" href="assets/brand.css?v=1"><link rel="stylesheet" href="assets/tabular-refine.css?v=18"><link rel="stylesheet" href="assets/presets.css?v=1"><link rel="stylesheet" href="assets/compact-headings.css?v=1"><link rel="stylesheet" href="assets/sigtap-filter-widget.css?v=1"><link rel="stylesheet" href="assets/rating.css?v=1"><script src="assets/sidebar.js?v=5" defer></script><script src="assets/rating.js?v=1" defer></script></head>
<body><div class="app-shell"><aside class="sidebar" id="spptabSidebar"><button class="sidebar-toggle" type="button" aria-controls="spptabSidebar" aria-expanded="true" aria-label="Recolher menu" title="Recolher menu"><span class="sidebar-toggle-icon" aria-hidden="true">‹</span></button><a class="brand" href="./"><span class="brand-mark" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></span><span><strong>TabulaSUS</strong><small>saúde em dados</small></span></a><div class="nav-label"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/><path d="M8 4.5v3M15 10.5v3M11 16.5v3"/></svg><span>ESPAÇO DE TRABALHO</span></div><nav aria-label="Navegação principal">
        <a class="nav-item" data-nav="home" href="index.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><path d="m3 10 9-7 9 7"/><path d="M5 9.5v10h14v-10M9 19.5v-6h6v6"/></svg></span>Início · mapa</a>
        <a class="nav-item" data-nav="ready" href="tabulacoes-prontas.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><path d="M6 3.5h9l4 4v13H6a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2Z"/><path d="M14.5 3.5v4h4M8 12h8M8 16h8"/></svg></span>Tabulações prontas</a>
        <a class="nav-item" data-nav="files" href="index.php?etapa=arquivos"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/></svg></span>Buscar arquivos</a>
        <a class="nav-item" data-nav="bases" href="bases.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><ellipse cx="12" cy="5" rx="7" ry="2.7"/><path d="M5 5v14c0 1.7 3.1 3 7 3s7-1.3 7-3V5M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/></svg></span>Minhas bases</a>
        <a class="nav-item active" data-nav="tabular" href="tabular.php" aria-current="page"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M3.5 10h17M3.5 15h17M9 4.5v15M15 4.5v15"/></svg></span>Tabular dados</a>
        <a class="nav-item" data-nav="sigtap" href="sigtap.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 0 4 22V5.5Z"/><path d="M4 5.5V22M8 7h8M8 11h8"/></svg></span>Explorar SIGTAP</a>
        <a class="nav-item" data-nav="saved" href="minhas-tabulacoes.php" id="savedTabulationsNav" hidden><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><path d="M7 3.5h10A1.5 1.5 0 0 1 18.5 5v16l-6.5-4-6.5 4V5A1.5 1.5 0 0 1 7 3.5Z"/></svg></span>Minhas Tabulações</a>
        <?php if (is_file(__DIR__ . '/studio.php')): ?><a class="nav-item studio-launch" data-nav="studio" href="studio.php" target="_blank" rel="noopener" title="Abrir o TabulaStudio em uma nova aba"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></svg></span><span class="studio-launch-copy"><strong>TabulaStudio</strong><small>Painéis e análises</small></span><span class="studio-launch-arrow" aria-hidden="true">↗</span></a><?php endif; ?>
      </nav><div class="sidebar-foot"><span class="source-dot"></span><div><strong>Estrutura da base</strong><small>DATASUS · DBC</small></div><span class="sidebar-version">v<?= htmlspecialchars(tabwin2_app_version(), ENT_QUOTES, 'UTF-8') ?></span></div></aside>
<main class="main-content tabular-main"><header class="topbar"><div class="breadcrumb">Dados públicos <span>/</span> <strong>Tabulação</strong></div><div class="top-tag"><span></span><b id="tabLocationName">Localidade</b></div></header><section class="intro"><div class="eyebrow"><span class="eyebrow-line"></span> LEITURA E TABULAÇÃO</div><h1>Uma etapa de cada vez.</h1><p>Selecione uma base local e monte sua tabulação. As definições oficiais são usadas quando disponíveis; nas demais bases, os campos são lidos diretamente da estrutura do arquivo.</p></section>
<div class="wizard-steps" role="list"><button class="wizard-step active" data-stage="1" type="button"><span>01</span><strong>Selecionar base</strong></button><i></i><button class="wizard-step" data-stage="3" type="button"><span>02</span><strong>Montar tabulação</strong></button></div>
<section class="workspace stage-panel" id="stage1"><div class="step-heading"><span class="step-number">01</span><div><h2>Escolha o arquivo DBC</h2><p>O TabulaSUS lê a base local e prepara os dados automaticamente na primeira utilização.</p></div></div><div class="tab-form"><label class="field"><span>ARQUIVO IMPORTADO</span><select id="sourceFile"><option value="">Carregando biblioteca…</option></select></label><div class="definition-status" id="sourceDetails">A biblioteca está sendo carregada.</div><button class="button button-primary" id="toConvert" disabled>Abrir opções de tabulação <span aria-hidden="true">→</span></button><div class="notice" id="notice1" hidden role="status"></div></div></section>
<section class="workspace stage-panel" id="stage2" hidden><div class="step-heading"><span class="step-number">02</span><div><h2>Converter DBC para DBF</h2><p>O DBF é a versão descompactada que a tabulação consegue ler.</p></div></div><div class="tab-form"><div class="definition-status" id="convertDetails">Selecione um arquivo na etapa anterior.</div><div class="convert-state" id="convertState" hidden><div class="progress-meta"><strong id="progressLabel">Preparando conversão</strong><span id="progressPercent">0%</span></div><div class="progress-track" role="progressbar" aria-label="Progresso da conversão" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><span id="progressFill"></span></div><small id="progressCopy">Aguarde enquanto o arquivo é convertido.</small></div><button class="button button-primary" id="startConvert" disabled>Converter arquivo <span aria-hidden="true">→</span></button><button class="button button-primary" id="toTabulate" hidden>Continuar para tabulação <span aria-hidden="true">→</span></button><div class="notice" id="notice2" hidden role="status"></div></div></section>
<section class="workspace stage-panel" id="stage3" hidden>
  <div class="step-heading"><span class="step-number">02</span><div><h2>Monte sua tabulação</h2><p>Escolha o que aparece nas linhas, nas colunas e qual medida será calculada.</p></div></div>
  <div class="tab-form">
    <div class="definition-status" id="definitionStatus">Preparando leitura do DBC e definição oficial…</div>
    <div class="schema-loading" id="schemaLoading" hidden role="status" aria-live="polite" aria-busy="true">
      <span class="brand-mark schema-loading__mark" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></span>
      <div class="schema-loading__copy"><span class="schema-loading__eyebrow">PREPARANDO TABULAÇÃO</span><strong id="schemaLoadingTitle">Alinhando os campos à definição oficial</strong><p id="schemaLoadingText">Na primeira vez, pode levar um pouco mais de tempo enquanto os recursos oficiais são baixados e preparados. Depois, a definição fica salva no cache deste navegador.</p><span class="schema-loading__track" aria-hidden="true"><span></span></span></div>
    </div>
    <div class="reader-progress" id="readerProgress" hidden role="status" aria-live="polite">
      <span class="brand-mark reader-progress__mark" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></span>
      <div class="reader-progress__content"><div class="reader-progress__meta"><strong id="readerProgressTitle">Preparando a leitura do DBC</strong><span id="readerProgressPercent">0%</span></div><div class="reader-progress__track" role="progressbar" aria-label="Progresso da leitura da base" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><span id="readerProgressFill"></span></div><small id="readerProgressText">Na primeira leitura, os dados são preparados no computador. Esse processo pode levar alguns minutos; depois, o arquivo fica pronto para as próximas tabulações.</small></div>
    </div>
    <div class="tabulation-layout" id="tabControls" hidden>
      <section class="choice-panel">
        <div class="choice-heading"><h3>Linhas</h3><p>O que será listado uma linha por vez.</p></div>
        <label class="field"><span>BUSCAR LINHA</span><input id="rowSearch" type="search" placeholder="Digite para localizar" autocomplete="off"></label>
        <select id="rowField" class="choice-list" size="7" aria-label="Escolha o que mostrar nas linhas"></select>
        <small class="list-status" id="rowListStatus" role="status"></small>
      </section>
      <section class="choice-panel">
        <div class="choice-heading"><h3>Colunas <span>opcional</span></h3><p>Divida o resultado por outra informação.</p></div>
        <label class="field"><span>BUSCAR COLUNA</span><input id="columnSearch" type="search" placeholder="Digite para localizar" autocomplete="off"></label>
        <select id="columnField" class="choice-list" size="7" aria-label="Escolha como dividir as colunas"></select>
        <small class="list-status" id="columnListStatus" role="status"></small>
        <div class="column-filter" id="columnValueFilter" hidden>
          <label class="field"><span>VER APENAS UMA CATEGORIA</span><select id="columnValue" disabled><option value="">Todas as categorias</option></select></label>
          <small id="columnValuesStatus" role="status">Escolha uma coluna para carregar as categorias.</small>
        </div>
      </section>
      <section class="choice-panel increment-panel" id="incrementSection" hidden>
        <div class="choice-heading"><h3>O que calcular? <span>(incremento)</span></h3><p>Frequência usa a quantidade padrão. “Número de registros” conta linhas.</p></div>
        <div class="increment-meta"><span>Marque uma ou mais medidas</span><strong id="incrementCount">1 selecionado</strong></div>
        <div class="increment-options" id="incrementOptions" role="group" aria-label="Medidas para calcular"></div>
        <small class="list-status">Para marcar mais de uma medida, deixe Colunas como “Não ativa”.</small>
      </section>
    </div>
    <section class="selection-builder" id="filterOptions" hidden>
      <div class="section-label"><div><h3>Seleções por categoria</h3><p>Escolha uma informação e marque as categorias que deseja manter ou excluir.</p></div></div>
      <div class="selection-layout">
        <div class="selection-available">
          <label class="field"><span>INFORMAÇÃO PARA FILTRAR</span><select id="filterField" disabled><option value="">Escolha uma informação…</option></select></label>
          <div class="category-search-row">
            <label class="field"><span>LOCALIZAR CATEGORIA</span><input id="filterSearch" type="search" placeholder="Digite um nome ou código" disabled></label>
          <button class="button button-secondary" id="locateCategory" type="button" disabled>Localizar categoria</button>
          </div>
          <div class="field"><span>CATEGORIAS DISPONÍVEIS</span><div id="filterValue" class="category-list" role="group" aria-label="Selecione uma ou mais categorias" aria-disabled="true"></div></div>
          <small class="selection-hint">Marque uma ou mais categorias e clique em Incluir ou Excluir.</small>
          <small class="list-status" id="filterStatus" role="status">Escolha uma informação para ver as categorias disponíveis.</small>
        </div>
        <div class="selection-actions" aria-label="Ações para as categorias selecionadas">
          <button class="button button-secondary" id="includeSelection" type="button" disabled>Incluir <span aria-hidden="true">→</span></button>
          <button class="button button-secondary exclude-action" id="excludeSelection" type="button" disabled>Excluir <span aria-hidden="true">→</span></button>
        </div>
        <div class="selection-active">
          <div class="active-title"><div><h3>Seleções ativas</h3><p>Categorias selecionadas e regras aplicadas.</p></div><span id="filterCount">Nenhuma</span></div>
          <small class="active-list-label">CATEGORIAS SELECIONADAS</small>
          <div class="active-filters" id="activeFilters" aria-live="polite"></div>
        </div>
      </div>
    </section>
    <section class="sigtap-widget" id="tabularSigtap" hidden></section>
    <details class="option-disclosure" id="fileOptions" hidden>
      <summary><strong>Juntar competências</strong><span id="fileCount">1 base selecionada</span></summary>
      <div class="disclosure-body">
        <p class="disclosure-help">Some mais de uma competência no mesmo resultado. Os arquivos precisam ser do mesmo tipo e ter a mesma estrutura; o sistema confere isso antes de processar.</p>
        <div class="file-add-row">
          <label class="field"><span>ESCOLHA OUTRA COMPETÊNCIA</span><select id="extraFile" disabled><option value="">Nenhuma base disponível</option></select></label>
          <button class="button button-secondary" id="addFile" type="button" disabled>Juntar ao resultado</button>
        </div>
        <div class="selected-files" id="selectedFiles" aria-live="polite"></div>
        <small class="disclosure-help" id="fileStatus" role="status">A primeira base é a que você escolheu na etapa inicial.</small>
      </div>
    </details>
    <section class="advanced-options" id="advancedOptions" hidden>
      <div class="tabwin-options" id="tabwinOptions">
      <div class="section-label"><div><h3>Opções do resultado</h3><p>Escolha como lidar com categorias sem valores ou sem descrição.</p></div></div>
      <div class="option-checks">
        <label><input id="suppressRows" type="checkbox" checked><span>Suprimir linhas zeradas<small>Oculta categorias cujo total é zero.</small></span></label>
        <label><input id="suppressColumns" type="checkbox" checked><span>Suprimir colunas zeradas<small>Oculta categorias de coluna cujo total é zero.</small></span></label>
        <label class="option-help"><input id="testCrc" type="checkbox"><span>Testar integridade do arquivo (CRC)<small>Compara o DBC original com o DBF convertido. Pode levar mais tempo.</small></span></label>
        <label class="option-help"><input id="saveRecords" type="checkbox"><span>Salvar registros selecionados<small>Gera um DBF para baixar com os registros que passaram pelos filtros.</small></span></label>
      </div>
      <fieldset class="unclassified-options"><legend>Categorias sem descrição na definição</legend>
        <label><input type="radio" name="unclassified" value="ignore" checked><span>Ignorar</span></label>
        <label><input type="radio" name="unclassified" value="include"><span>Incluir em uma linha agrupada</span></label>
        <label><input type="radio" name="unclassified" value="discriminate"><span>Discriminar pelos códigos</span></label>
      </fieldset>
      </div>
    </section>
    <label class="municipality-check" id="municipalityWrap" hidden><input id="municipalityFilter" type="checkbox" checked><span><strong id="municipalityTitle">Filtrar município escolhido</strong><small id="municipalityDescription">Município selecionado na tela inicial</small></span></label>
    <div class="tabulation-actions"><button class="button button-secondary" id="savePresetButton" type="button" disabled><span aria-hidden="true">＋</span> Salvar combinação</button><button class="button button-primary run-button" id="runButton" disabled>Gerar tabulação <span aria-hidden="true">↗</span></button></div>
    <small class="run-help">O resultado será aberto em uma nova aba.</small>
    <div class="notice" id="notice3" hidden role="status"></div>
    <dialog class="preset-dialog" id="presetDialog" aria-labelledby="presetDialogTitle"><div class="preset-dialog-card"><button class="preset-dialog-close" id="closePresetDialog" type="button" aria-label="Fechar">×</button><span class="preset-dialog-mark" aria-hidden="true"><span class="tile-motif"><i></i><i></i><i></i><i></i><i></i></span></span><p class="preset-dialog-eyebrow">MODELO REUTILIZÁVEL</p><h3 id="presetDialogTitle">Salvar combinação</h3><p class="preset-dialog-copy">Dê um nome fácil de reconhecer. A competência e a localidade escolhida ficam de fora, então você pode usar o modelo em outros meses compatíveis.</p><form id="presetForm"><label class="field"><span>NOME DA COMBINAÇÃO</span><input id="presetName" type="text" maxlength="80" placeholder="Ex.: Produção por município e procedimento" required autocomplete="off"></label><div class="preset-dialog-context" id="presetDialogContext"></div><div class="preset-dialog-actions"><button class="button button-secondary" id="cancelPreset" type="button">Cancelar</button><button class="button button-primary" id="confirmPreset" type="submit">Salvar combinação</button></div><div class="notice" id="presetNotice" hidden role="status"></div></form></div></dialog>
  </div>
</section>
<section class="workspace tab-result" id="resultPanel" hidden>
  <div class="results-head"><div><div class="results-title"><h3>Resultado da tabulação</h3><span class="count-badge" id="resultCount">0</span></div><p id="resultSummary"></p></div><button class="text-button" id="exportCsv" type="button">Exportar CSV</button></div>
  <div class="file-table-wrap"><table class="file-table result-table"><thead id="resultHead"></thead><tbody id="resultBody"></tbody><tfoot id="resultFoot"></tfoot></table></div>
</section><footer class="page-footer"><span>TabulaSUS <span class="footer-separator">·</span> tabulação em 2 etapas</span><span>Dados públicos do Ministério da Saúde / DATASUS</span></footer></main></div><script src="assets/tabulations-nav.js?v=1" defer></script><script src="assets/sigtap-filter-widget.js?v=2" defer></script><script src="assets/tabular.js?v=41" defer></script></body></html>
