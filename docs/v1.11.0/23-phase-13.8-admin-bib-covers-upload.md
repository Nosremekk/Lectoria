# Fase 13.8 — Administração Independente, Qualidade Bibliográfica, Capas e Upload Web (`v1.11.0`)

- **Branch**: `product/v1.11.0-phase-13.8-admin-bib-covers-upload`
- **Versão de Aplicação Preservada**: `APP_VERSION = 1.10.0` (bump reservado à Fase 13.12)
- **Schema SQLite**: `SCHEMA_VERSION = 15` (migração idempotente `v14 → v15` com backup automático pré-migração)
- **Estado**: `PHASE_13_8_READY_FOR_OWNER_REVIEW`

---

## 1. Encerramento das Correções Obrigatórias da Fase 13.7

Antes da execução da Fase 13.8, todas as regressões apontadas na revisão visual da Fase 13.7 foram corrigidas (commit `e89a650`) e revalidadas em staging real:

- **Dimensionamento consistente de capas**: corrigido em `.v2-book-grid` (`minmax(140px, 230px)`) para Favoritos, Quero ler, Coleções e grades reutilizadas com 0, 1, 2 ou muitas obras.
- **Estado ativo exclusivo na sidebar**: correspondência exata da rota `/me` com `aria-current="page"` único, eliminando a seleção simultânea de *Visão geral* com outras seções.
- **Eliminação da subnavegação duplicada no desktop**: `.v2-me-subnav` oculta no desktop (usando prioritariamente a sidebar) e compactada em barra horizontal rolável no mobile.
- **Compactação mobile do Atlas**: barra de abas em linha única com rolagem horizontal acessível, deixando conteúdo e ações principais visíveis acima da dobra em `390×844`.
- **Itens de polimento pós-13.7**: formalmente registrados na Seção `I` de `docs/v1.11.0/12-implementation-roadmap.md` para a Fase 13.11.

---

## 2. Arquitetura e Entregáveis da Fase 13.8 (`13.8.1` → `13.8.8`)

### 2.1 Schema SQLite v15 (`database.py` e `config.py`)
- `config.py`: `IMPORTS_DIR = DATA_DIR / "imports"`, `MAX_UPLOAD_FILE_BYTES = 250 MiB`, `MIN_FREE_DISK_BYTES = 256 MiB`, `MAX_IMPORT_CONCURRENCY = 1`.
- `database.py` (`_apply_migration_v15`):
  - `library_sources.source_mode` (`DEFAULT 'readonly_external'`) e `library_sources.allow_upload` (`DEFAULT 0`) — garantindo que todas as fontes externas preexistentes permaneçam estritamente somente-leitura.
  - `user_source_permissions.can_upload` (`DEFAULT 0`) — permissão granular de upload separada da leitura (`can_read`).
  - `import_jobs` — fila persistente de importações web (`queued`, `validating`, `processing`, `completed`, `duplicate`, `failed`, `cancelled`).
  - `bibliographic_change_history` — histórico auditável e reversível de edições individuais e em lote.
  - `cover_history` — histórico de capas anteriores para restauração segura.
  - Sanitização defensiva de referências órfãs `ON DELETE SET NULL` em `admin_audit_log` (detectada durante a validação no banco real do staging, onde `admin_audit_log.id=5` referenciava um usuário temporário da Fase 13.4 removido fora de `PRAGMA foreign_keys=ON`).

### 2.2 Serviços Backend Desacoplados
- **`admin_bibliographic_service.py`**:
  - Motor real de diagnóstico cobrindo as **12 classes** bibliográficas (sem regras hardcoded para o acervo pessoal).
  - Listagem administrativa paginada/filtrável por critério de diagnóstico.
  - Edição individual e em lote com prévia (`dry_run`), travamento de campos manuais (`manual_lock_fields`), sincronização completa com `works` / `editions` / `authors` / `series` / `subcategories` preservando `books.id`, progresso e anotações, e reversão via `bibliographic_change_history`.
  - Cálculo real de métricas de armazenamento (`compute_real_storage_metrics()`: `books_bytes`, `covers_size_bytes`, `imports_size_bytes`).
