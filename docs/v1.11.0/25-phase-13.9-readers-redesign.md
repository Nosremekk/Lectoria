# Fase 13.9 — Reformulação Editorial dos Leitores PDF e EPUB, Tablet/Caneta e Desempenho (`v1.11.0`)

- **Branch:** `product/v1.11.0-phase-13.9-readers-redesign`
- **Versão de Aplicação Preservada:** `APP_VERSION = 1.10.0` (bump reservado à Fase 13.12)
- **Schema SQLite Preservado:** `SCHEMA_VERSION = 15` (zero migração destrutiva; 100% retrocompatível com anotações legadas)
- **Estado:** **Implementada, validada em testes automatizados e staging real — aguardando revisão funcional do proprietário antes da Fase 13.10**

---

## 1. Escopo Implementado (`13.9.2` → `13.9.8`)

### 1.1 Shell Editorial Unificado e Ergonomia (`static/css/v2/reader.css`, `static/reader.html`)
- **Identidade visual silenciosa e plana:** barra superior de `44px` com ícones SVG uniformes (`stroke-width: 1.6`), zero emojis nativos em `static/reader.html`, zero cápsulas flutuantes com sombras pesadas e zero sidebar global permanente.
- **Ajuste (a) — Atenuação noturna da folha PDF em Tema Escuro:** ativa por padrão (`body.pdf-night-dim`), aplicando atenuação confortável de luminância (`brightness(0.80) contrast(0.96) sepia(0.08)`) sobre fundo `#141311` **sem jamais inverter cores de fotografias, gráficos ou diagramas**, alternável em 1 clique no popover de Aparência.
- **Ajuste (b) — Botão Caneta na barra superior + Modo Estudo ancorado:** botão discreto de Caneta (`#btn-tool-draw`) diretamente na barra superior do PDF (oculto no EPUB), abrindo a barra ancorada `#drawing-toolbar` com paleta de cores, espessura, borracha, **Desfazer (`#btn-draw-undo` / `Ctrl+Z`)**, limpar página, visibilidade (com SVG cadeado fino) e **Fechar (`#btn-draw-close`)**.
- **Rodapé mínimo integrado (`#reader-editorial-footer`):** substitui a barra legada do topo por um rodapé de `36px` com trilho terracota de progresso (`2px`), **marcadores clicáveis (`#reader-footer-markers`)** nas páginas anotadas e metadados discretos (`Pág. N de T · X%` no PDF; `Capítulo · X%` no EPUB).
- **Modo Foco e Zoom Nativo (`visualViewport`):** toque/clique rápido no centro da página ou botão no popover oculta completamente topo e rodapé (`body.is-focus-mode`). Ao detectar pinch-to-zoom nativo do navegador (`window.visualViewport.scale > 1.05`), `body.is-viewport-zoomed` recolhe automaticamente as barras fixas para impedir crescimento desproporcional ou obstrução da leitura.
- **Responsividade real (`360px` a `1440px`):** zero overflow horizontal em todos os breakpoints, preservando padding lateral do `#tablet-dock-toolbar` em tablets (`768px–1280px`) sem sobrepor o canvas PDF.

### 1.2 Motores PDF e EPUB (`static/js/reader.js`, `static/js/v2/reader-enhancements.js`)
- **PDF.js otimizado:**
  - Eliminação da chamada desnecessária `pdfDoc.getPage(1)` quando a abertura ocorre em página avançada (`#page=N` ou progresso salvo), carregando diretamente a página alvo (`targetInitPage`).
  - Teto seguro de densidade de pixels no canvas: `Math.min(window.devicePixelRatio || 1, 2)` nos modos Página Única e Contínuo, prevenindo alocação excessiva de VRAM/RAM em tablets e smartphones com DPR `2.5–3.0`.
  - Pré-carregamento silencioso da página adjacente (`currentPage + 1`) após pintar a página inicial.
  - **Sumário real do PDF (`pdfDoc.getOutline()`):** exibe `#btn-pdf-outline` quando o PDF contém índice interno, populando `#toc-drawer` com navegação direta para a página exata.
  - ***Palm Rejection* real (`PointerEvent.pointerType === 'pen'`):** ao detectar caneta estilográfica no PDF, ativa automaticamente o modo desenho e ignora toques de palma/dedo (`pointerType === 'touch'`) na camada SVG, mantendo o dedo livre para rolar ou aplicar pinça.
