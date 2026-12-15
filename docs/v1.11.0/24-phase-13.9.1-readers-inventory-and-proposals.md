# Fase 13.9.1 — Inventário Técnico, Baseline de Desempenho e Propostas Visuais dos Leitores PDF e EPUB (`v1.11.0`)

- **Etapa:** `13.9.1` (Preparatória — sem modificação dos leitores ativos em `static/reader.html` ou `static/js/reader.js`)
- **Versão preservada:** `APP_VERSION = 1.10.0` · `SCHEMA_VERSION = 15`
- **Ambiente de coleta:** Staging isolado (`lectoria-p134-staging` em `127.0.0.1:18765`, checkpoint `pre_p139_1` íntegro, produção `lectoria` e `lectoria-proxy` intocados)
- **Estado:** **Aguardando escolha e aprovação visual do proprietário antes da implementação da Fase 13.9**

---

## 1. Inventário Técnico Completo dos Leitores Atuais (PDF e EPUB)

### 1.1 Mapa de Arquivos Frontend e Backend

| Camada | Arquivo | Papel e dimensão |
| :--- | :--- | :--- |
| **Shell HTML** | `static/reader.html` (`1.013` linhas) | Shell único compartilhado por PDF e EPUB: cabeçalho com `17+` controles, barra de progresso, barra de busca PDF, viewport (`#single-page-wrapper`, `#continuous-wrapper`, `#epub-wrapper`), toolbars flutuantes (seleção e desenho), popovers de destaque/nota, 3 drawers (`#thumbnails-drawer`, `#toc-drawer`, `#annotations-drawer`), `#tablet-dock-toolbar`, `#reader-mobile-bottom-bar`, mobile sheet e modais (compartilhamento em clube e Atlas). |
| **Estilos** | `static/css/style.css` (`6.935` linhas, compartilhado com a biblioteca legada) | Estilos de todo o leitor, popovers, drawers, barra tablet e barra mobile. **Não** usa `filter: invert()` em canvas PDF. |
| **Motor JS Principal** | `static/js/reader.js` (`5.231` linhas) | Inicialização PDF.js e EPUB.js, renderização single/contínua, virtualização (`unloadSlotPage`), camadas SVG de desenho, marca-texto, notas, marcadores, busca textual PDF, Caderno de Estudos, atalhos de teclado e gestos touch. |
| **Integração Atlas** | `static/js/reader-knowledge.js` (`1.469` linhas) + `static/js/knowledge-api.js` | Modal `#modal-reader-knowledge`, associação de conceitos, conexões semânticas, backlinks e filtros no Caderno de Estudos. |
| **Bibliotecas Vendor** | `static/vendor/pdfjs/` e `static/vendor/epubjs/` | PDF.js, EPUB.js e JSZip servidos localmente sem CDN. |
| **Backend (Serviços)** | `library.py`, `progress.py`, `annotations_service.py`, `export_service.py`, `document_optimization_service.py`, `knowledge_service.py`, `shared_reading_service.py` | Resolução segura de arquivo (`resolve_book_file_for_user`), streaming HTTP Range 206, pinagem de representação (`?rep=`), progresso, CRUD de destaques/notas/desenhos/marcadores, exportação/importação e integração Atlas/Clubes. |

### 1.2 Endpoints de API Consumidos pelo Leitor

- **Documento e mídia:** `GET /api/books/{id}`, `GET /api/books/{id}/reader-representation`, `GET /api/books/{id}/file` (com suporte a `Range`, `HEAD`, `If-None-Match`/`304`, `If-Range` e `?rep=<rep_id>`), `GET /api/books/{id}/download`, `GET /api/books/{id}/cover`.
- **Progresso:** `GET /api/books/{id}/progress`, `POST /api/books/{id}/progress` (também via `navigator.sendBeacon` ao sair), `PUT /api/books/{id}/reading-status`.
- **Anotações e colaboração:** `GET /api/books/{id}/annotations`, `GET /api/books/{id}/pages/{page}/annotations`, `POST/DELETE /api/books/{id}/highlights`, `PATCH /api/books/{id}/highlights/{hid}/visibility`, `POST/PUT/DELETE /api/books/{id}/notes`, `PATCH /api/books/{id}/notes/{nid}/visibility`, `GET/PUT/DELETE /api/books/{id}/pages/{page}/drawing`, `PATCH /api/books/{id}/pages/{page}/drawing/visibility`, `GET/POST/DELETE /api/books/{id}/bookmarks`.
- **Exportação / Importação / Clubes / Atlas:** `GET /api/books/{id}/export/markdown`, `GET /api/books/{id}/export/json`, `POST /api/books/{id}/import/preview`, `POST /api/books/{id}/import/confirm`, `GET /api/books/{id}/collective-reads`, `POST /api/collective-reads/{read_id}/quotes`, e `/api/knowledge/*` (`concepts`, `entities`, `links`, `lookup`).

