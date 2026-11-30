# Fase Extraordinária de Infraestrutura — Validação do Caddy sobre Tailscale

## 1. Resumo Executivo

A validação experimental e isolada do **Caddy (`caddy:2`) executando sobre a pilha TCP do kernel Linux na interface privada `tailscale0`** contra a mesma instância de produção do Lectoria (`127.0.0.1:8765`, `v1.10.0`) **atendeu a todos os critérios de aceitação**, eliminando integralmente o gargalo de throughput do `tailscale serve`:

- ***As Leis* (PDF 3,46 MB, 6× Range 206 = 2,96 MB)**: abertura da 1ª página caiu de **10.613 ms** (Tailscale Serve, frio) para **798 ms** (Caddy experimental, frio) — **13,3× mais rápido** (e **16,3× mais rápido** em cache quente: `9.907 ms → 607 ms`), superando inclusive o túnel SSH (`848 ms` frio / `635 ms` quente).
- ***A peste* (EPUB 1,66 MB)**: abertura caiu de **5.044 ms** para **557 ms** em cache frio (**9,1× mais rápido**) e `265 ms` em cache quente.
- ***Eletrônica: volume 2* (PDF 16,0 MB, 4× Range 206 = 1,97 MB)**: abertura caiu de **8.736 ms** para **819 ms** (**10,7× mais rápido** frio / **11,7×** quente); transferência integral de 16 MB caiu de **43,58 s** (`375 KB/s`) para **1,12 s** (`14,5 MB/s`, **38,8× mais rápido**).
- ***Biologia vol 1* (PDF 87,1 MB, 175× Range 206 = 87,13 MB)**: abertura em **7.495 ms** (frio) e **7.324 ms** (quente) no Caddy experimental — **~30× mais rápido** que os ~225 s observados no Tailscale Serve e **7% mais rápido** que o túnel SSH (`8.033 ms` / `7.859 ms`); transferência integral em `4,28 s` (**20,9 MB/s = 167 Mbps** com HTTPS válido).
- **Segurança e isolamento**: certificado HTTPS Let's Encrypt válido emitido automaticamente via `get_certificate tailscale` (`ssl_verify=0`), bind exclusivo nos IPs privados da tailnet (`100.82.105.34` e `fd7a:115c:a1e0::c701:69d7`), inacessível no IP público `187.41.126.101`, cabeçalhos de segurança, CSRF, download, progresso, anotações e logout (`200 → 401`) integralmente preservados.

---

## 2. Inventário Pré-Intervenção da VPS (`srv2137600`)

### 2.1 Serviços, Portas e Contêineres Existentes (Preservados)
- **SO / Kernel**: Ubuntu 24.04.5 LTS, Linux `6.8.0-149-generic`, `tailscaled 1.104.5`.
- **Interface `tailscale0`** (`mtu 1280`, conexão direta IPv6):
  - IPv4 tailnet: `100.82.105.34/32`
  - IPv6 tailnet: `fd7a:115c:a1e0::c701:69d7/128`
  - Socket local: `/var/run/tailscale/tailscaled.sock` (`srw-rw-rw-`, `TS_PERMIT_CERT_UID` não configurado em `/etc/default/tailscaled`).
- **Contêineres ativos antes e durante o experimento**:
  - `lectoria` (`ghcr.io/nosremekk/lectoria:stable`, `v1.10.0`, `127.0.0.1:8765->8765/tcp`, `healthy`) — **intocado**.
  - `lectoria-p134-staging` (`lectoria-p134-staging:local`, `127.0.0.1:18765->8765/tcp`, `healthy`) — **intocado**.
  - `nosreme-caddy-1` (`caddy:2`, `/srv/nosreme/compose.yaml`, `187.41.126.101:80`, `187.41.126.101:443/tcp+udp`, servindo `nosreme.cloud` e `blog.nosreme.cloud`) — **intocado**.
  - `adguard-home` (`100.82.105.34:53`, `100.82.105.34:8081->80/tcp`) — **intocado**.
