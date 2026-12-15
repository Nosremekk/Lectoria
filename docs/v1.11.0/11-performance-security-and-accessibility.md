# Performance, Segurança e Acessibilidade — Biblioteca 2.0 (`11`)

A Biblioteca 2.0 deve **preservar integralmente** todos os ganhos de desempenho e hardening consolidados nas versões `v1.9.2` e `v1.10.0`, operando com folga no container atual de **768 MiB RAM / 1 vCPU** com SQLite 3 (WAL) e Uvicorn `--workers 1`.

---

## 1. Preservação de Performance e Orçamento Preliminar

### Invariantes da v1.10.0 Obrigatoriamente Preservados
- `SelectiveGZipMiddleware` (nível 5) e `HashedStaticFiles` (`immutable` com `?v=X.Y.Z&h=<sha256>`).
- Validação condicional `ETag`/`If-None-Match` (`304`) e `If-Range` RFC 9110 + `Vary: Cookie`.
- Pipeline de miniaturas WebP (`card` 360px, `detail` 600px, `BoundedSemaphore(1)`, teto 25 MP, excluído de backups).
- Carregamento seletivo de módulos por rota/ambiente (usuário comum nunca carrega código de `/admin/*`; EPUB nunca carrega `pdf.min.js`).
- `AbortController` em todas as trocas de rota, busca e filtros; zero polling contínuo.
- Projeções compactas nas listas (`compact=1`) e renderização incremental em lotes.
- Entrega de documentos por `Range` (512 KiB), fixação de representação (`?rep=<rep_id>`) e QPDF opcional (`disabled` por padrão, `scripts/bounded_exec.py`).

### Orçamento Preliminar de Performance (Alvos de Referência — Sem Promessa Antes de Medição)
| Superfície | Payload Inicial Alvo (Frio, GZip) | Requisições Iniciais Alvo | Critério Funcional |
|:---|:---|:---|:---|
| **Início (`/`)** | ≤ 650 KiB (incluindo miniaturas WebP) | ≤ 20 | Bibliotecas + Continuar lendo visíveis |
| **Biblioteca (`/library/:id`)** | ≤ 350 KiB (primeiras 12 capas WebP) | ≤ 16 | 12 capas renderizadas (`naturalWidth > 0`) |
| **Página da Obra (`/book/:id`)** | ≤ 180 KiB (capa `detail` + metadados) | ≤ 6 | Hero, botão Ler e metadados visíveis |
| **Administração (`/admin`)** | ≤ 120 KiB | ≤ 5 | Visão geral carregada com indicadores reais |
| **Memória do Container** | ≤ 250 MiB uso típico (teto 768 MiB) | — | Zero OOM sob uso cotidiano + tarefa background |

---

## 2. Invariantes de Segurança e Compatibilidade

1. **Separação visual não substitui autorização:** toda rota `/api/admin/*` continua exigindo `require_admin(request)` + CSRF; o shell `/admin/*` valida sessão administrativa no servidor.
2. **Isolamento estrito entre usuários:** bibliotecas virtuais, busca global, páginas `/book/:id`, `/author/:id`, `/series/:id`, `/me/*` e `/reader/:id` aplicam verificação de permissão no backend (`resolve_book_file_for_user`, Read-Time Authorization no Atlas, anti-IDOR em coleções/anotações e `404` em clubes privados).
3. **Cabeçalhos e Hardening:** `CSP enforce` (zero `eval`, zero `onclick`/`onsubmit` inline), `CSRF`, `LECTORIA_SECURE_COOKIES`, `LECTORIA_FORWARDED_ALLOW_IPS`, `Clear-Site-Data: "cache"` no logout, container `UID/GID 1000`, `ReadonlyRootfs=true`, `CapDrop=ALL`, `no-new-privileges:true`, `/storage/books:ro`.
4. **Compatibilidade de implantação:** funcionamento garantido em `localhost`, LAN, Tailscale Serve e reverse proxy genérico (Caddy/Nginx), preservando CI/CD imutável e `lectoria-auto-update.service`.

---

## 3. Padrão de Acessibilidade (WCAG 2.1 AA)

- **Contraste:** texto principal `#F3EFEA` sobre `#161413` (> 13:1) e secundário `#A89F96` (> 6:1).
- **Teclado:** navegação completa por `Tab`/`Shift+Tab`, `Escape` fecha drawers/menus/bottom-sheets, foco visível em todos os controles interativos, *skip link* ("Ir para o conteúdo principal").
- **Semântica ARIA:** landmarks (`<nav>`, `<main>`, `<aside>`), `aria-current="page"`, `aria-expanded` na sidebar/filtros, `role="menu"` em menus contextuais, textos alternativos significativos nas capas.
- **Toque e Movimento:** área mínima de toque `44×44 px` em mobile/tablet e respeito estrito a `prefers-reduced-motion: reduce`.
