# Lectoria — Fase 13.4: Modelo Bibliográfico, Organização Inteligente e Validação Real na VPS (`17`)

**Data:** 2026-11-30  
**Checkpoint inicial:** `product/v1.11.0-phase-13.3-bibliographic-metadata` @ `5f67981`  
**Branch local:** `product/v1.11.0-phase-13.4-bibliographic-model`  
**Versões:** `APP_VERSION = 1.10.0` (preservada até release) | `SCHEMA_VERSION = 14` (migrado com validação real)  
**Produção:** Intocada na `v1.10.0` (`sha256:a852960374457cf518af22ac5f8b72ec6244d6c1e59af30c62c715a85aff1769`, saudável, zero push/merge/deploy)

---

## 1. Diagrama de Entidades e Relacionamentos (Schema v14)

```mermaid
erDiagram
    LIBRARIES ||--o{ LIBRARY_SOURCE_LINKS : "mapeia fontes fisicas"
    LIBRARY_SOURCES ||--o{ LIBRARY_SOURCE_LINKS : "origem"
    LIBRARIES ||--o{ LIBRARY_RULES : "define regras (virtual)"
    LIBRARIES ||--o{ LIBRARY_WORKS : "contem"
    USERS ||--o{ USER_SOURCE_PERMISSIONS : "autorizacao por fonte"
    LIBRARY_SOURCES ||--o{ USER_SOURCE_PERMISSIONS : "escopo"

    SERIES ||--o{ WORKS : "agrupa volumes"
    WORKS ||--o{ EDITIONS : "possui"
    PUBLISHERS ||--o{ EDITIONS : "publica"
    EDITIONS ||--o{ BOOKS : "materializa-se em (UUID preservado)"
    WORKS ||--o{ BOOKS : "bib_work_id"

    WORKS }o--o{ AUTHORS : "work_authors (role)"
    WORKS }o--o{ CATEGORIES : "work_categories"
    CATEGORIES ||--o{ SUBCATEGORIES : "hierarquia estrita"
    SUBCATEGORIES ||--o{ WORK_CATEGORIES : "especializa"
    WORKS }o--o{ TAGS : "work_tags"

    BOOKS ||--o{ READING_PROGRESS : "progresso por arquivo"
    BOOKS ||--o{ HIGHLIGHTS : "coordenadas preservadas"
    BOOKS ||--o{ NOTES : "notas preservadas"
    BOOKS ||--o{ PAGE_DRAWINGS : "desenhos preservados"
    BOOKS ||--o{ BOOKMARKS : "marcadores preservados"
    BOOKS ||--o{ BIBLIOGRAPHIC_REVIEW_ITEMS : "revisao reversivel"
```

---

## 2. Correções Complementares da Fase 13.3 Aplicadas

- **Diferenciação de camada textual em PDF (`metadata_service.py`):** `extract_pdf_metadata_advanced()` agora distingue explicitamente:
  - `empty_pages_no_content` (páginas vazias sem texto e sem XObjects de imagem),
  - `scanned_no_text_layer` (`is_scanned_no_text=True`, páginas com imagens e `< 40` caracteres extraídos),
  - `partial_text_layer` (páginas mistas com texto e páginas de imagem sem texto),
  - `ok` (camada textual completa).
- **Fila concorrente e deduplicação (`background_enricher.py`):** adicionado `threading.Lock()` em `enqueue_books()`; testes cobrem tentativa efetiva de reenfileirar livro em processamento (`_current_book`) e concorrência multi-thread sem duplicatas.
- **Testes complementares (`tests/test_v1110_phase133_bibliographic_metadata.py`):**
  - Verificação do valor exato persistido de `cooldown_until` (inclusive `Retry-After = 90000s > 24h`) e expiração com retomada das consultas.
  - Google Books com e sem `GOOGLE_BOOKS_API_KEY`, comprovando zero vazamento em logs (`caplog`), `metadata_api_cache`, erros e `/api/metadata/diagnostics`.
  - Conflitos de autoria (`author_conflict = -25.0`) e idioma (`language_conflict = -12.0`) testados isoladamente.
  - Preservação efetiva de `manual_override`, `manual_lock_fields` e capa personalizada (`cover_type = 'custom'`).
