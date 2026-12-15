/**
 * Módulos administrativos: Tarefas (`/admin/tasks`), Usuários e Permissões (`/admin/users`)
 * e Diagnóstico & Manutenção (`/admin/diagnostics`) — Subfases 13.8.1, 13.8.5 e 13.8.7.
 */
import { apiFetch } from "../core/http.js";
import {
  createButton,
  createEmptyState,
  createErrorState,
  createLoadingState,
  createPageHeader,
  createSectionHeader,
  showToast,
} from "../components/ui.js";
import { createAdminStat, formatAuditActionPt, formatBytes, pluralPt, translateStatusPt } from "./overview-and-sources.js";

// =========================================================================
// 1. Tarefas e Processamento (`/admin/tasks`)
// =========================================================================
export async function renderAdminTasksView(main, ctx) {
  async function paint() {
    main.innerHTML = "";
    main.appendChild(createPageHeader({ title: "Tarefas e processamento", subtitle: "Scanner, fila de enriquecimento, otimização PDF e importações." }));
    main.appendChild(createLoadingState("Carregando status das filas..."));

    try {
      const [qStatus, opt, jobsRes] = await Promise.all([
        apiFetch("/api/metadata/queue/status").catch(() => ({})),
        apiFetch("/api/admin/optimization/status").catch(() => ({})),
        apiFetch("/api/v2/imports/jobs?limit=15").catch(() => ({ jobs: [] })),
      ]);

      main.innerHTML = "";
      main.appendChild(
        createPageHeader({
          title: "Tarefas e processamento",
          subtitle: "Controle cooperativo de filas em segundo plano (otimizado para 1 vCPU).",
          actions: [
            createButton({
              label: "Varrer acervo agora",
              variant: "primary",
              onClick: async () => {
                await apiFetch("/api/scan", { method: "POST" });
                showToast("Varredura concluída");
                paint();
              },
            }),
            createButton({ label: "Atualizar", variant: "secondary", onClick: paint }),
          ],
        })
      );

      const grid = document.createElement("div");
      grid.className = "v2-me-stats-grid";
      grid.append(
        createAdminStat("Fila de metadados", translateStatusPt(qStatus.state || (qStatus.running ? "running" : "idle")), `Pendentes: ${qStatus.pending ?? 0} · Concluídos: ${qStatus.completed ?? 0}`),
        createAdminStat("Otimização PDF", translateStatusPt((opt.config && opt.config.mode) || "disabled"), (opt.qpdf && opt.qpdf.available) ? opt.qpdf.version : "QPDF indisponível"),
        createAdminStat("Importações web", (jobsRes.jobs || []).length, "Últimas 15 tarefas", () => ctx.navigate("/admin/imports"))
      );
      main.appendChild(grid);

      const ctrl = document.createElement("div");
      ctrl.className = "v2-form-card";
      const h = document.createElement("h3");
      h.className = "v2-editorial-card-title";
      h.textContent = "Fila de enriquecimento bibliográfico";
      const row = document.createElement("div");
      row.className = "v2-form-row";
      row.append(
        createButton({
          label: "Iniciar fila",
          variant: "primary",
          size: "sm",
          onClick: async () => {
            await apiFetch("/api/metadata/queue/start", { method: "POST" });
            showToast("Fila iniciada");
            paint();
          },
        }),
        createButton({
          label: "Pausar",
          variant: "secondary",
          size: "sm",
          onClick: async () => {
            await apiFetch("/api/metadata/queue/pause", { method: "POST" });
            showToast("Fila pausada");
            paint();
          },
        }),
        createButton({
          label: "Cancelar pendentes",
          variant: "secondary",
          size: "sm",
          onClick: async () => {
            await apiFetch("/api/metadata/queue/cancel", { method: "POST" });
            showToast("Fila cancelada");
            paint();
          },
        })
      );
      ctrl.append(h, row);
      main.appendChild(ctrl);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createErrorState({ title: "Erro ao carregar tarefas", description: err.message, onRetry: paint }));
    }
  }

  await paint();
}

