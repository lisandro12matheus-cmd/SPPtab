<?php declare(strict_types=1); require_once __DIR__ . '/security.php'; tabwin2_page_security(); ?><!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#1b3654"><meta name="csrf-token" content="<?= htmlspecialchars(tabwin2_csrf_token(), ENT_QUOTES, 'UTF-8') ?>">
  <title>TabulaStudio · TabulaSUS</title>
  <link rel="stylesheet" href="assets/app.css?v=26"><link rel="stylesheet" href="assets/brand.css?v=1"><link rel="stylesheet" href="assets/compact-headings.css?v=1"><link rel="stylesheet" href="assets/studio.css?v=102">
  <script src="assets/studio.js?v=89" defer></script>
</head>
<body>
  <div class="app-shell studio-shell">
    <main class="main-content studio-main" id="studioMain">
      <header class="topbar studio-topbar">
        <div class="studio-lockup">
          <img class="studio-logo studio-logo-default" src="assets/tabulastudio-logo.png" alt="TabulaStudio">
          <img class="studio-logo studio-logo-dark" src="assets/tabulastudio-logo-dark.png?v=1" alt="" aria-hidden="true">
        </div>
        <a class="studio-return" href="index.php"><span aria-hidden="true">←</span> Voltar ao TabulaSUS</a>
      </header>

      <section class="studio-home" id="studioHome" aria-labelledby="savedPanelsTitle" hidden>
        <div class="home-toolbar">
          <h2 id="savedPanelsTitle">Meus painéis</h2>
        </div>
        <div class="home-library-toolbar">
          <div class="home-library-controls">
            <nav class="home-panel-tabs" id="homePanelTabs" role="tablist" aria-label="Separar painéis salvos e rascunhos">
              <button type="button" role="tab" id="savedPanelsTab" aria-selected="true" aria-controls="homePanels" tabindex="0" data-panel-mode="saved">Salvos <span class="home-tab-count" id="savedCount">0</span></button>
              <button type="button" role="tab" id="draftPanelsTab" aria-selected="false" aria-controls="homePanels" tabindex="-1" data-panel-mode="drafts">Rascunhos <span class="home-tab-count" id="draftCount">0</span></button>
            </nav>
            <button type="button" class="s-btn primary home-new" data-home="new">+ Novo painel</button>
          </div>
          <label class="home-search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg><input type="search" id="homeSearch" placeholder="Buscar painel" aria-label="Buscar painéis salvos"></label>
        </div>
        <div class="home-grid" id="homePanels" role="tabpanel" aria-labelledby="savedPanelsTab" tabindex="0"><p class="muted">Carregando…</p></div>
        <nav class="home-panel-pagination" id="homePanelPagination" aria-label="Páginas de painéis" hidden></nav>
        <div class="home-toolbar templates-head">
          <h2>Começar de um modelo pronto</h2>
          <div class="home-chips" id="homeTplFilter" role="tablist" aria-label="Filtrar modelos por área"></div>
        </div>
        <div class="template-cards home-templates" id="homeTemplates"></div>
        <nav class="home-template-pagination" id="homeTplPagination" aria-label="Páginas de modelos" hidden></nav>
      </section>

      <div class="studio-editor" id="studioEditor" hidden>
      <div class="studio-preview-bar" id="previewBar" hidden>
        <div class="preview-brand"><span class="preview-mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span><div><strong>TabulaStudio</strong><small id="previewTitle">Visualização do painel</small></div></div>
        <div class="preview-active-filters" id="previewFilters" aria-live="polite"></div>
        <div class="preview-actions" role="toolbar" aria-label="Ações da visualização">
          <button class="s-btn ghost preview-action" id="previewCsv" type="button" title="Exportar os dados dos gráficos desta página para CSV"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.8v9.1m0 0 3.3-3.3M10 11.9 6.7 8.6M3.5 12.7v3.1c0 .8.6 1.4 1.4 1.4h10.2c.8 0 1.4-.6 1.4-1.4v-3.1"/></svg><span>Exportar CSV</span></button>
          <button class="s-btn ghost preview-action" id="previewFullscreen" type="button" title="Abrir a visualização em tela cheia" aria-pressed="false"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 3.5H3.5V7M13 3.5h3.5V7M3.5 13v3.5H7M16.5 13v3.5H13"/></svg><span>Tela cheia</span></button>
          <a class="s-btn ghost preview-back" href="studio.php#painel"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M16 10H4m0 0 5-5m-5 5 5 5"/></svg><span>Voltar ao editor</span></a>
        </div>
      </div>
      <section class="studio-head">
        <div class="studio-title">

          <input id="panelName" class="panel-name" type="text" maxlength="80" value="Novo painel" aria-label="Nome do painel" title="Clique para renomear o painel">
          <span class="panel-meta" id="panelMeta"></span>
        </div>
        <div class="studio-actions" role="toolbar" aria-label="Ações do painel">
          <span class="tool-group"><button class="s-btn ghost icon" id="undoPanel" type="button" title="Desfazer (Ctrl+Z)" aria-label="Desfazer" disabled>↶</button><button class="s-btn ghost icon" id="redoPanel" type="button" title="Refazer (Ctrl+Y)" aria-label="Refazer" disabled>↷</button></span>
          <button class="s-btn ghost" id="previewPanel" type="button" title="Abrir uma visualização em outra aba">Visualizar</button>
          <button class="s-btn primary" id="savePanel" type="button">Salvar painel</button>
        </div>
      </section>

      <div class="editor-layout" id="editorLayout">
        <aside class="editor-sidebar" aria-label="Dados e filtros">
          <a class="sidebar-brand" href="#inicio" aria-label="TabulaStudio, voltar aos painéis">
            <svg class="sidebar-brand-mark" viewBox="0 0 48 48" aria-hidden="true">
              <rect x="2" y="2" width="13" height="13" rx="2.5"/><rect x="17.5" y="2" width="13" height="13" rx="2.5"/><rect x="33" y="2" width="13" height="13" rx="2.5"/>
              <rect x="17.5" y="17.5" width="13" height="13" rx="2.5"/><rect x="17.5" y="33" width="13" height="13" rx="2.5"/>
            </svg>
          </a>
          <button type="button" class="sidebar-toggle" id="sidebarToggle" aria-expanded="true" aria-controls="sidebarContent" title="Recolher dados e filtros"><span aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h16"/><path d="M8 4v4M15 10v4M11 16v4"/></svg></span><strong>Dados e filtros</strong><span class="sidebar-chevron" aria-hidden="true">‹</span></button>
          <div id="sidebarContent">
            <section class="ctx-bar" id="setupBar" aria-label="Base e recorte do painel">
              <div class="ctx-strip">
                <details class="sidebar-group" open><summary>Base de dados</summary><div class="sidebar-fields">          <button class="ctx-base" id="basePicker" type="button" aria-haspopup="dialog"><span class="base-dot" aria-hidden="true"></span><span class="ctx-base-text"><small id="bpCat"></small><strong id="bpName">Carregando…</strong></span><i class="ctx-caret" aria-hidden="true"></i></button>
          <select id="baseSelect" aria-hidden="true" tabindex="-1" hidden></select>
          <div class="sidebar-base-guide" id="sidebarBaseGuide"><strong>Primeiro, escolha a base</strong><span>Confira a fonte deste painel antes de criar os gráficos.</span><button type="button" id="sidebarChooseBase">Escolher base de dados</button></div>
