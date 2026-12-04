<?php declare(strict_types=1); require_once __DIR__ . '/security.php'; tabwin2_page_security(); ?><!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#f4f7f8"><meta name="csrf-token" content="<?= htmlspecialchars(tabwin2_csrf_token(), ENT_QUOTES, 'UTF-8') ?>">
  <title>TabulaStudio · TabulaSUS</title>
  <link rel="stylesheet" href="assets/app.css?v=22"><link rel="stylesheet" href="assets/brand.css?v=1"><link rel="stylesheet" href="assets/compact-headings.css?v=1"><link rel="stylesheet" href="assets/studio.css?v=12">
  <script src="assets/sidebar.js?v=4" defer></script><script src="assets/studio.js?v=32" defer></script>
</head>
<body>
  <div class="app-shell">
    <aside class="sidebar" id="spptabSidebar">
      <button class="sidebar-toggle" type="button" aria-controls="spptabSidebar" aria-expanded="true" aria-label="Recolher menu" title="Recolher menu"><span class="sidebar-toggle-icon" aria-hidden="true">‹</span></button>
      <a class="brand" href="./" aria-label="TabulaSUS, início"><span class="brand-mark" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></span><span><strong>TabulaSUS</strong><small>saúde em dados</small></span></a>
      <div class="nav-label">ESPAÇO DE TRABALHO</div>
      <nav aria-label="Navegação principal">
        <a class="nav-item" data-nav="home" href="index.php"><span class="nav-icon">⌂</span>Início · mapa</a>
        <a class="nav-item" data-nav="ready" href="tabulacoes-prontas.php"><span class="nav-icon">▧</span>Tabulações prontas</a>
        <a class="nav-item" data-nav="files" href="index.php?etapa=arquivos"><span class="nav-icon">⌕</span>Buscar arquivos</a>
        <a class="nav-item" data-nav="bases" href="bases.php"><span class="nav-icon">▦</span>Minhas bases</a>
        <a class="nav-item" data-nav="tabular" href="tabular.php"><span class="nav-icon">▤</span>Tabular dados</a>
        <a class="nav-item" data-nav="sigtap" href="sigtap.php"><span class="nav-icon">▦</span>Explorar SIGTAP</a>
        <a class="nav-item" data-nav="saved" href="minhas-tabulacoes.php" id="savedTabulationsNav" hidden><span class="nav-icon">▧</span>Minhas Tabulações</a>
      </nav>
      <div class="nav-label studio-nav-label">PACOTE OPCIONAL</div>
      <nav aria-label="TabulaStudio">
        <a class="nav-item active studio-nav" data-nav="studio" href="studio.php" aria-current="page"><span class="nav-icon">◫</span>TabulaStudio<small class="studio-beta">protótipo</small></a>
      </nav>
      <div class="sidebar-foot"><div><strong>TabulaStudio</strong><small>Painéis e assistente</small></div><span class="sidebar-version">v<?= htmlspecialchars(tabwin2_app_version(), ENT_QUOTES, 'UTF-8') ?></span></div>
    </aside>

    <main class="main-content studio-main" id="studioMain">
      <header class="topbar"><div class="breadcrumb">Análise aprofundada <span>/</span> <strong>TabulaStudio</strong></div></header>

      <section class="studio-home" id="studioHome" aria-labelledby="homeTitle" hidden>
        <div class="home-hero">
          <div class="home-hero-text">
            <div class="eyebrow"><span class="eyebrow-line"></span> TABULASTUDIO</div>
            <h1 id="homeTitle">Seus painéis</h1>
            <p>Monte painéis com as bases oficiais do SUS, salve quantos quiser e volte a eles quando os dados forem atualizados. Tudo fica neste computador.</p>
          </div>
          <div class="home-actions">
            <button class="s-btn ghost" id="homeImport" type="button">Importar arquivo</button>
            <button class="s-btn primary" id="homeNew" type="button">+ Novo painel</button>
          </div>
        </div>
        <div class="home-toolbar">
          <h2>Painéis salvos <span class="home-count" id="homeCount"></span></h2>
          <label class="home-search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg><input type="search" id="homeSearch" placeholder="Buscar painel" aria-label="Buscar painel salvo"></label>
        </div>
        <div class="home-grid" id="homePanels"><p class="muted">Carregando…</p></div>
        <div class="home-toolbar templates-head">
          <h2>Começar de um modelo pronto</h2>
          <div class="home-chips" id="homeTplFilter" role="tablist" aria-label="Filtrar modelos por área"></div>
        </div>
        <div class="template-cards home-templates" id="homeTemplates"></div>
      </section>

      <div class="studio-editor" id="studioEditor" hidden>
      <section class="studio-head">
        <div class="studio-title">
          <div class="eyebrow"><a class="back-link" href="#inicio" title="Voltar para a lista de painéis">← Seus painéis</a><span class="eyebrow-sep">/</span> PAINEL</div>
          <input id="panelName" class="panel-name" type="text" maxlength="80" value="Novo painel" aria-label="Nome do painel" title="Clique para renomear o painel">
          <span class="panel-meta" id="panelMeta"></span>
        </div>
        <div class="studio-actions" role="toolbar" aria-label="Ações do painel">
          <span class="tool-group"><button class="s-btn ghost icon" id="undoPanel" type="button" title="Desfazer (Ctrl+Z)" aria-label="Desfazer" disabled>↶</button><button class="s-btn ghost icon" id="redoPanel" type="button" title="Refazer (Ctrl+Y)" aria-label="Refazer" disabled>↷</button></span>
          <span class="tool-group"><button class="s-btn ghost" id="newPanel" type="button">Novo</button><button class="s-btn ghost" id="openTemplates" type="button">Modelos prontos</button><button class="s-btn ghost" id="openPanels" type="button" title="Voltar para a lista de painéis salvos">Meus painéis</button><button class="s-btn ghost" id="panelMore" type="button" aria-haspopup="menu" title="Imprimir, exportar ou importar">Mais ▾</button></span>
          <button class="s-btn primary" id="savePanel" type="button">Salvar painel</button>
          <input type="file" id="importFile" accept=".json,application/json" hidden>
        </div>
      </section>

      <section class="setup-bar" id="setupBar" aria-label="Dados do painel">
        <button class="setup-summary" id="setupToggle" type="button" aria-expanded="false" aria-controls="setupPanel" title="Mostrar ou esconder a base, o recorte e o assistente">
          <span class="base-dot" aria-hidden="true"></span>
          <span class="ss-text"><small>Base e recorte</small><strong id="ssBase">Carregando…</strong><span id="ssRecorte"></span></span>
          <span class="ss-action"><span class="ss-open">Editar</span><span class="ss-close">Recolher</span><i aria-hidden="true"></i></span>
        </button>
        <button class="s-btn primary setup-add" id="setupAdd" type="button"><span aria-hidden="true">+</span> Adicionar visual</button>
      </section>

      <div class="setup-panel" id="setupPanel" hidden>
      <section class="recorte-bar" aria-label="Base e recorte do painel">
        <div class="r-field base-field" title="Base usada pelo assistente e pelos novos blocos. Cada bloco guarda a própria base.">
          <span>Base de dados</span>
          <button class="base-picker" id="basePicker" type="button" aria-haspopup="dialog"><span class="base-dot" aria-hidden="true"></span><span class="bp-text"><small id="bpCat"></small><strong id="bpName">Carregando…</strong></span><span class="bp-change">Trocar base</span></button>
          <select id="baseSelect" aria-hidden="true" tabindex="-1" hidden></select>
        </div>
        <label class="r-field"><span>UF</span><select id="recUf"></select></label>
        <label class="r-field wide"><span>Município</span><select id="recMun"><option>Carregando…</option></select></label>
        <label class="r-field narrow"><span>Ano</span><select id="recAno"></select></label>
        <div class="r-field months"><span>Meses</span>
          <button class="month-toggle" id="monthToggle" type="button" aria-expanded="false">jan–set</button>
          <div class="month-pop" id="monthPop" hidden></div>
        </div>
        <div class="r-field months compare"><span>Comparar</span>
          <button class="month-toggle" id="compareToggle" type="button" aria-expanded="false">nenhum</button>
          <div class="month-pop compare-pop" id="comparePop" hidden></div>
        </div>
        <p class="recorte-note" id="recorteNote">Os blocos seguem este recorte, a menos que o pedido cite outro município ou período.</p>
      </section>

      <section class="composer" aria-label="Assistente">
        <div class="composer-head">
          <strong>O que você quer ver?</strong>
        </div>
        <form class="composer-form" id="askForm" autocomplete="off">
          <div class="ask-box">
            <svg class="ask-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg>
            <input id="askInput" type="text" maxlength="400" placeholder="Ex.: cobertura da tríplice viral por mês" aria-label="Pedido em português" aria-describedby="askKeys">
            <kbd class="ask-key" id="askKeys" title="Atalho: tecla / leva ao pedido">/</kbd>
            <button class="s-btn primary" type="submit" id="askButton">Interpretar</button>
          </div>
          <div class="ask-alt"><span>ou</span>
            <button class="link-btn" type="button" id="manualButton" title="Montar o bloco pelos menus, sem escrever">montar com cliques</button>
            <button class="link-btn" type="button" id="writeSpec" title="Escrever o bloco na linguagem simplificada (base, linhas, medidas, filtro…)">escrever na linguagem simplificada</button>
            <button class="link-btn" type="button" id="addTextBlock" title="Título de seção ou observação no painel">adicionar um bloco de texto</button>
          </div>
        </form>
        <div class="suggest-row"><span class="suggest-label">Experimente</span><div class="suggestions" id="suggestions"></div></div>
        <details class="base-about"><summary>Sobre esta base</summary><p class="base-hint" id="baseHint"></p></details>
        <div class="interp" id="interp" hidden></div>
      </section>
      </div>

      <section class="canvas" id="canvas" aria-label="Painel">
        <nav class="page-tabs" id="pageTabs" aria-label="Páginas do painel"></nav>
        <div class="panel-progress" id="panelProgress" hidden role="status" aria-live="polite">
          <div class="pp-text"><strong id="ppTitle">Calculando o painel</strong><span id="ppStage"></span></div>
          <div class="pp-track"><span id="ppFill"></span></div>
        </div>
        <div class="panel-filters" id="panelFilters" aria-live="polite"></div>
        <div class="canvas-empty" id="canvasEmpty">
          <div class="empty-art" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
          <h2 id="emptyTitle">Painel vazio</h2>
          <p>Clique em <b>+ Adicionar visual</b> e escreva um pedido, monte um bloco com cliques ou comece por um modelo pronto. Cada bloco guarda uma <b>especificação</b>, não a frase: reabrir o painel recalcula sem passar pelo assistente.</p>
          <div class="template-cards" id="emptyTemplates"></div>
        </div>
        <div class="blocks" id="blocks"></div>
      </section>
      </div>

      <footer class="studio-foot">Protótipo do TabulaStudio · os números saem dos mesmos arquivos oficiais dos relatórios prontos · nenhum dado sai deste computador.</footer>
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
          <div class="tpl-place"><span>LOCAL</span><strong id="tplPlace"></strong><small>troque depois em “Base e recorte”</small></div>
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
  <div class="toast" id="toast" role="status" hidden></div>
</body>
</html>