// =========================================================================
// 2. Usuários e Permissões (`/admin/users`)
// =========================================================================
export async function renderAdminUsersView(main, ctx) {
  async function paint() {
    main.innerHTML = "";
    main.appendChild(createPageHeader({ title: "Usuários e permissões", subtitle: "Contas, papéis, sessões e permissões de leitura e upload por fonte." }));
    main.appendChild(createLoadingState("Carregando usuários..."));

    try {
      const [uRes, sRes] = await Promise.all([apiFetch("/api/users"), apiFetch("/api/sources")]);
      const users = uRes.users || [];
      const sources = sRes.sources || [];

      main.innerHTML = "";
      main.appendChild(
        createPageHeader({
          title: "Usuários e permissões",
          subtitle: `${pluralPt(users.length, "conta cadastrada", "contas cadastradas")} · Controle granular de leitura e upload por fonte.`,
        })
      );

      // Criar novo usuário
      const form = document.createElement("form");
      form.className = "v2-form-card";
      const h = document.createElement("h3");
      h.className = "v2-editorial-card-title";
      h.textContent = "Criar novo usuário";
      const row = document.createElement("div");
      row.className = "v2-form-row";

      const mk = (id, lbl, type = "text", req = true) => {
        const f = document.createElement("div");
        f.className = "v2-field";
        const l = document.createElement("label");
        l.htmlFor = id;
        l.textContent = lbl;
        const i = document.createElement("input");
        i.id = id;
        i.className = "v2-input";
        i.type = type;
        i.required = req;
        f.append(l, i);
        return { f, i };
      };
      const fU = mk("u-name", "Usuário (login)");
      const fD = mk("u-disp", "Nome de exibição", "text", false);
      const fP = mk("u-pass", "Senha inicial", "password");
      const fR = document.createElement("div");
      fR.className = "v2-field";
      fR.style.flex = "0 1 150px";
      const lR = document.createElement("label");
      lR.htmlFor = "u-role";
      lR.textContent = "Papel";
      const sR = document.createElement("select");
      sR.id = "u-role";
      sR.className = "v2-select";
      for (const [k, v] of [["user", "Leitor"], ["admin", "Administrador"]]) {
        const o = document.createElement("option");
        o.value = k;
        o.textContent = v;
        sR.appendChild(o);
      }
      fR.append(lR, sR);

      row.append(fU.f, fD.f, fP.f, fR, createButton({ label: "Criar conta", variant: "primary", type: "submit" }));
      form.append(h, row);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch("/api/users", {
            method: "POST",
            body: {
              username: fU.i.value.trim(),
              display_name: fD.i.value.trim() || fU.i.value.trim(),
              password: fP.i.value,
              role: sR.value,
            },
          });
          showToast("Usuário criado");
          paint();
        } catch (err) {
          showToast(err.message || "Falha ao criar usuário");
        }
      });
      main.appendChild(form);

      // Lista de usuários
      const list = document.createElement("div");
      list.className = "v2-work-sections";
      for (const u of users) {
        const card = document.createElement("article");
        card.className = "v2-editorial-card";
        const head = document.createElement("div");
        head.className = "v2-editorial-card-head";
        const t = document.createElement("h3");
        t.className = "v2-editorial-card-title";
        t.textContent = `${u.display_name || u.username} (@${u.username})`;
        const b = document.createElement("span");
        b.className = `v2-badge-soft${u.role === "admin" ? " is-accent" : ""}`;
        b.textContent = u.role === "admin" ? "Administrador" : "Leitor";
        head.append(t, b);

        const acts = document.createElement("div");
        acts.className = "v2-form-row";
        acts.appendChild(
          createButton({
            label: "Revogar sessões",
            variant: "secondary",
            size: "sm",
            onClick: async () => {
              await apiFetch(`/api/users/${encodeURIComponent(u.id)}/revoke-sessions`, { method: "POST" });
              showToast(`Sessões de @${u.username} revogadas`);
            },
          })
        );
        if (u.role !== "admin" && sources.length > 0) {
          for (const s of sources) {
            acts.appendChild(
              createButton({
                label: `Permitir upload em "${s.name}"`,
                variant: "secondary",
                size: "sm",
                onClick: async () => {
                  await apiFetch(`/api/v2/admin/users/${encodeURIComponent(u.id)}/sources/${encodeURIComponent(s.id)}/permissions`, {
                    method: "PUT",
                    body: { can_access: true, can_upload: true },
                  });
                  showToast(`Permissão de upload concedida em "${s.name}"`);
                },
              })
            );
          }
        }
        card.append(head, acts);
        list.appendChild(card);
      }
      main.appendChild(list);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createErrorState({ title: "Erro ao carregar usuários", description: err.message, onRetry: paint }));
    }
  }

  await paint();
}