- **Correção terminológica (`docs/v1.11.0/16-phase-13.3-bibliographic-metadata.md`):** os 30 casos foram explicitamente reclassificados como *amostra sintética de regressão do mecanismo de scoring*, e os tempos de mock HTTP separados das latências reais de provedores.

---

## 3. Decisões Implementadas, Migração v13 → v14 e Preservação de Dados

### Decisões de Arquitetura
- **Separação estrutural (`DEC-03` Alternativa A):** `bibliographic_service.py` + `database.py` separam **Bibliotecas** (`libraries`), **Obras** (`works`), **Edições/Traduções** (`editions`), **Arquivos físicos** (`books`, preservando `books.id` e `books.work_id` legado), **Autores com papéis** (`authors`, `work_authors`), **Séries** (`series`), **Editoras** (`publishers`), **Categorias/Subcategorias** (`categories`, `subcategories`, `work_categories`), **Tags** (`tags`, `work_tags`) e **Coleções pessoais** (`collections`).
- **Bibliotecas reais vs prateleiras dinâmicas:** `libraries` contém apenas agrupamentos estruturais (`kind IN ('physical', 'virtual')`); *Adicionados recentemente*, *Favoritos* e *Para começar a ler* nunca aparecem como bibliotecas estruturais.
- **Acervos não comerciais:** apostilas (`handout`), artigos (`academic_paper`), documentação técnica (`technical_doc`) e digitalizações (`scanned`) funcionam integralmente sem exigir ISBN, editora ou série, e documentos sem classificação temática permanecem acessíveis (`unclassified_only=true`).

### Estratégia da Migração Transacional (`v13 → v14`)
1. Antes de iniciar, `database.init_db()` verifica `PRAGMA integrity_check` e gera backup consistente automático via SQLite Online Backup API (`lectoria_pre_migration_v13_to_v14.db.bak`).
2. Toda a criação de tabelas, índices, colunas aditivas em `books` (`bib_work_id`, `edition_id`, `document_kind`, `content_sha256_head`) e o backfill conservador rodam dentro de uma única transação `BEGIN ... COMMIT` (100% offline, sem mover/renomear/excluir arquivos físicos).
3. Em qualquer exceção, `conn.rollback()` restaura o banco `v13` intacto e utilizável (validado em teste automatizado).
4. Após o commit, `PRAGMA integrity_check` e `PRAGMA foreign_key_check` validam integridade estrutural e referencial.
5. Progresso (`reading_progress`), destaques (`highlights`), notas (`notes`), desenhos (`page_drawings`), marcadores (`bookmarks`), coleções, Atlas (`concepts`, `reflections`, `knowledge_links`), clubes, capas personalizadas e campos bloqueados (`manual_lock_fields`) permanecem vinculados a `books.id` sem perda nem compartilhamento indevido de coordenadas entre edições.

---

## 4. Regras de Associação Bibliográfica, Duplicatas e APIs `/api/v2/*`

- **Agrupamento automático conservador:** ocorre apenas por **ISBN-13 válido idêntico** sem conflito de volume, número distintivo no título (`MED 1` vs `MED 2`), idioma, título ou autoria.
- **Revisão explicável e reversível (`bibliographic_review_items`):** classifica separadamente `identical_file`, `same_edition_different_file`, `possible_same_work`, `possible_translation`, `volume_separation`, `ambiguous_association` e `unclassified_document`. Nenhuma duplicata é excluída automaticamente; aprovações gravam `previous_state_json` e podem ser desfeitas via `/revert` sem perda de dados pessoais.
- **Filtros de qualidade derivados da validação real:** siglas escolares soltas (`EM`, `EF`), softwares produtores (`Adobe InDesign`, etc.) e nomes de coleção idênticos ao título principal (`Quimica Feltre`) são descartados como pessoas autoras; `/api/v2/series` lista apenas séries reais (`>= 2` volumes).
- **Isolamento por fonte (`user_source_permissions`):** todas as consultas `/api/v2/*` aplicam filtragem por `source_id` autorizado; uma obra com arquivos em múltiplas fontes nunca expõe arquivos ou metadados de fontes restritas ao usuário.