### 1.3 Persistência SQLite e Formatos de Localização (Compatibilidade Obrigatória)

| Tabela SQLite | Colunas-chave | Formato de localização e regras de compatibilidade |
| :--- | :--- | :--- |
| `reading_progress` | `user_id`, `book_id`, `current_page`, `total_pages`, `percentage`, `progress_locator`, `is_completed_manual`, `updated_at` | PDF usa `current_page` (1-based) e `#page=N`; EPUB usa `progress_locator` (`epubcfi(...)`) e `#cfi=epubcfi(...)`. |
| `highlights` | `id`, `book_id`, `user_id`, `page`, `color`, `rects_json`, `selected_text`, `text_context`, `visibility`, `epub_cfi`, `chapter_label`, `created_at`, `updated_at` | PDF grava `rects_json` em coordenadas normalizadas `[0.0..1.0]` independentes de zoom/resolução; EPUB grava `epub_cfi` + `chapter_label` + `rects_json = "[]"`. `visibility` nasce sempre `'private'`. |
| `notes` | `id`, `book_id`, `user_id`, `page`, `highlight_id`, `content`, `color`, `visibility`, `epub_cfi`, `chapter_label`, `created_at`, `updated_at` | Vinculada a `highlight_id` opcional ou avulsa por página/CFI. |
| `page_drawings` | `id`, `book_id`, `user_id`, `page`, `strokes_json`, `visibility`, `created_at`, `updated_at` | Traços vetoriais em coordenadas normalizadas `[0.0..1.0]`, renderizados em `<svg>` com `viewBox="0 0 1000 ${vbHeight}"` isotrópico (`applySvgViewBox`). Camada pública (`.public-drawing-layer`) separada e somente leitura abaixo da pessoal (`.drawing-layer`). |
| `bookmarks` | `id`, `book_id`, `user_id`, `page`, `epub_cfi`, `chapter_label`, `label`, `created_at`, `updated_at` | Estritamente privados (sem coluna `visibility`), com índice único `uq_bookmarks_book_user_pos`. |

**Preferências em `localStorage`:** `lectoria_theme`, `lectoria_reader_mode` (`single`/`continuous`), `lectoria_tablet_dock` (`left`/`right`), `lectoria_layer_view_mode_u{userId}` (`all_visible`/`mine`/`hidden`), `lectoria_epub_font_size`, `lectoria_epub_font_family`, `lectoria_epub_line_height`, `lectoria_epub_margin`.

### 1.4 Matriz de Funcionalidades Reais (Funcional vs. Parcial vs. Ausente)

