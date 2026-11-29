# Catálogo de Decisões do Proprietário — Biblioteca 2.0 (`13`)

**Status:** **Todas as 7 decisões (`DEC-01` a `DEC-07`) formalmente aprovadas pelo proprietário em 2026-11-29:**
- `DEC-01`: **Aprovado — Alternativa B** (três shells HTML independentes, ES Modules nativos, CSS modular, zero-build).
- `DEC-02`: **Aprovado — Alternativa B** (tema escuro na Biblioteca e Administração; Claro, Escuro e Sépia preservados no conteúdo do leitor).
- `DEC-03`: **Aprovado — Alternativa A** (migração bibliográfica conservadora com backfill 1:1 e agrupamento por ISBN validado somente sem conflitos bibliográficos relevantes).
- `DEC-04`: **Aprovado — Alternativa A** (BrasilAPI e suporte opcional à API key do Google Books).
- `DEC-05`: **Aprovado — Alternativa A** (navegação direta para a página bibliográfica `/book/:id`).
- `DEC-06`: **Aprovado — Alternativa A** (manter os cinco atalhos diretos de Meu espaço na sidebar).
- `DEC-07`: **Aprovado — Alternativa A** (consolidar Nossa Biblioteca em Meu espaço e nas páginas bibliográficas, preservando integralmente suas funcionalidades).

---

Este catálogo reúne apenas as **7 decisões arquiteturais e de produto de alto impacto** que exigem confirmação explícita antes de iniciar a Fase 13.2. Decisões táticas de baixo risco (espaçamentos, remoção de `&`, correção dos bugs de `0 B` e `0 ms`, blacklist de `Adobe InDesign`) já estão cobertas pelos princípios aprovados e não precisam de votação individual.

---

### `DEC-01` — Arquitetura Frontend (Zero-Build ES Modules vs Framework Compilado)
- **Pergunta:** Adotar **3 shells HTML independentes com ES Modules nativos (zero-build)** ou introduzir um framework compilado (**Svelte 5 + Vite**)?
- **Contexto:** O proprietário pediu avaliação de framework novo; o `AGENTS.md` atual proíbe bundlers/frameworks para manter simplicidade, build rápido e zero supply-chain Node.js.
- **Alternativas:** (A) Modularizar `app.js` no shell único · **(B) 3 shells independentes + ES Modules nativos (zero-build)** · (C) Svelte 5 + Vite (build Node no Docker/CI).
- **Recomendação técnica:** **Alternativa B** — entrega isolamento real (Biblioteca / Leitura / Admin), rotas reais e performance máxima sem adicionar Node.js/npm/Vite. (Caso prefira framework compilado, **Alternativa C com Svelte 5 + Vite**, atualizando formalmente a regra no `AGENTS.md`.)
- **Impacto / Dependências / Reversibilidade:** Alto impacto estrutural; bloqueia **Fase 13.2**; difícil de reverter após 13.5.

### `DEC-02` — Tema dentro do Leitor de PDF/EPUB (Somente Escuro Global vs Escuro na Biblioteca + Sépia/Claro no Leitor)
- **Pergunta:** Manter a opção de **Sépia e Claro exclusivamente dentro do leitor de PDF/EPUB** enquanto toda a biblioteca e administração operam somente em tema escuro?
- **Contexto:** O proprietário escolheu *"Somente escuro"* para simplificar a identidade visual da biblioteca; porém, leitores de EPUB frequentemente apreciam papel Sépia/Claro durante longas sessões de leitura.
- **Alternativas:** (A) Somente escuro em 100% da aplicação (incluindo leitor) · **(B) Somente escuro na Biblioteca/Admin + preservar Claro/Escuro/Sépia apenas no canvas/texto do leitor**.
- **Recomendação técnica:** **Alternativa B** — elimina custo de manter dois temas na UI inteira (30+ telas) sem tirar conforto tipográfico do leitor EPUB/PDF.
- **Impacto / Dependências / Reversibilidade:** Baixo custo de manutenção; influencia **Fases 13.2 e 13.9**; facilmente reversível.

