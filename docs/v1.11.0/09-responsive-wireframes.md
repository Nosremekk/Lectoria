# Wireframes Documentais e Comportamento Responsivo (`09`)

Este documento apresenta a matriz de breakpoints reais (**360, 390, 768, 1024, 1366 e 1920 px**) e os **16 wireframes documentais** que demonstram hierarquia, navegação e ações principais da Biblioteca 2.0.

---

## 1. Matriz de Breakpoints (360 px a 1920 px)

| Largura | Classe | Navegação Principal | Colunas da Grade (Livros 2:3) | Cards Biblioteca (16:9) | Filtros | Administração |
|:---|:---|:---|:---:|:---:|:---|:---|
| **360 px** | Mobile compacto | Barra inferior (4 itens) + Drawer | 2 colunas | 1 coluna (scroll horiz.) | Bottom-sheet | Menu superior expansível |
| **390 px** | Mobile padrão | Barra inferior (4 itens) + Drawer | 2 colunas | 1,4 visíveis (scroll horiz.) | Bottom-sheet | Menu superior expansível |
| **768 px** | Tablet retrato | Sidebar recolhida (64 px) + Drawer | 4 colunas | 3 colunas | Gaveta lateral | Sidebar expansível |
| **1024 px** | Tablet paisagem / Laptop | Sidebar recolhível (240 / 64 px) | 5 colunas | 3–4 colunas | Painel lateral recolhível | Sidebar fixa 220 px |
| **1366 px** | Desktop padrão | Sidebar expandida (240 px, recolhível) | 6 colunas | 4 colunas | Painel lateral recolhível | Sidebar fixa 240 px |
| **1920 px** | Desktop amplo | Sidebar expandida (240 px, container máx. 1600 px) | 7–8 colunas | 5 colunas | Painel lateral recolhível | Sidebar fixa 240 px |

---

## 2. Wireframes das 16 Superfícies

### 1. Início Desktop (`/` — 1366 px)
```text
+-----------------------------------------------------------------------------+
| [=] [Logo] Lectoria                                             [Q]  [Perfil]|
+------------------+----------------------------------------------------------+
| [>] Início       |  Minhas bibliotecas                                      |
| [ ] Bibliotecas  |  +------------+ +------------+ +------------+            |
| [ ] Busca        |  |  16:9 img  | |  16:9 img  | |  16:9 img  |            |
| ---------------- |  +------------+ +------------+ +------------+            |
| Meu espaço       |  Filosofia       Literatura     Computação               |
|  o Favoritos     |                                                          |
|  o Quero ler     |  Continuar lendo                                         |
|  o Coleções      |  +--------+  +--------+  +--------+  +--------+          |
|  o Atlas         |  |  Capa  |  |  Capa  |  |  Capa  |  |  Capa  |          |
|  o Clubes        |  |  2:3   |  |  2:3   |  |  2:3   |  |  2:3   |          |
| ---------------- |  +--------+  +--------+  +--------+  +--------+          |
| [ ] Configurações|  ====----    =======-    ==------    =====---            |
| [ ] Admin*       |  Título 1    Título 2    Título 3    Título 4            |
|                  |  Autor 1     Autor 2     Autor 3     Autor 4             |
|                  |                                                          |
|                  |  Adicionados recentemente                                |
|                  |  [Capa 2:3]  [Capa 2:3]  [Capa 2:3]  [Capa 2:3]          |
+------------------+----------------------------------------------------------+
(*Admin visível apenas para administradores)
```

### 2. Início Mobile (`/` — 390 px)
```text
+----------------------------------+
| [=] Lectoria          [Q] [Perf] |
+----------------------------------+
| Minhas bibliotecas               |
| +---------------+ +------------+ |
| |  Filosofia    | | Literatura | |
| +---------------+ +------------+ |
|                                  |
| Continuar lendo                  |
| +------------+  +------------+   |
| |  Capa 2:3  |  |  Capa 2:3  |   |
| +------------+  +------------+   |
| ====------      ========--       |
| Título 1        Título 2         |
| Autor 1         Autor 2          |
|                                  |
| Adicionados recentemente         |
| [Capa 2:3]      [Capa 2:3]       |
+----------------------------------+
| [Início] [Bibl.] [Busca] [Espaço]|  <- Barra inferior compacta (44px+ toque)
+----------------------------------+
```