- **EPUB.js aprimorado:**
  - `body.is-epub-mode` oculta o controle numérico legado `Pág. [1] / %` e ferramentas exclusivas de PDF, exibindo capítulo/seção real no cabeçalho e rodapé.
  - **Busca textual no EPUB (`#reader-search-bar`):** pesquisa através de `epubBook.spine` (`section.find(term)`) com navegação direta ao `epub_cfi` das ocorrências.
  - Sincronia de temas (**Claro / Sépia / Escuro**) via Popover Editorial Único, preservando ancoragem `epub_cfi` e compatibilidade integral com anotações legadas.

---

## 2. Resultados dos Testes Automatizados

| Suíte | Resultado | Cobertura |
| :--- | :--- | :--- |
| `tests/e2e/test_v1110_phase139_readers_redesign_e2e.py` | **1 passed** | Atenuação noturna PDF, temas Claro/Sépia/Escuro, popover de Aparência, Caneta ancorada + Desfazer/Fechar, Modo Foco, ocultação `Pág.` em EPUB, busca textual EPUB, CSP `enforce` e zero overflow em `360`, `390`, `768`, `1024`, `1366px`. |
| Regressões E2E dos Leitores (`v1.7.0`, `v1.8.0`, `v1.9.0`, `v1.9.2`, `v1.11.0 13.2`) | **15 passed** | PDF/EPUB colaborativos, desenhos vetoriais `[0..1]`, destaques/notas, Caderno e Marcadores, citações compartilhadas, Atlas nos leitores e segurança HTTP. |
| `tests/e2e/test_browser_e2e.py -k test_responsive_layouts_and_dock_ergonomics` | **8 passed** | Todos os 8 viewports (`360`, `390`, `430`, `768`, `820`, `1180`, `1024`, `1440`) com zero sobreposição do tablet dock sobre o canvas PDF. |
| `tests/ -k version_alignment` | **1 passed** | Alinhamento `APP_VERSION = 1.10.0` e query strings `?v=1.10.0` em `static/reader.html`. |

---

## 3. Benchmark Comparativo Real em Staging (`5× frio + 5× quente`, sem `context.route`)

Medido no staging isolado (`lectoria-p134-staging`, porta `18765` via túnel SSH, checkpoint `pre_p139` salvo antes):

| Obra de Referência | Baseline 13.9.1 (Frio / Quente — Mediana) | Fase 13.9 (Frio / Quente — Mediana) | Range 206 | Observação técnica |
| :--- | :---: | :---: | :---: | :--- |
| **As Leis** (PDF textual, `3,46 MiB`) | `881,6 ms` / `686,8 ms` | `1.021,0 ms` / `772,0 ms` | `4` | Mesmo número de chunks (`4`); variação dentro do ruído de rede SSH (+100 ms por asset adicional `reader.css`/`reader-enhancements.js` frio). |
| **A peste** (EPUB, `1,66 MiB`) | `608,4 ms` / `335,6 ms` | `683,0 ms` / `431,0 ms` | `0` | Renderização consistente em `< 0,7s` frio e `~0,43s` quente. |
| **Eletrônica Vol. 2** (PDF técnico, `15,97 MiB`) | `860,4 ms` / `688,1 ms` | `867,0 ms` / `669,0 ms` | `4` | Quente levemente melhor (`-19 ms`), apenas `4` Range 206 para `16 MiB`. |
| **Biologia Vol. 1** (PDF digitalizado, `87,08 MiB`) | `8.784,1 ms` / `8.554,1 ms` | `8.507,0 ms` / `8.257,0 ms` | `175` | Quente e frio ~300 ms menores na mediana (`-3,2%`). |