### `DEC-03` — Política de Agrupamento de Arquivos em Obras (`works`) na Migração `v14`
- **Pergunta:** Na migração inicial `v13 → v14`, manter cada arquivo como `1 obra = 1 edição = 1 arquivo` (agrupando posteriormente apenas por confirmação humana ou ISBN idêntico exato), ou tentar agrupar automaticamente por similaridade de título/autor?
- **Alternativas:** **(A) Conservador: backfill `1:1` + agrupamento automático apenas por ISBN-13 idêntico validado; demais casos sugeridos para revisão** · (B) Agrupamento automático heurístico por título/autor.
- **Recomendação técnica:** **Alternativa A** — evita falsos agrupamentos (ex.: Volume 1 e Volume 2 fundidos por engano) e protege integralmente anotações e progresso.
- **Impacto / Dependências / Reversibilidade:** Médio impacto nos dados; influencia **Fase 13.4**; altamente reversível no modo conservador.

### `DEC-04` — Provedores de Metadados e Chave Opcional do Google Books
- **Pergunta:** Adicionar **BrasilAPI** como provedor prioritário para ISBNs brasileiros (`978-85`/`978-65`) e permitir configurar (opcionalmente, via variável de ambiente) uma API key do Google Books?
- **Contexto:** O Google Books anônimo sofre `HTTP 429` recorrente na VPS; a BrasilAPI é gratuita, brasileira e não exige chave.
- **Alternativas:** **(A) Adicionar BrasilAPI + campo opcional de API key Google Books + backoff 24h** · (B) Desativar Google Books por padrão e usar apenas Open Library + BrasilAPI + Crossref.
- **Recomendação técnica:** **Alternativa A** — melhora muito a cobertura de livros em português mantendo Google Books como fallback controlado.
- **Impacto / Dependências / Reversibilidade:** Baixo risco; influencia **Fase 13.3**; totalmente reversível.

### `DEC-05` — Preview Rápido Opcional de Livro vs Abertura Direta da Página `/book/:id`
- **Pergunta:** Ao clicar em um card de livro, navegar sempre direto para a **Página Bibliográfica `/book/:id`** (sem modal intermediário) ou oferecer também um popover de prévia rápida?
- **Alternativas:** **(A) Navegação direta para `/book/:id` (com menu contextual `...` para "Ler agora" e "Coleções")** · (B) Manter um modal/popover intermediário de prévia.
- **Recomendação técnica:** **Alternativa A** — elimina a inconsistência entre superfícies (problema #12) e simplifica radicalmente a experiência desktop e mobile.
- **Impacto / Dependências / Reversibilidade:** Médio impacto de UX; influencia **Fases 13.5 e 13.6**; facilmente reversível.

### `DEC-06` — Itens de Acesso Direto na Sidebar (`Meu espaço`)
- **Pergunta:** Confirmar a composição exata da sidebar (conforme a imagem conceitual enviada): **Início, Bibliotecas, Busca** + bloco **Meu espaço** com atalhos diretos para **Favoritos, Quero ler, Coleções, Atlas, Clubes** + **Configurações** (e **Administração** somente para admins)?
- **Alternativas:** **(A) Manter os 5 atalhos diretos sob "Meu espaço" na sidebar (idêntico à referência visual)** · (B) Colapsar todos os 5 dentro de um único item "Meu espaço".
- **Recomendação técnica:** **Alternativa A** — evita esconder Atlas, Clubes e Coleções atrás de cliques extras e preserva exatamente o equilíbrio visual da referência enviada.
- **Impacto / Dependências / Reversibilidade:** Baixo risco; influencia **Fases 13.2 e 13.7**; facilmente reversível.

### `DEC-07` — Remoção da Aba "Nossa Biblioteca" após Consolidação em Meu Espaço e `/book/:id`
- **Pergunta:** Autorizar a remoção da aba autônoma *"Nossa Biblioteca"* na **Fase 13.7**, após migrar todas as suas funcionalidades (resenhas, avaliações, citações compartilhadas e recomendações) para `/me` e para a seção da obra em `/book/:id`?
- **Contexto:** Pela regra de governança, nenhuma funcionalidade é removida sem aprovação expressa; aqui nada é perdido, apenas consolidado.
- **Alternativas:** **(A) Consolidar em `/me` e `/book/:id` e remover a aba redundante** · (B) Manter uma página dedicada separada para a comunidade.
- **Recomendação técnica:** **Alternativa A** — resolve diretamente o problema #2 (redundância de navegação) e alinha com a diretriz *"Concentrar em Meu espaço"*.
- **Impacto / Dependências / Reversibilidade:** Médio impacto de IA; influencia **Fase 13.7**; reversível.
