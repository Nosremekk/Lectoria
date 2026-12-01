# Lectoria v1.11.0 — Fase 13.7: Meu Espaço, Atlas, Clubes e Consolidação da Comunidade

## 1. Decisões Consolidadas e Atualização do Roadmap

Antes da implementação da Fase 13.7 (branch `product/v1.11.0-phase-13.7-my-space-atlas-clubs`, mantendo `APP_VERSION=1.10.0` e `SCHEMA_VERSION=14`), foram consolidadas as decisões documentais no commit `6c81be0`:

1. **Infraestrutura privada aprovada**: aprovação formal do Caddy privado sobre Tailscale em Fedora, celular e tablet registrada em [21-caddy-tailscale-production-migration.md](21-caddy-tailscale-production-migration.md) com itens de manutenção futura; numeração de [docs/DEPLOYMENT.md](../DEPLOYMENT.md) corrigida (`## 6. Proxy Reverso e Acesso Privado (Opcional)`).
2. **Fase 13.6 encerrada**: aprovação visual da página bibliográfica (`/book/:id`) e itens de acabamento registrados em [19-phase-13.6-work-detail-page.md](19-phase-13.6-work-detail-page.md); correção `parseSynopsisParagraphs()` implantada e **confirmada visualmente em *A peste* no staging real**.
3. **Roadmap oficial ampliado (`13.1` → `13.12`)**: atualizado em [12-implementation-roadmap.md](12-implementation-roadmap.md) contemplando Administração/Qualidade Bibliográfica/Capas/Upload Web (`13.8`), Reformulação Completa e Performance dos Leitores (`13.9`), Curadoria Assistida do Acervo Pessoal separada do núcleo open source (`13.10`), Integração/Polimento/Validação Final (`13.11`) e Publicação `v1.11.0` (`13.12`).

---

## 2. Funcionalidades Implementadas na Fase 13.7

### 2.1 Backend ([bibliographic_service.py](../../bibliographic_service.py), [main.py](../../main.py))
- Novo endpoint consolidado **`GET /api/v2/me/overview`** (`Cache-Control: private, no-store`, `Vary: Cookie`) sem alteração de schema (`SCHEMA_VERSION=14`) e com isolamento estrito por `user_id` e `source_id` autorizado:
  - Estatísticas reais (`books_in_progress`, `books_completed`, `total_pages_read`, `favorites_count`, `want_to_read_count`, `collections_count`, `reviews_count`, `highlights_count`, `notes_count`, `bookmarks_count`, `atlas_concepts_count`, `atlas_reflections_count`, `clubs_count`).
  - Listas de livros em andamento, histórico cronológico, favoritos, quero ler, avaliações/resenhas pessoais e caderno pessoal (destaques + notas com link direto à página).

### 2.2 Meu Espaço e Consolidação da "Nossa Biblioteca" ([my-space.js](../../static/js/v2/views/my-space.js))
- **`/me`**: visão pessoal editorial com estatísticas reais clicáveis, leituras em andamento (barra de progresso + CTA *Continuar* / *Ficha da obra*), minhas avaliações/resenhas e histórico recente.
- **`/me/favorites`** e **`/me/want-to-read`**: grades dedicadas de favoritos e fila de leitura.
- **`/me/collections`**: CRUD completo de coleções pessoais (criar, listar, visualizar livros da coleção, remover livro, excluir coleção).
- **`/me/notebook`**: caderno pessoal de destaques e notas com filtro por tipo (`Tudo` / `Destaques` / `Notas`), busca instantânea e abertura direta no leitor (`/reader/:id#page=N`).
- **`/me/community`** *(consolidação funcional da antiga "Nossa Biblioteca")*: mural de atividade consentida (`/api/social/feed`), recomendações com formulário de publicação (`/api/social/recommendations`) e citações compartilhadas (`/api/social/annotations`), preservando 100% dos dados históricos, permissões e privacidade.
- **`/settings`**: edição de perfil (`/api/profile/me`), controles granulares de privacidade (`/api/profile/me/privacy`) e encerramento seguro de sessão.

