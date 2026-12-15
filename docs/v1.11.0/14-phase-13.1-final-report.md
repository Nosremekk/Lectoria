# Relatório Final — Fase 13.1: Arquitetura de Produto da Biblioteca 2.0 (`14`)

**Data:** 2026-11-27  
**Branch documental local:** `product/v1.11.0-phase-13.1-architecture`  
**Base estável de referência:** `v1.10.0` (`main` @ `720ef51458696ca980dad57659d4f6896fb60f83`, `APP_VERSION = 1.10.0`, `SCHEMA_VERSION = 13`)  
**Escopo cumprido:** 100% documental e arquitetural — zero alterações em código funcional, HTML, CSS, JS, banco de dados ou VPS.

---

## 0. Registro Transparente do Estado da Release `v1.10.0`

- **Confirmado:** `main` e tag `v1.10.0` apontam para `720ef51458696ca980dad57659d4f6896fb60f83`; imagem imutável `ghcr.io/nosremekk/lectoria@sha256:a852960374457cf518af22ac5f8b72ec6244d6c1e59af30c62c715a85aff1769` promovida sem rebuild (`run 46062611073`); produção na VPS rodando `v1.10.0` saudável (`562d060ccc37...`, `SCHEMA_VERSION=13`, `OPT_MODE=disabled`, validação funcional e benchmarks Tailscale HTTPS concluídos).
- **Pendência administrativa registrada (da transição 12.5 → 13.1):** não foi colada neste histórico a confirmação final dos dois últimos comandos administrativos da `v1.10.0` (reativação do `lectoria-auto-update.timer` com evidência de `NO_EXECUTABLE_CHANGE` na VPS e publicação final da GitHub Release pela UI). Caso ainda não tenham sido executados, recomenda-se concluí-los antes do início da Fase 13.2.

---

## 1. Resumo da Arquitetura Atual
- **Backend:** 17 módulos Python/FastAPI desacoplados sobre SQLite 3 (WAL, 45 tabelas no schema v13), Uvicorn `--workers 1`, container endurecido (`768 MiB`, `UID/GID 1000`, `ReadonlyRootfs=true`, `/storage/books:ro`), `qpdf 12.2.0` e `Pillow 12.3.0` (WebP).
- **Frontend:** 29.568 linhas em 10 arquivos Vanilla (`static/index.html` 1.818 linhas, `static/js/app.js` 5.751 linhas, `static/js/reader.js` 5.231 linhas, `static/js/knowledge.js` 4.159 linhas, `static/css/style.css` 6.935 linhas), misturando biblioteca cotidiana, social e administração no mesmo shell.

## 2. Problemas Efetivamente Confirmados no Código
- **Bugs confirmados:** `#18` armazenamento `0 B` (`/api/admin/dashboard` nunca retorna `books_bytes`; `/api/admin/maintenance/status` nunca retorna `covers_size_bytes`); `#19` latência `0 ms` (`record_provider_stat` nunca grava `avg_latency_ms`); `#7` prateleiras de autores inválidos como `Adobe InDesign 15.1 (Windows)` (`library.py:1288-1305` agrupa string bruta sem blacklist); `#20` rate limit cumulativo do Google Books sem API key; `#22` 25+ ocorrências literais de `&amp;` em `static/index.html`; `#4` subcategorias sempre expostas sem dependência visual da categoria pai; `#11` campos vazios no modal; `#12` fluxos de clique inconsistentes entre superfícies.
- **Limitações arquiteturais e de produto confirmadas:** `#1–3`, `#5–6`, `#8–10`, `#13–17`, `#23` (navegação horizontal sobrecarregada, redundância entre Descoberta/Biblioteca/Nossa Biblioteca, cards poluídos, modal gigante, administração acoplada com 7 abas numeradas e mobile sem fluxos nativos).

