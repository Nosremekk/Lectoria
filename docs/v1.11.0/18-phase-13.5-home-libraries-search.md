# Lectoria — Fase 13.5: Início, Bibliotecas e Busca (`18`)

**Data:** 2026-11-30  
**Checkpoint inicial:** `product/v1.11.0-phase-13.4-bibliographic-model` @ `e0c77fc`  
**Branch local:** `product/v1.11.0-phase-13.5-home-libraries-search`  
**Versões:** `APP_VERSION = 1.10.0` | `SCHEMA_VERSION = 14`  
**Produção:** Intocada na `v1.10.0` (`healthy`, zero push/merge/deploy)

---

## 1. Decisões Implementadas e Arquitetura

- **Substituição da rota principal `/` com compatibilidade preservada:**
  - `/` entrega agora a nova experiência da Biblioteca 2.0 (`static/library-v2.html`), incluindo tela editorial nativa de login quando não autenticado.
  - `/classic` preserva explicitamente a interface clássica (`static/index.html`) para transição gradual; deep-links legados `/?tab=atlas`, `/?tab=clubs` e `/?tab=admin` continuam funcionando sem quebra.
  - Zero frameworks externos, zero etapa de build Node.js, ES Modules nativos e CSS modular versionado por tree-hash (`/static/m/<hash>/...`).
- **Direção visual editorial:**
  - Paleta escura quente e terracota preservada (`tokens.css`), tipografia serifada local (`Georgia, Cambria, "Times New Roman", serif`) aplicada seletivamente a títulos editoriais (`.v2-page-title`, `.v2-section-title`), mantendo sans-serif em controles e navegação.
  - Contraste reforçado nos menus contextuais (`.v2-menu`), pluralização correta (`1 obra` / `193 obras`, `1 biblioteca disponível` / `2 bibliotecas disponíveis`) e remoção de textos internos de desenvolvimento.
- **Nova página inicial pessoal (`GET /api/v2/home` + `/`):**
  - Seções exibidas conforme dados reais disponíveis: **Continuar lendo** (progresso real), **Quero ler** (`book_reviews.want_to_read = 1`), **Adicionados recentemente**, **Redescobrir no acervo** (rotação diária determinística entre obras não iniciadas, sem LLM) e **Explorar o acervo** (atalhos com contagens autorizadas de Obras, Autores, Séries e Categorias).
  - Deduplicação estrita entre seções (nenhuma obra se repete entre prateleiras) e isolamento total por usuário e fonte (`user_source_permissions`).
- **Bibliotecas e navegação bibliográfica (`/libraries`, `/library/:id`, `/authors`, `/series`, `/categories`):**
  - **Múltiplas bibliotecas:** card com composição visual de até 4 capas verticais reais (`.v2-library-collage`, `object-fit: cover`, sem deformação e sem composição de imagens no servidor) e fallback editorial.
  - **Biblioteca única:** faixa compacta (`.v2-library-strip`) com 4 miniaturas reais, liberando a primeira dobra diretamente para as abas e o catálogo.
  - **Abas integradas:** **Obras**, **Autores** (diretório completo com filtro instantâneo), **Séries** (agrupamentos reais `>= 2` volumes em ordem) e **Categorias** (hierarquia categoria → subcategorias compatíveis + *Sem classificação*).
- **Catálogo, filtros compactos e drawer mobile:**
  - Ordenação por `Título (A–Z)`, `Autor (A–Z)` e `Adicionados recentemente`.
  - Alternância **Grade / Lista** persistida em `sessionStorage`, carregamento progressivo em lotes de 36 obras, indicação discreta de múltiplas edições/arquivos (`.v2-edition-pill`), ações rápidas pessoais (*Favoritos*, *Quero ler*, *Ler agora*, *Baixar*) e restauração de filtros/ordenação/rolagem ao retornar de `/book/:id`.
  - Filtros compactos em desktop (`Categoria`, `Subcategoria` dependente, `Formato`, `Idioma`, `Estado de leitura`, `Sem classificação`) e **Drawer lateral acessível em mobile (`<= 768px`)** com fechamento via `Escape`, chips de filtros ativos e botão *Limpar filtros*.
