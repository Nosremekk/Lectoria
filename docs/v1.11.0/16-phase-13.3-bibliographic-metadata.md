# Lectoria — Fase 13.3: Identificação Bibliográfica e Enriquecimento de Metadados 2.0 (`16`)

**Data:** 2026-11-29  
**Checkpoint inicial:** `product/v1.11.0-phase-13.2-frontend-foundation` @ `f9c9e99`  
**Branch local:** `product/v1.11.0-phase-13.3-bibliographic-metadata`  
**Invariantes preservados:** `APP_VERSION = 1.10.0` | `SCHEMA_VERSION = 13` | Produção intocada na `v1.10.0` (zero push, merge ou deploy)

---

## 1. Arquivos Modificados e Criados

- `config.py`: adicionadas `GOOGLE_BOOKS_API_KEY` (via `LECTORIA_GOOGLE_BOOKS_API_KEY`, opcional, nunca logada/exposta) e `GOOGLE_BOOKS_429_COOLDOWN_SECONDS = 86400` (24h, `DEC-04`).
- `metadata_service.py`: evolução do motor existente (sem criar mecanismo paralelo) com filtro preciso de softwares produtores, extração de ISBN sensível a contexto CIP vs referências, diagnóstico de PDFs digitalizados sem camada textual + limite de tempo (`4,0s`), roteamento prioritário BrasilAPI (`978-85`/`978-65`) com curto-circuito, chave opcional redigida no Google Books, backoff persistente de 24h respeitando `Retry-After`, telemetria real de latência (`avg_latency_ms` via `perf_counter`, `None` sem chamadas) persistida em `system_settings` (`SCHEMA_VERSION=13` intacto) e guarda anti-conflito explicável.
- `library.py`: `get_discovery_shelves()` passa a filtrar autores via `normalize_author_name()`, eliminando prateleiras espúrias como *"Obras de Adobe InDesign 15.1 (Windows)"*.
- `background_enricher.py`: exposto `is_running` em `get_status()` (coordenação com `document_optimization_service`) e deduplicação estendida contra `self._current_book`.
- **Pendências pontuais da Fase 13.2 resolvidas:** `http_cache_service.py` (hash transitivo obsoleto sob `/static/m/<stale_hash>/...` agora retorna `HTTP 410 Gone` + `Cache-Control: no-store` + `X-Lectoria-Asset-Stale: 1`, impedindo mistura silenciosa de gerações incompatíveis), `tests/e2e/test_v1110_phase132_frontend_foundation_e2e.py` (`LECTORIA_SECURE_COOKIES=false`), `tests/test_v1110_phase132_frontend_foundation.py` e `docs/v1.11.0/15-phase-13.2-frontend-foundation.md`.
- `tests/test_v1110_phase133_bibliographic_metadata.py`: suíte dedicada + amostra reproduzível de 30 casos bibliográficos.

---

## 2. Arquitetura do Mecanismo de Identificação e Estratégia de Provedores

1. **Extração local progressiva:** lê metadados internos do PDF/EPUB, nome do arquivo, folha de rosto e CIP (até 10 páginas iniciais + 2 finais, máx. 24.000 caracteres e teto de 4,0s). Softwares produtores (`Adobe InDesign`, `Microsoft Word`, `LibreOffice`, `calibre`, `pdfTeX`, `.indd`, etc.) são classificados em `production_software` e nunca aceitos como autoria; autores humanos legítimos (ex.: *William Wordsworth*) são preservados. PDFs sem camada textual recebem `is_scanned_no_text=True` e `extraction_diagnosis="scanned_no_text_layer"` sem travar a fila.
2. **Validação e contexto de ISBN:** valida dígito verificador ISBN-10/13, converte ISBN-10 → ISBN-13 e pontua contexto (CIP/Copyright > prefixo `ISBN` > citações em `Referências`/`Bibliografia`).
3. **Ordem de provedores e curto-circuito:**
   - Para ISBN brasileiro (`978-85` / `978-65`): **BrasilAPI** primeiro; se retornar candidato confiável (`>= 85` e sem conflitos), encerra imediatamente sem acionar Open Library, Google Books ou Crossref.
   - Demais ISBNs: **Open Library** (curto-circuito se confiável) → **Google Books** (com chave opcional redigida e cooldown persistente de 24h em `metadata_provider_stats.cooldown_until` respeitando `Retry-After`) → **Crossref**.