## 3. Problemas Ainda Não Confirmados / Parcialmente Esperados
- `#21` (**Capas ausentes ou carregadas tardiamente**): parcialmente comportamento esperado na 1ª geração sob demanda de miniaturas WebP (`BoundedSemaphore(1)`) e em PDFs sem capa embutida (que geram fallback ou extraem da 1ª página apenas ao abrir no leitor); será mitigado com pré-geração cooperativa em tarefa agendada na Fase 13.8.

## 4. Síntese das Arquiteturas Propostas
- **Navegação ([`02`](02-information-architecture.md), [`03`](03-navigation-and-routing.md)):** 3 ambientes independentes — Biblioteca (sidebar recolhível desktop + barra inferior/drawer mobile), Leitura (`/reader/:id` imersivo) e Administração (`/admin/*` independente).
- **Frontend ([`05`](05-frontend-architecture-adr.md)):** recomendada **Alternativa B (3 shells independentes + ES Modules nativos zero-build + CSS modular)**; alternativa secundária **Svelte 5 + Vite** sujeita à aprovação em `DEC-01`.
- **Modelo bibliográfico ([`06`](06-bibliographic-domain-model.md)):** separação `works → editions → books` (preservando `books.id` e todos os vínculos de anotações/progresso/CFI/Atlas) + bibliotecas físicas e virtuais sem duplicação de arquivos.
- **Metadados ([`07`](07-metadata-and-classification-strategy.md)):** blacklist de softwares-autor, ISBN + folha de rosto, BrasilAPI + Open Library + Crossref + Google Books (backoff 24h + latência real), separação identificação × classificação, faixas de confiança e revisão humana protegendo `locked_fields`.
- **Administração ([`08`](08-admin-and-task-management.md)):** 9 páginas dedicadas sob `/admin/*`, indicadores corrigidos e interface unificada de tarefas internas vs externas do SO (QPDF mantido `disabled` por padrão; Restic mantido desativado).
- **Responsividade e Wireframes ([`09`](09-responsive-wireframes.md)):** 6 breakpoints reais (360 a 1920 px) e 16 wireframes documentais alinhados à nova identidade visual escura quente com acento terracota ([`04`](04-design-system-principles.md)).
- **Roadmap, Dependências e Riscos ([`10`](10-data-migration-and-compatibility.md), [`11`](11-performance-security-and-accessibility.md), [`12`](12-implementation-roadmap.md)):** 11 fases (`13.1`–`13.11`) com migração aditiva `v13→v14`, remoção progressiva de código legado sem duplicação permanente e preservação integral da performance `v1.10.0` (768 MiB / 1 vCPU).
- **Decisões para Aprovação ([`13`](13-owner-decisions.md)):** 7 decisões estratégicas (`DEC-01` a `DEC-07`).

---

## 5. Arquivos Documentais Criados (`docs/v1.11.0/`)
1. `00-product-vision.md`
2. `01-current-product-inventory.md`
3. `02-information-architecture.md`
4. `03-navigation-and-routing.md`
5. `04-design-system-principles.md`
6. `05-frontend-architecture-adr.md`
7. `06-bibliographic-domain-model.md`
8. `07-metadata-and-classification-strategy.md`
9. `08-admin-and-task-management.md`
10. `09-responsive-wireframes.md`
11. `10-data-migration-and-compatibility.md`
12. `11-performance-security-and-accessibility.md`
13. `12-implementation-roadmap.md`
14. `13-owner-decisions.md`
15. `14-phase-13.1-final-report.md`

---

## 6. Confirmações de Governança
- **Código funcional alterado:** Nenhum (`0` arquivos `.py`, `.html`, `.css`, `.js` ou `Dockerfile` modificados).
- **Produção:** Totalmente intocada na `v1.10.0`.
- **Push / Merge:** Nenhum realizado (commits exclusivamente locais na branch `product/v1.11.0-phase-13.1-architecture`).

`PHASE_13_1_READY_FOR_OWNER_REVIEW`