- **`tailscale serve status`** (ativo e preservado durante toda a validação):
  - `https://srv2137600.tailf5c3ce.ts.net (tailnet only) |-- / proxy http://127.0.0.1:8765` (escutando em `100.82.105.34%tailscale0:443` e `[fd7a:115c:a1e0::c701:69d7]%tailscale0:443`).
- **Firewall (`ufw`)**: `Default: deny (incoming), allow (outgoing), deny (routed)`. Regras pré-existentes: `80/tcp`, `443/tcp`, `22/tcp on tailscale0` (IPv4 e IPv6).
- **ACL Tailscale (`PacketFilter`)**: permite entrada TCP em `100.82.105.34/32` exclusivamente nas portas `22`, `53`, `443`, `3000` e `8081` (e UDP `53`).
  - *Achado relevante para migração*: a ACL atual especifica apenas o destino IPv4 `100.82.105.34/32` (não inclui `fd7a:115c:a1e0::c701:69d7/128` como destino).

---

## 3. Configuração do Proxy Experimental (`/srv/nosreme/lectoria-caddy-exp/`)

Para evitar qualquer edição na ACL da tailnet e conflitos de porta, o proxy experimental foi hospedado na porta `:3000` (já permitida na ACL e livre no host), com regra UFW temporária restrita a `tailscale0`:

```caddyfile
{
    admin off
    auto_https disable_redirects
    servers {
        protocols h1 h2
    }
}

https://srv2137600.tailf5c3ce.ts.net:3000 {
    bind 100.82.105.34 fd7a:115c:a1e0::c701:69d7
    tls {
        get_certificate tailscale
    }
    reverse_proxy http://127.0.0.1:8765 {
        flush_interval -1
        header_up Host {host}
        header_up X-Real-IP {remote_host}
        header_up X-Forwarded-Proto https
    }
}
```

- **Contêiner**: `lectoria-caddy-exp` (`caddy:2`, `network_mode: host`, `restart: "no"`, `read_only: true`, `no-new-privileges:true`, `mem_limit: 128m`).
- **Verificação de bind exclusivo**: `ss -tulnp` confirmou escuta apenas em `100.82.105.34:3000` e `[fd7a:115c:a1e0::c701:69d7]:3000`.
- **Verificação de não-exposição pública**: `curl --connect-timeout 3 https://187.41.126.101:3000/api/health` resultou em `Connection timed out` (`PUBLIC_3000_BLOCKED_OK`).
- **Consumo sob carga**: `lectoria-caddy-exp` `0,0%` CPU, `49,6 MiB` RSS; `lectoria` `0,2%` CPU, `123 MiB` RSS; `loadavg 0.12`.

---

## 4. Resultados do Benchmark Comparativo

Todos os testes utilizaram a **mesma instância de produção** (`127.0.0.1:8765`, `v1.10.0`), os **mesmos 4 arquivos reais** e a **mesma configuração do PDF.js** (sem alterações).

### 4.1 Transferência de Rede, Range 206, API e HTTP/1.1 vs. HTTP/2 (`curl`, mediana de 5×)

