# Migração Definitiva — Caddy Privado sobre Tailscale (Produção)

> [!NOTE]
> Este documento registra a **infraestrutura particular de acesso privado do proprietário** na VPS `srv2137600`. Nem o Tailscale nem o Caddy são dependências obrigatórias do projeto open source **Lectoria** (ver [docs/DEPLOYMENT.md](../DEPLOYMENT.md)).

---

## 1. Resumo Executivo

A substituição definitiva do `tailscale serve` pelo proxy reverso **Caddy privado dedicado (`lectoria-proxy`)** foi executada com sucesso em `/srv/nosreme/lectoria-proxy/`, preservando integralmente o domínio habitual `https://srv2137600.tailf5c3ce.ts.net`, o contêiner de produção `lectoria` (`v1.10.0`, banco de dados e livros originais intocados), o staging e todos os demais serviços da VPS (`nosreme.cloud`, `blog.nosreme.cloud`, `adguard-home`, SSH).

- **Indisponibilidade efetiva no cutover**: **1.219 ms (1,22 s)**.
- **Recuperação em reinicialização isolada (`systemctl restart lectoria-proxy.service`)**: **886 ms (0,89 s)**, sem afetar nenhum outro contêiner.
- **Ganho de desempenho medido no endereço definitivo (`:443`, sem túnel SSH)**:
  - ***As Leis* (PDF 3,46 MB)**: `10.613 ms → 782 ms` (frio, **13,6× mais rápido**) e `9.907 ms → 545 ms` (quente, **18,2× mais rápido**).
  - ***A peste* (EPUB 1,66 MB)**: `5.044 ms → 557 ms` (frio, **9,1× mais rápido**) e `266 ms` (quente).
  - ***Eletrônica Vol. 2* (PDF 16,0 MB)**: `8.736 ms → 768 ms` (frio, **11,4×**) e `8.287 ms → 489 ms` (quente, **16,9×**).
  - ***Biologia Vol. 1* (PDF 87,1 MB)**: `~225.000 ms → 10.122 ms` (frio) e `7.875 ms` (quente, **~28× mais rápido**).
- **Limpeza concluída**: `lectoria-caddy-exp` removido, regra temporária do UFW na porta `3000` removida, porta `3000` confirmada fechada remotamente (`Connection refused`), sessão diagnóstica removida (`PROD_REMAINING_DIAG = 0`).

---

## 2. Arquitetura Definitiva e Imagem Fixada

- **Diretório**: `/srv/nosreme/lectoria-proxy/` (100% separado do Caddy público em `/srv/nosreme/compose.yaml`).
- **Imagem fixada por digest imutável**:
  - `caddy@sha256:ce773ec7a742ce15ee6bf2bb5f65882b9e2a4487b10733e6f1484f86e6b5d8bc`
  - Versão validada: `Caddy v2.11.9 (h1:bhZtcRKQOq0fuLvEgCdPYvUxXyGn9kzjG4lh2332DTE=)`
- **Bind explícito exclusivo na interface Tailscale (`tailscale0`)**:
  - IPv4: `100.82.105.34:443`
  - IPv6: `[fd7a:115c:a1e0::c701:69d7]:443`
  - Zero wildcard (`0.0.0.0` ou `[::]`), zero bind no IP público `187.41.126.101`.
- **Protocolos**: `h1` (HTTP/1.1) e `h2` (HTTP/2). HTTP/3 desabilitado conforme diretriz.
- **Upstream**: `http://127.0.0.1:8765` (mesmo contêiner `lectoria` v1.10.0, inalterado).

### 2.1 `Caddyfile` Implantado (`/srv/nosreme/lectoria-proxy/Caddyfile`)

```caddyfile
{
	admin unix//tmp/caddy-admin.sock
	auto_https off
	servers {
		protocols h1 h2
	}
}

https://srv2137600.tailf5c3ce.ts.net:443 {
	bind 100.82.105.34 fd7a:115c:a1e0::c701:69d7
	tls /etc/caddy/certs/srv2137600.tailf5c3ce.ts.net.crt /etc/caddy/certs/srv2137600.tailf5c3ce.ts.net.key
	reverse_proxy http://127.0.0.1:8765 {
		flush_interval -1
		header_up Host {host}
		header_up X-Real-IP {remote_host}
		header_up X-Forwarded-Proto https
	}
}
```

