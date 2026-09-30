#!/usr/bin/env bash
# Use BT's existing Nginx, without installing or replacing the Ubuntu Nginx service.
set -euo pipefail
nginx=/www/server/nginx/sbin/nginx
vhost=/www/server/panel/vhost/nginx/cat.yhsun.cn.conf
webroot=/var/lib/catbutler-acme
snippet=/www/server/nginx/conf/catbutler-api.conf
[[ $EUID -eq 0 && -x $nginx && -d /www/server/panel/vhost/nginx ]] || { echo 'Expected BT Nginx'; exit 1; }
if [[ -e $vhost ]] && ! grep -q '^# Managed by Cat Butler$' "$vhost"; then
  echo "Existing BT site $vhost retained; integrate it first"; exit 1
fi
install -d -m 755 "$webroot/.well-known/acme-challenge"
install -m 644 deploy/nginx-api.conf "$snippet"
backup=$(mktemp)
had_site=false
if [[ -f $vhost ]]; then cp "$vhost" "$backup"; had_site=true; fi
restore() {
  if [[ $had_site == true ]]; then cp "$backup" "$vhost"; else rm -f "$vhost"; fi
  "$nginx" -t && "$nginx" -s reload
}
trap 'rm -f "$backup"' EXIT
# Start with HTTP only so first issuance never references missing certificate files.
cat > "$vhost" <<'NGINX'
# Managed by Cat Butler
server {
    listen 80;
    server_name cat.yhsun.cn;
    location ^~ /.well-known/acme-challenge/ { root /var/lib/catbutler-acme; default_type text/plain; }
    include /www/server/nginx/conf/catbutler-api.conf;
    location / { default_type text/plain; return 200 "Cat Butler API\n"; }
}
NGINX
if ! "$nginx" -t || ! "$nginx" -s reload; then restore; exit 1; fi
if ! certbot certonly --webroot -w "$webroot" --cert-name cat.yhsun.cn \
  --non-interactive --agree-tos --register-unsafely-without-email -d cat.yhsun.cn; then
  restore; echo 'Certificate issuance failed; previous site configuration restored'; exit 1
fi
cat > "$vhost" <<'NGINX'
# Managed by Cat Butler
server {
    listen 80;
    server_name cat.yhsun.cn;
    location ^~ /.well-known/acme-challenge/ { root /var/lib/catbutler-acme; default_type text/plain; }
    location / { return 301 https://cat.yhsun.cn$request_uri; }
}
server {
    listen 443 ssl;
    server_name cat.yhsun.cn;
    ssl_certificate /etc/letsencrypt/live/cat.yhsun.cn/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/cat.yhsun.cn/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    include /www/server/nginx/conf/catbutler-api.conf;
    location / { default_type text/plain; return 200 "Cat Butler API\n"; }
}
NGINX
if ! "$nginx" -t || ! "$nginx" -s reload; then restore; exit 1; fi
install -d -m 755 /etc/letsencrypt/renewal-hooks/deploy
cat > /etc/letsencrypt/renewal-hooks/deploy/catbutler-bt-nginx <<'HOOK'
#!/bin/sh
set -eu
[ "${RENEWED_LINEAGE:-}" = /etc/letsencrypt/live/cat.yhsun.cn ] || exit 0
/www/server/nginx/sbin/nginx -t
/www/server/nginx/sbin/nginx -s reload
HOOK
chmod 755 /etc/letsencrypt/renewal-hooks/deploy/catbutler-bt-nginx
echo 'BT Nginx HTTPS configured; Certbot renewal uses webroot and the BT reload hook'