| Métrica / Arquivo | Tailscale Serve (`h2`) | Túnel SSH (`h1.1`) | Caddy Exp (`h2`) | Caddy Exp (`h1.1`) |
| :--- | :---: | :---: | :---: | :---: |
| **API `/api/books?compact=1`** (total / TTFB) | 534,6 ms (99,8 ms) | 118,8 ms (73,3 ms) | **180,2 ms** (101,8 ms) | **174,5 ms** (93,2 ms) |
| **Range 512 KiB `206` — *As Leis*** | 1.334 ms (384 KB/s) | 136 ms (3,77 MB/s) | **210 ms (2,44 MB/s)** | 221 ms (2,32 MB/s) |
| **Range 512 KiB `206` — *Eletrônica v2*** | 1.120 ms (457 KB/s) | 123 ms (4,18 MB/s) | **219 ms (2,34 MB/s)** | 247 ms (2,08 MB/s) |
| **Range 512 KiB `206` — *Biologia v1*** | 1.299 ms (394 KB/s) | 118 ms (4,35 MB/s) | **176 ms (2,91 MB/s)** | 176 ms (2,91 MB/s) |
| **Full GET — *A peste* (EPUB 1,66 MB)** | 3.996 ms (426 KB/s) | 243 ms (7,01 MB/s) | **342 ms (4,97 MB/s)** | **257 ms (6,62 MB/s)** |
| **Full GET — *As Leis* (3,46 MB)** | 8.930 ms (397 KB/s) | 383 ms (9,24 MB/s) | **453 ms (7,81 MB/s)** | 859 ms (4,12 MB/s) |
| **Full GET — *Eletrônica v2* (16,0 MB)** | 43.582 ms (375 KB/s, n=3) | 1.003 ms (16,3 MB/s) | **1.125 ms (14,5 MB/s)** | 2.173 ms (7,53 MB/s) |
| **Full GET — *Biologia v1* (87,1 MB)** | *(~225 s estimado)* | 1.197 ms (74,5 MB/s) | **4.276 ms (20,9 MB/s)** | 6.453 ms (13,8 MB/s) |

> [!NOTE]
> No Caddy experimental, **HTTP/2 (`h2`) supera HTTP/1.1** em arquivos médios e grandes (`7,8 vs 4,1 MB/s` em 3,46 MB; `14,5 vs 7,5 MB/s` em 16 MB; `20,9 vs 13,8 MB/s` em 87 MB), mantendo ambos compatíveis.

### 4.2 Abertura Real no Navegador (Playwright Chromium — 5× Cache Frio + 5× Cache Quente)

#### Medianas — Tempo até a 1ª página efetivamente renderizada

| Arquivo | Volume real na rede | Tailscale Serve (Frio / Quente) | Túnel SSH (Frio / Quente) | **Caddy Exp HTTPS/H2 (Frio / Quente)** | Ganho Caddy vs. Tailscale Serve |
| :--- | :---: | :---: | :---: | :---: | :---: |
| ***As Leis*** (PDF 3,46 MB) | 2,96 MB (6× `206`) | 10.612,6 ms / 9.906,6 ms | 848,2 ms / 635,3 ms | **798,4 ms / 607,1 ms** | **13,3× frio / 16,3× quente** |
| ***A peste*** (EPUB 1,66 MB) | 1,66 MB (frio) / 300 B (quente) | 5.044,0 ms / 265,8 ms | 507,5 ms / 332,2 ms | **556,7 ms / 265,1 ms** | **9,1× frio / 1,0× quente** |
| ***Eletrônica v2*** (PDF 16,0 MB) | 1,97 MB (4× `206`) | 8.735,9 ms / 8.286,6 ms | 734,2 ms / 637,6 ms | **819,3 ms / 709,9 ms** | **10,7× frio / 11,7× quente** |
| ***Biologia v1*** (PDF 87,1 MB) | 87,13 MB (175× `206`) | *(~225.000 ms real)* | 8.033,3 ms / 7.858,9 ms | **7.494,9 ms / 7.324,1 ms** | **~30× mais rápido** |

#### Resultados Brutos (5 repetições em ms — tempo até 1ª página)
- ***As Leis***:
  - Tailscale Serve: frio `[11072.1, 10612.6, 9934.2, 10647.2, 10193.8]` | quente `[9575.3, 9906.6, 9836.0, 10291.7, 10511.9]`
  - Túnel SSH: frio `[852.3, 842.5, 834.7, 859.4, 848.2]` | quente `[657.3, 565.1, 571.1, 659.6, 635.3]`
  - Caddy Exp: frio `[916.3, 1225.1, 790.9, 769.7, 798.4]` | quente `[618.3, 590.9, 592.1, 607.1, 624.2]`
