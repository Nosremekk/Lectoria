# Roadmap Oficial da Biblioteca 2.0 (`v1.11.0`) — Fases 13.1 a 13.12 (`12`)

A ordem proposta (`13.1` → `13.12`) foi conciliada após a aprovação das Fases 13.1–13.6 e da migração definitiva de infraestrutura (Caddy privado sobre Tailscale), preservando integralmente todas as entregas anteriores e incorporando a ampliação formal do escopo de Administração/Capas/Upload Web (`13.8`), Reformulação e Performance dos Leitores (`13.9`), Curadoria Assistida do Acervo Pessoal (`13.10`), Validação Final (`13.11`) e Publicação `v1.11.0` (`13.12`).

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
    P2 --> P7["13.7 Meu Espaço, Atlas & Clubes"]
    P6 --> P7
    P2 --> P8["13.8 Admin, Capas & Upload Web"]
    P3 --> P8
    P4 --> P8
    P5 --> P9["13.9 Leitores PDF/EPUB, Mobile & Perf"]
    P6 --> P9
    P7 --> P9
    P8 --> P9
    P8 --> P10["13.10 Curadoria Assistida (Acervo Pessoal)"]
    P9 --> P11["13.11 Integração, Polimento & Validação Final"]
    P10 --> P11
    P11 --> P12["13.12 Publicação v1.11.0"]
