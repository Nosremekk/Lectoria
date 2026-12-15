# Fase 13.12 — Publicação Oficial da Release `v1.11.0` e Validação em Produção

**Release:** `v1.11.0` (`APP_VERSION = 1.11.0`, `SCHEMA_VERSION = 15`)  
**Commit validado da tag `v1.11.0`:** `a7ccb30` (`main`)  
**Digest imutável publicado no GHCR (`:stable` == `:v1.11.0` == `:1.11.0`):**  
`sha256:f1c3e55742ac35c4388c1998f896fa9feb1e741b1cecac693518c88e533527bc`  
**Status da Produção:** Saudável (`200 OK`), `Schema v15`, integridade confirmada e `NO_EXECUTABLE_CHANGE` validado

---

## 1. Pipeline de Publicação e Build Imutável (GitHub Actions / GHCR)

| Etapa | Run / Artefato | Resultado |
| :--- | :--- | :---: |
| **Release Bump & Alinhamento** | `config.py`, `static/*.html`, `static/js/app.js`, `CHANGELOG.md`, `README.md`, `docs/DEPLOYMENT.md` | `test_v151_frontend_backend_version_alignment` aprovado |
| **CI/CD `main` (`a7ccb30`)** | GitHub Actions `run 49620591687` (`Publish Docker Image (GHCR)`) | **Sucesso (`447/447` testes aprovados + smoke test + publicação `:sha-a7ccb30` e `:stable`)** |
| **Promoção Imutável `v1.11.0`** | GitHub Actions `run 49624057623` (`tag v1.11.0` → `a7ccb30`) | **Sucesso — digest idêntico `sha256:f1c3e557...27bc` promovido sem rebuild** |

---

## 2. Backup Pré-Deploy e Atualização Controlada da Produção

1. **Pausa controlada:** `lectoria-auto-update.timer` pausado antes do merge/deploy; `nosreme-restic-backup.timer` mantido `disabled` conforme política vigente.
2. **Backup consistente pré-deploy (`Schema 13`):**
   - SQLite online backup verificado (`BACKUP_DB_INTEGRITY=ok`, `SCHEMA_VERSION=13`) + arquivo `covers_pre_v1110.tar.gz` validado.
   - Backup preventivo adicional executado automaticamente pelo `lectoria-auto-update.service`.
3. **Virada controlada (`lectoria-auto-update.service`):**
   - `EXECUTABLE_CHANGE_DETECTED` → `UPDATE_SUCCESS: container 'lectoria' atualizado e saudavel (id=sha256:f1c3e55742ac35c4388c1998f896fa9feb1e741b1cecac693518c88e533527bc)`.
   - Migração automática `Schema 13 → 15` concluída sem erros: `PROD_SCHEMA=15`, `PROD_INTEGRITY=ok`, `PROD_FK_VIOLATIONS=0`.
   - Saúde confirmada em `127.0.0.1:8765/api/health` e pelo proxy Caddy privado (`lectoria-proxy.service = active`).
   - Consumo medido pós-deploy: `lectoria = 55,07 MiB` RAM (`0,21%` CPU), `lectoria-proxy = 12,65 MiB` RAM (`0,00%` CPU).

---

## 3. Aplicação Segura da Curadoria (Fase 13.10) em Produção

Aplicação controlada e reversível dos lotes aprovados da Fase 13.10 sobre as obras correspondentes existentes na produção (sem duplicatas, sem alterar `books.id`, sem tocar nos arquivos originais `:ro` e sem interromper sessões ativas de usuários):

| Indicador em Produção (`v1.11.0`, `Schema v15`) | Valor Confirmado Pós-Curadoria |
| :--- | :---: |
| **Integridade SQLite / Foreign Keys** | `PRAGMA integrity_check = ok` · `fk_violations = 0` |
| **Obras ativas / Obras sem categoria** | `193` ativas · **`0` sem categoria (`100%` classificadas)** |
| **Capas (`custom` + `extracted` / `fallback`)** | **`182` capas reais (`94,3%`)** (`38` custom + `144` extracted) · `11` fallback |
| **Séries estruturadas** | `21` séries (sem fusão indevida de volumes) |
| **Auditoria reversível gravada** | `115` registros em `bibliographic_change_history` + `19` em `cover_history` |
| **Preservação de dados pessoais** | `reading_progress = 68` · `highlights = 6` · `notes = 29` · `page_drawings = 41` (100% preservados, incluindo uso simultâneo ativo) |

---

## 4. Reativação do Auto-Update e Validação `NO_EXECUTABLE_CHANGE`

- `lectoria-auto-update.timer` reativado (`active`).
- Execução imediata de `lectoria-auto-update.service` confirmou:
  - `NO_EXECUTABLE_CHANGE: container ja executa a imagem mais recente (sha256:83c4757c0bb73e5ca21140dc5c4327b95439f29cfd7fb02e59fba98b6bb5b41e)`
  - `CONTAINER_UNCHANGED_OK` (mesmo container ID antes e depois, zero recriação desnecessária).
- `nosreme-restic-backup.timer` confirmado `disabled`.

---

## 5. Encerramento do Ciclo `v1.11.0`

Todas as 12 fases do roadmap da Biblioteca 2.0 (`13.1` a `13.12`) estão formalmente concluídas e validadas em produção na release **`v1.11.0`**.