### 2.2 `compose.yaml` Implantado (`/srv/nosreme/lectoria-proxy/compose.yaml`)

```yaml
services:
  lectoria-proxy:
    image: caddy@sha256:ce773ec7a742ce15ee6bf2bb5f65882b9e2a4487b10733e6f1484f86e6b5d8bc
    container_name: lectoria-proxy
    user: "1000:1000"
    network_mode: host
    restart: "no"
    read_only: true
    cap_drop:
      - ALL
    cap_add:
      - NET_BIND_SERVICE
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:rw,noexec,nosuid,size=32m
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - ./certs:/etc/caddy/certs:ro
      - ./data:/data
      - ./config:/config
    mem_limit: 128m
```

---

## 3. Modelo de Permissões e Renovação de Certificados

### 3.1 Avaliação da Integração Nativa vs. Renovação Externa
- **Integração nativa (`get_certificate tailscale`)**: exige execução como `root` ou configuração de `TS_PERMIT_CERT_UID=1000` em `/etc/default/tailscaled` seguida de reinicialização do `tailscaled` (interrompendo brevemente o SSH sobre Tailscale) e montagem do socket `/var/run/tailscale/tailscaled.sock` dentro do contêiner.
- **Modelo adotado (menor privilégio e menor superfície de ataque)**:
  - **Processo Caddy não-root**: verificado em runtime com `UID 1000 (emerson)`, `read_only: true`, `cap_drop: [ALL]`, `cap_add: [CAP_NET_BIND_SERVICE]`, `no-new-privileges:true`, `mem_limit: 128 MiB`, **sem montagem do socket `tailscaled.sock`**.
  - **Admin API sem porta TCP**: `admin unix//tmp/caddy-admin.sock` (nenhuma porta `2019` exposta; permite `caddy reload` gracioso).
  - **Certificados persistentes**: `/srv/nosreme/lectoria-proxy/certs/` (`0750 root:emerson`), `srv2137600.tailf5c3ce.ts.net.crt` (`0644 root:emerson`), `srv2137600.tailf5c3ce.ts.net.key` (`0640 root:emerson`), montados como `:ro` no contêiner.
  - **Certificado atual**: Let's Encrypt (`CN = YE1`), válido até `Feb 5 17:56:01 2027 GMT`.
  - **Renovação automática e recarregamento comprovado**: timer `lectoria-proxy-cert.timer` (`OnCalendar=weekly`, `OnBootSec=5min`, `RandomizedDelaySec=1h`, `Persistent=true`) executa `/srv/nosreme/lectoria-proxy/renew-cert.sh` (`tailscale cert` + ajuste de permissões + `docker exec lectoria-proxy caddy reload --config /etc/caddy/Caddyfile --address unix//tmp/caddy-admin.sock`). Validado em runtime com `CERT_RENEW_AND_RELOAD_OK`.

---

## 4. Inicialização após Reboot e Recuperação Automática

Unidade dedicada `/etc/systemd/system/lectoria-proxy.service` (sem alterar globalmente o `docker.service`):

- `After=network-online.target tailscaled.service docker.service`, `Wants=network-online.target tailscaled.service`, `Requires=docker.service`.
- `ExecStartPre=/srv/nosreme/lectoria-proxy/wait-tailscale-addrs.sh`: aguarda ativamente até 60 s que ambos os endereços `100.82.105.34` (IPv4) e `fd7a:115c:a1e0::c701:69d7` (IPv6) estejam efetivamente atribuídos à interface `tailscale0` antes de iniciar o Caddy.
- `Restart=on-failure`, `RestartSec=5s`, `StartLimitIntervalSec=120`, `StartLimitBurst=10`.
- **Teste de recuperação isolada**: `systemctl restart lectoria-proxy.service` recuperou o serviço em **886 ms**, mantendo `lectoria`, `lectoria-p134-staging`, `nosreme-caddy-1` e `adguard-home` sem qualquer interrupção.

