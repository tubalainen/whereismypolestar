# Running behind nginx and Cloudflare

How to put the app behind your own nginx reverse proxy, with Cloudflare in front of it.
Setting up nginx, TLS certificates or the Cloudflare account itself is not covered here.

```
browser → Cloudflare → nginx (your server) → app container (port 8000)
```

## nginx

The app is plain HTTP: pages, form posts and HTMX requests. It does not use WebSockets
towards the browser (the WebSocket in the code is the app's own outgoing connection to
aisstream.io), so nginx needs no `Upgrade` handling.

```nginx
# In the http { } block: at most 10 requests a second per visitor, short bursts allowed.
limit_req_zone $binary_remote_addr zone=polestar:10m rate=10r/s;

server {
    listen 443 ssl;
    http2 on;
    server_name polestar.example.com;

    # ssl_certificate / ssl_certificate_key: your certificate, e.g. a Cloudflare origin certificate.

    location / {
        limit_req zone=polestar burst=20 nodelay;

        proxy_pass http://127.0.0.1:8000;   # APP_PORT in .env, 8000 by default
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Real-IP $remote_addr;
    }

    # Monitoring checks the app directly; no rate limit.
    location = /healthz {
        proxy_pass http://127.0.0.1:8000;
    }
}
```

If nginx and the app run on the same host, bind the app to localhost only so it cannot
be reached around the proxy, e.g. `APP_PORT=127.0.0.1:8000` in `.env`.

### Real visitor IPs from Cloudflare

Behind Cloudflare, nginx sees Cloudflare's addresses, so the rate limit above would treat
all visitors as one. Let nginx take the visitor's address from Cloudflare's header, and
only from Cloudflare's own ranges
([current list](https://www.cloudflare.com/ips/)):

```nginx
# In the http { } block. Repeat set_real_ip_from for every Cloudflare range.
set_real_ip_from 173.245.48.0/20;
set_real_ip_from 2400:cb00::/32;
# ...
real_ip_header CF-Connecting-IP;
```

## How the app trusts proxy headers

The app runs under uvicorn with `--proxy-headers`, so it reads `X-Forwarded-For` and
`X-Forwarded-Proto` for client addresses in its logs and for the request scheme. Which
senders it trusts comes from the `FORWARDED_ALLOW_IPS` environment variable:

| Value | When |
|---|---|
| `*` (the default) | The app is only reachable through your proxy (bound to localhost or a private Docker network). |
| `127.0.0.1` or the proxy's address, comma-separated | The app's port can be reached by others: only the proxy may then set these headers. |

Set it in `.env`, for example `FORWARDED_ALLOW_IPS=127.0.0.1,172.17.0.1` (the second
address is Docker's default bridge gateway, which is where nginx on the host appears from).

## Health check

`GET /healthz` returns `{"status": "ok"}` with status 200 while the app is up. Point
uptime monitoring at it; Docker's own health check uses the same URL.

## Cloudflare

- **Proxy status:** orange cloud (proxied) on the DNS record, SSL/TLS mode **Full (strict)**
  with a certificate on nginx.
- **Caching:** cache static files, not pages. Everything under `/static/` (CSS, JavaScript,
  icons) is safe to cache; Cloudflare's default rules already cache these by file
  extension. Pages and HTMX responses depend on what the visitor typed and on live ship
  positions, so never use "Cache Everything" on `/`. If you add a cache rule, scope it to
  `/static/*`.
- **Rate limiting:** a Cloudflare rate limiting rule (e.g. 100 requests per minute per IP
  on `/`) stops floods before they reach your server; the nginx limit above is the
  second line.
- **Health check:** exclude `/healthz` from any WAF challenge so monitoring is not blocked.
