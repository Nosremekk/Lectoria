# Fase 13.10 — Curadoria Assistida do Acervo Pessoal (Etapa 1: Inventário & Lote Piloto 1)

**Branch:** `product/v1.11.0-phase-13.10-personal-curation`  
**Ambiente alvo:** Staging isolado (`lectoria-p134-staging`, porta `18765`, `APP_VERSION = 1.10.0`, `SCHEMA_VERSION = 15`)  
**Produção (`lectoria` v1.10.0 + `lectoria-proxy`):** Intocada e saudável  
**Checkpoint pré-curadoria:** `/srv/nosreme/lectoria-p134-staging/checkpoints/pre_p1310.db` (`6,8 MiB`)

> [!IMPORTANT]
> **Separação Estrita de Privacidade:** Nenhum título real, nome de arquivo pessoal, lista de livros, dado privado ou chave de API é versionado neste repositório. Os artefatos detalhados do acervo pessoal residem exclusivamente fora do Git em `~/lectoria_curation/` (`p1310_inventory_baseline.json`, `batch_01_frontmatter.json`, `batch_01_proposal.json`). Este documento registra exclusivamente a metodologia, a melhoria genérica do motor de lotes e as métricas agregadas/anonimizadas.

---

## 1. Inventário Diagnóstico Baseline (Métricas Agregadas)

Levantamento integral em modo somente-leitura (`sqlite3 ...?mode=ro`) sobre todas as **193 obras ativas** no staging (`is_missing = 0`):

| Dimensão / Indicador | Quantidade | % do Acervo (`193`) |
| :--- | :---: | :---: |
| **Total de obras ativas** | `193` | `100,0%` |
| — PDFs / EPUBs | `184` PDF · `9` EPUB | `95,3%` · `4,7%` |
| — Obras com dados pessoais ativos (progresso, destaques, notas, desenhos ou marcadores) | `49` | `25,4%` |
| **(a) Problemas de autoria (total com ao menos 1 ocorrência)** | **`76`** | **`39,4%`** |
| — Autores ausentes | `47` | `24,4%` |
| — Autores inválidos / espúrios (ex.: softwares de diagramação, caracteres isolados, siglas técnicas) | `17` | `8,8%` |
| — Autores compostos concatenados / duplicados / com ruído de marcador | `9` | `4,7%` |
| — Capitalização inconsistente em autores | `3` | `1,6%` |
| **(b) Problemas de título (capitalização inconsistente / slugs técnicos)** | **`10`** | **`5,2%`** |
| **(c) Séries e volumes** | — | — |
| — Volumes já vinculados a séries (`12` séries existentes) | `24` | `12,4%` |
| — Volumes detectados ainda sem vínculo de série (nunca fundir como edições) | `7` | `3,6%` |
| **(d) Classificação temática (`5` categorias cadastradas)** | — | — |
| — Obras sem categoria principal | `89` | `46,1%` |
| — Obras com categoria, mas sem subcategoria | `13` | `6,7%` |
| **(e) Capas** | — | — |
| — Capas extraídas (`extracted`: PDF pág. 1 / EPUB embutida) | `143` | `74,1%` |
| — Capas personalizadas (`custom`) | `19` | `9,8%` |
| — Capas ausentes / fallback SVG genérico (`fallback`) | `31` | `16,1%` |
| **Cobertura complementar de metadados** | — | — |
| — Sem ISBN (`isbn10`/`isbn13`) | `113` | `58,5%` |
| — Sem editora | `115` | `59,6%` |
| — Sem descrição / sinopse | `179` | `92,7%` |
| **Estado de identificação atual** | `79` `manual_override` · `49` `identified` · `22` `needs_review` · `26` `not_found` · `17` `rate_limited` | — |

---

## 2. Melhoria Genérica no Pipeline de Curadoria em Lotes

Para permitir a aplicação transacional, auditável e reversível de lotes heterogêneos (onde cada obra recebe seu próprio conjunto de campos corrigidos, proveniência por campo, confiança e travamento contra sobrescrita), foi adicionada uma função genérica e reutilizável em `admin_bibliographic_service.py`:

