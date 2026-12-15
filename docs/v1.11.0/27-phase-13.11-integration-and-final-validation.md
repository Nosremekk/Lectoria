# Fase 13.11 — Integração, Polimento Visual e Validação Final (`v1.11.0-rc`)

**Branch:** `product/v1.11.0-phase-13.11-final-validation`  
**Versão em desenvolvimento:** `APP_VERSION = 1.10.0` *(bump para `1.11.0` reservado exclusivamente à Fase 13.12)*  
**Schema SQLite:** `v15` (migração validada integralmente a partir do banco real `v13` de produção)  
**Produção (`lectoria` v1.10.0 + `lectoria-proxy`):** Intocada e saudável durante toda a validação

---

## 1. Comparativo Integrado — Antes (`v1.10.0`) × Depois (`v1.11.0-rc`)

| Eixo | `v1.10.0` (Produção Atual) | `v1.11.0-rc` (Validado em Staging) |
| :--- | :--- | :--- |
| **Arquitetura Frontend** | Shell único monolítico (`app.js`) | 3 shells independentes (`index.html`, `reader.html`, `admin.html`), ES Modules nativos (zero-build), roteamento History API, módulos com hash imutável `/static/m/<tree_hash>/` |
| **Modelo Bibliográfico (`SQLite`)** | `Schema v13` (tabela plana `books`) | `Schema v15` (`works`, `editions`, `authors`, `series`, `publishers`, `libraries`, `bibliographic_change_history`, `cover_history`, `import_jobs`), preservando 100% de `books.id` e anotações |
| **Identificação e Qualidade** | Google Books sem backoff, autores-software (`Adobe InDesign`), `0 ms` falso em métricas | BrasilAPI + Crossref + Open Library + Google Books com backoff 24h, latência real medida, central de diagnóstico em 12 critérios, edição individual/lote reversível e proteção por `manual_lock_fields` |
| **Administração, Capas e Upload Web** | Painel embutido acoplado; sem upload web | Shell `/admin/*` dedicado em 9 áreas 100% em português, Central de Capas reversível (extração PDF/EPUB + upload + WebP), upload web em streaming para bibliotecas gerenciadas (preservando mounts `:ro`) |
| **Leitores PDF e EPUB** | Barra superior poluída (15+ botões), folha branca ofuscante no escuro, `Pág. 1/%` quebrado no EPUB | Barra superior limpa (`44px`, ≤ 5 ícones SVG finos), popovers consolidados (Aparência + Mais Opções), atenuação noturna da folha PDF com 3 níveis de contraste sem inverter imagens, botão Caneta no topo (desktop e mobile) + *palm rejection*, Modo Foco + `visualViewport`, rodapé terracota com marcadores clicáveis, busca textual EPUB e sumário PDF |
| **Meu Espaço, Atlas e Clubes** | Navegação duplicada ("Nossa Biblioteca" separada), barras empilhadas no mobile | Consolidação sob `/me/*`, notas extensas expansíveis no Caderno sem truncamento, Atlas mobile (`390px`) com faixa horizontal única, pluralizações naturais em português |
| **Curadoria Assistida (Staging Real)** | `89` obras sem categoria, `17` autores inválidos, `31` capas fallback, `24` volumes em séries | **`0` obras sem categoria (`100%`)**, **`0` títulos em caixa inconsistente**, `56` volumes em `21` séries, `181/193` capas reais (`93,8%`), originais `:ro` intocados |

---

## 2. Polimento Consolidado Aplicado na Fase 13.11

- **Administração (`/admin/*`):**
  - Tradução de 100% dos termos técnicos residuais (`disabled` → `Desativado`, `completed` → `Concluído`, `duplicate` → `Duplicado`, `extracted` → `Extraída`, `fallback` → `Editorial (fallback)`, `volume_separation` → `Separação de volume`, `healthy`/`available` → `Disponível`).
  - Padronização dos provedores (`BrasilAPI`, `Crossref`, `Google Books`, `Open Library`).
  - Correção de pluralizações artificiais (`1 sessão`, `193 obras`, `2 membros`, `1 conta cadastrada`, `1 arquivo`, `1 evento recente`) em Administração, Meu Espaço, Clubes e Caderno.
  - Alinhamento estável de botões junto a títulos longos (`.v2-file-row`), sidebar sem corte de texto e trilha de auditoria administrativa legível em português.
- **Biblioteca, Ficha da Obra e Meu Espaço:**
  - Proporção consistente (`2:3`, sem esticamento) para `0`, `1`, `2` ou muitos itens em Favoritos e Coleções.
  - Atlas mobile (`390px`) simplificado para uma única faixa horizontal rolável de abas (`subnavH == 0`, `tabsH == 48px`).
  - Notas extensas no Caderno de Estudos com recolhimento/expansão sob demanda (`Expandir nota` / `Recolher nota`) preservando 100% do texto.
  - Largura confortável de leitura (`max-width: 68ch`) para sinopses na ficha `/book/:id`.
