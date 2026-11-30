# Roadmap Oficial da Biblioteca 2.0 (`v1.11.0`) — Fases 13.1 a 13.11 (`12`)

A ordem proposta (`13.1` → `13.11`) foi validada quanto às dependências técnicas e é **totalmente viável sem alterações estruturais**. Apenas uma nota operacional: a correção da latência `0 ms` dos provedores entra naturalmente na **13.3**, e a correção de `books_bytes` (`0 B`) / `covers_size_bytes` entra na **13.8** (podendo ser antecipada como correção pontual caso desejado).

---

## Grafo de Dependências

```mermaid
flowchart LR
    P1["13.1 Arquitetura"] --> P2["13.2 Design System & Fundação"]
    P1 --> P3["13.3 Motor de Metadados"]
    P3 --> P4["13.4 Modelo Bibliográfico & Bibliotecas"]
    P2 --> P5["13.5 Início, Biblioteca & Busca"]
    P4 --> P5
    P4 --> P6["13.6 Páginas Bibliográficas"]
    P5 --> P6
    P2 --> P7["13.7 Meu Espaço"]
    P6 --> P7
    P2 --> P8["13.8 Administração Independente"]
    P3 --> P8
    P4 --> P8
    P5 --> P9["13.9 Mobile, Leitores & A11y"]
    P6 --> P9
    P7 --> P9
    P8 --> P9
    P9 --> P10["13.10 Integração & Validação"]
    P10 --> P11["13.11 Publicação v1.11.0"]
```

---

## Detalhamento das 11 Fases

| Fase | Objetivos e Escopo | Dependências | Entregáveis Principais | Riscos e Mitigação | Testes e Aceitação | Reversão | Decisões Requeridas |
|:---|:---|:---|:---|:---|:---|:---|:---|
| **13.1 — Arquitetura de produto** | Inventário, diagnóstico dos 23 problemas, IA, rotas, Design System, ADR frontend, domínio, wireframes e decisões. | `v1.10.0` (`720ef51`) | 15 documentos em `docs/v1.11.0/`. | Documentação excessiva desconectada do código (mitigado por inspeção direta). | Revisão do proprietário; zero código funcional alterado. | Remover branch documental. | Aprovação de `DEC-01` a `DEC-07`. |
| **13.2 — Design system e fundação frontend** | Tokens da nova identidade visual escura quente, componentes base (cards 2:3 e 16:9, sidebar recolhível, bottom nav, menus), roteador History API e 3 shells HTML. | `13.1` + `DEC-01`, `DEC-02` | `tokens.css`, `layout.css`, `components.css`, shell roteável, suporte FastAPI a rotas de página. | Regressão em `CSP enforce` ou `AssetManifest` (mitigado por testes CSP/manifesto). | Testes de rotas, CSP enforce, cache `immutable`, E2E de navegação base. | Reverter branch; zero mudança de banco. | `DEC-01` (Frontend), `DEC-02` (Temas). |
| **13.3 — Motor de identificação bibliográfica** | Blacklist de softwares-autor (`Adobe InDesign`), validação de ISBN/folha de rosto, BrasilAPI, latência real (`avg_latency_ms`), backoff/janela 24h Google Books, confiança + revisão humana. | `13.1` | `metadata_service.py` aprimorado, provedor BrasilAPI, separação identificação × classificação. | Rate limits externos em testes (mitigado por mocks determinísticos + cache). | Testes unitários de blacklist, ISBN, confiança, latência real e proteção de `locked_fields`. | Reverter serviço; dados existentes preservados. | `DEC-04` (API key opcional Google Books). |
| **13.4 — Modelo bibliográfico e bibliotecas inteligentes** | Migração `SCHEMA_VERSION` `13 → 14` (`works`, `editions`, `authors`, `series`, `publishers`, `libraries` físicas/virtuais, `tags`) preservando `books.id` e anotações. | `13.1`, `13.3` | Migração idempotente `v14`, backfill `1:1`, `libraries_service.py`, endpoints `/api/libraries/*` e `/api/works/*`. | Perda de vínculo de anotações ou lentidão em queries (mitigado por índices + preservação de `book_id`). | Testes de migração `v13→v14`, backfill, permissões em bibliotecas virtuais, backup/restore. | Restaurar backup `v13` + reverter código. | `DEC-03` (Política de agrupamento automático). |
| **13.5 — Início, biblioteca e busca** | Nova tela Início enxuta (`/`), `/libraries`, `/library/:id` (grade 2:3 limpa, filtros hierárquicos coerentes Categoria→Subcategoria, lista) e Busca global `/search`. | `13.2`, `13.4` | Views Início, Bibliotecas e Busca; remoção de prateleiras repetitivas e ampersands. | Regressão de tráfego/capas (mitigado por miniaturas WebP e `compact=1`). | E2E Playwright (Início, Biblioteca, filtro hierárquico, Busca, 0 erros console). | Reverter commits da fase. | — |
| **13.6 — Páginas bibliográficas** | Substituição do modal por páginas dedicadas `/book/:id`, `/author/:id`, `/series/:id`; seletor de edições; ocultação de campos vazios; ações admin contextuais. | `13.4`, `13.5` | Views Obra, Autor e Série; remoção do modal legado `#modal-book-details`. | Quebra de cliques em superfícies secundárias (mitigado por helper único de navegação). | E2E cobrindo entrada por Início, Biblioteca, Busca, Atlas e Clubes. | Reverter commits da fase. | `DEC-05` (Preview rápido opcional). |
| **13.7 — Meu espaço** | Consolidação de Favoritos, Quero ler, Coleções, Caderno, Atlas, Clubes e atividades compartilhadas em `/me/*` + atalhos na sidebar; remoção da aba "Nossa Biblioteca". | `13.2`, `13.6` | Views `/me/*` integrando `knowledge.js` e `shared_reading.js`; `/settings`. | Quebra de isolamento de privacidade ou Clubes privados (mitigado por testes IDOR/404). | Suíte completa de Atlas, Clubes, Caderno e E2E de `/me/*`. | Reverter commits da fase. | `DEC-06` (Atalhos diretos da sidebar). |
| **13.8 — Administração independente** | Shell `/admin/*` com sidebar própria, 9 páginas dedicadas, tarefa agendada unificada, correção de `books_bytes`/`covers_size_bytes` (`0 B`) e remoção de `#admin-section` de `app.js`. | `13.2`, `13.3`, `13.4` | Shell `/admin/*`, endpoints corrigidos de armazenamento/métricas/tarefas. | Vazamento de rota admin para usuário comum (mitigado por guarda server-side + `require_admin`). | Testes RBAC 403, CSRF, indicadores reais (não-zero), tarefas unificadas e E2E admin. | Reverter commits da fase. | — |
| **13.9 — Mobile, leitores e acessibilidade** | Refinamento real de 360/390/768 px (barra inferior + drawer + bottom-sheet de filtros), alinhamento visual do leitor PDF/EPUB (`/reader/:id`) e auditoria WCAG AA / teclado. | `13.5`–`13.8` | Responsividade validada nos 6 breakpoints, alias `/reader.html` → `/reader/:id`, a11y. | Regressão no leitor PDF/EPUB ou coordenadas de anotações (mitigado por E2E dedicados). | E2E em viewports 360, 390, 768, 1024, 1366, 1920 px + testes de teclado e leitores. | Reverter commits da fase. | — |
| **13.10 — Integração e validação** | Validação integral de migração `v13→v14` em cópia real do banco, segurança, benchmarks em staging isolado na VPS (`768 MiB`), memória/CPU e suíte completa + Docker. | `13.9` | Relatório de validação integrada, benchmarks Antes (`v1.10.0`) × Depois (`v1.11.0-rc`). | Degradação de performance ou RAM > 250 MiB (mitigado por profiling antes do release). | 100% testes unitários, API, E2E e Docker + benchmark staging verde. | Ajustes direcionados antes de publicar. | Aprovação para release `v1.11.0`. |
| **13.11 — Publicação da v1.11.0** | Bump `APP_VERSION=1.11.0`, PR + CI, backup pré-deploy na VPS, merge em `main`, imagem imutável GHCR, deploy via `lectoria-auto-update`, validação Tailscale e Release. | `13.10` | Release `v1.11.0` em produção + relatório final de validação. | Falha de migração em produção (mitigado por backup `v13` pré-deploy + rollback por digest). | Healthcheck, invariantes de hardening, validação funcional e `NO_EXECUTABLE_CHANGE`. | Rollback para `v1.10.0` + restore `v13`. | Autorização expressa de deploy. |