| Capacidade | PDF | EPUB | Situação atual verificada no código |
| :--- | :---: | :---: | :--- |
| Renderização local (sem CDN) | Funcional | Funcional | PDF.js e EPUB.js+JSZip locais; bloqueio explícito de EPUBs com DRM. |
| Modo Página Única e Rolagem Contínua | Funcional | Parcial | PDF suporta ambos com virtualização (`unloadSlotPage`); EPUB opera em paginação EPUB.js. |
| Sumário / Índice (TOC) | **Ausente** | Funcional | `pdfDoc.getOutline()` não é chamado em `reader.js`; apenas EPUB possui `#toc-drawer`. |
| Miniaturas de páginas | Funcional | N/A | `#thumbnails-drawer` com `IntersectionObserver` sob demanda. |
| Busca textual (`Ctrl+F` / `/`) | Funcional | **Ausente** | `#reader-search-bar` usa `page.getTextContent()` apenas para PDF; não há busca no EPUB. |
| Seleção, destaques (5 cores), notas e popovers | Funcional | Funcional | Compatível com reflow no EPUB e coordenadas normalizadas no PDF; publicação explícita. |
| Desenho vetorial SVG e borracha | Funcional | N/A | Camada dupla (própria + pública), borracha geométrica; **sem** detecção de `pointerType === 'pen'` (sem *palm rejection* real). |
| Marcadores rápidos (`k`) e Caderno de Estudos | Funcional | Funcional | Escopos `mine`/`public`/`all_visible`, busca com debounce, ordenação numérica CFI e integração Atlas. |
| Modo imersivo / auto-hide de barras | **Ausente** | **Ausente** | Cabeçalho fixo permanente com `17+` botões no desktop; sem ocultação inteligente por toque/inatividade. |
| Gestos touch (pinch-zoom, duplo toque, swipe) | Funcional | Parcial | Implementado em `viewportEl` (`touchstart`/`touchmove`/`touchend`), mas sem feedback visual contínuo no pinch-zoom. |
| Temas Claro / Escuro / Sépia | Parcial | Funcional | No EPUB altera texto/fundo; no PDF altera apenas o entorno (sem opção suave de conforto ocular que preserve imagens). |
| Atalhos de teclado e acessibilidade | Funcional | Funcional | Setas, `PageUp`/`PageDown`, `Espaço`, `+/-`, `w`, `p`, `m`, `b`, `k`, `v`, `?`, `Ctrl+F`, `Escape`; foco/ARIA parcialmente cobertos. |
| Tratamento de falhas e fallback de localizador | Funcional | Funcional | Fallback seguro para `#page=` fora dos limites e `#cfi=` inválido; tratamento de `HTTP 409` na representação pinada. |

---

## 2. Diagnóstico de Desempenho e Baseline Reproduzível

### 2.1 Metodologia Reproduzível

- **Alvo:** Staging real (`lectoria-p134-staging`, `127.0.0.1:18765` via túnel SSH `127.0.0.1:18767`, Chromium headless Playwright `1366×900`, **sem `context.route`**).
- **Protocolo:** `5` repetições **frio** (novo `browser.new_context()`, cache HTTP vazio) + `5` repetições **quente** (segunda abertura no mesmo contexto reaproveitando cache HTTP real do Chromium) para cada uma das 4 obras de referência.
- **Script:** Executado sem modificar dados permanentes; progresso original e sessões temporárias integralmente restaurados/limpos ao final (`CLEANUP_P139_1_OK sessions=0 integrity=ok`).

### 2.2 Resultados do Baseline Atual (Mediana e Dispersão IQR)

| Obra de Referência | Cache | 1ª Página (Mediana) | Min – Max (IQR) | Próx. Pág. (Mediana) | TTFB `/file` | Reqs (`206`) | Transferência (Mediana) | JS Heap |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **As Leis** (PDF textual, `3,46 MiB`, 452 p.) | Frio | **881,6 ms** | 863,3–884,2 (`14,8 ms`) | 70,6 ms | 25,4 ms | 19 (`4`) | 6.042,6 KiB | 9,5 MB |
| **As Leis** | Quente | **686,8 ms** | 639,5–736,8 (`54,4 ms`) | 69,0 ms | 28,3 ms | 17 (`4`) | 6.017,7 KiB | 9,5 MB |
| **A peste** (EPUB, `1,66 MiB`, 67 seç.) | Frio | **608,4 ms** | 594,9–633,6 (`11,4 ms`) | 410,9 ms | 26,6 ms | 23 (`0`) | 2.450,0 KiB | 10,7 MB |
| **A peste** | Quente | **335,6 ms** | 327,1–383,8 (`36,6 ms`) | 407,2 ms | 26,7 ms | 23 (`0`) | 2.389,0 KiB | 10,1 MB |
| **Eletrônica Vol. 2** (PDF técnico, `15,97 MiB`, 500 p.) | Frio | **860,4 ms** | 821,2–906,8 (`19,1 ms`) | 67,5 ms | 25,7 ms | 19 (`4`) | 18.859,0 KiB | 9,5 MB |
| **Eletrônica Vol. 2** | Quente | **688,1 ms** | 649,1–776,4 (`16,9 ms`) | 70,7 ms | 27,2 ms | 17 (`4`) | 18.841,9 KiB | 9,5 MB |
| **Biologia Vol. 1** (PDF digitalizado, `87,08 MiB`, 299 p.) | Frio | **8.784,1 ms** | 8.043,8–10.977,4 (`906,9 ms`) | 107,6 ms | 25,0 ms | 190 (`175`) | 178.851,2 KiB* | 9,5 MB |
| **Biologia Vol. 1** | Quente | **8.554,1 ms** | 8.428,4–9.024,3 (`179,2 ms`) | 95,5 ms | 26,3 ms | 190 (`175`) | 178.851,2 KiB* | 9,5 MB |

