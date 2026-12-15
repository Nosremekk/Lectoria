# Lectoria v1.11.0 — Fase 13.6: Página Bibliográfica da Obra (`/book/:id`)

## 1. Checkpoint e Governança

- **Branch base**: `product/v1.11.0-phase-13.5-home-libraries-search` (`40779e3`)
- **Branch da Fase 13.6**: `product/v1.11.0-phase-13.6-work-detail-page`
- **Versão mantida**: `APP_VERSION = 1.10.0` (sem bump de release), `SCHEMA_VERSION = 14` (sem nova migração destrutiva).
- **Arquitetura preservada**: FastAPI + SQLite WAL + ES Modules nativos + CSS modular, sem frameworks JS nem etapa de build Node.js.
- **Isolamento de ambiente**: Nenhuma alteração em produção (`lectoria` em `127.0.0.1:8765`, imagem `sha256:a852960374457cf518af22ac5f8b72ec6244d6c1e59af30c62c715a85aff1769`), backups oficiais, Tailscale, firewall ou sudoers.

---

## 2. Observações Registradas no Roadmap (Fases 13.5 e 13.8)

Antes da implementação de `/book/:id`, foram registradas em [docs/v1.11.0/12-implementation-roadmap.md](12-implementation-roadmap.md) (commit `b8a8673`):

- **Acabamento visual pós-13.5** (para fases de acabamento/polimento): fileiras horizontais com navegação por setas/gestos na página inicial, preservação da grade convencional em Bibliotecas, composições de capas para séries, representação mais informativa de autores sem serviços externos, compactação do cabeçalho mobile, controle segmentado Grade/Lista, contraste dos menus contextuais e truncamento do placeholder do filtro de autores.
- **Revisão bibliográfica (Fase 13.8)**: evidências reais observadas no acervo de 193 livros (89 obras sem classificação, entidades de autores compostas, capitalização inconsistente, títulos com sufixos/prefixos ruidosos, além do achado adicional observado na Fase 13.6 em *Apostila MED 1 Completa* com `edition = "edição reservados"` e sinopses EPUB contendo marcação HTML bruta).

---

## 3. Implementação da Página Bibliográfica (`/book/:id`)

### 3.1 Backend ([bibliographic_service.py](../../bibliographic_service.py))
Enriquecimento de `get_work_detail(work_id, user_id, user_role)` com consultas em lote (zero N+1) mantendo isolamento estrito por usuário e por `source_id` autorizado:

- **Obra**: `subtitle`, `synopsis`, `document_kind`, `authors` com `role` (`author`, `coauthor`, `translator`, `editor`, `organizer`, `illustrator`, `contributor`), `categories` e `subcategories`.
- **Edições e Arquivos**: distinção explícita **Obra → Edição → Arquivo**, expondo por arquivo `format`, `filesize`, `page_count`, `progress_percent`, `is_completed`, `highlights_count`, `notes_count` e `bookmarks_count`.
- **Série e Volumes (`series_volumes`)**: volumes ordenados da série (quando há `>= 2` volumes acessíveis ao usuário), com marcação `is_current` e navegação direta para o volume anterior/próximo.
- **Estado pessoal (`personal`)**: `active_book_id`, `current_page`, `page_count`, `progress_percent`, `is_completed`, `is_favorite`, `want_to_read`, `collections` (com `contains_book`) e totais pessoais de destaques, notas e marcadores.

