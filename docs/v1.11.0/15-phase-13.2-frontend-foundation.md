# Lectoria — Fase 13.2: Design System e Fundação Frontend da Biblioteca 2.0 (`15`)

**Data:** 2026-11-29  
**Branch local:** `product/v1.11.0-phase-13.2-frontend-foundation` (a partir de `bb06122`)  
**Invariantes preservados:** `APP_VERSION = 1.10.0` | `SCHEMA_VERSION = 13` | Produção `v1.10.0` intocada (zero push, zero merge, zero deploy)

---

## 1. Decisões do Proprietário Formalmente Registradas

Registradas em [`13-owner-decisions.md`](13-owner-decisions.md) e refletidas em [`05-frontend-architecture-adr.md`](05-frontend-architecture-adr.md):
- `DEC-01`: **B** — três shells HTML independentes, ES Modules nativos, CSS modular e arquitetura zero-build.
- `DEC-02`: **B** — tema escuro na Biblioteca e Administração; Claro, Escuro e Sépia preservados no leitor.
- `DEC-03`: **A** — migração bibliográfica conservadora (backfill 1:1 + ISBN validado sem conflitos).
- `DEC-04`: **A** — BrasilAPI e suporte opcional à API key do Google Books.
- `DEC-05`: **A** — navegação direta para `/book/:id`.
- `DEC-06`: **A** — manter os cinco atalhos diretos de *Meu espaço* na sidebar.
- `DEC-07`: **A** — consolidar *Nossa Biblioteca* em *Meu espaço* e `/book/:id`.

---

## 2. Arquitetura Implementada e Árvore de Módulos

### Design System Modular (`static/css/v2/`)
- `tokens.css` — paleta editorial escura quente (`#161413`, `#1E1B1A`, `#272321`, `#F3EFEA`, `#A89F96`, `#C45C3E` + variações acessíveis WCAG AA `--v2-accent-fill: #A8472B` e `--v2-accent-text: #E38266`), espaçamentos, raios, tipografia local (zero fontes externas) e z-index.
- `base.css` — reset acessível, `:focus-visible`, `.v2-skip-link`, `@media (prefers-reduced-motion: reduce)`.
- `typography.css`, `layout.css`, `components.css`, `utilities.css`, `responsive.css` (breakpoints reais 360, 390, 768, 1024, 1366 e 1920 px), `index.css` (entrypoint `@import`).

### ES Modules Nativos (`static/js/v2/`)
- `core/http.js` — cliente HTTP reaproveitando cookie `lectoria_csrf` e `AbortController`.
- `core/auth.js` — integração com `/api/auth/status`, `/api/auth/logout` e `isAdminUser`.
- `core/manifest.js` — leitor CSP-safe de `<meta name="lectoria-asset-manifest">`.
- `core/store.js` — estado compartilhado mínimo (sidebar recolhida + limpeza no logout).
- `core/router.js` — roteador History API (links reais, Ctrl/Cmd+clique, `popstate`, preservação de query strings e `#fragments`, cancelamento `AbortController`, limpeza de listeners `cleanup()`, restauração de scroll e foco acessível em `#v2-main`).
- `components/icons.js` e `components/ui.js` — 18 componentes canônicos DOM-safe (card de livro 2:3, card panorâmico de biblioteca 16:9, barra de progresso, botões, menu contextual com `Escape`, cabeçalhos de página/seção, inputs, selects, chips de filtro, estados vazio/carregamento/erro, diálogo de confirmação acessível e região `aria-live` de toasts).
- `layouts/shell.js` — shell compartilhado para Biblioteca (sidebar 240/64 px + barra inferior mobile 4 destinos + drawer com `Escape`) e Administração (sidebar dedicada + "Voltar à biblioteca").
- `adapters/legacy-bridge.js` — adaptador temporário documentado (remoção programada: Bibliotecas/Busca na **13.5**, `/book/:id` na **13.6**, Meu espaço/Atlas/Clubes na **13.7**, Administração completa na **13.8**).
- `library-shell.js` (`static/library-v2.html`) e `admin-shell.js` (`static/admin.html`).

---

## 3. Versionamento Transitivo de ES Modules e Rotas FastAPI

- **Cache imutável transitivo zero-build (`http_cache_service.py`):**
  - `AssetManifest.get_v2_tree_hash()` calcula SHA-256 (12 hex chars) sobre toda a árvore `static/js/v2/**/*.js` e `static/css/v2/**/*.css` (em memória, compatível com `ReadonlyRootfs=true`).
  - `render_html()` reescreve entrypoints `/static/js/v2/*` e `/static/css/v2/*` para `/static/m/<tree_hash>/...`. Como todos os `import './...'` e `@import './...'` são relativos, o navegador resolve **100% dos módulos transitivos** sob o mesmo `<tree_hash>` — sem `<script type="importmap">` inline e 100% compatível com `CSP enforce` (`script-src 'self'`).
  - `HashedStaticFiles` entrega `Cache-Control: public, max-age=31536000, immutable` + `ETag` + `304` somente quando `<tree_hash>` coincide com o atual; hashes obsoletos recebem `public, no-cache` e path traversal retorna `404`.
  - Alterar qualquer módulo transitivo invalida imediatamente `<tree_hash>` e o `ETag` do HTML mesmo com `APP_VERSION=1.10.0` inalterada.
