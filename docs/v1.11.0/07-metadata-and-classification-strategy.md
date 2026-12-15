# Estratégia do Motor de Identificação Bibliográfica e Classificação (`07`)

Este documento analisa o motor atual (`metadata_service.py`, `background_enricher.py`, `library.py`, `taxonomy_service.py`) e define a arquitetura de metadados confiáveis com revisão humana para a Fase 13.3.

---

## 1. Diagnóstico do Motor Atual

Provedores atualmente implementados em `metadata_service.py`:
- **Open Library** (`OpenLibraryClient` — busca por ISBN e título/autor).
- **Google Books** (`GoogleBooksClient` — busca por ISBN e título/autor).
- **Crossref** (`CrossrefClient` — artigos e obras com DOI/título acadêmico).
- **BrasilAPI** — *ainda não implementada* (recomendada na Fase 13.3 para ISBNs brasileiros `978-85` / `978-65`, com excelente cobertura editorial nacional e sem cota restritiva anônima).

### Bugs e Fragilidades Confirmadas no Código
1. **Latência sempre `0 ms` (`metadata_service.py:655-735`):** `record_provider_stat()` não recebe nem persiste `latency_ms` em `metadata_provider_stats`, deixando `avg_latency_ms` eternamente em `0`.
2. **Rate limit persistente no Google Books:** consultas sem API key esgotam rapidamente a cota anônima por IP (`HTTP 429`), e o contador `rate_limit_count` acumula indefinidamente sem janela temporal (ex.: últimas 24h).
3. **Autores inválidos (`library.py:1288-1305`):** valores de ferramentas de editoração extraídos do PDF (`/Author` / `/Creator`, como `Adobe InDesign 15.1 (Windows)`, `Microsoft Word`, `LaTeX`, `Calibre`, `Scanner`, `Administrator`) são gravados como autor real e chegam a gerar prateleiras *"Obras de Adobe InDesign 15.1 (Windows)"*!

---

## 2. Pipeline de Extração Local Confiável (Sem Dependência Externa)

1. **Sanitização e Blacklist de Autores/Ferramentas:**
   - Rejeitar strings que correspondam a softwares de editoração/PDF (`adobe`, `indesign`, `acrobat`, `word`, `libreoffice`, `calibre`, `latex`, `pdfkit`, `ghostscript`, `scanner`, `hp `, `canon`, `epson`, `windows`, `macos`, `user`, `admin`, URLs, caminhos de arquivo e nomes de arquivo `.docx`/`.indd`).
   - Normalizar ordem (*"Sobrenome, Nome"* → *"Nome Sobrenome"* com `sort_name` preservado), remover ruídos de pontuação e unificar acentuação/caixa na chave de busca.
2. **Extração e Validação Estrita de ISBN:**
   - Buscar ISBN-10 e ISBN-13 nos metadados internos do PDF/EPUB, nome do arquivo e **texto das primeiras 5 páginas (folha de rosto e ficha catalográfica)** via `pypdf` / XML do EPUB.
   - Validar dígito verificador (módulo 11 para ISBN-10; módulo 10 para ISBN-13) antes de consultar qualquer provedor externo.
3. **Separação entre Identificação Bibliográfica e Classificação Temática:**
   - **Identificação bibliográfica:** busca obra/edição/autor/editora/ano/ISBN (local + provedores externos).
   - **Classificação temática:** atribui categoria/subcategoria/tags por regras locais determinísticas (palavras-chave de título/sumário/pasta/assuntos + taxonomia configurável), permitindo classificar apostilas e documentos técnicos **sem depender de ISBN ou consulta externa**.

---

## 3. Estratégia de Provedores, Cache, Rate Limit e Confiança

- **Ordem inteligente de consulta:**
  1. Cache persistente local (`metadata_api_cache`, TTL 30 dias para sucesso, 7 dias para `not_found`).
  2. Para ISBN brasileiro (`978-85` / `978-65`): **BrasilAPI** primeiro → **Open Library** → **Google Books** (se fora de cooldown ou com API key opcional configurada pelo admin).
  3. Para ISBN internacional / títulos gerais: **Open Library** → **Crossref** (se perfil acadêmico/DOI) → **Google Books** (com backoff exponencial real e limite por minuto).
- **Instrumentação real de métricas:** medir `time.perf_counter()` por requisição, atualizar `avg_latency_ms` por média móvel exponencial, registrar janelas de erro/rate-limit das últimas 24h e exibir `—` quando não houver chamadas.
- **Pontuação de confiança e faixas de decisão (Automação com Revisão por Confiança):**
  - **≥ 0,85 (Alta confiança):** aplica automaticamente campos vazios ou não travados (`locked_fields`) e marca `identified`.
  - **0,55 – 0,84 (Confiança média / ambíguo):** salva candidatos em `metadata_candidates` e encaminha para a fila **Revisão bibliográfica** (`/admin/metadata`), sem sobrescrever silenciosamente.
  - **< 0,55 (Baixa confiança):** mantém metadados locais sanitizados (`local_only` / `not_found`), sem poluir o acervo com falsos positivos.
- **Proveniência e proteção absoluta de edições manuais:** todo campo alterado manualmente por um administrador entra em `locked_fields` e registra `source = 'manual'` em `metadata_provenance`; nenhuma rotina automática pode sobrescrever campos manuais.
- **OCR limitado e opcional:** não ativar OCR em massa nem enviar arquivos a terceiros ou rodar LLM na VPS; caso futuramente necessário para livros digitalizados sem camada de texto, restringir OCR opcional apenas às primeiras 2–3 páginas (capa/ficha catalográfica) sob demanda administrativa (fora do escopo obrigatório da 13.3).