</div></details>
                <details class="sidebar-group" open><summary>Local</summary><div class="sidebar-fields">          <label class="ctx-seg"><span>UF</span><select id="recUf"></select></label>
          <label class="ctx-seg wide"><span>Município</span><select id="recMun"><option>Carregando…</option></select></label>
</div></details>
                <details class="sidebar-group" open><summary>Período</summary><div class="sidebar-fields">          <label class="ctx-seg"><span>Ano</span><select id="recAno"></select></label>
          <div class="ctx-seg pop"><span>Meses</span>
            <button class="month-toggle" id="monthToggle" type="button" aria-expanded="false">jan–set</button>
            <div class="month-pop" id="monthPop" hidden></div>
          </div>
</div></details>
                <details class="sidebar-group" open><summary>Comparação</summary><div class="sidebar-fields">          <div class="ctx-seg pop compare"><span>Comparar</span>
            <button class="month-toggle" id="compareToggle" type="button" aria-expanded="false">nenhum</button>
            <div class="month-pop compare-pop" id="comparePop" hidden></div>
          </div>
</div></details>
              </div>
          <span class="ctx-info" tabindex="0" role="button" aria-label="Sobre esta base e o recorte" aria-describedby="ctxTip"><i aria-hidden="true">i</i>
            <span class="ctx-tip" id="ctxTip" role="tooltip"><span id="recorteNote">Os blocos seguem este recorte, a menos que o pedido cite outro município ou período.</span><span class="ctx-tip-hint" id="baseHint"></span></span>
          </span>
            </section>
          </div>
        </aside>
        <div class="editor-workspace">
        <div class="workspace-toolbar">
          <nav class="page-tabs" id="pageTabs" aria-label="Páginas do painel"></nav>
          <details class="editor-navigation">
            <summary aria-label="Opções do painel"><span>Opções</span><i aria-hidden="true"></i></summary>
            <div class="editor-menu-content">
              <strong class="editor-menu-label">Painel</strong>
              <button type="button" id="newPanel">Novo painel</button>
              <button type="button" id="openTemplates">Modelos prontos</button>
              <button type="button" id="openPanels">Meus painéis</button>
              <a href="index.php">Voltar ao TabulaSUS</a>
              <hr>
              <strong class="editor-menu-label">Arquivo</strong>
              <button type="button" data-panel-act="print">Imprimir / salvar em PDF</button>
              <button type="button" data-panel-act="export">Exportar painel</button>
              <button type="button" data-panel-act="import">Importar painel…</button>
            </div>
          </details>
          <input type="file" id="importFile" accept=".json,application/json" hidden>
        </div>
      <div class="setup-panel" id="setupPanel">
      <section class="composer" aria-label="Assistente">
        <div class="composer-head">
          <strong>O que você quer visualizar?</strong>
          <button class="composer-close" id="composerClose" type="button" aria-label="Fechar" title="Fechar (Esc)">×</button>
        </div>
        <form class="composer-form" id="askForm" autocomplete="off">
          <div class="ask-box">
            <svg class="ask-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg>
            <input id="askInput" type="text" maxlength="400" placeholder="Descreva o gráfico, indicador ou tabela que deseja criar…" aria-label="Pedido em português" aria-describedby="askKeys">
            <kbd class="ask-key" id="askKeys" title="Atalho: tecla / leva ao pedido">/</kbd>
            <div class="ask-tools" role="group" aria-label="Ferramentas do painel">
              <details class="global-filter-menu" id="panelFiltersMenu">
                <summary id="panelFilterToggle" aria-label="Filtros gerais do painel" title="Filtros gerais aplicados aos gráficos">
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16l-6.3 7.2v5.1l-3.4 1.8v-6.9L4 5Z"/></svg>
                  <span>Filtros</span><em id="panelFilterCount" hidden></em>
                </summary>
                <div class="global-filter-popover">
                  <div class="global-filter-header"><div><strong>Filtros gerais</strong><span>Aplicados aos gráficos do painel</span></div><button type="button" data-pf-menu-close aria-label="Fechar filtros" title="Fechar">×</button></div>
                  <div class="panel-filters" id="panelFilters" aria-live="polite"></div>
                </div>
              </details>
              <details class="composer-options" id="composerOptions">
                <summary aria-label="Mais opções de criação" title="Mais opções de criação">⋯</summary>
                <div class="composer-options-popover">
                  <div class="composer-option-actions">
                    <button class="composer-manual-action" type="button" id="manualButton"><strong>Montar com cliques</strong><span>Escolha medidas, linhas, filtros e visual.</span><b aria-hidden="true">›</b></button>
                    <button class="link-btn" type="button" id="writeSpec">Escrever na linguagem simplificada</button>
                    <button class="link-btn" type="button" id="addTextBlock">Adicionar bloco de texto</button>
                  </div>
                  <div class="suggest-row"><span class="suggest-label">Sugestões</span><div class="suggestions" id="suggestions"></div></div>
                </div>
              </details>
            </div>
            <button class="s-btn primary" type="submit" id="askButton" disabled><span class="ask-button-label">Enviar pedido</span></button>
            <div class="visual-picker-float" id="visualPicker">
              <button class="visual-picker-trigger" id="visualPickerToggle" type="button" aria-haspopup="dialog" aria-expanded="false" aria-controls="visualPickerPopover" disabled>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg><span>Adicionar visual</span><i aria-hidden="true">⌄</i>
              </button>
              <div class="visual-picker-popover" id="visualPickerPopover" role="dialog" aria-label="Escolher tipo de visual" hidden>
                <div class="visual-picker-head"><div><strong>Escolha um visual</strong><span>Selecione o formato para adicionar ao painel.</span></div><button type="button" data-visual-picker-close aria-label="Fechar seletor">×</button></div>
                <div class="visual-picker-grid" id="visualPickerGrid"></div>
              </div>
            </div>
          </div>
        </form>
        <div class="interp" id="interp" hidden></div>
      </section>
      </div>

      <section class="canvas" id="canvas" aria-label="Painel">
        <div class="panel-progress" id="panelProgress" hidden role="status" aria-live="polite">
          <div class="pp-text"><strong id="ppTitle">Calculando o painel</strong><span id="ppStage"></span></div>
          <div class="pp-track"><span id="ppFill"></span></div>
        </div>
        <div class="canvas-board" id="canvasBoard">
          <div class="board-ruler board-ruler-x" id="boardRulerX" aria-hidden="true"><span>0 px</span><span>300 px</span><span>600 px</span><span>900 px</span><span>1.200 px</span></div>
          <div class="board-viewport" id="boardViewport">
            <div class="board-surface-frame" id="boardSurfaceFrame"><div class="board-surface" id="boardSurface"><div class="blocks" id="blocks"></div><button type="button" class="board-resize-grip" id="boardResizeGrip" aria-label="Redimensionar a prancheta" title="Arraste para alterar largura e altura da prancheta"><span></span></button></div></div>
          </div>
          <div class="board-status">
            <span class="board-help">Mova pela alça pontilhada · redimensione os gráficos pelas bordas</span>
            <div class="board-view-controls" aria-label="Visualização e dimensões da prancheta">
              <div class="board-zoom-controls" role="group" aria-label="Zoom da prancheta">
                <button type="button" id="boardZoomOut" aria-label="Diminuir zoom" title="Diminuir zoom">−</button>
                <output id="boardZoomLevel" aria-live="polite">100%</output>
                <button type="button" id="boardZoomIn" aria-label="Aumentar zoom" title="Aumentar zoom">+</button>
                <button type="button" id="boardZoomFit" aria-pressed="true" title="Ajustar a prancheta à área visível">Ajustar</button>
              </div>
              <span class="board-controls-divider" aria-hidden="true"></span>
              <div class="board-size-controls board-size-controls-global" role="group" aria-label="Dimensões da prancheta"><strong>Prancheta</strong><label>Largura <input id="boardWidthInput" type="number" min="600" max="3600" step="12" aria-label="Largura da prancheta em pixels"> px</label><span aria-hidden="true">×</span><label>Altura <input id="boardHeightInput" type="number" min="600" max="19992" step="12" aria-label="Altura da prancheta em pixels"> px</label><span>px · grade 12 px</span></div>
            </div>
          </div>
        </div>
      </section>
        </div>
      </div>
      </div>

    </main>
  </div>

  <dialog class="s-dialog" id="editorDialog" aria-labelledby="editorTitle">
    <form method="dialog" class="editor" id="editorForm">
      <header><div><div class="eyebrow"><span class="eyebrow-line"></span> MONTAR COM CLIQUES</div><h2 id="editorTitle">Editor do bloco</h2><p>Mesma especificação que o assistente monta, agora pelos menus.</p></div><button class="x" value="cancel" aria-label="Fechar">×</button></header>
      <div class="editor-body" id="editorBody"></div>
      <footer><span class="editor-error" id="editorError" role="alert"></span><button class="s-btn ghost" value="cancel">Cancelar</button><button class="s-btn primary" id="editorApply" value="apply">Aplicar</button></footer>
    </form>
  </dialog>

  <dialog class="s-dialog small" id="listDialog" aria-labelledby="listTitle">
    <form method="dialog" class="editor">
      <header><div><h2 id="listTitle">Painéis</h2><p id="listSubtitle"></p></div><button class="x" value="cancel" aria-label="Fechar">×</button></header>
      <div class="editor-body" id="listBody"></div>
    </form>
  </dialog>

  <dialog class="s-dialog" id="specDialog" aria-labelledby="specTitle">
    <form method="dialog" class="editor">
      <header><div><div class="eyebrow"><span class="eyebrow-line"></span> CONTRATO DO BLOCO</div><h2 id="specTitle">Especificação</h2><p>É isto que fica salvo e que o motor executa. Edite o texto e aplique: a linguagem simplificada é a mesma especificação escrita em português.</p></div><button class="x" value="cancel" aria-label="Fechar">×</button></header>
      <div class="editor-body spec-body"><div><h3>Linguagem simplificada <small>editável</small></h3><textarea id="specDsl" spellcheck="false" rows="12"></textarea>
        <p class="ed-hint">Exemplos: <code>filtro Vacina: Influenza (gripe)</code> · <code>filtro Idade em anos: 60 anos ou mais</code> · <code>cálculo % do total</code> · <code>visual barras empilhadas, top 10</code></p></div>
        <div><h3>JSON validado</h3><pre id="specJson"></pre></div></div>
      <footer><span class="editor-error" id="specError" role="alert"></span><button class="s-btn ghost" value="cancel">Fechar</button><button class="s-btn primary" id="specApply" type="button">Aplicar texto</button></footer>
    </form>
  </dialog>
  <dialog class="s-dialog base-dialog" id="baseDialog" aria-labelledby="baseDialogTitle">
    <form method="dialog" class="editor">
      <header><div><div class="eyebrow"><span class="eyebrow-line"></span> BASE DE DADOS</div><h2 id="baseDialogTitle">Escolha a base</h2><p>A base vale para o assistente e para os próximos blocos. Cada bloco guarda a própria base, então dá para misturar bases no mesmo painel.</p></div><button class="x" value="cancel" aria-label="Fechar">×</button></header>
      <div class="base-dialog-search"><label class="home-search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg><input type="search" id="baseSearch" placeholder="Buscar: dengue, internações, leitos, vacina…" aria-label="Buscar base"></label></div>
      <div class="editor-body base-list" id="baseList"></div>
    </form>
  </dialog>
  <dialog class="s-dialog small tpl-dialog" id="tplDialog" aria-labelledby="tplTitle">
    <form method="dialog" class="editor">
      <header><div><div class="eyebrow"><span class="eyebrow-line"></span> RECORTE DO MODELO</div><h2 id="tplTitle">Modelo pronto</h2><p id="tplSub"></p></div><button class="x" value="cancel" aria-label="Fechar">×</button></header>
      <div class="editor-body tpl-body">
        <div class="tpl-row">
          <label class="tpl-field"><span>ANO</span><select id="tplYear"></select></label>
          <div class="tpl-place"><span>LOCAL</span><strong id="tplPlace"></strong><small>troque depois na barra do painel</small></div>
        </div>
        <div class="tpl-months-head"><span>MESES</span>
          <div class="tpl-quick"><button type="button" data-tq="all">Todos com dados</button><button type="button" data-tq="last3">Últimos 3</button><button type="button" data-tq="s1">1º semestre</button><button type="button" data-tq="s2">2º semestre</button><button type="button" data-tq="clear">Limpar</button></div>
        </div>
        <div class="tpl-months" id="tplMonths" role="group" aria-label="Meses"></div>
        <p class="tpl-note" id="tplNote"></p>
      </div>
      <footer><span class="editor-error" id="tplError" role="alert"></span><button class="s-btn ghost" value="cancel">Cancelar</button><button class="s-btn primary" id="tplOpen" type="button">Abrir modelo</button></footer>
    </form>
  </dialog>
  <dialog class="s-dialog small rename-dialog" id="renamePanelDialog" aria-labelledby="renamePanelTitle">
    <form method="dialog" class="editor" id="renamePanelForm">
      <header><div><h2 id="renamePanelTitle">Renomear painel</h2><p>O nome aparece na sua biblioteca de painéis.</p></div><button class="x" type="submit" value="cancel" aria-label="Fechar">×</button></header>
      <div class="editor-body"><label class="rename-field" for="renamePanelInput"><span>Nome do painel</span><input type="text" id="renamePanelInput" maxlength="80" autocomplete="off" required></label></div>
      <footer><span class="editor-error" id="renamePanelError" role="alert"></span><button class="s-btn ghost" type="submit" value="cancel">Cancelar</button><button class="s-btn primary" type="submit" value="save">Salvar</button></footer>
    </form>
  </dialog>
  <dialog class="s-dialog appearance-dialog" id="appearanceDialog" aria-labelledby="appearanceTitle">
    <div class="editor">
      <header><div><div class="eyebrow"><span class="eyebrow-line"></span> APARÊNCIA DO BLOCO</div><h2 id="appearanceTitle">Personalizar visual</h2><p>Organize cores, informações e apresentação deste bloco.</p></div><button class="x" type="button" data-appearance-action="close" aria-label="Fechar">×</button></header>
      <div class="editor-body appearance-body" id="appearanceBody"></div>
      <footer><span class="editor-error" aria-live="polite"></span><button class="s-btn ghost" type="button" data-appearance-action="close">Cancelar</button><button class="s-btn primary" type="button" data-appearance-action="save">Aplicar aparência</button></footer>
    </div>
  </dialog>
  <dialog class="s-dialog small filter-dialog" id="filterDialog" aria-labelledby="filterDialogTitle">
    <div class="editor">
      <header><div><div class="eyebrow"><span class="eyebrow-line"></span> FILTRO DO PAINEL</div><h2 id="filterDialogTitle">Configurar filtro</h2><p>Este controle filtra os gráficos compatíveis. Município, estabelecimento, gestão, natureza e outras dimensões aparecem quando existem na base escolhida.</p></div><button class="x" type="button" data-filter-dialog-action="cancel" aria-label="Fechar">×</button></header>
      <div class="editor-body filter-config-body">
        <label class="appearance-field"><span>Base de dados</span><select id="filterBase"></select></label>
        <label class="appearance-field"><span>Dimensão do filtro</span><select id="filterDimension"></select><small id="filterDimensionHint"></small></label>
        <label class="appearance-field"><span>Formato do controle</span><select id="filterControl"><option value="checkbox">Caixas de seleção · múltipla escolha</option><option value="buttons">Botões · múltipla escolha</option><option value="select">Lista suspensa · uma opção</option><option value="radio">Opções únicas · uma opção</option></select></label>
      </div>
      <footer><span class="editor-error" aria-live="polite"></span><button class="s-btn ghost" type="button" data-filter-dialog-action="cancel">Cancelar</button><button class="s-btn primary" type="button" data-filter-dialog-action="save">Aplicar filtro</button></footer>
    </div>
  </dialog>
  <div class="toast" id="toast" role="status" hidden></div>
</body>
</html>