### Endpoints Disponíveis
- `GET /api/v2/libraries` · `POST /api/v2/libraries` (admin, bibliotecas virtuais)
- `GET /api/v2/libraries/{library_id}/works`
- `GET /api/v2/works` · `GET /api/v2/works/{work_id}`
- `GET /api/v2/authors` · `GET /api/v2/series`
- `GET /api/v2/filters` (retorna subcategorias estritamente compatíveis com `category_id` + `unclassified_count`)
- `GET /api/v2/books/{book_id}/association`
- `GET /api/v2/bibliographic/review` · `POST /api/v2/bibliographic/review/analyze` · `POST /api/v2/bibliographic/review/{id}/approve` · `POST /api/v2/bibliographic/review/{id}/revert`
- Todos os endpoints clássicos (`/api/books`, `/api/books/{id}/file`, Range 206, `/api/health`, backup/restauração) permanecem integralmente preservados.

---

## 5. Resultados dos Testes Automatizados Locais

- **Testes específicos das Fases 13.3 e 13.4 (`test_v1110_phase133_bibliographic_metadata.py` + `test_v1110_phase134_bibliographic_model.py`):** **10 passed, 0 failed** (executados sobre o commit final `eb142ef`).
- **Suíte unitária e de integração (`--ignore=tests/e2e`):** **374 passed, 2 skipped, 0 failed** *(os 2 testes ignorados dependem do daemon Docker local, indisponível nesta máquina — não declarados como executados no CI para este código)*.
- **Suíte E2E Playwright (`tests/e2e`):** **57 passed, 0 failed** (`257,67 s`).
- **Performance sintética local (base de 300 obras, `test_phase134_query_performance_300_works`):** `list_libraries`, `list_works`, `get_hierarchical_filters` e busca executaram todos abaixo de `200 ms` sem consultas N+1.

---

## 6. Validação com o Acervo Real na VPS (`lectoria-p134-staging`)

### 6.1 Ambiente de Staging Isolado
- **Contêiner:** `lectoria-p134-staging` (`ID: 4ff98b8860e92bee71af01a35e32c8c9eb3ab142d1c85f55215fc8aee7ea4486`, reconstruído sobre `eb142ef`)
- **Imagem local:** `lectoria-p134-staging:local` (`VCS_REF=eb142ef5c5c4c67cdabb3b87bf29219662c9fcce`, sem tocar em tags de produção)
- **Diretórios isolados na VPS:** `/srv/nosreme/lectoria-p134-staging/{data,backups,src,compose.yaml}`
- **Acervo real montado somente leitura:** `/srv/nosreme/lectoria/books:/storage/books:ro` (193 arquivos PDF/EPUB reais, zero cópia ou modificação dos arquivos originais)
- **Hardening e rede:** `127.0.0.1:18765:8765`, rede isolada `lectoria-p134-net`, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, `user: 1000:1000`, `mem_limit: 768m`, `cpus: 0.5`.
- **Isolamento de sessões:** as 7 sessões copiadas do banco de produção foram invalidadas antes da subida; credenciais temporárias de teste e o usuário temporário `p134test` foram removidos ao final da validação automatizada.

### 6.2 Migração Real (`v13 → v14`) na Cópia Consistente
- **Tempo de migração (medição isolada sem rede):** **`0,652 s`** · **Pico de RSS:** **`31,4 MiB`**
- **Integridade pós-migração:** `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0 violações`.