- **`covers_service.py`**:
  - Extração de capa incorporada de EPUB, extração de página específica de PDF (`pdftoppm` / fallback `pypdf`), upload de imagem personalizada com snapshot automático em `cover_history`, restauração da capa anterior e regeneração de derivados WebP — **sem nunca modificar o PDF/EPUB original**.
- **`import_service.py`**:
  - Criação e gestão de destinos gerenciados graváveis (`managed_writable`) dentro de `IMPORTS_DIR` (totalmente compatível com `read_only: true` no container Docker).
  - Upload web em streaming incremental (chunks de `64 KiB`, sem carregar o arquivo inteiro na RAM), offloaded via `run_in_threadpool` para não bloquear o event loop do Uvicorn `--workers 1`.
  - Validação de segurança rigorosa: magic bytes + `pypdf` para PDF; ZIP traversal, symlinks internos e ZIP bomb (`>100x` / limites de descompressão) para EPUB; checagem de limite de tamanho (`413`), espaço livre em disco (`507`), bloqueio de fontes `readonly_external` (`403`), deduplicação por `SHA-256`, publicação atômica sem sobrescrita silenciosa, worker persistente com `BoundedSemaphore(1)`, cancelamento seguro e recuperação automática pós-reinicialização (`recover_interrupted_import_jobs()`).

### 2.3 Shell Administrativo Definitivo (`/admin/*`)
9 áreas independentes em `static/js/v2/admin/` (`overview-and-sources.js`, `catalog-and-quality.js`, `covers-and-imports.js`, `users-tasks-diagnostics.js`) sem placeholders nem pontes para o painel legado:
1. `/admin` — Visão geral com métricas reais (`books_bytes`, `covers_size_bytes`, espaço livre, QPDF, provedores).
2. `/admin/libraries` — Gestão de fontes `Somente leitura` vs. destinos `Gravável (Upload)`.
3. `/admin/catalog` — Catálogo bibliográfico, editor individual/em lote e histórico reversível.
4. `/admin/quality` — Central de diagnóstico (12 classes clicáveis) e revisão de duplicidades.
5. `/admin/covers` — Central de capas com filtros, upload, extração PDF/EPUB e regeneração WebP.
6. `/admin/imports` — Upload web drag-and-drop/múltiplo em streaming e fila persistente de jobs.
7. `/admin/tasks` — Tarefas em segundo plano e otimização de documentos.
8. `/admin/users` — Gestão de usuários e permissões granulares de upload por fonte.
9. `/admin/diagnostics` — Diagnóstico técnico, armazenamento real e logs de auditoria.

---

## 3. Resultados das Suítes de Testes Automatizados

| Suíte | Resultado | Observações |
| :--- | :--- | :--- |
| **Unitários & API** (`.venv/bin/pytest --ignore=tests/e2e -q -rs`) | **382 passed, 0 failed** (2 skipped) | Os 2 skips são `test_v192_docker_auto_update_integration.py` e `test_v192_docker_hardening_integration.py` (Docker Engine indisponível no host local; hardening validado diretamente em `lectoria-p134-staging` na VPS). |
| **E2E Playwright** (`.venv/bin/pytest tests/e2e -q`) | **61 passed, 0 failed** | Inclui regressões 13.2, 13.7 e fluxo completo da Fase 13.8 em Desktop (`1366×900`), Tablet (`768×1024`) e Mobile (`390×844`) com zero overflow horizontal e zero erros de console/CSP. |

---

## 4. Validação Real em Staging Isolado na VPS (`lectoria-p134-staging`)

