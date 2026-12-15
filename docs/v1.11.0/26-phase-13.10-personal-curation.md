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

## 4. Próximo Passo (Gate de Aprovação)

**Aguardando revisão e aprovação expressa do proprietário sobre o Lote Piloto 1 (`batch_01_proposal.json`) antes de aplicá-lo no staging (`dry_run=False`) ou avançar para os Lotes 2+.**