### 2.3 Atlas Integrado ao Novo Design System ([atlas.js](../../static/js/v2/views/atlas.js))
- **`/me/atlas`**: substituição integral da ponte de transição por interface editorial completa com 7 sub-abas:
  - **Visão geral** (`/api/knowledge/summary` com contadores reais e itens recentes).
  - **Conceitos** (CRUD, tags, painel de detalhes com backlinks recebidos/enviados e navegação direta para obras/conceitos).
  - **Reflexões** (CRUD com vínculo opcional a obra e renderização segura em parágrafos sem `innerHTML`, 100% compatível com `CSP enforce`).
  - **Conexões semânticas** (listagem, criação entre conceitos/reflexões/obras e remoção).
  - **Pesquisa FTS5** (`/api/knowledge/search`).
  - **Mapa SVG local** (`/api/knowledge/graph?entity_type=...&entity_id=...`, construído via `createElementNS`, interativo para recentralizar ou abrir obras).
  - **Exportação portável** (Markdown `.zip`, JSON v2.0, CSV).

### 2.4 Clubes de Leitura e Leitura Compartilhada ([clubs.js](../../static/js/v2/views/clubs.js))
- **`/me/clubs`**: listagem de clubes do usuário e públicos, gestão de convites pendentes (Aceitar/Recusar), criação de clube público ou privado e adesão a clubes públicos.
- **`/me/clubs/:id`**: detalhe do clube (com tratamento honesto de `404` anti-enumeração para clubes privados), gestão de leituras coletivas (criação para `owner`/`moderator`), lista de membros e papéis.
- **`/me/clubs/:id/readings/:rid`**: painel de leitura coletiva com **Discussões** (tópicos, respostas encadeadas e proteção real de spoilers com carregamento sob demanda ao clicar em *Revelar spoiler*), **Metas voluntárias** (sem sincronização compulsória de progresso privado) e **Citações compartilhadas voluntárias**, respeitando o modo somente-leitura para leituras concluídas/canceladas ou clubes arquivados.

### 2.5 Shell, Sidebar e Responsividade
- Atualizados [library-shell.js](../../static/js/v2/library-shell.js), [shell.js](../../static/js/v2/layouts/shell.js), [components.css](../../static/css/v2/components.css) e [responsive.css](../../static/css/v2/responsive.css).
- Corrigida chave de entidades HTML em [work-detail.js](../../static/js/v2/views/work-detail.js) (commit `bc1bfaa`) para conformidade integral com a auditoria estática de ampersand da Fase 13.2.

---

## 3. Resultados da Validação Automatizada

| Suíte | Resultado | Observação |
| :--- | :--- | :--- |
| Testes unitários e integração (`pytest --ignore=tests/e2e -q -rs`) | **380 aprovados, 2 ignorados, 0 falhas** | Inclui `tests/test_v1110_phase137_my_space_atlas_clubs.py` (isolamento de usuário/fonte e `404` de clube privado). Os 2 testes ignorados (`test_v192_docker_auto_update_integration.py` e `test_v192_docker_hardening_integration.py`) exigem Docker Engine no host local e rodam no CI. |
| Testes E2E completos (`pytest tests/e2e -q`) | **60 aprovados, 0 falhas** | Inclui `tests/e2e/test_v1110_phase137_my_space_atlas_clubs_e2e.py` em Chromium headless com `CSP_MODE=enforce`, desktop `1366×900` e mobile `390×844`. |

---

## 4. Validação no Staging Real (`lectoria-p134-staging`)

- **Checkpoint recuperável**: `/srv/nosreme/lectoria-p134-staging/checkpoints/pre_p137/` (`lectoria.db` 7,0 MB + `compose.yaml`).
- **Produção e proxy definitivo**: `lectoria` (`v1.10.0`) e `lectoria-proxy` (`https://srv2137600.tailf5c3ce.ts.net/api/health`) confirmados `healthy` e intocados.
- **Limpeza pós-validação**: `STAGING_SESSIONS_AFTER = 0` e túnel SSH temporário encerrado.

### 4.1 Latência Real na VPS (`127.0.0.1:18765`, mediana 5×) e Métricas de Página (Playwright)