| Entidade / Métrica | Antes (`v13`) | Depois (`v14` final) | Preservação |
|:---|---:|---:|:---|
| `schema_version` | 13 | **14** | Migrado + `.db.bak` gerado |
| `books` (193 ativos + 45 `is_missing=1`; 224 PDF, 14 EPUB) | 238 | **238** | 100% preservado |
| `users` (1 admin, 4 leitores) | 5 | **5** | 100% preservado |
| `reading_progress` | 61 | **61** | 100% preservado |
| `highlights` / `notes` / `page_drawings` / `bookmarks` | 1 / 22 / 28 / 0 | **1 / 22 / 28 / 0** | 100% preservado |
| `concepts` / `reflections` / `knowledge_links` (Atlas) | 5 / 1 / 6 | **5 / 1 / 6** | 100% preservado |
| `reading_clubs` / `collective_reads` / `book_reviews` | 1 / 2 / 2 | **1 / 2 / 2** | 100% preservado |
| Capas personalizadas (`cover_type='custom'`) | 20 | **20** | 100% preservado |
| Livros com campos bloqueados (`manual_lock_fields`) | 100 | **100** | 100% preservado |
| `metadata_provenance` | 1.574 | **1.574** | 100% preservado |
| `works` / `editions` resultantes | n/a | **226 / 226** | Backfill conservador |
| `authors` / `work_authors` | n/a | **103 / 155** | Sem softwares/siglas/coleções |
| `series` (total / com `>= 2` volumes exibidas em API) | n/a | **12 / 6** | Volumes separados |
| `libraries` (`Biblioteca Principal`, `physical`) | n/a | **1** | Estrutural |

### 6.3 Avaliação Bibliográfica Real (Amostra Local + Consultas Externas Controladas)
- **Estado do acervo ativo (193 livros):** `79 manual_override`, `49 identified`, `22 needs_review`, `26 not_found`, `17 rate_limited`.
- **Amostra de 50 documentos reais analisados localmente:** livros brasileiros e estrangeiros (Filosofia, Literatura, Computação, Física, Biologia, Geografia, Química, História), séries multi-volume (`História da Filosofia`, `Biologia`, `Tópicos de Física`, `Química Feltre`, `Fundamentos de Matemática Elementar`), apostilas (`Apostila MED 1..4`, `Gabaritos MED`), documentos sem ISBN (`As Leis`, `A República`, `O Aleph`, `Vigiar e Punir`) e PDFs com metadado de software (`Adobe InDesign 15.0/15.1` em `Matemática I/III` e `Química IV`).
- **Consultas externas controladas (11 documentos reais pendentes/em revisão/rate-limited, tempo total `37,1 s`):**
  - **Identificações aplicadas automaticamente (`reliable`):** **0** (comportamento conservador confirmado: nenhum candidato duvidoso foi aplicado automaticamente).
  - **Encaminhados para revisão humana (`needs_review`, score `82`):** **3** — *Teach Yourself French* (Open Library), *Frankenstein* (Mary Shelley, Open Library) e *O estrangeiro* (Albert Camus, Open Library — requer revisão humana por caracteres de controle no título retornado pela Open Library: `˜O œestrangeiro`).
  - **Não encontrados (`not_found`):** **5** — *Head First Java 3E*, *As Leis*, *O Conceito do Político* (ISBN português `978972...`), *Sobre a geração e a corrupção* (autor truncado `Ana`), *English for Everyone Level 4*. Nenhum falso positivo do Crossref (scores `6–15`) foi aceito.
  - **Limitados por provedor (`rate_limited`):** **3** — *Matemática I*, *Química IV* e *Matemática III* (PDFs didáticos com `/Author = Adobe InDesign`).
  - **Telemetria real observada nos provedores:**
    - `openlibrary`: `16` chamadas reais, `8` cache hits, latência média **`678,3 ms`**.
    - `crossref`: `7` chamadas reais, `4` cache hits, latência média **`2.103,0 ms`**.
    - `googlebooks` (`api_key_configured: false`): `1` chamada real retornou `HTTP 429` (`1.105,0 ms`) e ativou **cooldown persistente de 24h** (`cooldown_until: 2026-12-01 11:33:50`), evitando novas chamadas bloqueadas nos 10 livros restantes.
    - `brasilapi`: `0` chamadas reais neste lote (nenhum dos 11 possuía ISBN brasileiro `978-85`/`978-65` válido; `avg_latency_ms: null`).