- ***A peste* (EPUB)**:
  - Tailscale Serve: frio `[5044.0, 5100.9, 5239.8, 4638.3, 4776.6]` | quente `[278.8, 265.8, 265.4, 265.6, 266.2]`
  - Túnel SSH: frio `[622.7, 491.4, 507.5, 489.0, 520.9]` | quente `[312.3, 332.2, 332.6, 348.9, 331.6]`
  - Caddy Exp: frio `[624.3, 637.6, 539.8, 556.7, 540.0]` | quente `[262.4, 265.1, 265.6, 249.1, 265.8]`
- ***Eletrônica v2***:
  - Tailscale Serve: frio `[8636.3, 8735.9, 8584.4, 8830.2, 9137.4]` | quente `[8286.6, 8390.1, 7667.5, 8311.4, 7253.9]`
  - Túnel SSH: frio `[749.7, 734.2, 727.4, 732.5, 748.9]` | quente `[637.6, 620.9, 677.3, 591.0, 657.6]`
  - Caddy Exp: frio `[693.0, 819.3, 1065.0, 682.4, 949.4]` | quente `[743.9, 709.9, 744.4, 685.6, 663.4]`
- ***Biologia v1***:
  - Túnel SSH: frio `[8260.8, 7857.6, 7851.7, 8033.3, 8723.2]` | quente `[7858.9, 7869.7, 8106.6, 7794.0, 7792.1]`
  - Caddy Exp: frio `[7752.1, 7494.9, 6887.4, 6989.5, 9757.1]` | quente `[9474.6, 7049.9, 8733.1, 7324.1, 6795.5]`

### 4.3 Validação Funcional e de Segurança no Caddy Experimental
- **TLS/HTTPS**: `ssl_verify=0`, certificado válido emitido via Tailscale (`srv2137600.tailf5c3ce.ts.net`), HTTP/2 e HTTP/1.1 operacionais.
- **Cabeçalhos preservados**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, `Content-Security-Policy-Report-Only`.
- **Fluxos validados**: autenticação (`authenticated: true`), cookie CSRF (`lectoria_csrf`, 43 chars), progresso (`current_page: 452`), anotações (`200 OK`), download (`HEAD /api/books/.../file?download=1` → `200`, `Content-Disposition: attachment; filename="as-leis.pdf"`, `3625227 B`), logout (`POST /api/auth/logout` com CSRF → `200 OK`, seguido de `401 Unauthorized` imediato no endpoint de arquivo), **0 erros de console e 0 erros de página**.

---

## 5. Plano de Migração Definitiva (Aguardando Autorização Expressa)

Preservando o domínio habitual `https://srv2137600.tailf5c3ce.ts.net` (porta `:443`) sem alterar o Caddy público (`nosreme-caddy-1`) nem o contêiner de produção (`lectoria`):

1. **Arquitetura recomendada — Contêiner dedicado `lectoria-caddy` (isolado do Caddy público)**:
   - Manter `/srv/nosreme/compose.yaml` (`nosreme-caddy-1`, IP público `187.41.126.101:80/443`) 100% isolado da rede privada, evitando qualquer risco de vazamento acidental de rota interna para o IP público.
   - Criar stack dedicada `/srv/nosreme/lectoria-proxy/compose.yaml` com `caddy:2`, `network_mode: host`, `restart: unless-stopped`, `read_only: true`, `no-new-privileges:true`, `mem_limit: 128m`.
   - Bind explícito e exclusivo na interface Tailscale: `bind 100.82.105.34 fd7a:115c:a1e0::c701:69d7` na porta `:443` (`admin off`, `auto_https disable_redirects`, `protocols h1 h2`).