*\*Nota técnica sobre a soma de `content-length`: o total reportado inclui a resposta `HEAD` (que informa o tamanho total do arquivo `89.167 KiB` no cabeçalho `Content-Length` sem corpo) somado aos `175` chunks `Range 206` (~`87,1 MiB` de payload real transferido).*

### 2.3 Gargalos Identificados no Código e no Baseline

1. **Transferência integral em PDFs mal/não linearizados (`Biologia Vol. 1`):** Mesmo com `disableStream: true`, `disableAutoFetch: true` e `rangeChunkSize: 524288`, `Biologia Vol. 1` disparou **`175` requisições `Range 206`** (100% do arquivo) antes de pintar a página 1 (`8,78 s` frio / `8,55 s` quente). Como `/api/books/{id}/file` emite `Cache-Control: private, no-cache`, o navegador revalida/baixa todos os chunks novamente no quente.
2. **Busca desnecessária da página 1 ao abrir em página avançada (`reader.js:5145`):** `const firstPage = await pdfDoc.getPage(1)` é executado mesmo quando o leitor vai abrir diretamente na página salva `N` (ex.: pág. 142), gerando chunks extras desnecessários.
3. **Sem teto de `devicePixelRatio` no canvas (`reader.js:793` e `955`):** Em tablets Android/iPad com `DPR = 2.5–3.0` e zoom elevado, o canvas pode alocar dezenas de megabytes de bitmap por página, elevando risco de pressão de memória/OOM em tablets.
4. **Sobrecarga de UI e CSS legado:** `reader.html` carrega o `style.css` monolítico inteiro (`6.935` linhas, compartilhado com a biblioteca clássica) e renderiza `17+` controles simultâneos na barra superior, além de duplicar controles entre cabeçalho e `#tablet-dock-toolbar` no tablet retrato (`768×1024`).

### 2.4 Situação Atual do QPDF e Hipóteses de Ganho

- **Estado atual:** `document_optimization_service.py` está implementado e **desativado por padrão (`mode = "disabled"`)**, mantendo 100% dos arquivos originais intocados (`/app/books:ro`) e gravando derivados apenas em `<DATA_DIR>/optimized/pdf/` com `qpdf 12.2.0`, isolamento via `scripts/bounded_exec.py` (sem `preexec_fn`, `RLIMIT_AS`/`RLIMIT_CPU`), guarda anti-regressão (> +15%) e pinagem imutável por sessão (`?rep=<rep_id>`).
- **Hipóteses reais para validar na implementação da Fase 13.9 (antes de qualquer ativação):**
  - *H1 (Linearização real `qpdf --linearize`):* Em `Biologia Vol. 1`, reescrever a tabela `xref` e os objetos da página 1 no início do arquivo deve reduzir as `175` requisições `Range 206` para `~3–6` chunks na abertura (`< 2 s` em vez de `8,8 s`), mantendo originais intocados.
  - *H2 (Pular `getPage(1)` ao abrir em página `N`):* Reduzir 1–2 chunks e ~150–300 ms ao retomar leituras no meio de livros extensos.
  - *H3 (Teto adaptativo de DPR `Math.min(dpr, 2)` + cache de renderização de 1 página adjacente):* Reduzir pico de RAM em tablets sem perda perceptível de nitidez e baixar `next_page_ms` de ~70–100 ms para `< 30 ms`.

---

## 3. Captura do Estado Atual e Propostas Visuais Isoladas

### 3.1 Screenshots do Estado Atual (Staging Real — `~/lectoria_screenshots/p139_1_current_readers/`)

Capturados 10 screenshots reais (todos com `overflow = false`), evidenciando visualmente os problemas levantados:
- **PDF textual (`As Leis`):** `01_pdf_textual_desktop_1366.png`, `02_pdf_textual_tablet_portrait_768.png`, `03_pdf_textual_tablet_landscape_1024.png`, `04_pdf_textual_mobile_390.png` — barra superior densa no desktop e controles duplicados entre cabeçalho e dock lateral no tablet `768×1024`.
- **PDF digitalizado pesado (`Biologia Vol. 1`):** `05_pdf_heavy_desktop_1366.png`.
- **EPUB (`A peste`):** `06_epub_desktop_1366.png`, `07_epub_tablet_portrait_768.png`, `08_epub_mobile_390.png` — exibe indicador quebrado `Pág. [1] / %` no cabeçalho e área vazia sem orientação em seções iniciais sem texto.
- **Anotações e Caderno (`Realismo Capitalista`):** `09_pdf_annotations_drawer_desktop_1366.png`, `10_pdf_annotations_tablet_landscape_1024.png` — cabeçalho do Caderno excessivamente denso antes do primeiro item e pluralizações artificiais (`item(s)`, `conceito(s)`).