### 6.4 Organização do Acervo Completo e Análise de Duplicatas
- Executada via `POST /api/v2/bibliographic/review/analyze` em **`142 ms`**:
  - **`volume_separation`: 22** (inclui `Gabaritos MED 1` vs `MED 2` com ISBN repetido, após a correção no commit `eb142ef`, mais todos os volumes de Física, Filosofia, Geografia, Biologia, História e Química — zero fusões indevidas de volumes).
  - **`possible_same_work`: 5** (Mil Platôs e História da Filosofia, encaminhados para revisão humana).
  - **`ambiguous_association`: 7** (volumes de *Fundamentos de Matemática Elementar* diferenciados por subtítulo, mantidos separados para revisão).
  - **`identical_file`: 0** e **`same_edition_different_file`: 0** entre arquivos ativos (`is_missing=0`). Os 12 agrupamentos por ISBN na migração conectam arquivos ativos a registros históricos `is_missing=1` da antiga subpasta `n/`, preservando anotações históricas sem apagar dados.
  - **`unclassified_document`: 89 ativos** (107 considerando históricos), todos plenamente acessíveis em `/libraries?unclassified=1`.

### 6.5 Performance Real na VPS (1 vCPU, 3.915 MiB RAM)
- **Recursos dos contêineres em operação:**
  - Produção (`lectoria`): `CPU 0,22%`, `RAM 107,3 MiB / 768 MiB` — **saudável e sem impacto observável** (`load average 0,01–0,09`).
  - Staging (`lectoria-p134-staging`): `CPU 0,17%`, `RAM 53,87 MiB / 768 MiB` em repouso (`peak` observado via cgroups `~94–153 MiB` sob carga).
- **Latências SQLite server-side na VPS (cópia real, 15 execuções):**
  - `list_libraries`: mediana **`1,72 ms`** (máx `2,30 ms`)
  - `list_works (36)`: mediana **`3,09 ms`** (máx `3,81 ms`)
  - `list_works (busca "Platão")`: mediana **`2,36 ms`** (máx `3,07 ms`)
  - `list_works (unclassified)`: mediana **`2,74 ms`** (máx `4,74 ms`)
  - `get_hierarchical_filters`: mediana **`2,83 ms`** (máx `4,20 ms`) · `category_id=1`: **`2,68 ms`**
  - `list_authors (50)`: **`1,91 ms`** · `list_series`: **`1,83 ms`** · `work_detail`: **`1,58 ms`**
  - `analyze_bibliographic_associations` (acervo completo): **`24,95 ms`**
- **Latências HTTP ponta-a-ponta via túnel SSH (`127.0.0.1:18765`, 136 requisições, `4,23 MB` transferidos):**
  - *Nota metodológica:* os tempos abaixo incluem RTT do túnel SSH e **não são equivalentes** a benchmarks via Tailscale HTTPS.
  - `/api/v2/libraries`: frio `97,8 ms` · mediana quente `153,7 ms` (`366 B`)
  - `/api/v2/libraries/{id}/works?limit=36`: frio `63,9 ms` · mediana quente `114,8 ms` (`19,2 KB`)
  - `/api/v2/works?limit=36`: frio `114,5 ms` · mediana quente `114,6 ms` (`19,2 KB`)
  - `/api/v2/filters`: frio `100,3 ms` · mediana quente `54,1 ms` (`7,3 KB`)
  - `/api/v2/works/{id}`: frio `103,3 ms` · mediana quente `111,0 ms` (`2,2 KB`)
  - `/api/v2/works?q=Platão`: frio `111,1 ms` · mediana quente `111,7 ms` (`5,8 KB`)
  - `/api/books?compact=1&limit=36` (legado): frio `180,8 ms` · mediana quente `152,1 ms` (`265,4 KB` — payload `13,8x` maior que `/api/v2/works`).

---

## 7. Evidências Visuais (Screenshots Locais — Não Versionados)

### A. Base local isolada (34 documentos sintéticos representativos)
Diretório: `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/screenshots_p134_local/`
- `01_libraries_desktop_1366.png` — Bibliotecas estruturais em desktop
- `02_library_navigation_desktop_1366.png` — Navegação em biblioteca virtual (`Filosofia`)
- `03_work_multi_edition_1366.png` — Obra com múltiplas edições/formatos (`Dom Casmurro` PDF + EPUB + tradução EN)
- `04_series_navigation_1366.png` — Navegação por série multi-volume
- `05_unclassified_documents_1366.png` — Estado de documentos sem classificação
- `06_libraries_mobile_390.png` — Visualização móvel (390×844)

