# Estratégia de Migração de Dados, Compatibilidade e Transição (`10`)

Este documento define como evoluir o banco SQLite da versão `v13` (`v1.10.0`) para o modelo bibliográfico da Biblioteca 2.0 (`v14`, prevista apenas na Fase 13.4) com **zero perda de dados**, preservação integral de IDs e caminho claro de reversão.

---

## 1. Princípios de Migração

1. **Preservação absoluta de `books.id` (UUIDs):** nenhum documento existente muda de `id`. Todos os vínculos históricos (`reading_progress`, `highlights`, `notes`, `page_drawings`, `bookmarks`, `collection_books`, `book_reviews`, `book_recommendations`, `collective_reads`, `knowledge_links`) continuam íntegros sem reescrever chaves estrangeiras.
2. **Migração aditiva e idempotente (`SCHEMA_VERSION` `13` → `14` na Fase 13.4):**
   - Cria novas tabelas (`works`, `editions`, `authors`, `work_authors`, `series`, `publishers`, `libraries`, `library_rules`, `library_works`, `tags`, `work_tags`).
   - Adiciona colunas nullable em `books`: `work_id TEXT`, `edition_id TEXT`, `document_kind TEXT DEFAULT 'book'`.
   - Backfill automático `1:1` na primeira inicialização após migração: cada linha existente em `books` gera uma `work` + `edition` correspondente, vinculando `books.work_id` e `books.edition_id`.
   - Autores válidos são normalizados para `authors` + `work_authors`; strings de software detectadas pela blacklist (ex.: `Adobe InDesign 15.1 (Windows)`) são marcadas como `author_status = 'invalid_tool'` sem apagar o registro bruto original em `metadata_provenance`.
   - Fontes físicas existentes em `library_sources` geram automaticamente bibliotecas físicas iniciais em `libraries (kind='physical')`, garantindo que o acervo apareça pronto no primeiro acesso.
3. **Sem consolidação destrutiva:** arquivos duplicados ou edições diferentes do mesmo livro **nunca** são mesclados automaticamente em uma única `edition` nem excluídos; o agrupamento em `work` ocorre apenas com alta confiança ou confirmação humana.

---

## 2. Compatibilidade com Backups e Restauração

- **Backup obrigatório antes da migração:** ao atualizar para `v1.11.0`, o `lectoria-auto-update.service` gera automaticamente backup consistente do banco `v13` antes de subir a nova imagem.
- **Restauração de backups `v13` na `v1.11.0`:** totalmente suportada (o `backup_service.py` restaura `v13` e o `init_db()` reaplica a migração idempotente para `v14`).
- **Rollback para `v1.10.0`:** caso seja necessário retornar à `v1.10.0` após a migração `v14`, o procedimento oficial é restaurar o backup pré-upgrade (`v13`) e fixar o digest da `v1.10.0` (`sha256:a8529603...`), conforme política anti-downgrade de schema do `backup_service.py`.

---

## 3. Estratégia de Transição Frontend Sem Duplicação Permanente

- **Migração por ambiente/rota (Fases 13.2 → 13.9):**
  1. Fase 13.2 cria o Design System (`tokens.css`, `layout.css`, `components.css`) e o shell roteável da Biblioteca 2.0.
  2. Fases 13.5–13.7 substituem progressivamente Descoberta → Início, Biblioteca → `/library/:id`, Modal → `/book/:id` e Nossa Biblioteca → `/me`.
  3. Fase 13.8 extrai a administração para o shell independente `/admin/*`, removendo `#admin-section` e ~850 linhas de código admin de `app.js`.
  4. **Regra anti-duplicação:** ao concluir cada superfície na nova arquitetura e validar seus testes E2E, o bloco legado correspondente em `static/index.html` e `app.js` é **removido na mesma fase** — nunca mantendo duas interfaces completas em paralelo após a Fase 13.9.
- **Preservação de URLs legadas:** aliases leves redirecionam `/reader.html?id=...` → `/reader/:id` e `?tab=atlas` → `/me/atlas`, mantendo 100% dos links existentes em notas e marcadores funcionais.