### 3.2 Proposta Unificada Definitiva (Poda Rigorosa, Zero Ruído e Dois Protótipos por Formato)

Após revisão do estado atual e descarte das 3 variantes intermediárias (A/B/C), foi consolidada uma **proposta unificada definitiva** em `docs/v1.11.0/proposals/reader-13.9.1/`, dividida em dois protótipos realistas e navegáveis:
- [`unified-pdf-reader.html`](proposals/reader-13.9.1/unified-pdf-reader.html) — Leitor PDF técnico/diagramado, ajuste de largura, modo Estudo/Caneta ancorado sob demanda, painel recolhível (`Caderno / Sumário / Marcadores / Busca`) e demonstração de `visualViewport`.
- [`unified-epub-reader.html`](proposals/reader-13.9.1/unified-epub-reader.html) — Leitor EPUB com mancha editorial de 60–68 caracteres, popover de Aparência com controles reais (tema, fonte, tamanho, entrelinha, margens), menu contextual limpo de seleção e indicador de capítulo.
- [`unified-reader.css`](proposals/reader-13.9.1/unified-reader.css) — Folha editorial plana nos 3 temas (**Claro**, **Sépia** e **Escuro**), sem inversão cromática de imagens, **zero emojis nativos** (100% ícones SVG uniformes com `stroke-width: 1.6`), zero cápsulas flutuantes com sombras pesadas, zero pílulas neon e zero botões flutuantes sobre o texto.

#### Plano de Poda Rigorosa dos Controles Atuais

| Superfície anterior (`static/reader.html`) | Destino na Proposta Unificada | Ganho direto |
| :--- | :--- | :--- |
| `17+` botões permanentes na barra superior desktop (miniaturas, 7 botões EPUB, 3 modos, select camadas, busca, marcador, caderno, 2 modos view, 4 zoom, tema, download, atalhos) | **Barra superior plana (`44px`)** com Voltar, título curto da obra e **3 ícones SVG finos**: *Buscar*, *Sumário/Caderno* e *Aparência/Mais*. | Redução de > 80% do ruído visual permanente; zero duplicação em tablet. |
| `#tablet-dock-toolbar` permanente + barra inferior mobile espessa | Eliminado como barra duplicada; **rodapé mínimo integrado (`36px`)** com trilho fino de progresso em terracota (`2px`) + marcadores de anotações no próprio trilho. Toque no centro recolhe topo e rodapé (**Modo Foco**). | Mais de 90% da tela dedicada à página em `390×844` e `360×800`, sem exigir zoom out. |
| `#drawing-toolbar` flutuante + botões soltos | **Barra ancorada sob demanda (`40px`)** no **Modo Estudo / Caneta** (caneta, marca-texto, borracha, 3 cores, desfazer, fechar), ativada manualmente ou automaticamente por `pointerType === 'pen'` com *palm rejection*. | Zero sobreposição sobre o centro do documento e ergonomia limpa em tablet. |
| 3 drawers separados (`#thumbnails-drawer`, `#toc-drawer`, `#annotations-drawer`) com múltiplas faixas de filtros empilhados | **Painel único recolhível** com seletor simples (`Caderno · Sumário · Marcadores · Busca`): painel lateral de `316px` em `>= 1024px` (sem esmagar a página) e gaveta inferior limpa em `<= 1023px` (`768px` e `390px`). | Sem múltiplas linhas de abas nem obstrução em mobile/tablet retrato. |

#### Arquitetura de Compatibilidade com Zoom Nativo (`visualViewport`) e Coordenadas `[0..1]`

1. **Convivência com pinch-to-zoom nativo do navegador:**
   - Monitoramento de `window.visualViewport` (`resize` e `scroll`). Quando `visualViewport.scale > 1.05` (usuário aplicou pinça nativa no mobile ou tablet), o leitor entra automaticamente em **Modo Foco**, recolhendo topo e rodapé para que barras fixas nunca cresçam desproporcionalmente nem invadam a área útil da página.
   - Em dispositivos touch, o gesto de pinça no viewport não bloqueia a fluidez do navegador; ao encerrar o zoom ou tocar no centro em escala `1.0`, os controles reaparecem de forma discreta.