### 3.2 Frontend Editorial ([work-detail.js](../../static/js/v2/views/work-detail.js), [components.css](../../static/css/v2/components.css), [responsive.css](../../static/css/v2/responsive.css))
- **Hero editorial**: capa nítida em proporção 2:3 (`GET /api/books/{id}/cover?variant=detail`), título serifado, subtítulo, autores navegáveis com papel, chips de categorias/subcategorias navegáveis e badge da série/volume.
- **Ações principais e pessoais**:
  - CTA primário contextual (*Ler agora* / *Continuar leitura* / *Reler obra*) abrindo `/reader/{book_id}` no arquivo selecionado.
  - Card de progresso individual por arquivo (página atual, percentual, barra de progresso e contagem pessoal de destaques/notas/marcadores).
  - *Favoritar* e *Quero ler* via `PUT /api/books/{id}/reviews/me` (corrigido também em `static/js/v2/library-shell.js` após detecção em E2E).
  - Painel inline de *Coleções* (`POST /api/collections/{id}/books` e `DELETE /api/collections/{id}/books/{book_id}`).
  - *Baixar original* (`/api/books/{id}/file?download=1`).
- **Seletor de Edições e Arquivos**: alternância limpa entre edições (incluindo idioma, tradução, editora, ano e ISBN-13) e listagem individual dos arquivos físicos (PDF/EPUB), preservando progresso e anotações por arquivo.
- **Estados incompletos honestos**: ausência de sinopse, autoria, ISBN ou categoria é exibida sem dados inventados.
- **Sanitização segura de sinopses EPUB**: detectada durante a inspeção visual real de *A peste* (Albert Camus), cuja descrição continha tags `<p>`, `<div>`, `<em>` e `<hr>`. Implementada função `parseSynopsisParagraphs()` sem uso de `innerHTML` (100% compatível com CSP `enforce` e livre de XSS), renderizando parágrafos limpos via `textContent`.

---

## 4. Validação Automatizada

| Suíte | Resultado | Observação |
| :--- | :--- | :--- |
| Testes unitários e integração (`pytest --ignore=tests/e2e -q -rs`) | **379 aprovados, 2 ignorados, 0 falhas** | Os 2 testes ignorados (`test_v192_docker_auto_update_integration.py` e `test_v192_docker_hardening_integration.py`) requerem Docker Engine no host local e rodam no CI (`ubuntu-latest`). O runtime endurecido real foi verificado diretamente no contêiner `lectoria-p134-staging`. |
| Testes E2E completos (`pytest tests/e2e -q`) | **59 aprovados, 0 falhas** | Inclui `tests/e2e/test_v1110_phase136_work_detail_e2e.py` em Chromium headless com CSP `enforce`, desktop `1366×900` e mobile `390×844`. |
| Revalidação E2E após `parseSynopsisParagraphs` | **1 aprovado, 0 falhas** | `tests/e2e/test_v1110_phase136_work_detail_e2e.py` (5,05 s). |

---

## 5. Validação no Ambiente Isolado de Staging na VPS

- **Checkpoint recuperável**: `/srv/nosreme/lectoria-p134-staging/checkpoints/pre_p136/` (`lectoria.db` 7,0 MB via SQLite Online Backup API + `compose.yaml`).
- **Contêiner atualizado**: exclusivamente `lectoria-p134-staging` (`127.0.0.1:18765`), com hardening preservado (`RO=true`, `Mem=768MiB`, `User=1000:1000`, `CapDrop=[ALL]`, `Status=running`, `Health=healthy`).
- **Consumo medido na VPS**:
  - `lectoria-p134-staging`: `CPU=0.21%`, `MEM=52.89 MiB / 768 MiB`
  - `lectoria` (produção): `CPU=0.20%`, `MEM=144.1 MiB / 768 MiB`, `v1.10.0`, `healthy` e intocada.
- **Higiene pós-validação**: todas as sessões temporárias de staging foram removidas (`SESSIONS_AFTER = 0`) e o túnel SSH temporário encerrado.

### 5.1 Desempenho Real de `/book/:id` (Acervo Real — 193 Livros)

#### Latência direta no host da VPS (`127.0.0.1:18765`, sem overhead de túnel)