- **Checkpoint recuperável**: `/srv/nosreme/lectoria-p134-staging/checkpoints/pre_p138/` (`lectoria.db` via SQLite Online Backup API + `compose.yaml`, `integrity=ok`, `schema_v=14`, `193` livros ativos).
- **Migração real `v14 → v15`**: `MIGRATION_OK integrity=ok fk_violations=0 schema_v=15 active_books=193`; fonte original preservada como `(1, 'Biblioteca Principal', 'readonly_external', 0)`.
- **Armazenamento real medido em `/api/admin/dashboard`**:
  - `books_bytes`: `7.202.068.638 B` (**6,71 GiB**) — corrigido do antigo `0 B`.
  - `covers_size_bytes`: `41.809.860 B` (**39,9 MiB**).
  - `db_bytes`: `7.061.504 B` (**6,7 MiB**) | `disk_free_bytes`: `35.097.174.016 B` (**32,7 GiB**).
- **Diagnóstico real sobre os 193 livros ativos**:
  - Sem classificação: `89` | Autor ausente/inválido: `58` | Autores compostos: `11` | Capitalização inconsistente: `14` | Ruído técnico: `16` | ISBN inválido/conflitante: `2` | Séries incompletas: `4` | Possíveis duplicidades: `34` | Capas ausentes: `31` | Baixa confiança/incompletos: `126`.
- **Benchmarks reais (via túnel SSH contra `127.0.0.1:18765`)**:
  - `GET /api/admin/dashboard`: `98.4 ms` (`10,2 KB`)
  - `GET /api/v2/admin/bibliographic/diagnostics`: `126.6 ms` (`57,9 KB`)
  - `GET /api/v2/admin/bibliographic/catalog?limit=60`: `71.1 ms` (`54,0 KB`)
  - `GET /api/v2/admin/covers?limit=60`: `123.5 ms` (`17,8 KB`)
  - Upload streaming + validação + publicação atômica + indexação PDF: `397.6 ms`
  - Upload streaming + validação + publicação atômica + indexação + extração de capa EPUB: `494.9 ms`
  - Detecção de duplicata `SHA-256`: `127.0 ms`
  - Edição bibliográfica individual: `171.2 ms` | Reversão: `122.6 ms`
- **Limpeza integral pós-validação**:
  - `CLEANUP_OK sessions=0 active_books=193 integrity=ok fk_violations=0 sources=[(1, 'Biblioteca Principal', 'readonly_external', 0)]`
  - Pasta temporária `staging_val_p138`, livros/works/jobs/sessão de teste removidos integralmente.
  - Produção (`lectoria` em `127.0.0.1:8765`, `v1.10.0`) e `lectoria-proxy` intocados e saudáveis.

### Evidências Visuais Reais (`~/lectoria_screenshots/p138_real_staging/`)
Todos os 11 screenshots foram capturados em staging real com **0 erros de console**, **0 page errors** e **0 overflow horizontal**:
1. `01_p137fix_favorites_desktop_1366.png` (`/me/favorites`, `1366×900`)
2. `02_p137fix_atlas_mobile_390.png` (`/me/atlas`, `390×844`)
3. `03_admin_overview_desktop_1366.png` (`/admin`, `1366×900`)
4. `04_admin_libraries_desktop_1366.png` (`/admin/libraries`, `1366×900`)
5. `05_admin_quality_desktop_1366.png` (`/admin/quality`, `1366×900`)
6. `06_admin_catalog_desktop_1366.png` (`/admin/catalog`, `1366×900`)
7. `07_admin_covers_desktop_1366.png` (`/admin/covers`, `1366×900`)
8. `08_admin_imports_desktop_1366.png` (`/admin/imports`, `1366×900`)
9. `09_admin_diagnostics_desktop_1366.png` (`/admin/diagnostics`, `1366×900`)
10. `10_admin_overview_mobile_390.png` (`/admin`, `390×844`)
11. `11_admin_imports_mobile_390.png` (`/admin/imports`, `390×844`)

---

## 5. Encerramento

**`PHASE_13_8_READY_FOR_OWNER_REVIEW`**