---

## 5. Resultados Comparativos Pós-Migração (`https://srv2137600.tailf5c3ce.ts.net`)

### 5.1 Abertura Real no Navegador (Playwright Chromium — 5× Frio / 5× Quente)

| Arquivo | Volume real na rede | Tailscale Serve (Antes — Frio / Quente) | **Caddy Definitivo `:443` (Depois — Frio / Quente)** | Ganho Efetivo |
| :--- | :---: | :---: | :---: | :---: |
| ***As Leis*** (PDF 3,46 MB) | 2,96 MB (6× `206`) | 10.612,6 ms / 9.906,6 ms | **782,1 ms / 545,4 ms** | **13,6× frio / 18,2× quente** |
| ***A peste*** (EPUB 1,66 MB) | 1,66 MB frio / 300 B quente | 5.044,0 ms / 265,8 ms | **556,8 ms / 265,8 ms** | **9,1× frio** |
| ***Eletrônica Vol. 2*** (PDF 16,0 MB) | 1,97 MB (4× `206`) | 8.735,9 ms / 8.286,6 ms | **767,7 ms / 488,9 ms** | **11,4× frio / 16,9× quente** |
| ***Biologia Vol. 1*** (PDF 87,1 MB) | 87,13 MB (175× `206`) | *(~225.000 ms real)* | **10.121,7 ms / 7.875,2 ms** | **~22× – 28× mais rápido** |

#### Repetições Brutas no Endereço Definitivo (ms até a 1ª página)
- ***As Leis***: frio `[1085.6, 1487.6, 751.3, 782.1, 758.0]` | quente `[542.1, 565.2, 538.6, 545.4, 629.9]`
- ***A peste* (EPUB)**: frio `[648.1, 524.0, 539.4, 657.6, 556.8]` | quente `[279.1, 265.7, 265.7, 265.8, 267.2]`
- ***Eletrônica Vol. 2***: frio `[786.6, 768.5, 767.7, 703.9, 715.8]` | quente `[464.2, 488.9, 486.6, 572.5, 609.0]`
- ***Biologia Vol. 1***: frio `[6953.8, 10121.7, 12183.3, 7225.1, 12215.0]` | quente `[9779.9, 7712.5, 7875.2, 7492.0, 9611.0]`

### 5.2 Rede, API, Range 206 e Recursos (`curl`, mediana 5×)
- **API `/api/books?compact=1`**: `165,4 ms` (`h2`, TTFB `88,7 ms`) / `172,2 ms` (`h1.1`, TTFB `86,4 ms`) vs. `534,6 ms` no Tailscale Serve.
- **Range 512 KiB (`206`)**: *As Leis* `193,0 ms` (`2,65 MB/s`), *Eletrônica v2* `173,0 ms` (`2,96 MB/s`), *Biologia v1* `198,2 ms` (`2,58 MB/s`).
- **Transferência integral (`h2`)**: *A peste* `392 ms` (`4,34 MB/s`), *As Leis* `589 ms` (`6,01 MB/s`), *Eletrônica v2* `2,46 s` (`6,63 MB/s`), *Biologia v1* `7,91 s` (`11,27 MB/s` ≈ `90 Mbps`).
- **CPU e RAM sob carga**: `lectoria-proxy` (`UID 1000`): `0,2%` CPU, `47,7 MiB` RSS; `lectoria`: `0,2%` CPU, `123,5 MiB` RSS; `loadavg = 0.10`.