4. **Critérios de confiança e rejeição (precisão acima de cobertura):**
   - `volume_conflict`: `-45,0` (bloqueia aplicação automática mesmo com ISBN idêntico).
   - `title_conflict` em match de ISBN (`title_sim < 0,25` com título não genérico): `-35,0` (bloqueia aplicação automática).
   - `author_conflict` (`author_sim < 0,20` entre autores humanos válidos): `-25,0` (bloqueia aplicação automática).
   - `language_conflict`: `-12,0`.
   - Qualquer conflito forte limita o score a `<= 74,9` (`needs_review` ou `insufficient`), jamais `reliable`.

---

## 3. Comparação Antes × Depois (Amostra Sintética de Regressão de 30 Casos do Mecanismo de Scoring)

> **Nota metodológica:** os 30 casos abaixo constituem uma **amostra sintética de regressão do mecanismo de scoring**, e não uma avaliação de precisão bibliográfica sobre livros reais. Da mesma forma, os valores de `avg_latency_ms > 0` verificados na suíte unitária são obtidos sobre respostas HTTP simuladas e validam exclusivamente a instrumentação de cálculo/persistência da telemetria, não representando latências reais observadas de provedores externos (a avaliação real com o acervo da VPS é conduzida na Fase 13.4).

| Métrica (Amostra sintética de regressão — 30 casos) | Mecanismo Anterior (`v1.10.0`) | Novo Mecanismo (Fase 13.3) |
|:---|:---|:---|
| **Verdadeiros positivos (`reliable` corretos no scoring sintético)** | 15 / 15 | **15 / 15** |
| **Falsos positivos aplicados automaticamente (conflitos de volume/título/autor)** | Aplicava `reliable` em ISBN igual com volume ou título conflitante | **0 / 15** |
| **Prateleira *"Obras de Adobe InDesign..."*** | Gerada quando `>= 2` livros | **Bloqueada (0 ocorrências)** |
| **ISBN de ficha CIP vs Referências** | Pegava primeiro ISBN em ordem linear | **Prioriza CIP/Copyright** |
| **Chamadas externas em ISBN brasileiro resolvido pela BrasilAPI** | 4 provedores em sequência | **1 chamada (curto-circuito) + cache hit subsequente** |
| **Instrumentação de latência (`avg_latency_ms`)** | Sempre `0 ms` | **EMA real (> 0 ms após chamada; `None` sem chamadas)** |
| **Backoff Google Books após HTTP 429** | 60s apenas em memória | **24h persistente em SQLite (ou `Retry-After` maior)** |

### Exemplos Concretos de Conflitos Evitados
- `Biologia Moderna Vol. 1` × `Biologia Moderna Vol. 2` com mesmo ISBN → penalidade `volume_conflict = -45.0`, rebaixado para revisão (`confidence != "reliable"`).
- `Crítica da Razão Pura` (Kant) × `Receitas Rápidas de Cozinha` com ISBN reaproveitado/errado → penalidade `title_conflict = -35.0`, nunca aplicado automaticamente.
- Metadados corrigidos manualmente (`manual_override` / `locked_fields`) e capas personalizadas permanecem integralmente preservados.

---

## 4. Resultados dos Testes, Limitações e Próxima Fase

- **Unitários + Integração (`--ignore=tests/e2e`):** **370 passed**, 2 skipped (Docker daemon local — **não executados localmente**), **0 failed**.
- **E2E Playwright (`tests/e2e`):** **57 passed**, **0 failed** (executados sobre o código final).
- **Total Geral:** **427 passed, 2 skipped, 0 failed**.
- **Limitações reais:** (1) os 2 testes Docker não foram executados localmente por ausência de daemon Docker (executados no CI); (2) documentos digitalizados sem camada textual recebem diagnóstico claro (`scanned_no_text_layer`), sem OCR automático nesta fase; (3) telemetria estendida (`avg_latency_ms`, `cache_hits`) usa `system_settings` para preservar `SCHEMA_VERSION=13`, podendo receber colunas dedicadas na migração `v13 → v14` da **Fase 13.4**.
- **Dependências para a Fase 13.4:** o modelo bibliográfico (`works`, `editions`, `authors`, `series`, `libraries`) consumirá diretamente `normalize_author_name()`, `is_production_software_author()`, `production_software`, `is_brazilian_isbn()` e os scores explicáveis anti-conflito desta fase.