| Obra real | `/api/v2/books/{id}/association` (mediana 5x) | Payload JSON | `/api/books/{id}/cover?variant=detail` (mediana 5x) | Tamanho / Tipo da Capa |
| :--- | :--- | :--- | :--- | :--- |
| *As Leis* (Platão, progresso 59,3%) | **7,37 ms** (min 6,13 / max 28,78) | 2,5 KB | **8,90 ms** | 56,8 KB (`image/webp`, 600×848) |
| *História da Filosofia vol 2* (série 4 vols.) | **6,52 ms** (min 6,44 / max 49,84) | 3,3 KB | **9,24 ms** | 2,4 KB (`image/svg+xml`) |
| *A peste* (Albert Camus, sinopse longa + ISBN) | **7,54 ms** (min 6,40 / max 49,07) | 5,6 KB | **6,99 ms** | 55,8 KB (`image/webp`, 600×925) |

#### Carregamento completo da página no Chromium (via túnel temporário, cache frio)

- **Requisições HTTP por carregamento frio**: **22 requisições** (HTML + CSS modular + ES Modules + API + capa `variant=detail`).
- **Transferência total**: **167 KB – 223 KB** por página.
- **Erros de console / página / HTTP >= 400**: **0** em todas as 9 capturas.
- **Overflow horizontal (`scrollWidth > innerWidth`)**: **`false`** em todos os testes desktop (`1366×900`) e mobile (`390×844`).

### 5.2 Screenshots Reais Capturados (`/home/vini/lectoria_screenshots/p136_real_staging/`)

1. `01_work_progress_complete_1366.png` — *As Leis* (Platão) com progresso real (`Página 268 de 452 (59%)`) e CTA *Continuar leitura*.
2. `02_work_rich_metadata_1366.png` — *A peste* (Albert Camus) com capa real WebP, categorias/subcategoria e evidência da sinopse EPUB com HTML (corrigida localmente em seguida com `parseSynopsisParagraphs`).
3. `03_work_series_volumes_1366.png` — *História da Filosofia vol 2* com capa editorial SVG, ficha bibliográfica completa (Paulus, 2003, ISBN-13), arquivos e faixa de série com 4 volumes + botão `Próximo: Vol. 3 →`.
4. `04_work_incomplete_metadata_1366.png` — *Apostila MED 1 Completa* demonstrando estado honesto sem autoria nem sinopse (zero campos inventados) e registrando evidência para a Fase 13.8.
5. `05_work_collections_panel_1366.png` — Vista de ações pessoais e coleções em *As Leis*.
6. `06_work_editions_section_1366.png` — Seção inferior de *A peste* (Edições e arquivos).
7. `07_work_mobile_390.png` — *As Leis* em mobile `390×844` (capa centralizada, CTA full-width, barra inferior limpa).
8. `08_work_series_mobile_390.png` — *História da Filosofia vol 2* (página completa) em mobile `390×844` com volumes da série empilhados.
9. `09_work_incomplete_mobile_390.png` — *Apostila MED 1 Completa* em mobile `390×844`.

---

## 6. Encerramento e Aprovação Visual

A Fase 13.6 foi **aprovada visualmente pelo proprietário**, com o registro dos itens abaixo:

- **Correção `parseSynopsisParagraphs()` no staging**: aplicada localmente no commit `67ae08d` (posterior ao build de staging `9a1b0da`); será implantada e confirmada visualmente em *A peste* na atualização isolada do staging da Fase 13.7.
- **Itens de acabamento visual registrados para fase posterior (não bloqueantes)**:
  - Melhor aproveitamento do espaço ao lado da capa.
  - Hierarquia mais clara entre ações primárias e secundárias.
  - Uso de ícones acessíveis para ações secundárias.
  - Sinopses com largura confortável de leitura e expansão opcional.
  - Ficha bibliográfica mais compacta.
  - Capas dos volumes na navegação de séries.
  - Compactação das ações e do cabeçalho no mobile.
  - Revisão das interações de coleções e seleção de edições.

`PHASE_13_6_APPROVED`
