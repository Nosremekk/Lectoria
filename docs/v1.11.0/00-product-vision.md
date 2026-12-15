# Lectoria — Visão de Produto: Biblioteca 2.0 (`v1.11.0`)

**Fase:** 13.1 — Arquitetura de Produto, Navegação e Planejamento  
**Versão-alvo provisória:** `v1.11.0`  
**Base estável de referência:** `v1.10.0` (`main` @ `720ef51458696ca980dad57659d4f6896fb60f83`, `APP_VERSION=1.10.0`, `SCHEMA_VERSION=13`)

---

## 1. Propósito da Biblioteca 2.0

A **Lectoria v1.10.0** consolidou infraestrutura endurecida, backups consistentes, CI/CD imutável e ganhos substanciais de desempenho em hardware modesto (VPS 1 vCPU, 768 MiB RAM). A **Biblioteca 2.0 (`v1.11.0`)** unifica as antigas Fases 13 (*Biblioteca Inteligente*) e 14 (*Design e UX*) em um único ciclo coordenado para transformar a Lectoria em uma **biblioteca digital pessoal organizada, sóbria, responsiva e bibliograficamente inteligente**.

O objetivo não é "maquiar" o CSS existente nem empilhar novas abas sobre o shell monolítico atual (`static/index.html` com 1.818 linhas e `static/js/app.js` com 5.751 linhas), mas estabelecer uma **arquitetura de produto coerente**, orientada ao livro e à leitura.

---

## 2. Referências Conceituais (Sem Cópia Literal)

| Referência | O que absorvemos conceitualmente | O que NÃO copiamos |
| :--- | :--- | :--- |
| **Jellyfin** | Separação clara entre experiência cotidiana de consumo e área administrativa independente com sidebar própria; tela inicial enxuta com *Minhas bibliotecas* (cards panorâmicos 16:9) + *Continuar lendo* + *Adicionados recentemente*; páginas dedicadas de item; tarefas agendadas unificadas. | Estética de streaming de vídeo, cores/marca ou complexidade de plugins/transcoding. |
| **Calibre** | Rigor bibliográfico: separação entre **obra intelectual**, **edição** e **arquivo físico**; autores normalizados, séries/volumes, metadados com proveniência e revisão por confiança; suporte a acervos heterogêneos (livros, apostilas, artigos, digitalizações sem ISBN). | Interface desktop densa com tabelas de dezenas de colunas visíveis simultaneamente. |
| **Identidade Editorial Própria (Lectoria)** | Nova identidade visual escura quente (carvão/sépia profundo com acento terracota/cobre), tipografia editorial legível, capas como protagonistas absolutas, leitura imersiva (PDF/EPUB) e gestão pessoal de conhecimento (Atlas). | Aparência genérica de dashboards de IA, excesso de badges, bordas decorativas ou ampersands (`&`). |

---

## 3. Diretrizes Confirmadas pelo Proprietário

As escolhas abaixo orientam toda a documentação da Fase 13.1 (detalhadas nas decisões em [`13-owner-decisions.md`](13-owner-decisions.md)):

1. **Identidade visual:** Nova identidade visual (baseada na referência conceitual aprovada: fundo escuro quente `#191716` / superfície `#221F1D`, acento terracota `#C45C3E`, sidebar recolhível limpa, cards sem poluição visual).
2. **Navegação desktop:** Menu lateral recolhível persistente.
3. **Navegação mobile:** Combinação de barra inferior compacta (4 destinos essenciais) + menu lateral temporário (*drawer*).
4. **Organização das bibliotecas:** Suporte unificado a **bibliotecas físicas e virtuais** (sem exigir reorganização de pastas nem duplicação física).
5. **Detalhes dos livros:** **Página bibliográfica dedicada** (`/book/:id`), substituindo o modal atual com múltiplas abas.
6. **Administração:** **Área independente** (`/admin/*`) com layout, sidebar e rotas próprias, removendo controles administrativos da navegação cotidiana.
7. **Frontend:** Avaliação técnica formal de framework moderno versus evolução modular do Vanilla JS ([`05-frontend-architecture-adr.md`](05-frontend-architecture-adr.md)).
8. **Metadados:** **Automação com revisão por confiança** (separando identificação bibliográfica de classificação temática e filtrando softwares tratados como autores).
9. **Temas:** **Somente escuro** na interface principal da biblioteca (mantendo avaliação explícita sobre preservar Sépia/Claro exclusivamente dentro do leitor de PDF/EPUB).
10. **Funcionalidades sociais:** **Concentradas em Meu espaço** (eliminando a redundância de "Nossa Biblioteca" no topo).

---

## 4. Princípios Não Negociáveis (Restrições de Engenharia)

- **Hardware modesto preservado:** operação estável no container atual de **768 MiB RAM / 1 vCPU** com Uvicorn `--workers 1` e SQLite 3 (WAL). Zero PostgreSQL, Redis ou LLM permanente na VPS.
- **Performance v1.10.0 preservada:** compressão seletiva, estáticos `immutable` por hash, miniaturas WebP, carregamento incremental, lazy loading, `Range` 206, fixação de representação (`?rep=`) e QPDF opcional (`disabled` por padrão).
- **Segurança e privacidade intactas:** autorização no backend em todas as rotas, isolamento entre usuários, CSRF, CSP, `/app/books:ro`, preservação 100% dos arquivos originais e backups consistentes.
- **Migração incremental:** nenhuma funcionalidade existente será removida sem aprovação expressa do proprietário.
