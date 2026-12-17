<?php declare(strict_types=1); require_once __DIR__ . '/security.php'; tabwin2_page_security(); ?><!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#f4f7f8"><meta name="csrf-token" content="<?= htmlspecialchars(tabwin2_csrf_token(), ENT_QUOTES, 'UTF-8') ?>">
  <title>Minhas Tabulações · TabulaSUS</title>
  <link rel="stylesheet" href="assets/app.css?v=26"><link rel="stylesheet" href="assets/brand.css?v=1"><link rel="stylesheet" href="assets/tabular-refine.css?v=18"><link rel="stylesheet" href="assets/presets.css?v=3"><link rel="stylesheet" href="assets/compact-headings.css?v=1">
  <link rel="stylesheet" href="assets/rating.css?v=1"><script src="assets/sidebar.js?v=5" defer></script><script src="assets/rating.js?v=1" defer></script>
</head>
<body>
  <div class="app-shell">
    <aside class="sidebar" id="spptabSidebar">
      <button class="sidebar-toggle" type="button" aria-controls="spptabSidebar" aria-expanded="true" aria-label="Recolher menu" title="Recolher menu"><span class="sidebar-toggle-icon" aria-hidden="true">‹</span></button>
      <a class="brand" href="./" aria-label="TabulaSUS, início"><span class="brand-mark" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></span><span><strong>TabulaSUS</strong><small>saúde em dados</small></span></a>
      <div class="nav-label"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/><path d="M8 4.5v3M15 10.5v3M11 16.5v3"/></svg><span>ESPAÇO DE TRABALHO</span></div>
<nav aria-label="Navegação principal">
        <a class="nav-item" data-nav="home" href="index.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><path d="m3 10 9-7 9 7"/><path d="M5 9.5v10h14v-10M9 19.5v-6h6v6"/></svg></span>Início · mapa</a>
        <a class="nav-item" data-nav="ready" href="tabulacoes-prontas.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><path d="M6 3.5h9l4 4v13H6a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2Z"/><path d="M14.5 3.5v4h4M8 12h8M8 16h8"/></svg></span>Tabulações prontas</a>
        <a class="nav-item" data-nav="files" href="index.php?etapa=arquivos"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/></svg></span>Buscar arquivos</a>
        <a class="nav-item" data-nav="bases" href="bases.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><ellipse cx="12" cy="5" rx="7" ry="2.7"/><path d="M5 5v14c0 1.7 3.1 3 7 3s7-1.3 7-3V5M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/></svg></span>Minhas bases</a>
        <a class="nav-item" data-nav="tabular" href="tabular.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M3.5 10h17M3.5 15h17M9 4.5v15M15 4.5v15"/></svg></span>Tabular dados</a>
        <a class="nav-item" data-nav="sigtap" href="sigtap.php"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 0 4 22V5.5Z"/><path d="M4 5.5V22M8 7h8M8 11h8"/></svg></span>Explorar SIGTAP</a>
        <a class="nav-item active" data-nav="saved" href="minhas-tabulacoes.php" aria-current="page" id="savedTabulationsNav" hidden><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><path d="M7 3.5h10A1.5 1.5 0 0 1 18.5 5v16l-6.5-4-6.5 4V5A1.5 1.5 0 0 1 7 3.5Z"/></svg></span>Minhas Tabulações</a>
        <?php if (is_file(__DIR__ . '/studio.php')): ?><a class="nav-item studio-launch" data-nav="studio" href="studio.php" target="_blank" rel="noopener" title="Abrir o TabulaStudio em uma nova aba"><span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" focusable="false"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></svg></span><span class="studio-launch-copy"><strong>TabulaStudio</strong><small>Painéis e análises</small></span><span class="studio-launch-arrow" aria-hidden="true">↗</span></a><?php endif; ?>
      </nav>
      <div class="sidebar-foot"><span class="source-dot"></span><div><strong>Combinações salvas</strong><small>Neste computador</small></div><span class="sidebar-version">v<?= htmlspecialchars(tabwin2_app_version(), ENT_QUOTES, 'UTF-8') ?></span></div>
    </aside>
    <main class="main-content presets-main">
      <header class="topbar"><div class="breadcrumb">Dados públicos <span>/</span> <strong>Minhas Tabulações</strong></div><div class="top-tag"><span></span><b id="selectedFileTag">Selecione um arquivo</b></div></header>
      <section class="intro presets-intro"><div class="eyebrow"><span class="eyebrow-line"></span> COMBINAÇÕES REUTILIZÁVEIS</div><h1>Minhas Tabulações</h1><p>Salve uma configuração uma vez e aplique em outras competências com a mesma estrutura e definição oficial.</p></section>

      <section class="workspace preset-context-card" aria-labelledby="presetSourceTitle">
        <div class="preset-context-heading"><span class="preset-heading-mark" aria-hidden="true"><span class="tile-motif"><i></i><i></i><i></i><i></i><i></i></span></span><div><h2 id="presetSourceTitle">Escolha o arquivo de referência</h2><p>As combinações aparecem quando a estrutura da base é compatível.</p></div></div>
        <div class="preset-context-controls"><label class="field"><span>DBC SELECIONADO</span><select id="presetSource"><option value="">Carregando biblioteca…</option></select></label><div class="preset-context-info" id="presetSourceInfo" role="status">Localizando o arquivo selecionado…</div></div>
      </section>

      <section class="workspace preset-list-card" aria-labelledby="presetsTitle">
        <div class="preset-list-head"><div><div class="preset-list-title"><span class="tile-motif" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span><h2 id="presetsTitle">Combinações salvas</h2><span class="count-badge" id="presetCount">0</span></div><p id="presetListDescription">Selecione um arquivo para ver as combinações compatíveis.</p></div><a class="text-button" id="createPresetLink" href="tabular.php" hidden>Salvar uma combinação <span aria-hidden="true">↗</span></a></div>
        <div class="preset-list-state" id="presetLoading" role="status" aria-live="polite"><span class="tile-motif tile-motif--large" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span><strong>Consultando combinações</strong><span>Conferindo a estrutura e a definição oficial…</span></div>
        <div class="preset-cards" id="presetCards"></div>
        <div class="preset-list-state preset-empty" id="presetEmpty" hidden><span class="preset-empty-mark" aria-hidden="true"><span class="tile-motif"><i></i><i></i><i></i><i></i><i></i></span></span><strong id="presetEmptyTitle">Nenhuma combinação salva</strong><span id="presetEmptyCopy">Monte uma tabulação e salve as opções para reutilizar em outra competência.</span><a class="button button-primary" id="presetEmptyAction" href="tabular.php">Ir para tabular dados <span aria-hidden="true">→</span></a></div>
        <div class="preset-notice" id="presetPageNotice" role="status" aria-live="polite" hidden></div>
      </section>
      <footer class="page-footer"><span>TabulaSUS <span class="footer-separator">·</span> combinações salvas neste computador</span><span>A competência e a localidade não ficam salvas na combinação</span></footer>
    </main>
  </div>
  <script src="assets/tabulations-nav.js?v=1" defer></script><script src="assets/saved-tabulations.js?v=8" defer></script>
</body>
</html>