- **`apply_curation_batch_proposals(proposals, admin_user_id, batch_id, dry_run=True, respect_manual_locks=True)`**:
  - Executa prévia (`dry_run=True`) com diff exato `before × after` por obra e lista explícita de `skipped_locked_fields`.
  - Respeita rigorosamente `manual_lock_fields` existentes, nunca sobrescrevendo campos revisados manualmente sem autorização explícita (`override_locks=True`).
  - Em `dry_run=False`, grava cada atualização com `action="curation_batch:<batch_id>"` em `bibliographic_change_history`, permitindo reversão granular ou integral do lote via `revert_bibliographic_change()`.
  - Zero regras específicas ou nomes de obras do proprietário no código-fonte.
- **Validação automatizada:** `tests/test_v1110_phase1310_curation_batch.py` + `tests/test_v1110_phase138_admin_bib_covers_upload.py` (`3/3` aprovados).

---

## 3. Resumo Estrutural do Lote Piloto 1 (`dry_run`)

Salvo exclusivamente fora do repositório em `~/lectoria_curation/batch_01_proposal.json` (ainda **não aplicado** ao banco de staging):

- **Total de obras no Lote Piloto 1:** `18` obras prioritárias.
- **Distribuição por grupo de intervenção:**
  - **Grupo A (`7` obras):** Série didática multi-volume com títulos em formato slug técnico, autores ausentes e anos inconsistentes — normalização baseada 100% nas folhas de rosto e páginas de copyright internas, vinculação à série preservando cada volume como obra distinta (sem fusão).
  - **Grupo B (`4` obras):** Série de material didático pré-vestibular com editoras corrompidas/trocadas e anos divergentes — correção baseada na página de copyright interna, marcação `document_kind = 'courseware'` e agrupamento em série própria.
  - **Grupo C (`7` obras):** Títulos truncados em CAIXA ALTA ou minúsculas sem acento, editoras com ruído de OCR, autoria duplicada ou com marcador espúrio, e caso clássico de tradutores cadastrados no campo de autor principal (corrigido via ficha catalográfica CIP).
- **Nível de confiança das propostas:**
  - `16` propostas com confiança **≥ 0,98** (evidência direta de folha de rosto, página de copyright ou ficha CIP).
  - `2` propostas com confiança **0,82–0,85** marcadas com `requires_owner_confirmation = true` (PDFs sem camada OCR completa nas páginas iniciais; nenhum ISBN, ano ou editora foi inventado).
- **Preservação garantida:** `books.id`, arquivos originais `:ro`, progresso de leitura, destaques, notas, desenhos e marcadores permanecem 100% intactos.

---

## 4. Aplicação Auditada do Lote Piloto 1 e Preparação dos Lotes 2, 3 e 4

### 4.1 Aplicação do Lote Piloto 1 no Staging (`dry_run=False`)
- **Aplicação:** `18/18` obras aplicadas transacionalmente no staging via `apply_curation_batch_proposals()`, com registro integral em `bibliographic_change_history` (`18` entradas iniciais + `4` overrides autorizados sobre travas legadas de campos corrompidos) e proteção em `manual_lock_fields`.
- **Auditoria pós-aplicação:**
  - `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0` violações.
  - Preservação integral confirmada: `books = 193`, `reading_progress = 62`, `highlights = 1`, `notes = 22`, `page_drawings = 28`, `bookmarks = 0`.
  - Redução imediata de obras sem categoria: `89 → 80` (`-9` obras na primeira passada).
  - Produção (`lectoria` `v1.10.0` em `127.0.0.1:8765` e `lectoria-proxy.service`) 100% intocada e saudável.

### 4.2 Lotes Seguintes Gerados em `dry_run` (fora do Git em `~/lectoria_curation/`)
- **Lote 2 (`batch_02_proposal.json` — `30` obras, Identidade, Autoria & Séries):**
  - Remoção de `11` autores-software de diagramação e limpeza de ISBNs lixo gerados por OCR, `4` volumes de gabaritos didáticos com editora/ISBN corrompidos, `3` volumes de série de física, `3` volumes de série filosófica, separação de papel autor × prefaciador/introdutor, normalização de coautores concatenados e vínculo de séries sem fusão de volumes.