### 3. Lista de Bibliotecas (`/libraries`)
```text
+------------------+----------------------------------------------------------+
| Sidebar          |  Bibliotecas                                             |
|                  |  +------------------+ +------------------+ +------------+ |
|                  |  | 16:9 Filosofia   | | 16:9 Literatura  | | 16:9 Comp. | |
|                  |  +------------------+ +------------------+ +------------+ |
|                  |  Filosofia (Virtual)  Literatura (Física)  Computação    |
+------------------+----------------------------------------------------------+
```

### 4. Biblioteca Específica (`/library/:id`)
```text
+------------------+----------------------------------------------------------+
| Sidebar          |  Filosofia (48 obras)       [Ordenar v] [Grade|Lista] [Filtros (1)]
|                  |  [Chip ativo: Ética x]                                   |
|                  |  +--------+ +--------+ +--------+ +--------+ +--------+  |
|                  |  |  2:3   | |  2:3   | |  2:3   | |  2:3   | |  2:3   |  |
|                  |  +--------+ +--------+ +--------+ +--------+ +--------+  |
|                  |  Título ... Título ... Título ... Título ... Título ...  |
|                  |  (Painel lateral recolhível: Categoria -> Subcategoria,  |
|                  |   Autor, Série, Idioma, Formato, Estado de leitura)      |
+------------------+----------------------------------------------------------+
```

### 5. Busca Global (`/search`)
```text
+------------------+----------------------------------------------------------+
| Sidebar          |  [ Buscar obras, autores, séries, notas ou Atlas...   ]  |
|                  |  Abas: [Tudo] [Obras] [Autores] [Séries] [Atlas]         |
|                  |  --- Obras (6) ---                                       |
|                  |  [Capa] Título · Autor · Série                           |
|                  |  --- Autores (2) ---                                     |
|                  |  [Avatar/Inicial] Nome do Autor (4 obras)                |
+------------------+----------------------------------------------------------+
```

### 6. Página da Obra (`/book/:id`)
```text
+------------------+----------------------------------------------------------+
| Sidebar          |  <- Voltar                                               |
|                  |  +-----------+  Título da Obra                           |
|                  |  |           |  Subtítulo (se houver)                    |
|                  |  | Capa 600p |  por [Autor clicável] · [Série #2]        |
|                  |  |   2:3     |  ====-------- 42% (p. 118 de 280)         |
|                  |  |           |  [ Continuar lendo ] [Fav] [Quero] [...]  |
|                  |  +-----------+                                           |
|                  |  Sinopse (omitida se vazia)                              |
|                  |  Edições e arquivos: (•) PDF 2ª ed.  ( ) EPUB 2ª ed.     |
|                  |  Ficha bibliográfica (apenas campos preenchidos)         |
|                  |  Suas anotações e Atlas (4 destaques · 2 conceitos)      |
|                  |  Obras relacionadas (mesma série / autor)                |
+------------------+----------------------------------------------------------+
```

### 7. Página do Autor (`/author/:id`)
```text
+------------------+----------------------------------------------------------+
| Sidebar          |  Nome do Autor                                           |
|                  |  5 obras no acervo · 2 séries                            |
|                  |  [Grade de obras 2:3 ordenadas por série/título]         |
+------------------+----------------------------------------------------------+
```

### 8. Página da Série (`/series/:id`)
```text
+------------------+----------------------------------------------------------+
| Sidebar          |  Nome da Série                                           |
|                  |  4 volumes disponíveis · por [Autor]                     |
|                  |  #1 [Capa] Vol. 1   #2 [Capa] Vol. 2   #3 [Capa] Vol. 3  |
+------------------+----------------------------------------------------------+
```

### 9. Meu Espaço (`/me`)
```text
+------------------+----------------------------------------------------------+
| Sidebar          |  Meu espaço                                              |
|                  |  Subnav: [Resumo] [Favoritos] [Quero ler] [Coleções]     |
|                  |          [Caderno] [Atlas] [Clubes] [Atividades]         |
|                  |  - Leituras em andamento (carrossel limpo)               |
|                  |  - Coleções recentes · Últimas anotações do Caderno      |
|                  |  - Atividades e recomendações compartilhadas             |
+------------------+----------------------------------------------------------+
```