```

---

## Detalhamento das 12 Fases

| Fase | Objetivos e Escopo | Dependências | Entregáveis Principais | Riscos e Mitigação | Testes e Aceitação | Reversão | Decisões Requeridas |
|:---|:---|:---|:---|:---|:---|:---|:---|
| **13.1 — Arquitetura de produto** *(concluída)* | Inventário, diagnóstico dos 23 problemas, IA, rotas, Design System, ADR frontend, domínio, wireframes e decisões. | `v1.10.0` (`720ef51`) | 15 documentos em `docs/v1.11.0/`. | Documentação excessiva desconectada do código (mitigado por inspeção direta). | Revisão do proprietário; zero código funcional alterado. | Remover branch documental. | Aprovação de `DEC-01` a `DEC-07`. |
| **13.2 — Design system e fundação frontend** *(concluída)* | Tokens da nova identidade visual escura quente, componentes base (cards 2:3 e 16:9, sidebar recolhível, bottom nav, menus), roteador History API e 3 shells HTML. | `13.1` + `DEC-01`, `DEC-02` | `tokens.css`, `layout.css`, `components.css`, shell roteável, suporte FastAPI a rotas de página. | Regressão em `CSP enforce` ou `AssetManifest` (mitigado por testes CSP/manifesto). | Testes de rotas, CSP enforce, cache `immutable`, E2E de navegação base. | Reverter branch; zero mudança de banco. | `DEC-01`, `DEC-02`. |
| **13.3 — Motor de identificação bibliográfica** *(concluída)* | Blacklist de softwares-autor (`Adobe InDesign`), validação de ISBN/folha de rosto, BrasilAPI, latência real (`avg_latency_ms`), backoff/janela 24h Google Books, confiança + revisão humana. | `13.1` | `metadata_service.py` aprimorado, provedor BrasilAPI, separação identificação × classificação. | Rate limits externos em testes (mitigado por mocks determinísticos + cache). | Testes unitários de blacklist, ISBN, confiança, latência real e proteção de `locked_fields`. | Reverter serviço; dados existentes preservados. | `DEC-04`. |
| **13.4 — Modelo bibliográfico e bibliotecas inteligentes** *(concluída)* | Migração `SCHEMA_VERSION` `13 → 14` (`works`, `editions`, `authors`, `series`, `publishers`, `libraries`, `tags`) preservando `books.id` e anotações. | `13.1`, `13.3` | Migração idempotente `v14`, backfill, `bibliographic_service.py`, endpoints `/api/v2/*`. | Perda de vínculo de anotações ou lentidão (mitigado por índices + preservação de `book_id`). | Testes de migração `v13→v14`, backfill, permissões, backup/restore e staging real. | Restaurar backup `v13` + reverter código. | `DEC-03`. |
| **13.5 — Início, biblioteca e busca** *(concluída)* | Nova tela Início enxuta (`/`), `/libraries`, `/library/:id`, filtros hierárquicos Categoria→Subcategoria, Grade/Lista e Busca global `/search`. | `13.2`, `13.4` | Views Início, Bibliotecas e Busca; rota de compatibilidade `/classic`. | Regressão de tráfego/capas (mitigado por miniaturas WebP e `compact=1`). | E2E Playwright + 14 screenshots reais em staging. | Reverter commits da fase. | — |
| **13.6 — Páginas bibliográficas** *(concluída e aprovada)* | Página dedicada `/book/:id` distinguindo Obra → Edição → Arquivo, seletor de edições, série/volumes, ações pessoais e estados incompletos honestos. | `13.4`, `13.5` | `work-detail.js`, `get_work_detail` em lote, sanitização segura de sinopses EPUB. | Quebra de cliques ou dados inventados (mitigado por testes e inspeção real). | Suíte completa + E2E + 9 screenshots reais em staging. | Reverter commits da fase. | `DEC-05`. |
| **13.7 — Meu espaço, Atlas e Clubes** *(concluída e aprovada)* | Consolidação de Meu Espaço (`/me/*`), integração completa do Atlas e dos Clubes ao novo design system e consolidação da antiga "Nossa Biblioteca" com equivalência funcional comprovada. | `13.2`, `13.6` | Views `/me`, `/me/favorites`, `/me/want-to-read`, `/me/collections`, `/me/notebook`, `/me/community`, `/me/atlas`, `/me/clubs`, `/settings`. | Quebra de isolamento de privacidade ou Clubes privados (mitigado por testes IDOR/404). | Suíte completa de Atlas, Clubes, Caderno, Social e E2E de `/me/*`. | Reverter commits da fase. | `DEC-06`. |
| **13.8 — Administração independente, qualidade bibliográfica, capas e upload web** *(concluída — aguardando revisão)* | Shell `/admin/*` dedicado, correção de `books_bytes`/`covers_size_bytes`, edição individual/lote de metadados com proveniência/confiança/reversibilidade, gerenciamento completo de capas e **upload web em streaming de PDF/EPUB** para bibliotecas gerenciadas (preservando bibliotecas externas `:ro`). | `13.2`, `13.3`, `13.4` | Shell `/admin/*` (9 áreas), `SCHEMA_VERSION=15`, `admin_bibliographic_service.py`, `import_service.py`, gestor de capas reversível e upload web em streaming. | Exposição admin, sobrescrita de originais ou RAM excessiva no upload (mitigado por RBAC, volume dedicado, publicação atômica, limites e validação estrutural). | Testes RBAC 403, CSRF, segurança de upload (path traversal/symlinks/ZIP bomb), capas, metadados, E2E admin e staging real. | Restaurar checkpoint `pre_p138` (`v14`) + reverter commits; originais `:ro` intactos. | Revisão do proprietário (`PHASE_13_8_READY_FOR_OWNER_REVIEW`). |
| **13.9 — Reformulação completa dos leitores PDF/EPUB, performance e mobile/a11y** *(concluída e aprovada)* | Redesign editorial e funcional completo dos leitores (barra superior podada a ≤ 5 ícones SVG, popovers consolidados de Aparência e Mais Opções, atenuação noturna da folha PDF com 3 níveis de contraste sem inversão de imagens, botão Caneta + barra ancorada sem corte ao lado do Caderno com Desfazer e *palm rejection*, Modo Foco + `visualViewport`, rodapé terracota com marcadores clicáveis, sumário PDF `getOutline()`, busca textual EPUB, teto DPR `<= 2`, eliminação de `getPage(1)` e investigação empírica de `qpdf`). | `13.5`–`13.8` | `static/css/v2/reader.css`, `static/js/v2/reader-enhancements.js`, `static/reader.html`, `static/js/reader.js`, relatório `25-phase-13.9-readers-redesign.md` e 8 screenshots reais em staging. | Regressão de coordenadas de anotações ou consumo de RAM em tablet (mitigado por testes E2E e teto DPR). | 15 suítes E2E/regressão aprovadas (`100%`, incluindo 8 breakpoints e CSP enforce) + benchmark 5× frio/quente em staging. | Restaurar checkpoint `pre_p139` + reverter branch; originais preservados. | Aprovada funcionalmente pelo proprietário. |
| **13.10 — Curadoria assistida do acervo pessoal** *(concluída)* | Processo assistido (sem dependência obrigatória de IA paga) dedicado à melhoria sistemática do acervo real do proprietário em staging isolado: inventário completo das 193 obras, aplicação auditada e reversível dos Lotes 1–4 + varredura residual (`119` registros bibliográficos + `19` capas extraídas), levando obras sem categoria de `89 → 0` (`100%` classificadas), títulos em caixa inconsistente `10 → 0`, séries `24 → 56` volumes e capas reais `83,9% → 93,8%`, preservando integralmente originais `:ro` e dados pessoais. | `13.8`, `13.9` | `admin_bibliographic_service.py` (`apply_curation_batch_proposals`), relatório anonimizado `26-phase-13.10-personal-curation.md`, artefatos nominais e 4 screenshots exclusivamente locais fora do Git (`~/lectoria_curation/`, `~/lectoria_screenshots/p1310_curation/`). | Alucinação de metadados ou exposição de dados privados (mitigado por revisão humana por lote, evidência documental direta, proibição de versionar dados pessoais e preservação de `books.id`/hashes). | Testes unitários de `dry_run`, `manual_lock_fields` e reversão (`3/3`) + auditoria final Antes × Depois (`integrity=ok`, `fk=0`, `sessions=0`). | Reverter lotes via histórico bibliográfico ou checkpoints `pre_p1310.db` / `pre_p1310_batches_2_4.db`. | Aguardando autorização do proprietário para iniciar a Fase 13.11. |
| **13.11 — Integração, polimento visual e validação final** *(concluída — pronta para Fase 13.12)* | Acabamento visual consolidado (Admin 100% em PT-BR, provedores padronizados, pluralizações naturais, Atlas mobile com barra única, notas expansíveis no Caderno, popover EPUB limpo e botão Caneta 1-toque no PDF mobile), validação real de migração `v13→v15` sobre cópia RO do banco de produção, ciclo backup/restore, suíte completa (`383` unit/API + `8/8` E2E + `2/2` Docker integração reais). | `13.9`, `13.10` | Relatório integrado `27-phase-13.11-integration-and-final-validation.md`, staging final validado (`pre_p1311.db`, `sessions=0`) e 8 screenshots em `~/lectoria_screenshots/p1311_final/`. | Degradação ou regressão pré-release (mitigado por 393 testes reais sem skips mascarados e migração isolada `v13→v15`). | `383/383` unit/API + `8/8` E2E + `2/2` Docker integração reais + migração `v13→v15` `integrity=ok, fk=0`. | Ajustes direcionados antes de publicar. | Aguardando aprovação final do proprietário para iniciar a Fase 13.12 (`v1.11.0`). |
| **13.12 — Publicação da v1.11.0** *(concluída)* | Bump `APP_VERSION=1.11.0`, merge em `main` (`a7ccb30`), CI `447/447` verde (`run 49620591687`), promoção imutável `v1.11.0` no GHCR (`sha256:f1c3e557...27bc`, `run 49624057623`), backup pré-deploy `schema 13`, deploy controlado (`Schema 13 → 15`, `integrity=ok`, `fk=0`), aplicação reversível da curadoria em produção (`0` sem categoria, `94,3%` capas reais), reativação do `lectoria-auto-update.timer` e confirmação de `NO_EXECUTABLE_CHANGE`. | `13.11` | Release `v1.11.0` em produção + relatório final `28-phase-13.12-v1.11.0-release.md`. | Falha de migração em produção (mitigado por backup `v13` pré-deploy + rollback por digest). | Healthcheck `v1.11.0`, `Schema v15`, `integrity=ok`, `fk=0`, `55 MiB` RAM e `NO_EXECUTABLE_CHANGE`. | Rollback para `v1.10.0` + restore `v13`. | Concluída e validada em produção. |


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
- Investigação de carregamento prioritário da página solicitada, pré-carregamento adaptativo, consumo de memória em tablets e renderização de páginas com muitas imagens (utilizando *Biologia Vol. 1* como benchmark real, sem ativar otimização global antes de validação e autorização).

### D. Acabamento Visual da Página Bibliográfica (pós-Fase 13.6 — Fase 13.11)
Registrados após aprovação visual da Fase 13.6 (não bloqueantes):
- Melhor aproveitamento do espaço ao lado da capa; hierarquia mais clara entre ações primárias e secundárias; ícones acessíveis para ações secundárias.
- Sinopses com largura confortável de leitura e expansão opcional; ficha bibliográfica mais compacta.
- Capas dos volumes na navegação de séries; compactação das ações e do cabeçalho no mobile; revisão das interações de coleções e seleção de edições.

### E. Ampliação da Fase 13.8 — Qualidade Bibliográfica, Capas e Upload Web
1. **Qualidade bibliográfica**: edição individual e em lote, detecção de campos ausentes/suspeitos/contraditórios, proveniência e confiança por campo, comparação atual × proposta, revisão de autores/coautores/títulos/subtítulos/séries/volumes/editoras/idiomas/ISBNs/categorias, detecção de duplicidades, fusões e separações reversíveis, histórico de alterações, proteção contra sobrescrita automática de campos manuais, reprocessamento seletivo e tratamento adequado de apostilas/artigos/materiais sem ISBN (investigando casos reais como *Apostila MED 1*, *História da Filosofia*, *As Leis* e títulos contaminados, sem regras hardcoded no núcleo genérico).
2. **Gerenciamento de capas**: extração do EPUB, identificação nas primeiras páginas do PDF, seleção manual de página do PDF como capa, upload de imagem personalizada, recuperação externa apenas para edição confirmada (nunca misturando edições diferentes sem revisão), capa editorial de fallback, regeneração segura de miniaturas e preservação de capas personalizadas.
3. **Upload web de PDF e EPUB** (independente de Tailscale, Caddy ou Hostinger):
   - Seleção simples/múltipla, arrastar e soltar, suporte a desktop/celular/tablet, progresso individual e geral, cancelamento/interrupções, avaliação de uploads retomáveis, seleção de biblioteca de destino e subdiretório autorizado, organização previsível, deduplicação por hash, extração inicial de metadados/capas, processamento assíncrono e relatório de importação/erros.
   - Distinção arquitetural estrita entre **bibliotecas externas somente-leitura (`:ro`)** e **bibliotecas gerenciadas pelo Lectoria** (volume dedicado integrado ao modelo de fontes, sem conceder escrita ao acervo original).
   - Requisitos de segurança e estabilidade: upload em streaming (sem carregar arquivo inteiro na RAM), limites configuráveis de tamanho e concorrência, checagem de espaço em disco, arquivos temporários + publicação atômica, validação estrutural de PDF/EPUB, proteção contra path traversal/symlinks/ZIP bombs/sobrescrita, autorização por usuário/biblioteca, CSRF, auditoria, limpeza de uploads incompletos, recuperação após queda do servidor e estratégia explícita de backup dos arquivos importados.

### F. Ampliação da Fase 13.9 — Reformulação Completa dos Leitores PDF e EPUB
- Antes da implementação, produzir **inventário funcional dos leitores existentes e propostas visuais** (não tratar como simples troca de cores).
- Escopo editorial e maduro (especialmente em tablets): barra de ferramentas redesenhada, modo imersivo, ocultação inteligente de controles, navegação por páginas/capítulos, sumário lateral, miniaturas PDF sob demanda, indicadores discretos de progresso, zoom/ajuste de página, temas claro/escuro/sépia, tipografia EPUB, experiência touch/gestos, ferramentas de anotação (marcadores, destaques, desenhos, notas), acesso ao caderno de estudos, acessibilidade/teclado e layout responsivo completo, preservando 100% da compatibilidade com anotações legadas.

### G. Nova Fase 13.10 — Curadoria Assistida do Acervo Pessoal (Separada do Núcleo Open Source)
- Processo assistido por IA (sem dependência obrigatória de serviços pagos de IA) para inventariar obras/edições/arquivos, examinar capas/folhas de rosto/fichas catalográficas/metadados, consultar fontes confiáveis, distinguir ausência de erro (sem inventar dados), aplicar correções em lotes revisáveis e reversíveis e medir evolução da qualidade.
- Avaliar exportação opcional de metadados para arquivos sidecar, manifestos portáveis e cópias de PDFs (Info/XMP) e EPUBs corrigidos — sem modificar originais automaticamente e exigindo design prévio de preservação de identidade, progresso, anotações, marcadores, hashes, backups e rollback antes de qualquer substituição futura.

### H. Manutenção Futura da Infraestrutura Privada (Caddy sobre Tailscale — Aprovada)
- Acompanhamento da renovação efetiva do certificado Let's Encrypt (`Feb 5 2027`), supervisão contínua via systemd (`lectoria-proxy.service`), validação pós-reboot autorizado, atualizações de segurança do digest fixado do Caddy e limitação vigente da ACL IPv6 (detalhes em [21-caddy-tailscale-production-migration.md](21-caddy-tailscale-production-migration.md)).

### I. Melhorias Visuais e de Experiência de Meu Espaço, Atlas e Clubes (Fase 13.11)
Registradas na aprovação da Fase 13.7 (preservando identidade editorial, paleta e arquitetura frontend):
- Compactar estatísticas de Meu espaço, melhorar alinhamento dos cartões de estatísticas e priorizar leituras em andamento com pequenas capas.
- Oferecer agrupamento das anotações do Caderno por obra e visualização compacta/expansível de notas extensas sem truncar conteúdo.
- Transformar a Comunidade em mural cronológico mais natural (melhor identificação de usuários, atividades e obras) e carregar o catálogo de recomendações sob demanda.
- Desenvolver identidade visual mais característica para o Atlas, avaliar prévia do mapa de conhecimento na visão geral (apenas conexões reais) e adicionar rótulos textuais aos indicadores de estado por cor.
- Melhorar apresentação de Clubes, leituras coletivas e estados vazios, avaliar visibilidade privada como padrão na criação de clubes e corrigir pluralizações artificiais (ex.: `"2 membro(s)"` → `"2 membros"`).
