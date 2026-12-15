# Modelo de Domínio Bibliográfico e Bibliotecas Inteligentes (`06`)

No schema atual (`v13`), a tabela `books` mistura **obra intelectual**, **edição**, **arquivo físico em disco** e **classificação**. Isso impede agrupar um PDF e um EPUB do mesmo livro, relacionar traduções diferentes ou organizar volumes de uma série sem duplicação artificial.

---

## 1. Modelo Conceitual (Separação Obra → Edição → Arquivo)

```mermaid
erDiagram
    WORKS ||--o{ EDITIONS : "possui"
    EDITIONS ||--o{ BOOKS : "materializa-se em (arquivo físico)"
    WORKS }o--o{ AUTHORS : "autoria / papel (work_authors)"
    SERIES ||--o{ WORKS : "agrupa volumes"
    PUBLISHERS ||--o{ EDITIONS : "publica"
    LIBRARIES ||--o{ LIBRARY_RULES : "define regras (virtual)"
    LIBRARIES }o--o{ WORKS : "contém (library_works)"
    CATEGORIES ||--o{ WORKS : "classifica"
    BOOKS ||--o{ READING_PROGRESS : "progresso por arquivo/edição"
    BOOKS ||--o{ HIGHLIGHTS : "coordenadas / CFI preservados"
    BOOKS ||--o{ NOTES : "notas preservadas"
    BOOKS ||--o{ PAGE_DRAWINGS : "desenhos preservados"
```

### Entidades Principais
1. **`works` (Obra intelectual):** `id` (UUID), `canonical_title`, `sort_title`, `original_title`, `original_language`, `synopsis`, `series_id`, `series_index` (REAL — ex.: `1`, `2`, `2.5`), `document_kind` (`book` | `academic_paper` | `handout` | `technical_doc` | `scanned` | `anthology` | `other`), `primary_edition_id`.
2. **`editions` (Edição / Tradução):** `id` (UUID), `work_id`, `title`, `subtitle`, `publisher_id`, `publish_year`, `language`, `isbn10`, `isbn13`, `edition_label` (ex.: *"2ª ed. rev."*), `page_count`, `translator_names`, `cover_path`.
3. **`books` (Arquivo físico existente — UUID PRESERVADO!):** mantém o `id` atual como chave primária imutável, adicionando `edition_id` (FK opcional → `editions.id`) e `work_id` (FK opcional → `works.id`), além de `source_id`, `rel_path`, `filesize`, `format` (`pdf`/`epub`), `sha256_head`, `is_missing`.
4. **`authors` e `work_authors`:** entidades normalizadas (`id`, `name`, `sort_name`, `normalized_key`, `is_verified`) com papel explícito (`author`, `translator`, `editor`, `organizer`, `illustrator`, `contributor`), eliminando strings soltas e duplicatas por acentuação/ordem (*"Platão"* vs *"PLATAO"*).
5. **`series` e `publishers`:** tabelas normalizadas (`id`, `name`, `sort_name`, `description`) para páginas dedicadas `/series/:id` e filtros precisos.
6. **`categories` (hierárquica) e `tags`:** categoria pai (`parent_id IS NULL`), subcategoria (`parent_id = cat.id`) e tags livres; separadas de `collections` (pessoais do usuário).

---

## 2. Acervos Não Comerciais e Casos Especiais

A Lectoria **não assume que todo arquivo é um livro comercial com ISBN**:
- **Apostilas, artigos, documentação técnica e digitalizações sem ISBN:** criam automaticamente uma `work` + `edition` local (`document_kind = 'handout' | 'technical_doc' | 'scanned'`) sem depender de provedores externos.
- **Múltiplas traduções e idiomas:** mesma `work`, `editions` distintas (ex.: tradução A em PT-BR e edição B em EN), selecionáveis na página `/book/:id`.
- **PDF e EPUB da mesma edição:** mesma `edition`, dois registros em `books` (dois arquivos físicos).
- **Possíveis duplicatas:** sinalizadas na revisão administrativa (`/admin/metadata`), **nunca removidas automaticamente**.

---

## 3. Vínculo Seguro de Progresso, Anotações e Atlas

- `reading_progress`, `highlights`, `notes`, `page_drawings`, `bookmarks` e `knowledge_links` **permanecem vinculados a `book_id` (arquivo físico específico)** — garantindo que coordenadas `(x, y)` de PDF e `epubcfi(...)` de EPUB nunca sejam deslocados ou misturados entre edições diferentes!
- Na página da obra (`/book/:id`), quando há múltiplas edições/arquivos, o usuário vê claramente qual edição está lendo e em qual arquivo estão suas anotações, **sem consolidação automática destrutiva**.

---

## 4. Bibliotecas Físicas e Virtuais (`libraries`)

| Conceito | Escopo | Persistência | Controle de Acesso |
|:---|:---|:---|:---|
| **Fonte de arquivos (`library_sources`)** | Diretório físico no disco (`/storage/books/...`) | `library_sources` | Admin |
| **Biblioteca física** | Mapeada diretamente a uma ou mais `library_sources` | `libraries (kind='physical')` | Compartilhada (por permissão) |
| **Biblioteca virtual** | Definida por regras (categorias, tags, formato, idioma, pasta) e/ou seleção manual | `libraries (kind='virtual')` + `library_rules` + `library_works` | Compartilhada (nunca amplia acesso!) |
| **Categoria / Subcategoria** | Classificação temática da obra | `categories` + `work_categories` | Global (gerida por admin) |
| **Coleção pessoal** | Lista privada do leitor | `collections` + `collection_books` | Estritamente privada ao usuário |

**Invariante de segurança:** uma biblioteca virtual é apenas uma visão/filtro sobre obras autorizadas; ela **nunca** concede acesso a arquivos cujas fontes ou permissões estejam restritas ao usuário, nem exige reorganização física das pastas em `/storage/books`.