- **Busca unificada (`GET /api/v2/search` + `/search`):**
  - Campo amplo responsivo, debounce (280 ms), cancelamento via `AbortController`, persistência na URL (`?q=...`), normalização de acentos e caixa, ordenação por relevância e apresentação separada de **Autores**, **Séries** e **Obras**, com filtro de formato e estado vazio útil.

---

## 2. Investigação das Pendências Bibliográficas do Acervo Real (Seção 9)

Auditoria somente leitura sobre a cópia do acervo real (`lectoria-p134-staging`), sem alterar metadados de produção nem codificar regras específicas por livro:

| Caso observado | Origem diagnosticada | Ação na Fase 13.5 |
|:---|:---|:---|
| **Adobe InDesign como autor na interface clássica** (`Biologia III/IV`, `Matemática I/III`, `Química IV`) | Regressão de apresentação em `library.py` (`get_books` retornava `books.author` bruto, enquanto o modelo v14 já filtrava). | **Corrigido na apresentação** em `library.py` via `is_production_software_author()` sem alterar o banco. |
| **Quebra de linha em edição de *Administração de sistemas Linux*** (`Edição \nLincoln`, ano `1993`, autores concatenados) | Metadados antigos gravados em enriquecimento anterior (`brasilapi`/regex CIP). | Sanitização de quebras de linha em `editions.edition_label` na API v2; correção editorial encaminhada à revisão administrativa. |
| ***Advanced Grammar in Use*** (autor desconhecido + resíduo de filename no título) | Extração antiga de filename marcada como `manual_override` (`author = NULL`). | Encaminhado à revisão administrativa / re-enriquecimento futuro. |
| ***O Aleph*** sem classificação | Registro `manual_override` sem linha em `book_categories` no banco v13 original. | Encaminhado à classificação administrativa (acessível em *Sem classificação*). |
| **Versões de *As Leis* (Platão)** (`As Leis`, `As Leis e Epínomis`, `The Laws of Plato`) | Documentos sem ISBN com títulos/edições distintas (`not_found`/`rate_limited`). | Mantidos conservadoramente separados (`DEC-03`); encaminhados à revisão administrativa para vinculação como edições se desejado. |
| **Títulos com resíduos de nome de arquivo** | Fallback antigo de scanner antes das Fases 13.3/13.4. | Encaminhado à revisão administrativa. |

---

## 3. Resultados dos Testes Automatizados Locais

- **Testes unitários e de integração (`--ignore=tests/e2e`):** **378 passed, 2 skipped** *(daemon Docker local indisponível — não executados localmente)*, **0 failed**.
- **Suíte E2E Playwright (`tests/e2e`):** **58 passed, 0 failed** (incluindo `test_phase135_e2e_home_libraries_tabs_filters_search_and_mobile` cobrindo login nativo em `/`, Início, Continuar lendo, Bibliotecas, Abas, Grade/Lista, filtros hierárquicos, retorno pelo histórico, Busca sem acento/vazia, Drawer mobile com `Escape` e compatibilidade `/classic`, além do `test_phase132_e2e_shells_routing_csp_keyboard_and_responsive` com CSP `enforce` e 0 erros de console).
- **Total consolidado:** **436 passed, 2 skipped, 0 failed**.

---

## 4. Validação no Staging da VPS (`lectoria-p134-staging`) e Performance

- **Checkpoint pré-atualização:** `/srv/nosreme/lectoria-p134-staging/checkpoints/pre_p135/` (`lectoria.db` + `compose.yaml`).
- **Imagem atualizada:** `lectoria-p134-staging:local` (`sha256:6e41e0d6081d9e2c986403bf4a83e83b62152692a6bc2a4259f8b882f026cc0b`, `VCS_REF=75bdc048...`).
- **Sessões e isolamento:** sessões copiadas invalidadas; durante o teste existiu apenas 1 sessão temporária; após os testes, `DELETE FROM sessions` confirmou `SESSIONS_AFTER = 0`.
- **Saúde e recursos da VPS:**
  - Produção (`lectoria`): **`v1.10.0`, `healthy`**, `CPU 0,49%`, `RAM 107,5 MiB / 768 MiB`, `load average 0,01–0,06` — totalmente intocada.
  - Staging (`lectoria-p134-staging`): **`v1.10.0`, `healthy`**, `CPU 0,21%`, `RAM 53,88 MiB / 768 MiB`.