- **Rotas implementadas em `main.py`:**
  - Shell Biblioteca legado preservado em `/` (`static/index.html`) para transição sem quebra.
  - Shell Biblioteca 2.0 em `/libraries`, `/library/{id}`, `/book/{id}`, `/author/{id}`, `/series/{id}`, `/search`, `/me`, `/me/{section:path}`, `/settings` (`static/library-v2.html`).
  - Shell Administrativo Independente em `/admin` e `/admin/{subpath:path}` (`static/admin.html`), protegido no backend por `require_admin(request)` (`401` anônimo, `403` usuário comum, `Cache-Control: private, no-store`, `Vary: Cookie`).
  - Shell do Leitor preservado em `/reader/{book_id}` e `/reader.html?id=...` (`307`).
  - `/api/*` mantém precedência absoluta (rotas inexistentes retornam `404 JSON`).

---

## 4. Evidências de Segurança, Validação Visual e Benchmarks

### Segurança
- Anônimo em `/admin` → `401`; usuário comum autenticado em `/admin` e `/admin/users` → `403 Forbidden`.
- Zero inline handlers (`onclick=`, `onsubmit=`), zero `eval()`, zero `&amp;` em textos autorais v2, **0 violações CSP** em Chromium real sob `LECTORIA_CSP_MODE=enforce`.
- Isolamento confirmado: `/libraries` nunca carrega `admin-shell.js` nem `pdf.min.js`; `/admin` nunca carrega `library-shell.js`.

### 8 Screenshots Reais (Fixtures Sintéticas, Zero Dados Privados)
1. Desktop 1366px: `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/p132_01_library_desktop_1366.png`
2. Sidebar recolhida 1366px: `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/p132_02_library_sidebar_collapsed_1366.png`
3. Mobile 390px (bottom nav): `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/p132_03_library_mobile_390.png`
4. Menu contextual 1366px: `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/p132_04_library_context_menu_1366.png`
5. Rota de obra `/book/:id`: `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/p132_05_book_transition_1366.png`
6. Busca / estado vazio: `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/p132_06_search_empty_state_1366.png`
7. Administração independente `/admin`: `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/p132_07_admin_foundation_1366.png`
8. Leitor PDF preservado: `/home/vini/.gemini/antigravity/brain/9ae11ae2-ebc0-44c2-9e79-22a1b0910e27/p132_08_reader_preserved_1366.png`

### Benchmarks Locais (Playwright Real, Sem `route()`, `CSP enforce`)
| Superfície | Frio (ms / KiB / reqs) | Quente (ms / KiB / reqs) | Duplicadas | Erros | Módulos JS Carregados |
|:---|:---|:---|:---:|:---:|:---|
| **Legado `/`** | `662,7 ms` / `126,3 KiB` / `10` | `607,0 ms` / `93,4 KiB` / `10` | 0 | 0 | `app.js` |
| **Biblioteca 2.0 `/libraries`** | **`631,1 ms` / `56,9 KiB` (-55%)** / `24` | **`571,5 ms` / `24,1 KiB`** / `24` | 0 | 0 | `library-shell.js` + core v2 (0 admin, 0 PDF.js) |
| **Administração `/admin`** | **`603,0 ms` / `22,4 KiB`** / `21` | **`574,1 ms` / `22,4 KiB`** / `21` | 0 | 0 | `admin-shell.js` + core v2 (0 library-shell) |

---

## 5. Suíte Final Completa (Sobre o Código Final)

| Suíte | Resultado |
| :--- | :--- |
| Unitários + Integração (`--ignore=tests/e2e`, incluindo `test_v1110_phase132_frontend_foundation.py`) | **366 passed**, 2 skipped (Docker local), **0 failed** (`6m17s`) |
| E2E Playwright (`tests/e2e`, incluindo `test_v1110_phase132_frontend_foundation_e2e.py` sob `CSP enforce`) | **57 passed**, **0 failed** (`4m19s`) |
| **Total Geral** | **423 passed, 2 skipped, 0 failed** |

---

## 6. Limitações Reais e Pendências das Fases Seguintes
- A rota `/` ainda entrega `static/index.html` legado durante a transição para preservar 100% das funcionalidades cotidianas até a **Fase 13.5** (Início, Biblioteca e Busca definitivos).
- Os bugs de backend diagnosticados na 13.1 (`avg_latency_ms = 0 ms`, `books_bytes = 0 B`, blacklist `Adobe InDesign`, BrasilAPI) e a migração `v13 → v14` pertencem às **Fases 13.3, 13.4 e 13.8**, respeitando estritamente o limite de escopo desta fase.
- Os 2 testes Docker permanecem ignorados no host local sem daemon Docker (executados automaticamente no CI).
- **Ajustes pontuais incorporados no início da Fase 13.3:** (a) hash transitivo obsoleto sob `/static/m/<stale_hash>/...` agora retorna `HTTP 410 Gone` + `Cache-Control: no-store` (`X-Lectoria-Asset-Stale: 1`) impedindo mistura silenciosa de gerações incompatíveis em abas antigas; (b) variável corrigida para `LECTORIA_SECURE_COOKIES=false` no E2E da 13.2; (c) testes E2E dedicados adicionais de ativação do skip link, navegação interna completa entre obras/autores/séries, foco em diálogos de confirmação e integração final do leitor ficam registrados para as **Fases 13.5, 13.6 e 13.9**.