- **Lote 3 (`batch_03_proposal.json` — `59` obras, Classificação Temática):**
  - Classificação em categoria e subcategoria alinhada à taxonomia de `5` categorias do Lectoria (`confiança 0,96–0,99`), cobrindo `59` obras sem categoria adicionalmente às já classificadas no Lote 2.
- **Lote 4 (`batch_04_covers_proposal.json` — `31` obras com capa `fallback`):**
  - Inspeção automatizada via `pdfimages -list -f 1 -l 2` e `pdftotext` (somente leitura):
    - `19` PDFs com imagem raster real de capa na página 1 (`extract_pdf_page_1`) — aptos para extração direta via Central de Capas.
    - `1` PDF com imagem grande porém alta densidade textual na pág. 1 (`inspect_pages_1_to_3`).
    - `3` PDFs com apenas ícones pequenos ou timeout na pág. 1 (`inspect_or_custom_upload`).
    - `8` PDFs com páginas 1–2 de **texto puro** (`0` imagens) — recomendação de **manter fallback editorial ou upload manual** (`keep_editorial_fallback_or_manual_upload`), evitando transformar páginas de texto em capa.

---

## 5. Balanço Quantitativo Final — Antes × Depois (Fase 13.10 Concluída)

Após aplicação dos **Lotes 1 (`18`), 2 (`30`), 3 (`59`), 4 (`19/19` capas extraídas com `0` erros: `11` nativas via `extract-pdf-page` + `8` renderizadas via `pdftoppm` em `120 dpi` e publicadas via `/upload` com derivados WebP e `cover_history`) e varredura residual de alta confiança (`8` obras)**:

| Indicador (Acervo Ativo = `193` obras) | Baseline (`pre_p1310`) | Pós-Curadoria (Fase 13.10) | Evolução |
| :--- | :---: | :---: | :---: |
| **Obras sem categoria principal** | `89` (`46,1%`) | **`0` (`0,0%`)** | **`-89` (`-100,0%`)** |
| **Títulos em CAIXA ALTA / minúsculas / slug** | `10` (`5,2%`) | **`0` (`0,0%`)** | **`-10` (`-100,0%`)** |
| **Autores inválidos / softwares de diagramação** | `17` (`8,8%`) | **`4` (`2,1%`)** *(4 siglas legadas preservadas sem suposição)* | **`-13` (`-76,5%`)** |
| **Autores ausentes** | `47` (`24,4%`) | **`26` (`13,5%`)** *(sem inventar autoria não confirmada)* | **`-21` (`-44,7%`)** |
| **Volumes vinculados a séries (sem fusão)** | `24` (`12` séries) | **`56` (`21` séries)** | **`+32` volumes (`+133,3%`)** |
| **Capas reais (`extracted` + `custom`)** | `162` (`83,9%`) | **`181` (`93,8%`)** | **`+19` capas reais** |
| **Capas `fallback` (editorial)** | `31` (`16,1%`) | **`12` (`6,2%`)** *(8 PDFs de texto puro + 4 casos ambíguos preservados)* | **`-19` (`-61,3%`)** |
| **Histórico reversível gravado** | `0` | **`119` bibliográficos + `19` de capas** | 100% reversível |
| **Integridade & Dados Pessoais** | `193` livros · `62` prog. · `1` hl · `22` notas · `28` des. | **100% preservados**, `integrity=ok`, `fk=0`, `sessions=0` | Zero perda |

### 5.1 Política de Preservação de Originais e Exportação Opcional
- Todos os arquivos originais no mount `:ro` permanecem **100% intocados** (zero reescrita em PDFs/EPUBs originais).
- A eventual exportação de metadados para sidecars, manifestos portáveis ou cópias derivadas com Info/XMP/EPUB corrigidos permanece **estritamente opcional e não autorizada** nesta etapa.
- Evidências visuais reais da biblioteca e fichas curadas salvas exclusivamente fora do Git em `~/lectoria_screenshots/p1310_curation/` (`4` capturas auditadas).
- Checkpoints preservados no staging: `pre_p1310.db` e `pre_p1310_batches_2_4.db`. Produção (`lectoria` `v1.10.0` + `lectoria-proxy.service`) intocada e saudável.

**Fase 13.10 concluída. Aguardando autorização do proprietário para iniciar a Fase 13.11 (Integração, Polimento e Validação Final).**