- **Métricas HTTP via túnel SSH (`127.0.0.1:18766 → 18765`, 100 requisições, `1,12 MB` transferidos):**
  - *Nota metodológica:* os tempos abaixo incluem RTT do túnel SSH e **não representam medições via Tailscale HTTPS**.
  - `/api/v2/home`: frio `75,8 ms` · mediana quente `114,9 ms` (`13,4 KB`)
  - `/api/v2/libraries`: frio `98,5 ms` · mediana quente `155,2 ms` (`366 B`)
  - `/api/v2/works?limit=36&sort=title`: frio `123,8 ms` · mediana quente `111,9 ms` (`20,6 KB`)
  - `/api/v2/works?limit=36&sort=author`: frio `109,4 ms` · mediana quente `115,9 ms` (`21,9 KB`)
  - `/api/v2/works?limit=36&sort=recent`: frio `63,8 ms` · mediana quente `120,6 ms` (`18,7 KB`)
  - `/api/v2/filters`: frio `116,9 ms` · mediana quente `115,0 ms` (`7,5 KB`)
  - `/api/v2/search?q=platao`: frio `70,8 ms` · mediana quente `86,0 ms` (`7,1 KB`)
  - `/api/v2/authors?limit=100`: frio `119,7 ms` · mediana quente `117,8 ms` (`14,3 KB`)
  - `/api/v2/series`: frio `157,5 ms` · mediana quente `154,2 ms` (`1,0 KB`)
- **Erros JS / console na validação Playwright sobre o acervo real:** `PAGE_ERRORS: []`, `CONSOLE_ERRORS: []`.

---

## 5. Evidências Visuais (Acervo Real na VPS — Não Versionadas)

Diretório local: `/home/vini/lectoria_screenshots/p135_real_staging/`
- `01_home_1366.png` — Nova página inicial completa (1366×900)
- `02_home_continue_reading_1366.png` — Seção *Continuar lendo* com progresso real
- `03_libraries_grid_1366.png` — Bibliotecas + abas + catálogo em grade
- `04_libraries_list_1366.png` — Catálogo em lista
- `05_authors_tab_1366.png` — Aba *Autores*
- `06_series_tab_1366.png` — Aba *Séries*
- `07_categories_tab_1366.png` — Aba *Categorias*
- `08_search_results_1366.png` — Busca unificada com resultados reais (`platao`)
- `09_search_empty_1366.png` — Busca sem resultados (estado vazio útil)
- `10_sidebar_expanded_1366.png` · `11_sidebar_collapsed_1366.png` — Sidebar expandida e recolhida
- `12_home_mobile_390.png` — Página inicial mobile (390×844)
- `13_libraries_mobile_390.png` — Bibliotecas mobile (390×844)
- `14_mobile_filters_drawer_390.png` — Drawer lateral de filtros mobile (390×844)

---

## 6. Acesso Manual ao Staging

1. Em um terminal local, abra o túnel SSH:
   ```bash
   ssh -L 18765:127.0.0.1:18765 lectoria-vps
   ```
2. Acesse `http://127.0.0.1:18765/` para validar a nova página inicial, `/libraries`, `/search` e `/classic`, utilizando sua conta normal da Lectoria.

---

## 7. Limitações e Próxima Fase

- **Limitações conhecidas:** (1) os 2 testes Docker não foram executados localmente por ausência de daemon Docker; (2) a página `/book/:id` permanece em modo de transição estrutural (redesign editorial completo reservado à **Fase 13.6**); (3) as superfícies *Meu espaço* (Favoritos, Quero ler, Coleções, Atlas, Clubes) e *Administração completa* seguem reservadas às Fases **13.7** e **13.8**.
- **Próximo passo:** aguardar aprovação do proprietário antes de iniciar a **Fase 13.6 — Página da Obra (`/book/:id`)**.