2. **Alinhamento geométrico imune a zoom (`canvas` + `SVG`):**
   - Destaques (`highlights.rects_json`) e desenhos (`page_drawings.strokes_json`) permanecem 100% persistidos em coordenadas normalizadas `[0.0..1.0]` relativas ao container da página (`.page-container`).
   - O `<svg>` de desenho utiliza `viewBox` isotrópico proporcional ao aspect ratio da página (`0 0 1000 vbHeight`), acompanhando exatamente o tamanho CSS da página tanto em zoom nativo (`visualViewport`) quanto em re-renderização do PDF.js (`Largura / Página / %`), sem qualquer desvio ou perda de compatibilidade com anotações antigas.
3. **Preservação de imagens nos 3 temas:**
   - No EPUB, **Claro**, **Sépia** e **Escuro** estilizam diretamente fundo e tipografia. No PDF, alteram a moldura externa e oferecem papel levemente aquecido sem jamais aplicar `filter: invert()` sobre o `<canvas>`, preservando fotografias, gráficos e diagramas técnicos.

#### Screenshots da Proposta Unificada (`~/lectoria_screenshots/p139_1_unified/`)

Capturados **12 screenshots** nos 3 temas (Claro, Sépia e Escuro) em Desktop (`1366×900`), Tablet (`768×1024` e `1024×768`) e Mobile (`390×844`), além de validação adicional em `360×800` — **todos com `overflow = false`**:
- **PDF:** `01_pdf_dark_desktop_1366.png`, `02_pdf_dark_pen_panel_desktop_1366.png`, `03_pdf_sepia_tablet_landscape_1024.png`, `04_pdf_light_tablet_portrait_768.png`, `05_pdf_dark_mobile_390.png`, `06_pdf_dark_pen_mobile_390.png`.
- **EPUB:** `07_epub_sepia_desktop_1366.png`, `08_epub_light_appearance_desktop_1366.png`, `09_epub_dark_tablet_portrait_768.png`, `10_epub_sepia_tablet_landscape_1024.png`, `11_epub_light_mobile_390.png`, `12_epub_dark_mobile_390.png`.

---

## 4. Plano de Migração Segura para a Fase 13.9 (Após Aprovação)

1. **Zero quebra de dados:** Manter `SCHEMA_VERSION = 15` (nenhuma migração destrutiva necessária); preservar integralmente `rects_json` `[0..1]`, `strokes_json` `[0..1]`, `epub_cfi`, `visibility` privada por padrão e URLs `/reader/{id}#page=N` / `#cfi=...`.
2. **Modularização zero-build (`DEC-01`):** Extrair `static/js/reader.js` (`5.231` linhas) em módulos ES nativos sob `static/js/v2/reader/` (`engine-pdf.js`, `engine-epub.js`, `annotations-layer.js`, `drawing-pen.js`, `notebook-panel.js`, `toolbar-shell.js`) e CSS dedicado `static/css/v2/reader.css`, sem carregar `style.css` legado.
3. **Novas capacidades prioritárias:** Sumário PDF (`pdfDoc.getOutline()`), busca textual EPUB, modo foco com auto-hide + integração `visualViewport`, *palm rejection* real via `PointerEvent.pointerType === 'pen'`, teto de DPR em tablets e benchmark controlado de `qpdf --linearize` em `Biologia Vol. 1` (mantendo desativado por padrão até validação).
4. **Validação:** Preservar 100% dos testes E2E existentes do leitor (destaques, notas, desenhos, EPUB CFI, Atlas, clubes) e adicionar regressões de tablet/mobile (`360px`, `390px`, `768px`, `1024px`), teclado e desempenho comparadas contra este baseline.

---

## 5. Aguardando Aprovação Visual do Proprietário

**Nenhuma alteração foi feita nos leitores ativos.** Solicita-se a revisão dos protótipos unificados (`docs/v1.11.0/proposals/reader-13.9.1/unified-pdf-reader.html` e `unified-epub-reader.html`) e dos 12 screenshots (`~/lectoria_screenshots/p139_1_unified/`) para aprovação visual explícita antes de iniciar a implementação da Fase 13.9.