### B. Acervo real na VPS (`lectoria-p134-staging` via túnel SSH)
Diretório: `/home/vini/lectoria_screenshots/p134_real_staging/`
- `01_classic_home_1366.png` — Página inicial clássica preservada
- `02_libraries_overview_1366.png` — Visão geral de Bibliotecas (`Biblioteca Principal`, 193 obras)
- `03_library_biblioteca_principal_large_1366.png` — Biblioteca com acervo real completo
- `04_category_filosofia_subcategory_1366.png` — Navegação hierárquica por categoria (`Filosofia`) e subcategoria compatível
- `05_author_platao_1366.png` — Navegação por autor real (`Platão`)
- `06_series_biologia_1366.png` — Navegação por série real (`Biologia`)
- `07_work_multiple_files_1366.png` — Página de obra com detalhes e arquivos
- `08_search_platao_results_1366.png` — Busca real (`Platão`)
- `09_unclassified_documents_1366.png` — Documentos reais sem classificação (89 obras)
- `10_admin_1366.png` — Administração independente (`/admin`)
- `11_sidebar_expanded_1366.png` · `12_sidebar_collapsed_1366.png` — Barra lateral expandida e recolhida
- `13_libraries_mobile_390.png` · `14_library_mobile_390.png` · `15_work_mobile_390.png` — Interface móvel (390×844)

---

## 8. Acesso Manual ao Staging e Procedimento Seguro de Limpeza

O contêiner `lectoria-p134-staging` permanece ativo temporariamente para sua validação pessoal.

### Como acessar pelo navegador local
1. Abra um túnel SSH em um terminal local:
   ```bash
   ssh -L 18765:127.0.0.1:18765 lectoria-vps
   ```
2. Acesse `http://127.0.0.1:18765/libraries` (ou `/`, `/admin`, `/search`) e faça login com sua conta normal da Lectoria (os dados são isolados da produção).

### Como remover o staging com segurança após sua validação
```bash
sudo bash -c 'cd /srv/nosreme/lectoria-p134-staging && docker compose -f compose.yaml down && docker rmi lectoria-p134-staging:local'
rm -rf /srv/nosreme/lectoria-p134-staging ~/lectoria-p134-src*.tar.gz ~/p134_inventory.sh
```
*(Este comando nunca toca em `/srv/nosreme/lectoria`, `/srv/nosreme/lectoria/books` nem no contêiner `lectoria`.)*

---

## 9. Limitações Reais e Pendências Registradas para as Fases 13.5 / 13.6

- **Limitações reais observadas no acervo:**
  1. Os 2 testes Docker da suíte não foram executados localmente por ausência de daemon Docker local.
  2. `last_error_reason` em livros `not_found`/`rate_limited` ainda pode registrar strings residuais `"None: None"` em caminhos sem erro HTTP explícito (ajuste cosmético de diagnóstico para próxima rodada).
  3. Alguns títulos retornados pela Open Library contêm caracteres de controle MARC (`˜O œestrangeiro`); mantidos em `needs_review` para revisão humana.
  4. Autores truncados em metadados internos de PDFs antigos (ex.: `Ana` em *Sobre a geração e a corrupção*) e séries cujo título original inclui subtítulo longo (`The Laws of Plato; the Text ed...`) dependem de revisão humana ou curadoria editorial.
- **Itens registrados para as Fases 13.5 e 13.6 (conforme escopo):**
  - Remoção de textos internos de desenvolvimento da interface final.
  - Substituição definitiva de recortes genéricos por bibliotecas reais (físicas e virtuais) com capas compostas/representativas.
  - Melhor aproveitamento do espaço no celular e busca mais integrada/natural.
  - Página `/book/:id` editorial completa com capa, autoria, descrição, edições, anotações, Atlas e ações.
  - Remoção gradual das dependências visuais da interface clássica.
