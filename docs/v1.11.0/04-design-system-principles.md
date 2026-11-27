# Princípios Permanentes de Design e Design System (`04`)

Este documento estabelece a **nova identidade visual editorial** da Lectoria 2.0, alinhada à referência visual aprovada pelo proprietário (`media_1795813434220_1e5433a4.jpg`), eliminando ruído visual e aparência genérica de interfaces geradas por IA.

---

## 1. Filosofia Visual

- **O livro é o protagonista:** capas, títulos e autores conduzem a hierarquia visual; a interface recua para um fundo escuro quente e silencioso.
- **Sobriedade editorial:** zero gradientes decorativos gratuitos, zero efeitos neon/glassmorphism exagerados, zero cards dentro de cards.
- **Uma ação principal por contexto:** ações secundárias vivem em menus contextuais (`...`) ou na página dedicada da obra.
- **Sem campos vazios:** metadados ausentes simplesmente não são renderizados no modo de visualização.
- **Português editorial natural:** usar sempre a conjunção **"e"** em vez de `&` (ex.: *"Automação e fila"*, *"Manutenção e auditoria"*, *"Filtros e ordenação"*).
- **Ícones vetoriais limpos (SVG stroke 1.5px):** nunca usar emojis como substitutos indiscriminados de ícones de navegação ou ação.

---

## 2. Paleta de Cores (Tema Escuro Editorial Quente)

O proprietário definiu **somente tema escuro** para a biblioteca (a preservação de Sépia/Claro exclusivamente no leitor de PDF/EPUB consta como decisão aberta `DEC-02` em [`13-owner-decisions.md`](13-owner-decisions.md)).

| Token | Hex | Uso |
|:---|:---|:---|
| `--bg-canvas` | `#161413` | Fundo principal da aplicação |
| `--bg-surface` | `#1E1B1A` | Sidebar, cabeçalho, superfícies secundárias |
| `--bg-elevated` | `#272321` | Menus contextuais, popovers, inputs, estados hover |
| `--border-subtle` | `rgba(255, 245, 235, 0.08)` | Divisórias sutis (1px, uso mínimo) |
| `--text-primary` | `#F3EFEA` | Títulos, nomes de obras, texto principal (contraste > 13:1) |
| `--text-secondary` | `#A89F96` | Autores, subtítulos, metadados secundários (contraste > 6:1) |
| `--text-muted` | `#7A726A` | Rótulos discretos, placeholders |
| `--accent-primary` | `#C45C3E` | Terracota editorial: item ativo, botão primário, barra de progresso |
| `--accent-soft` | `rgba(196, 92, 62, 0.16)` | Fundo suave de item ativo na sidebar |
| `--status-success` | `#5B9A6F` | Estados saudáveis / concluídos |
| `--status-warning` | `#C9943E` | Revisão necessária / rate limit |
| `--status-danger` | `#C75252` | Erros / ações destrutivas |

---

## 3. Tipografia, Espaçamento e Geometria

- **Tipografia de Interface:** pilha sans-serif legível do sistema (`Inter`, `system-ui`, `-apple-system`, `sans-serif`) sem fontes externas pesadas bloqueando renderização.
- **Tipografia Editorial (opcional em títulos de obra/Atlas/leitura):** serifa clássica discreta (`Newsreader` local ou `Georgia`, `serif`) em sinopses e reflexões.
- **Escala modular:** `12px` (micro/progresso), `14px` (UI/sidebar/autor), `16px` (corpo/título de card), `20px` (título de seção), `28–32px` (título da página da obra).
- **Grid de espaçamento:** múltiplos de `4px` (`8`, `12`, `16`, `24`, `32px`).
- **Raios de borda:** `8px` em capas `2:3` e cards panorâmicos `16:9`; `6px` em botões e itens da sidebar.

---

## 4. Anatomia dos Componentes Canônicos

1. **Card de Biblioteca (`16:9`):** imagem panorâmica com `border-radius: 8px`, nome limpo abaixo (ex.: *Filosofia*, *Literatura*, *Computação*), sem bordas grossas nem contadores poluindo a imagem.
2. **Card de Livro (`2:3`):**
   - Capa com `aspect-ratio: 2 / 3`, `object-fit: cover`, `loading="lazy"`, `decoding="async"`.
   - Barra de progresso fina (`3px`, `--accent-primary` sobre trilho escuro) imediatamente abaixo da capa, exibida **somente** quando `0 < progresso < 100%`.
   - Título (`--text-primary`, máx. 2 linhas com reticências) e Autor (`--text-secondary`, 1 linha).
   - Botão de menu contextual (`...`) discreto no hover/foco (desktop) ou canto discreto acessível por toque (mobile).
   - **Proibido no card:** botões permanentes de download/coleções/detalhes, badges de tamanho em MB, extensão `.pdf` ou status de enriquecimento.
3. **Sidebar Desktop Recolhível:** largura expandida `240px`, recolhida `64px` (somente ícones com `title`/`aria-label`), seções separadas por divisória `1px` sutil (`--border-subtle`).

---

## 5. Acessibilidade e Movimento

- Contraste mínimo **WCAG 2.1 AA** (≥ 4,5:1 texto normal, ≥ 3:1 componentes de UI).
- Navegação integral por teclado (`Tab`, `Enter`, `Escape`, foco visível com anel `2px solid var(--accent-primary)`).
- Alvos de toque mínimos de `44×44px` em tablet e mobile.
- Respeito estrito a `@media (prefers-reduced-motion: reduce)`, desativando transições e animações não essenciais.