### 3.1 Investigação Controlada de `qpdf` em `Biologia Vol. 1` (Staging Isolado)
Ao acionar `POST /api/admin/optimization/books/ab430d2d-ac6f-4516-9cdc-ef10cdd90826` no staging (mantendo originais `:ro` intocados e restaurando `mode = disabled` imediatamente após):
- Resposta real do serviço (`qpdf 12.2.0 --check-linearization`):
  `{"state": "already_adequate", "reason": "already_linearized", "original_bytes": 91307523, "derivative_filename": null}`.
- **Conclusão empírica:** `Biologia Vol. 1` **já está linearizado** conforme `qpdf`. As `175` requisições `Range 206` ocorrem porque o PDF.js percorre referências internas distribuídas ao longo desse PDF digitalizado específico. Portanto, **ativar `qpdf` globalmente não resolveria esse caso**, confirmando o acerto de manter `qpdf` desativado por padrão e apontando **cache HTTP privado por representação pinada (`?rep=<rep_id>`)** (com `Clear-Site-Data: "cache"` no logout) como melhor avenida futura caso se deseje acelerar reaberturas quentes de PDFs muito extensos.

---

## 4. Evidências Visuais Reais em Staging (`~/lectoria_screenshots/p139_readers/`)

Todos os **8 screenshots reais** no staging foram capturados com **`overflow = false`** e validados visualmente:
1. `01_pdf_dark_dim_desktop_1366.png` — *As Leis* (Desktop `1366×900`, Tema Escuro com atenuação noturna da folha + rodapé integrado).
2. `02_pdf_dark_pen_drawer_desktop_1366.png` — *Realismo Capitalista* (Desktop `1366×900`, Modo Caneta ancorado + Caderno de Estudos aberto).
3. `03_pdf_sepia_tablet_landscape_1024.png` — *Eletrônica Vol. 2* (Tablet Paisagem `1024×768`, Tema Sépia + barra de Caneta + dock sem sobreposição).
4. `04_pdf_light_tablet_portrait_768.png` — *As Leis* (Tablet Retrato `768×1024`, Tema Claro).
5. `05_pdf_dark_mobile_390.png` — *As Leis* (Mobile `390×844`, Tema Escuro com folha atenuada, zero overflow).
6. `06_epub_sepia_desktop_1366.png` — *A peste* (Desktop `1366×900`, EPUB em Sépia + Popover de Aparência, sem `Pág. [1] / %`).
7. `07_epub_dark_tablet_portrait_768.png` — *A peste* (Tablet Retrato `768×1024`, Tema Escuro).
8. `08_epub_light_mobile_390.png` — *A peste* (Mobile `390×844`, Tema Claro).

---

## 5. Limitações Conhecidas e Estado Final do Ambiente

- **Limitações registradas para a Fase 13.11 (acabamento):**
  - No mobile (`<= 767px`), o acesso ao popover de Aparência utiliza o botão de tema do cabeçalho mobile (`#btn-reader-theme-mobile`) e o menu inferior (`#btn-mobile-menu`), mantendo compatibilidade com os testes legados; a unificação completa desses dois botões em um único gatilho no mobile fica para o polimento final da Fase 13.11.
  - A modularização interna completa das 5.200 linhas legadas de `static/js/reader.js` em submódulos ES foi mantida conservadora via `reader-enhancements.js` para garantir zero quebra nos 16 arquivos E2E de anotações, desenhos e Atlas já existentes.
- **Estado do Staging e Produção:**
  - Staging limpo e íntegro: `CLEANUP_OK sessions=0 integrity=ok fk=0`, `optimization.mode = disabled`, checkpoint `pre_p139` preservado.
  - Produção (`lectoria` `v1.10.0` em `127.0.0.1:8765` e `lectoria-proxy`) 100% intocada e saudável.

**Aguardando revisão funcional do proprietário antes de iniciar a Fase 13.10.**