| Endpoint / Rota | Latência API (mediana) | Requisições (cache frio) | Transferência (cache frio) | Erros Console/HTTP | Overflow Mobile `390px` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `/me` (`/api/v2/me/overview`) | **8,23 ms** (27,1 KB) | 24 | 306 KB | 0 | `false` |
| `/me/favorites` | 8,23 ms | 25 | 308 KB | 0 | `false` |
| `/me/collections` (`/api/collections`) | **5,90 ms** | 24 | 279 KB | 0 | `false` |
| `/me/notebook` | 8,23 ms | 24 | 306 KB | 0 | `false` |
| `/me/community` (`/api/social/feed`) | **11,40 ms** (9,0 KB) | 27 | 555 KB | 0 | `false` |
| `/me/atlas` (`/api/knowledge/summary`) | **6,79 ms** (1,4 KB) | 24 | 280 KB | 0 | `false` |
| `/me/clubs` (`/api/reading-clubs`) | **4,13 ms** | 25 | 279 KB | 0 | `false` |
| `/book/:id` (*A peste* — fix sinopse EPUB) | — | 25 | 340 KB | 0 (`raw_html=false`) | `false` |

### 4.2 Screenshots Reais Capturados (`/home/vini/lectoria_screenshots/p137_real_staging/`)
1. `01_me_overview_1366.png` — `/me` com dados reais do usuário `vini` (33 em andamento, 3 concluídos, 901 páginas, 8 destaques/notas, 3 itens no Atlas, 1 clube ativo, resenha de *Sociedade do cansaço*).
2. `02_me_favorites_1366.png` — `/me/favorites`.
3. `03_me_collections_1366.png` — `/me/collections`.
4. `04_me_notebook_1366.png` — `/me/notebook`.
5. `05_me_community_1366.png` — `/me/community` (antiga Nossa Biblioteca consolidada).
6. `06_me_atlas_1366.png` — `/me/atlas` preservando os 2 conceitos reais (*Racionalidade instrumental*, *Tecnica*), 1 reflexão e 2 conexões.
7. `07_me_clubs_1366.png` — `/me/clubs` preservando o clube privado real do usuário.
8. `08_book_a_peste_synopsis_fixed_1366.png` — `/book/0d5333d1-...` (*A peste*) confirmando visualmente a correção `parseSynopsisParagraphs()` sem nenhuma tag HTML bruta.
9. `09_me_overview_mobile_390.png` — `/me` em mobile `390×844`.
10. `10_me_atlas_mobile_390.png` — `/me/atlas` em mobile `390×844`.

---

## 5. Limitações e Pendências Conhecidas
- A subnavegação horizontal `.v2-me-subnav` coexiste com os atalhos da sidebar em desktop (útil no mobile/tablet e na troca rápida entre seções; pode ser refinada na etapa de acabamento visual da Fase 13.11).
- Em `/me/community`, o carregamento de `/api/books?compact=1` para popular o seletor de recomendações eleva o peso inicial para `555 KB` (pode ser carregado sob demanda apenas ao abrir a aba *Recomendações* na etapa de polimento).
- A rota de compatibilidade `/classic` continua preservada até a validação final da `v1.11.0`.

## 5. Correções de Regressão Pós-Revisão Visual (Encerramento da Fase 13.7)

Após revisão dos 10 screenshots reais pelo proprietário, foram corrigidas e cobertas por testes E2E específicos:
- **Dimensionamento consistente de cartões com 1–2 obras**: corrigida a classe `.v2-book-grid` em `my-space.js` (antes `.v2-grid`) e adicionado `max-width: 220px` em `.v2-book-grid > .v2-book-card`, garantindo dimensões uniformes em Favoritos, Quero ler e demais grades com 0, 1, 2 ou muitas obras (validado via `bounding_box()` em `140px–230px`).
- **Seleção única e `aria-current="page"` na sidebar**: `setActivePath()` em `shell.js` passou a tratar `/me` com correspondência exata na sidebar (mantendo o agrupamento apenas na barra inferior mobile), eliminando a marcação simultânea de *Visão geral* com *Atlas* ou *Clubes*.
- **Eliminação de duplicação no desktop e compactação mobile**: `.v2-me-subnav` oculta no desktop (`> 768px`, priorizando a sidebar) e compactada em faixa horizontal rolável de linha única no mobile (`<= 768px`), acompanhada por `.v2-tab-strip` também em linha única rolável no Atlas (`height <= 60px` validado no E2E).

`PHASE_13_7_APPROVED`