### 10. Atlas (`/me/atlas`)
```text
+------------------+----------------------------------------------------------+
| Sidebar          |  Atlas — Conhecimento Conectado    [+ Conceito] [Export] |
|                  |  [ Buscar conceitos, reflexões e conexões (FTS5)... ]    |
|                  |  Subnav: [Visão geral] [Conceitos] [Reflexões] [Mapa SVG]|
|                  |  [Lista limpa / Editor Markdown seguro / Grafo local]    |
+------------------+----------------------------------------------------------+
```

### 11. Administração Geral (`/admin`)
```text
+------------------+----------------------------------------------------------+
| [<- Biblioteca]  |  Visão geral do servidor                                 |
| ---------------- |  [Obras: 193]  [Usuários: 3]  [Acervo: 5,2 GB] [Livre]   |
| > Visão geral    |                                                          |
|   Bibliotecas    |  Atenção necessária                                      |
|   Metadados      |  - 14 obras aguardando revisão bibliográfica  [Revisar]  |
|   Usuários       |  - Último backup: hoje 03:00 (íntegro)                   |
|   Tarefas        |                                                          |
|   Armazenamento  |  Tarefas em andamento: Nenhuma                           |
|   Backups        |  Versão: v1.11.0 · Schema: v14 · QPDF: 12.2.0            |
|   Rede e seg.    |                                                          |
|   Logs           |                                                          |
+------------------+----------------------------------------------------------+
```

### 12. Administração de Metadados (`/admin/metadata`)
```text
+------------------+----------------------------------------------------------+
| Admin Sidebar    |  Metadados e Revisão Bibliográfica    [Enriquecer fila]  |
|                  |  Provedores: Open Library (180ms OK) · BrasilAPI (95ms)  |
|                  |              Google Books (Cooldown 12m · RL 24h: 3)     |
|                  |  Fila de revisão (confiança 0,55–0,84 / ambíguos):       |
|                  |  [Capa] Obra local  <->  Candidato (0,78) [Aprovar][Ed.] |
+------------------+----------------------------------------------------------+
```

### 13. Tarefas Agendadas (`/admin/tasks`)
```text
+------------------+----------------------------------------------------------+
| Admin Sidebar    |  Tarefas agendadas                                       |
|                  |  --- Tarefas internas ---                                |
|                  |  Scanner de bibliotecas      Ociosa    [Executar agora]  |
|                  |  Enriquecimento de metadados Ociosa    [Executar] [Cfg]  |
|                  |  Miniaturas WebP             Ociosa    [Executar]        |
|                  |  Otimização PDF (QPDF)       Desativada [Configurar]     |
|                  |  --- Tarefas geridas pelo sistema (somente leitura) ---  |
|                  |  Backup diário (systemd)     Último: 03:00 (OK)          |
+------------------+----------------------------------------------------------+
```

### 14. Administração Mobile (`/admin` — 390 px)
```text
+----------------------------------+
| [=] Administração  [<- Bibl.]    |
+----------------------------------+
| [Visão geral v]  <- seletor/drawer
| +--------------+ +-------------+ |
| | Obras: 193   | | Acervo: 5GB | |
| +--------------+ +-------------+ |
| Atenção necessária               |
| - 14 obras p/ revisão [Abrir]    |
+----------------------------------+
```

### 15. Leitor PDF (`/reader/:id`)
```text
+-----------------------------------------------------------------------------+
| [<- Obra]  Título do PDF           [ 118 / 280 ]  [Q] [Marca] [Atlas] [...] |
+-----------------------------------------------------------------------------+
|                                                                             |
|                     +-------------------------------+                       |
|                     |      Página PDF (Canvas)      |  (Painel lateral      |
|                     |   + camada SVG de desenhos    |   recolhível apenas   |
|                     |   + destaques / pins de notas |   quando aberto)      |
|                     +-------------------------------+                       |
|                                                                             |
+-----------------------------------------------------------------------------+
```

### 16. Leitor EPUB (`/reader/:id`)
```text
+-----------------------------------------------------------------------------+
| [<- Obra]  Título do EPUB        [Sumário] [Aa] [Q] [Atlas] [Marcador] [...] |
+-----------------------------------------------------------------------------+
|                                                                             |
|                         Capítulo IV — Da Justiça                            |
|                  Texto fluido EPUB com tipografia editorial,                |
|                  margens confortáveis e destaques por CFI.                  |
|                                                                             |
+-----------------------------------------------------------------------------+
| [< Anterior]              Capítulo 4 · 38%                       [Próximo >]|
+-----------------------------------------------------------------------------+
```