---

## Observações Registradas pelo Proprietário após Aprovação da Fase 13.5

### A. Itens de Acabamento Visual e Interação (Fases 13.8 / 13.9)
- Avaliar fileiras horizontais com navegação por setas e gestos na página inicial (`/`) em *Continuar lendo*, *Adicionados recentemente* e *Redescobrir no acervo*, evitando que uma única seção ocupe toda a primeira tela.
- Preservar a grade convencional na página `/libraries`.
- Melhorar a representação visual das séries utilizando composições das capas dos volumes existentes.
- Avaliar representação mais informativa para autores, sem depender de serviços externos de imagens.
- Compactar o cabeçalho das bibliotecas no mobile.
- Unificar os controles *Grade* e *Lista* em um componente segmentado responsivo.
- Melhorar o contraste dos menus contextuais sobre as capas.
- Corrigir o truncamento do placeholder do filtro de autores.
- Preservar integralmente a identidade editorial e a sobriedade visual estabelecidas.

### B. Evidências Bibliográficas para Revisão Administrativa (Fase 13.8)
Evidenciadas na validação com o acervo real (sem fusões destrutivas nem regras codificadas para títulos específicos):
- 89 das 193 obras ativas sem classificação temática.
- Possíveis entidades de autores compostas indevidamente por múltiplos autores concatenados.
- Capitalização inconsistente em títulos/autores antigos.
- Nomes de autores incompletos ou truncados em metadados internos antigos.
- Títulos contaminados por resíduos de nomes de arquivos.
- Possíveis séries ainda não identificadas (ex.: volumes diferenciados por subtítulo).
- Possíveis duplicidades bibliográficas pendentes de investigação administrativa.

### C. Investigação Futura de Desempenho do PDF.js e Linearização (Fase 13.9)
Registrada após o diagnóstico Tailscale Serve vs. SSH (sem ativar otimização global de PDFs nesta etapa):
- Verificação real da linearização dos PDFs grandes com `qpdf --check-linearization`.
- Investigação detalhada dos motivos pelos quais *Biologia Vol. 1* (`87,1 MB`, embora contenha `/Linearized` no cabeçalho) exigiu transferência integral (175 requisições `Range 206` = 100% do arquivo) antes de renderizar a primeira página.
- Testes controlados com representações derivadas linearizadas (`qpdf --linearize`), preservando integralmente os arquivos originais imutáveis.
- Avaliação do tamanho dos chunks (`rangeChunkSize`) e das opções de carregamento do PDF.js (`disableAutoFetch`, `disableStream`, `length`).
- Avaliação segura de cache HTTP para representações imutáveis pinadas por hash, garantindo preservação rigorosa de autenticação, privacidade entre usuários e invalidação/isolamento após logout.
