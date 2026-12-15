# ADR — Arquitetura Frontend da Biblioteca 2.0 (`05`)

**Status:** Aprovado pelo proprietário em 2026-11-29 (`DEC-01: Alternativa B` — 3 shells HTML independentes, ES Modules nativos, CSS modular e arquitetura zero-build)  
**Contexto:** O frontend atual da Lectoria totaliza **29.568 linhas** em 10 arquivos monolíticos (`static/js/app.js`: 5.751 linhas; `static/js/reader.js`: 5.231 linhas; `static/js/knowledge.js`: 4.159 linhas; `static/css/style.css`: 6.935 linhas; `static/index.html`: 1.818 linhas), sem bundler e com `AssetManifest` SHA-256 + `HashedStaticFiles` (`immutable`) + `CSP enforce`.

---

## 1. Alternativas Avaliadas

### Alternativa A — Modularização Progressiva do `app.js` no Shell Único Atual
Quebrar `app.js` em múltiplos arquivos Vanilla JS mantidos sob o mesmo `static/index.html`.
- **Prós:** zero novas dependências; menor esforço inicial.
- **Contras:** mantém biblioteca e administração acopladas no mesmo documento HTML; dificulta rotas reais e evolução de layout independente.

### Alternativa B — Arquitetura Multi-Shell com ES Modules Nativos (Zero-Build) *(Recomendada)*
Separar o frontend em **3 shells HTML leves e independentes** (`/`, `/reader/:id`, `/admin/*`), compostos por **ES Modules nativos (`<script type="module">`)**, roteador History API enxuto (~120 linhas), camada de estado por domínio e CSS modular com tokens (`tokens.css`, `layout.css`, `components.css`, `admin.css`), integrados diretamente ao `AssetManifest` SHA-256 existente.
- **Prós:**
  - **Zero Node.js / npm / Vite / Webpack** no build Docker e no CI (preserva `AGENTS.md` e build de ~25s).
  - Isolamento real: usuário comum **nunca baixa 1 byte** de código administrativo; leitor **nunca carrega** código da biblioteca.
  - 100% compatível com `CSP enforce` (`script-src 'self'`, zero `eval`), `HashedStaticFiles` (`immutable`) e os **56 testes E2E Playwright** existentes.
  - Migração incremental superfície por superfície (Início → Bibliotecas → Página da Obra → Meu espaço → Admin), mantendo `reader.js` e `knowledge*.js` reutilizáveis sem reescrita em massa.
- **Contras:** exige disciplina na organização de templates DOM e limpeza de event listeners (`AbortController` por view).

### Alternativa C — Framework Frontend com Build (Svelte 5 ou Preact + Vite)
Reescrever a camada de UI da biblioteca e da administração usando Svelte 5 ou Preact compilado via Vite em `static/dist/`, preservando `reader.js` em ilha dedicada.
- **Prós:** reatividade declarativa nativa, tipagem TypeScript opcional, roteamento e composição de componentes muito confortáveis em telas ricas (Página da Obra, Revisão Bibliográfica, Admin).
- **Contras:**
  - Introduz **Node.js + npm + Vite** no `Dockerfile` (estágio builder extra), CI e ambiente local, contrariando a diretriz histórica do `AGENTS.md` (exigiria atualização formal da governança).
  - Aumenta superfície de dependências/supply-chain (`package-lock.json`, auditorias npm) e custo de manutenção em projeto mantido de forma enxuta.
  - Exige reescrita mais extensa de `knowledge.js` (4.159 linhas) e `shared_reading.js` (1.365 linhas) ou convivência prolongada com pontes imperativas.

---

## 2. Matriz Comparativa

| Critério | A (Modular no shell único) | B (Multi-Shell + ES Modules) | C (Svelte/Preact + Vite) |
|:---|:---|:---|:---|
| **Complexidade de build/CI** | Nenhuma | Nenhuma | Média (Node + Vite no Docker/CI) |
| **Manutenibilidade longo prazo** | Média | Alta | Muito alta |
| **Dependências externas** | Zero | Zero | Dezenas (devDependencies npm) |
| **Tamanho de bundle inicial** | Médio | **Mínimo** (carregamento por rota) | Pequeno (~15–35 KiB gzip runtime) |
| **Compatibilidade com CSP enforce** | Total | Total | Total (com Vite build limpo) |
| **Performance em 1 vCPU / WAN** | Boa | **Excelente** | Excelente |
| **Migração incremental** | Fácil | **Excelente** (por rota/shell) | Moderada (exige ponte p/ legado) |
| **Risco de regressão nos 56 E2E** | Baixo | **Baixo–Médio** | Médio–Alto |
| **Alinhamento com `AGENTS.md`** | Total | **Total** | Requer revisão formal de regra |

---

## 3. Recomendação Técnica

Recomenda-se a **Alternativa B (3 Shells Independentes + ES Modules Nativos + CSS Modular)** por entregar isolamento completo entre Biblioteca, Leitura e Administração, rotas reais com History API, carregamento seletivo de módulos e zero custo de toolchain/supply-chain Node.js — mantendo o projeto fiel à filosofia de simplicidade e longevidade da Lectoria.

Caso o proprietário deseje **explicitamente** adotar um framework compilado (Alternativa C), a recomendação técnica secundária é **Svelte 5 + Vite** (em vez de React) pelo menor runtime, ausência de Virtual DOM e excelente ergonomia de componentes, restrito aos shells de Biblioteca e Administração (mantendo `reader.js` desacoplado). Esta escolha está registrada como **`DEC-01`** em [`13-owner-decisions.md`](13-owner-decisions.md).
