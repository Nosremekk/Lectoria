# Administração Independente e Gestão Unificada de Tarefas (`08`)

A administração da Lectoria 2.0 deixa de ser uma aba numerada (`1. Dashboard` .. `7. Manutenção & Auditoria`) dentro da biblioteca cotidiana para se tornar um **ambiente independente (`/admin/*`)**, inspirado conceitualmente no painel administrativo do Jellyfin.

---

## 1. Estrutura da Sidebar Administrativa

No topo da sidebar administrativa: identidade **Lectoria · Administração** e botão explícito **"Voltar à biblioteca"** (`/`).

| Seção | Rota | Escopo Funcional |
|:---|:---|:---|
| **Visão geral** | `/admin` | Saúde do servidor, versão (`APP_VERSION` / `SCHEMA_VERSION`), contagem de obras/arquivos/usuários, uso real de armazenamento, tarefas em execução e alertas acionáveis (ex.: obras aguardando revisão, backups atrasados). |
| **Bibliotecas** | `/admin/libraries` | Fontes físicas (`library_sources`), seletor de diretórios, scanner sob demanda, criação/edição de bibliotecas físicas e virtuais, gestão de categorias e subcategorias. |
| **Metadados** | `/admin/metadata` | Saúde dos provedores (com latência real em ms e rate limits de 24h), fila de revisão bibliográfica (confiança média/ambíguos), busca/reconciliação manual, capas e detecção de possíveis duplicatas. |
| **Usuários** | `/admin/users` | Criação/edição de contas, papéis (`admin`/`user`), status ativo/inativo e revogação de sessões. |
| **Tarefas agendadas** | `/admin/tasks` | Visão unificada de todas as tarefas internas da aplicação + status somente-leitura das tarefas externas do SO. |
| **Armazenamento** | `/admin/storage` | Detalhamento real por categoria (originais, banco SQLite, capas originais, miniaturas WebP, derivados PDF QPDF, backups, espaço livre em disco) e ações de limpeza segura de caches regeneráveis. |
| **Backups** | `/admin/backups` | Histórico de backups locais, criação sob demanda, verificação de integridade SQLite (`mode=ro`), inspeção de conteúdo e restauração validada. |
| **Rede e segurança** | `/admin/security` | Apenas configurações realmente controladas pela aplicação (estado efetivo de `LECTORIA_CSP_MODE`, `LECTORIA_SECURE_COOKIES`, `LECTORIA_HSTS_ENABLED`, `LECTORIA_FORWARDED_ALLOW_IPS`, política de sessões). **Zero controles fictícios** de SO, Docker ou Tailscale. |
| **Logs e auditoria** | `/admin/logs` | Trilha `admin_audit_log`, falhas recentes de provedores/scanner e histórico de execução de tarefas. |

---

## 2. Correção dos Indicadores Incorretos Confirmados

| Indicador | Bug Atual Confirmado | Contrato Corrigido na 2.0 |
|:---|:---|:---|
| **Armazenamento dos livros (`0 B`)** | `/api/admin/dashboard` não calcula `SUM(filesize)` (`books_bytes` ausente). | Somar `COALESCE(SUM(filesize), 0)` de `books WHERE is_missing = 0`, separado de `db_bytes`, `covers_bytes`, `thumbs_bytes`, `optimized_bytes`, `backups_bytes` e `disk_free_bytes`. |
| **Capas em disco (`0 B`)** | `/api/admin/maintenance/status` não retorna `covers_size_bytes`. | Retornar tamanho real separado: `covers_original_bytes` e `covers_thumbs_bytes`. |
| **Latência de provedores (`0 ms`)** | `record_provider_stat()` nunca registra `avg_latency_ms`. | Persistir média móvel real em ms; retornar `null` (exibir `—`) quando `total_requests == 0`. |
| **Rate limit Google Books** | Contador cumulativo infinito sem janela temporal. | Exibir contagem das últimas 24h, status de cooldown atual (`cooldown_until`) e total histórico separadamente. |

---

## 3. Interface Unificada de Tarefas Agendadas (`/admin/tasks`)

Sem criar um segundo motor de execução, a interface unifica a visualização e o controle das rotinas existentes (`automation_service.py`, `background_enricher.py`, `document_optimization_service.py`, `backup_service.py`), distinguindo claramente **origem interna vs externa**:

| Tarefa | Motor Responsável | Tipo | Coordenação / Limites |
|:---|:---|:---|:---|
| **Varredura de bibliotecas (Scanner)** | `automation_service` / `library.py` | Interna | Idempotente; respeita `:ro` |
| **Enriquecimento bibliográfico** | `background_enricher` / `metadata_service` | Interna | Rate limit, backoff, fila de confiança |
| **Pré-geração de miniaturas WebP** | `thumbnail_service` (cooperativo) | Interna | `BoundedSemaphore(1)`, teto 25 MP |
| **Otimização de PDFs (QPDF)** | `document_optimization_service` | Interna | **`disabled` por padrão**; `bounded_exec.py`, 1 worker, respeita leitura ativa + backup + LRU |
| **Manutenção do SQLite (`VACUUM`/`ANALYZE`)** | `automation_service` | Interna | Respeita `_backup_lock` |
| **Backup local (aplicação / systemd)** | `backup_service` / `lectoria-backup.timer` | Interna + Externa (SO) | Exibir claramente quando o agendamento diário é gerido pelo `systemd` |
| **Atualização automática de imagem** | `lectoria-auto-update.timer` | Externa (SO) | Apenas informativo (nunca manipular systemd de dentro do container) |

*(Nota: o backup remoto Restic permanece desativado conforme diretriz vigente.)*