### 5.3 Segurança, Isolamento Público e IPv4/IPv6
- **Isolamento do IP público com SNI/Host privado**: `curl --resolve srv2137600.tailf5c3ce.ts.net:443:187.41.126.101 https://srv2137600.tailf5c3ce.ts.net/api/health` → **rejeitado no handshake TLS** (`tlsv1 alert internal error`, HTTP `000`).
- **IPv4 tailnet (`100.82.105.34:443`)**: `HTTP/2 200`, `ssl_verify=0`.
- **IPv6 tailnet (`[fd7a:115c:a1e0::c701:69d7]:443`)**: operacional localmente na VPS (`200 OK` validado no cutover); no acesso remoto a partir do Fedora sofre timeout exclusivamente porque a ACL vigente do Tailscale contempla apenas o destino IPv4 `100.82.105.34/32:443` (mantida inalterada conforme diretriz).
- **Fluxos funcionais validados**: autenticação (`authenticated=true`), cabeçalhos `nosniff` / `SAMEORIGIN` / `via: 1.1 Caddy`, download (`200`, `3.625.227 B`), progresso (`452`), anotações (`OK`), logout com CSRF (`200 → 401` imediato em `/api/books/.../file`), `0` erros de console/página.
- **Serviços preservados**: `nosreme.cloud` (`200`), `blog.nosreme.cloud` (`200`), `lectoria` (`healthy`), `lectoria-p134-staging` (`healthy`), `adguard-home` (`Up 3 weeks`), SSH operacional.

---

## 6. Procedimentos Operacionais e Rollback

- **Status do proxy e do timer**:
  ```bash
  sudo systemctl status lectoria-proxy.service lectoria-proxy-cert.timer
  ```
- **Reinicialização isolada**:
  ```bash
  sudo systemctl restart lectoria-proxy.service
  ```
- **Renovação manual + reload gracioso**:
  ```bash
  sudo bash /srv/nosreme/lectoria-proxy/renew-cert.sh
  ```
- **Backup pré-migração**: `/srv/nosreme/lectoria-proxy/backup_pre_migration/` (`tailscale_serve_status.json`, `ufw_status.txt`, `ss_tulnp.txt`, `docker_ps.txt`, `caddy_image_inspect.json`).
- **Rollback rápido para Tailscale Serve (< 5 s)**:
  ```bash
  sudo bash /srv/nosreme/lectoria-proxy/rollback_to_tailscale_serve.sh
  ```

---

## 7. Limitações e Riscos Remanescentes

1. **ACL IPv6 da tailnet**: caso deseje que dispositivos acessem o proxy diretamente via IPv6 tailnet (`fd7a:115c:a1e0::c701:69d7:443`), basta adicionar esse destino na ACL do painel Tailscale; o Caddy já está escutando nesse endereço.
2. **Transferência integral de *Biologia Vol. 1* (`87,1 MB`)**: os ~7,9–10,1 s atuais decorrem exclusivamente do PDF.js baixar os 175 chunks (100% do arquivo), item já planejado para investigação na **Fase 13.9** ([12-implementation-roadmap.md](12-implementation-roadmap.md)).
3. **Renovação de certificado**: o timer semanal depende de `tailscaled.service` ativo e conectividade com Let's Encrypt via Tailscale; o certificado atual possui folga até fevereiro de 2027.

## 8. Aprovação Formal e Itens de Manutenção Futura

- **Status**: **APROVADA FORMALMENTE PELO PROPRIETÁRIO** após validação funcional real em **Fedora, celular e tablet**.
- **Infraestrutura preservada**: proxy `lectoria-proxy`, firewall, ACLs, certificados e demais serviços mantidos sem novas intervenções.
- **Itens de manutenção futura registrados (sem ação imediata)**:
  - Verificação da renovação efetiva do certificado quando próximo ao vencimento (`Feb 5 2027`).
  - Supervisão contínua do processo `lectoria-proxy` pelo systemd.
  - Validação da inicialização automática após um futuro reboot autorizado da VPS.
  - Atualizações de segurança da imagem fixada `caddy@sha256:ce773ec7...` quando disponíveis.
  - Limitação vigente da ACL IPv6 da tailnet (apenas IPv4 `100.82.105.34/32:443` liberado remotamente).

`CADDY_TAILSCALE_PRODUCTION_MIGRATION_APPROVED`
