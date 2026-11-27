# Arquitetura de Informação — Biblioteca 2.0 (`02`)

A Arquitetura de Informação (IA) da Lectoria 2.0 elimina a mistura entre exploração cotidiana, leitura imersiva e administração do servidor, organizando o produto em **três ambientes distintos**, inspirados na clareza estrutural do Jellyfin e na profundidade bibliográfica do Calibre.

---

## 1. Os Três Ambientes Principais

```mermaid
flowchart LR
    U["Usuário Autenticado"] --> A["1. Ambiente de Biblioteca<br/>(/, /libraries, /book/:id, /search, /me)"]
    A --> B["2. Ambiente de Leitura<br/>(/reader/:id — PDF & EPUB)"]
    A -. "Somente Admin<br/>(menu de perfil / rodapé sidebar)" .-> C["3. Ambiente Administrativo<br/>(/admin/* — Layout e Sidebar Próprios)"]
    C -. "Voltar à Biblioteca" .-> A
```

### A. Ambiente de Biblioteca (Consumo e Estudo Cotidiano)
Navegação principal via **menu lateral recolhível** no desktop (e barra inferior + drawer no mobile):
- **Navegação Primária:**
  - **Início** (`/`) — Ponto de entrada enxuto e pessoal.
  - **Bibliotecas** (`/libraries` e `/library/:id`) — Acesso às bibliotecas físicas e virtuais.
  - **Busca** (`/search`) — Pesquisa global unificada (obras, autores, séries, categorias, anotações e Atlas).
- **Seção `Meu espaço`** (atalhos diretos na sidebar, refletindo a referência visual aprovada):
  - **Favoritos** (`/me/favorites`)
  - **Quero ler** (`/me/want-to-read`)
  - **Coleções** (`/me/collections`)
  - **Atlas** (`/me/atlas`)
  - **Clubes** (`/me/clubs`)
  - *(Dentro de `/me` também ficam: Em andamento, Concluídos, Caderno de estudos e Atividades compartilhadas — eliminando a aba duplicada "Nossa Biblioteca".)*
- **Rodapé da Sidebar / Menu de Perfil:**
  - **Configurações** (`/settings`) — Preferências pessoais, perfil e privacidade.
  - **Administração** (`/admin`) — Visível e acessível **exclusivamente** para administradores.

### B. Ambiente de Leitura (`/reader/:id`)
- Experiência imersiva e dedicada, sem herdar a sidebar da biblioteca nem controles administrativos.
- Mantém cabeçalho minimalista (voltar à obra `/book/:id`, título, paginação, busca, anotações, Atlas contextual, download do original e configurações de leitura).

### C. Ambiente Administrativo (`/admin/*`)
- Layout totalmente independente com **sidebar administrativa dedicada** e botão explícito **"Voltar à biblioteca"** no topo.
- Seções: **Visão geral**, **Bibliotecas**, **Metadados**, **Usuários**, **Tarefas agendadas**, **Armazenamento**, **Backups**, **Rede e segurança**, **Logs e auditoria** (detalhado em [`08-admin-and-task-management.md`](08-admin-and-task-management.md)).

---

## 2. Estrutura do Início (`/`)

Seguindo exatamente a clareza editorial da referência visual aprovada pelo proprietário:
1. **Minhas bibliotecas:** linha horizontal de cards panorâmicos (`16:9`) com capa/mosaico sutil e nome da biblioteca (ex.: *Filosofia*, *Literatura*, *Computação*).
2. **Continuar lendo:** obras em andamento com capa `2:3`, barra de progresso fina na cor terracota sob a capa, título e autor (máximo 6–10 itens).
3. **Adicionados recentemente:** obras indexadas recentemente com capa `2:3`, título e autor.
4. **Favoritos** *(exibida somente quando o usuário possui favoritos)*.
5. **Redescoberta do acervo** *(opcional, 1 prateleira determinística/rotativa de obras não lidas com metadados confiáveis, sem IA externa)*.

**Regras negativas obrigatórias do Início:**
- Nunca gerar uma prateleira para cada categoria ou cada autor.
- Nunca exibir prateleiras vazias ou repetidas.
- Nunca exibir seções derivadas de autores com baixa confiança ou nomes de software (ex.: `Adobe InDesign`).

---

## 3. Biblioteca (`/libraries` e `/library/:id`) e Filtros Hierárquicos

- **Grade centrada nas capas (`2:3`):** exibe apenas capa, progresso fino (quando > 0%), título (até 2 linhas) e autor. Metadados técnicos (MB, páginas, formato, origem) ficam fora do card.
- **Controles de exploração:** barra superior limpa com título da biblioteca, seletor de ordenação, alternador Grade/Lista e botão **"Filtros"** (com contador de filtros ativos) que abre painel recolhível lateral (desktop) ou *bottom-sheet* (mobile).
- **Coerência hierárquica Categoria → Subcategoria (correção do problema #4):**
  - O seletor de **Subcategoria** só aparece (ou fica habilitado) após a seleção de uma **Categoria** pai, listando exclusivamente subcategorias filhas válidas daquela categoria.
  - Ao alterar ou limpar a categoria pai, qualquer subcategoria incompatível é limpa imediatamente antes de disparar nova consulta (com `AbortController`).
- **Ações no card:** clique abre `/book/:id`; menu contextual (`...`) oferece *Ler agora*, *Adicionar à coleção*, *Favoritar*, *Quero ler* e *Baixar original*.

---

## 4. Página Bibliográfica Dedicada (`/book/:id`)

Substitui o modal `#modal-book-details` (problema #10), unificando a experiência a partir de qualquer superfície (Início, Biblioteca, Busca, Autor, Série, Clubes ou Atlas):
- **Cabeçalho editorial (hero):** capa em alta resolução (`detail` 600px), título, subtítulo, autor clicável (`/author/:id`), série e volume clicáveis (`/series/:id`), barra de progresso e **uma ação principal clara** (*Ler* ou *Continuar lendo — p. X*).
- **Ações secundárias organizadas:** *Favoritar*, *Quero ler*, *Coleções* e menu contextual (`...` com *Baixar original*, *Indicar/Compartilhar* e, para admins, *Editar metadados*, *Alterar capa*, *Identificar obra* e *Gerenciar edições*).
- **Corpo sem campos vazios:** exibe sinopse (se existir), seletor de **Edições e arquivos disponíveis** (PDF/EPUB da mesma obra), **Informações bibliográficas** (somente campos preenchidos: editora, ano, idioma, ISBN, páginas, categorias), **Suas anotações e Atlas** (resumo sob demanda) e **Obras relacionadas** (mesma série ou autor).
- **Preview rápido opcional:** não recriar modal com abas; qualquer prévia futura, se desejada, deve limitar-se a um popover de resumo com botão "Ver página da obra".
