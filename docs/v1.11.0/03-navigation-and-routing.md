# Estratégia de Rotas e Navegação (`03`)

Este documento define o mapa de URLs da Biblioteca 2.0, sua integração com o FastAPI, preservação de compatibilidade com links legados e comportamento de cache, CSP e histórico.

---

## 1. Mapa de Rotas Conceitual

| Ambiente | Rota | Conteúdo / Destino | Permissão |
|:---|:---|:---|:---|
| **Público** | `/login` | Autenticação e setup inicial | Público |
| **Biblioteca** | `/` | Início (Minhas bibliotecas, Continuar lendo, Recentes) | Autenticado |
| **Biblioteca** | `/libraries` | Visão geral de todas as bibliotecas físicas e virtuais | Autenticado |
| **Biblioteca** | `/library/:id` | Exploração de uma biblioteca (grade/lista, filtros recolhíveis) | Autenticado |
| **Biblioteca** | `/book/:id` | Página bibliográfica dedicada da obra/edição | Autenticado |
| **Biblioteca** | `/author/:id` | Página do autor (biografia curta, obras no acervo) | Autenticado |
| **Biblioteca** | `/series/:id` | Página da série (volumes ordenados) | Autenticado |
| **Biblioteca** | `/search` | Busca global unificada (`?q=...&type=...`) | Autenticado |
| **Meu espaço** | `/me` | Painel pessoal (em andamento, concluídos, caderno, atividades) | Autenticado |
| **Meu espaço** | `/me/favorites` | Livros favoritos | Autenticado |
| **Meu espaço** | `/me/want-to-read` | Lista Quero ler | Autenticado |
| **Meu espaço** | `/me/collections` | Coleções pessoais (`/me/collections/:id`) | Autenticado |
| **Meu espaço** | `/me/atlas` | Atlas — Conhecimento Conectado | Autenticado |
| **Meu espaço** | `/me/clubs` | Clubes de leitura e leituras coletivas | Autenticado |
| **Pessoal** | `/settings` | Perfil, privacidade e preferências de leitura | Autenticado |
| **Leitura** | `/reader/:id` | Leitor PDF / EPUB imersivo (`#page=N`, `#cfi=...`) | Autenticado |
| **Admin** | `/admin` | Visão geral do servidor | **Admin** |
| **Admin** | `/admin/libraries` | Fontes, diretórios, scanner, bibliotecas e categorias | **Admin** |
| **Admin** | `/admin/metadata` | Provedores, revisão bibliográfica, capas e rate limits | **Admin** |
| **Admin** | `/admin/users` | Contas, papéis e sessões ativas | **Admin** |
| **Admin** | `/admin/tasks` | Tarefas agendadas e filas unificadas (incl. QPDF) | **Admin** |
| **Admin** | `/admin/storage` | Uso de disco por categoria e limpeza de derivados | **Admin** |
| **Admin** | `/admin/backups` | Histórico de backups, validação e restauração | **Admin** |
| **Admin** | `/admin/security` | Configurações suportadas pela aplicação (CSRF/CSP/cookies) | **Admin** |
| **Admin** | `/admin/logs` | Eventos, falhas e auditoria administrativa | **Admin** |

---

## 2. Integração com FastAPI e Compatibilidade

1. **Rotas de API e Estáticos intocadas:** `/api/*` e `/static/*` mantêm precedência absoluta no FastAPI. Qualquer rota inexistente sob `/api/*` continua retornando `HTTP 404 JSON` (nunca HTML).
2. **Três entrypoints HTML leves (sem SPA gigante único):**
   - Shell da Biblioteca (`/` e rotas de biblioteca/meu espaço) → serve o shell da biblioteca com `Cache-Control: no-cache` e manifesto SHA-256 de módulos sob demanda.
   - Shell do Leitor (`/reader/:id` e legado `/reader.html?id=...`) → serve exclusivamente o shell do leitor (mantendo carregamento condicional de PDF.js/EPUB.js).
   - Shell Administrativo (`/admin` e `/admin/*`) → exige validação prévia de sessão/admin no backend ou redirecionamento seguro; nunca carrega código administrativo para leitores comuns!
3. **Preservação de links legados (Deep Links):**
   - `/reader.html?id=<book_id>#page=12` e `#cfi=...` continuam funcionando integralmente (redirecionamento ou alias transparente para `/reader/:id#...`), preservando 100% dos links existentes em notas, Atlas, marcadores e clubes.
   - Parâmetros de URL legados da biblioteca (`?tab=atlas`, `?tab=clubs`) redirecionam silenciosamente para `/me/atlas` e `/me/clubs`.

---

## 3. Histórico, Estado, Cache e Segurança

- **History API nativa (`history.pushState` / `popstate`):** suporte completo a botão Voltar/Avançar, atualização de página (`F5`) e compartilhamento de URLs internas.
- **Preservação de filtros, ordenação e scroll:**
  - Filtros e ordenação da biblioteca são refletidos na *query string* (`/library/filosofia?sort=title_asc&cat=etica&sub=antiga`), permitindo recarregar ou voltar mantendo exatamente o recorte.
  - Posição de scroll é salva por chave de rota em `sessionStorage` e restaurada ao voltar de `/book/:id` para `/library/:id`.
- **Carregamento seletivo, Cache e CSP:**
  - Todos os scripts continuam servidos via `HashedStaticFiles` com `?v=X.Y.Z&h=<sha256>` (`Cache-Control: public, max-age=31536000, immutable`) e 100% compatíveis com `CSP enforce` (`script-src 'self'`, zero `eval`, zero handlers inline).
- **Rotas inválidas e permissões:**
  - Rota de biblioteca desconhecida exibe página 404 editorial com link para `/`.
  - Acesso a `/admin/*` por usuário não-admin é bloqueado tanto na interface (redireciona para `/`) quanto em **todos** os endpoints `/api/admin/*` (`HTTP 403 Forbidden`).
  - Documentos inexistentes ou não autorizados em `/book/:id` ou `/reader/:id` exibem estado neutro sem vazar existência (anti-enumeração).