- **Leitores (`/reader`):**
  - Remoção de `Sumário` e `Sépia` redundantes do popover de Aparência do EPUB (`#btn-epub-toc` consolidado no menu `Mais Opções`).
  - Botão **Caneta (`✎`)** de 1 toque adicionado diretamente ao cabeçalho mobile do leitor PDF (`#btn-mobile-pen-top`).
- **Staging:** confirmada ausência de fontes/bibliotecas temporárias de teste (`Biblioteca Principal` com `193` obras curadas).

---

## 3. Validação Real de Migração (`Schema 13 → Schema 15`) e Backup/Restore

Executada em diretório temporário isolado na VPS sobre uma cópia online somente-leitura (`sqlite3 ...?mode=ro` + `.backup()`) do banco de produção atual (`6,41 MiB`, `schema 13`) — **zero escrita no banco real de produção e zero alteração no banco curado do staging**:

- **Migração `v13 → v15`:**
  - `migrated_schema = 15`, `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0` violações.
  - Backfill bibliográfico completo: `226` `works` e `226` `editions` gerados.
  - Preservação **100% idêntica** de todos os registros e `books.id`: `books = 238`, `users = 5`, `reading_progress = 68`, `highlights = 6`, `notes = 29`, `page_drawings = 40`, `bookmarks = 0`, `concepts = 5`, `reflections = 1`, `knowledge_links = 6`, `reading_clubs = 1`, `collective_reads = 2`.
- **Ciclo Completo de Backup e Restore:**
  - `backup_service.create_backup()` gerou snapshot consistente (`7.172.096 B`).
  - `backup_service.restore_backup()` restaurou com `integrity = ok`, `fk_violations = 0` e **invalidação obrigatória de sessões** (`sess_before_restore = 4 → sess_after_restore = 0`).
  - Empacotamento `tar.gz` de `/storage/data/imports/` validado e diretório temporário removido ao final.

---

## 4. Resultados Completos da Suíte de Testes (Sem Skips Mascarados)

| Suíte | Comando / Ambiente | Resultado Real |
| :--- | :--- | :---: |
| **Unitários, API, Segurança & Migrações** | `.venv/bin/pytest tests/ --ignore=tests/e2e --ignore=tests/test_v192_docker_* -q` | **`383 passed, 0 failed`** (`6m08s`) |
| **E2E Playwright (`13.2`, `13.5`, `13.6`, `13.7`, `13.8`, `13.9`, EPUB Colab, CSP/HTTP Security)** | `.venv/bin/pytest tests/e2e/test_v1110_* tests/e2e/test_v180_epub_collaborative_e2e.py tests/e2e/test_v192_csp_and_http_security.py -q` | **`8/8 passed`** |
| **Docker Integration — Auto-Update Real** | `sudo bash /srv/nosreme/lectoria-p134-staging/run_p1311_docker_tests.sh` (VPS com Docker Engine) | **`PASSED`** (`test_v192_docker_real_integration_end_to_end`) |
| **Docker Integration — Hardening Non-Root Runtime** | `sudo bash /srv/nosreme/lectoria-p134-staging/run_p1311_docker_tests.sh` (após fix de `SUDO_UID`/`SUDO_GID` no teste) | **`PASSED`** (`test_v192_real_docker_nonroot_and_hardening_runtime`) |
| **Auditoria Documental & Privacidade** | Varredura em `docs/DEPLOYMENT.md`, `README.md`, `.env.example` | **Zero IPs privados, domínios pessoais, segredos ou listas nominais de livros** |

---

## 5. Evidências Finais e Gate de Release (Fase 13.12)

- **8 screenshots finais auditados fora do Git** em `~/lectoria_screenshots/p1311_final/`:
  1. `01_libraries_1366.png` — Biblioteca geral curada.
  2. `02_favorites_1366.png` — Favoritos com proporção consistente.
  3. `03_work_detail_1366.png` — Ficha bibliográfica polida.
  4. `04_admin_overview_ptbr_1366.png` — Visão geral admin 100% em português (`Desativado`, `1 sessão`, `0 Sem classificação`, provedores padronizados).
  5. `05_admin_diagnostics_ptbr_1366.png` — Diagnóstico e auditoria legíveis.
  6. `06_reader_epub_appearance_clean_1366.png` — Popover de Aparência EPUB limpo.
  7. `07_atlas_mobile_390.png` — Atlas mobile com barra única horizontal.
  8. `08_reader_pdf_mobile_pen_390.png` — Leitor PDF mobile com acesso direto à Caneta.
- **Estado final dos ambientes:**
  - Staging (`lectoria-p134-staging`, checkpoint `pre_p1311.db`): `CLEANUP_OK sessions=0 integrity=ok fk=0`, saudável.
  - Produção (`lectoria` `v1.10.0` em `127.0.0.1:8765` + `lectoria-proxy.service`): intocada e saudável.

**Fase 13.11 concluída. Aguardando revisão final do proprietário para autorizar a Fase 13.12 (Publicação da `v1.11.0`).**