// =========================================================================
// 3. Diagnóstico, Armazenamento, Backups e Auditoria (`/admin/diagnostics`)
// =========================================================================
export async function renderAdminDiagnosticsView(main, ctx) {
  async function paint() {
    main.innerHTML = "";
    main.appendChild(createPageHeader({ title: "Diagnóstico e manutenção", subtitle: "Armazenamento real, backups SQLite, cache e trilha de auditoria." }));
    main.appendChild(createLoadingState("Coletando diagnósticos reais..."));

    try {
      const [dash, bkpRes, logsRes] = await Promise.all([
        apiFetch("/api/admin/dashboard"),
        apiFetch("/api/backups").catch(() => ({ backups: [] })),
        apiFetch("/api/admin/audit-logs?limit=25").catch(() => ({ logs: [] })),
      ]);

      const stg = dash.storage || {};
      const backups = bkpRes.backups || [];
      const logs = logsRes.logs || [];

      main.innerHTML = "";
      main.appendChild(
        createPageHeader({
          title: "Diagnóstico e manutenção",
          subtitle: `Schema SQLite v${dash.schema_version || "?"} · Integridade, backups locais e auditoria.`,
          actions: [
            createButton({
              label: "Criar backup agora",
              variant: "primary",
              onClick: async () => {
                try {
                  await apiFetch("/api/backup", { method: "POST" });
                  showToast("Backup consistente criado via SQLite Online Backup API");
                  paint();
                } catch (err) {
                  showToast(err.message || "Falha ao criar backup");
                }
              },
            }),
            createButton({
              label: "Limpar cache regenerável",
              variant: "secondary",
              onClick: async () => {
                await apiFetch("/api/admin/maintenance/clear-cache", { method: "POST" });
                showToast("Cache regenerável limpo");
                paint();
              },
            }),
          ],
        })
      );

      const grid = document.createElement("div");
      grid.className = "v2-me-stats-grid";
      grid.append(
        createAdminStat("Livros no acervo", formatBytes(stg.books_bytes || 0)),
        createAdminStat("Capas e miniaturas", formatBytes(stg.covers_size_bytes || 0)),
        createAdminStat("Importados web", formatBytes(stg.imports_size_bytes || 0)),
        createAdminStat("Banco SQLite", formatBytes(stg.db_bytes || 0)),
        createAdminStat("Backups locais", formatBytes(stg.backups_size_bytes || 0), pluralPt(backups.length, "arquivo", "arquivos")),
        createAdminStat("Espaço livre", formatBytes(stg.disk_free_bytes || 0))
      );
      main.appendChild(grid);

      // Backups
      main.appendChild(createSectionHeader({ title: "Backups locais", subtitle: pluralPt(backups.length, "snapshot", "snapshots") }));
      if (backups.length === 0) {
        main.appendChild(createEmptyState({ title: "Nenhum backup local", description: "Clique em 'Criar backup agora' para gerar um snapshot consistente." }));
      } else {
        const bList = document.createElement("div");
        bList.className = "v2-work-sections";
        for (const bk of backups.slice(0, 10)) {
          const row = document.createElement("div");
          row.className = "v2-file-row";
          const name = document.createElement("strong");
          name.textContent = bk.name || bk.filename || "backup";
          const meta = document.createElement("span");
          meta.className = "v2-editorial-card-meta";
          meta.textContent = formatBytes(bk.size_bytes || bk.size || 0);
          row.append(name, meta);
          bList.appendChild(row);
        }
        main.appendChild(bList);
      }

      // Logs de auditoria
      const lSec = document.createElement("section");
      lSec.className = "v2-section";
      lSec.appendChild(createSectionHeader({ title: "Trilha de auditoria administrativa", subtitle: pluralPt(logs.length, "evento recente", "eventos recentes") }));
      for (const lg of logs) {
        const row = document.createElement("div");
        row.className = "v2-file-row";
        const left = document.createElement("div");
        left.className = "v2-file-row-info";
        left.textContent = `${formatAuditActionPt(lg.action)} — ${lg.username || `uid:${lg.user_id || "?"}`}`;
        const right = document.createElement("span");
        right.className = "v2-editorial-card-meta";
        right.textContent = String(lg.created_at || "").replace("T", " ").slice(0, 19);
        row.append(left, right);
        lSec.appendChild(row);
      }
      main.appendChild(lSec);
    } catch (err) {
      main.innerHTML = "";
      main.appendChild(createErrorState({ title: "Erro ao carregar diagnóstico", description: err.message, onRetry: paint }));
    }
  }

  await paint();
}