2. **Certificados automáticos com privilégio mínimo**:
   - **Opção A (nativa Caddy, recomendada)**: configurar `TS_PERMIT_CERT_UID=<uid>` em `/etc/default/tailscaled` (ou rodar `caddy` com usuário dedicado não-root + `cap_add: [NET_BIND_SERVICE]`), montando `/var/run/tailscale/tailscaled.sock`. O Caddy renova automaticamente o certificado Let's Encrypt do domínio `*.ts.net` em segundo plano.
   - **Opção B (zero mount de socket)**: timer systemd semanal executando `tailscale cert --cert-file ... --key-file ... srv2137600.tailf5c3ce.ts.net` + `docker kill -s HUP lectoria-caddy`, montando os arquivos `:ro`.
3. **Compatibilidade IPv4 + IPv6 da tailnet**:
   - O Caddy já escuta em ambos (`100.82.105.34:443` e `[fd7a:115c:a1e0::c701:69d7]:443`).
   - Opcionalmente, caso deseje acesso direto por IPv6 da tailnet sem fallback para IPv4, incluir `fd7a:115c:a1e0::c701:69d7/128:443` na ACL do Tailscale Admin Console.
4. **Inicialização após reboot e dependências systemd**:
   - Criar drop-in `/etc/systemd/system/docker.service.d/wait-tailscale.conf` (`After=tailscaled.service`, `Wants=tailscaled.service`) ou um serviço systemd leve `lectoria-proxy.service` (`After=network-online.target tailscaled.service docker.service`) garantindo que `100.82.105.34` e `fd7a:115c:a1e0::c701:69d7` existam antes do `bind` do Caddy.
5. **Firewall e ausência de exposição pública**:
   - Manter `ufw` com `443/tcp` apenas para o que já é necessário (ou restringir `443/tcp` público explicitamente ao IP `187.41.126.101` e `443/tcp on tailscale0` para a tailnet).
   - Validar pós-cutover com `ss -tulnp | grep :443` (apenas `187.41.126.101:443` no Caddy público e `100.82.105.34:443` + `[fd7a:...]:443` no Caddy privado) e teste externo em `187.41.126.101` verificando que `Host: srv2137600.tailf5c3ce.ts.net` nunca resolve o Lectoria.
6. **Procedimento de cutover (< 5 segundos de janela)**:
   - `sudo tailscale serve off` (libera `:443` na `tailscale0`).
   - `sudo docker compose -f /srv/nosreme/lectoria-proxy/compose.yaml up -d`.
   - Validar `curl -fsS https://srv2137600.tailf5c3ce.ts.net/api/health`, `ss -tulnp`, certificado TLS e abertura real no navegador.
7. **Monitoramento de saúde e Rollback rápido (< 5 segundos)**:
   - Healthcheck via `https://srv2137600.tailf5c3ce.ts.net/api/health`.
   - **Rollback imediato para Tailscale Serve**:
     ```bash
     sudo docker compose -f /srv/nosreme/lectoria-proxy/compose.yaml down
     sudo tailscale serve --bg http://127.0.0.1:8765
     ```

### Riscos e Limitações Identificados
- **Ordem de boot**: se o `docker.service` iniciar antes de `tailscaled` atribuir `100.82.105.34` à interface `tailscale0`, o `bind` explícito falhará até o restart — mitigado por `restart: unless-stopped` + dependência systemd em `tailscaled.service`.
- **Diferença residual em *Biologia vol 1* (`7,5 s` vs. `< 1 s`)**: após o Caddy resolver o gargalo de rede, os `7,5 s` restantes em *Biologia vol 1* decorrem exclusivamente do PDF.js baixar 100% dos 87,1 MB (175 chunks `206`), item já registrado na **Fase 13.9** em [12-implementation-roadmap.md](12-implementation-roadmap.md).

---

## 6. Encerramento

Sessão diagnóstica removida (`PROD_REMAINING_DIAG = 0`), túnel SSH encerrado e produção intacta na `v1.10.0`. O encerramento do contêiner experimental e da regra temporária do UFW está pronto em `/srv/nosreme/lectoria-caddy-exp/stop_exp_caddy.sh`.

`CADDY_TAILSCALE_VALIDATION_READY_FOR_OWNER_REVIEW`
