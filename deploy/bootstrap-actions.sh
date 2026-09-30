#!/usr/bin/env bash
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root'; exit 1; }
cd "$(dirname "$0")/.."
source /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]] || { echo 'Expected Ubuntu 24.04'; exit 1; }
domain=cat.yhsun.cn
public_ip=39.106.231.33
[[ -n ${DEPLOY_PUBLIC_KEY:-} && $DEPLOY_PUBLIC_KEY == ssh-ed25519\ * ]] || { echo 'Missing dedicated Ed25519 DEPLOY_PUBLIC_KEY'; exit 1; }
nginx_mode=system
if command -v nginx >/dev/null; then
  nginx_binary=$(readlink -f "$(command -v nginx)")
  case "$nginx_binary" in
    /usr/sbin/nginx) ;;
    /www/server/nginx/sbin/nginx) nginx_mode=bt ;;
    *) echo "Unsupported Nginx path: $nginx_binary; no changes made"; exit 1 ;;
  esac
  export nginx_mode
  python3 - <<'CHECK_NGINX'
import os,re,subprocess
text=subprocess.check_output(['nginx','-T'],stderr=subprocess.STDOUT,text=True)
bt=os.environ['nginx_mode']=='bt'
allowed='/www/server/panel/vhost/nginx/cat.yhsun.cn.conf' if bt else '/etc/nginx/sites-enabled/catbutler.conf'
if bt and not re.search(r'\binclude\s+["\']?/www/server/panel/vhost/nginx/\*\.conf["\']?\s*;',text):
    raise SystemExit('BT Nginx does not include the expected vhost directory; no changes made')
current=''
for line in text.splitlines():
    if line.startswith('# configuration file '):current=line.split('# configuration file ',1)[1].rstrip(':')
    clean=line.split('#',1)[0]
    if re.search(r'\bserver_name\s+[^;]*\bcat\.yhsun\.cn\b',clean):
        if current!=allowed or (bt and '# Managed by Cat Butler' not in open(allowed).read()):
            raise SystemExit('Existing cat.yhsun.cn server block in '+current+' must be integrated before bootstrap; no changes made')
CHECK_NGINX
fi
if ss -ltn | awk '{print $4}' | grep -Eq ':8000$' && ! systemctl is-active --quiet catbutler-backend; then
  echo 'Port 8000 is already in use; no changes made'; exit 1
fi
apt-get update
packages=(python3-venv certbot coturn ffmpeg sqlite3)
if [[ $nginx_mode == system ]]; then packages+=(nginx python3-certbot-nginx); fi
DEBIAN_FRONTEND=noninteractive apt-get install -y "${packages[@]}"
id catbutler >/dev/null 2>&1 || useradd --system --home /var/lib/catbutler --shell /usr/sbin/nologin catbutler
id catdeploy >/dev/null 2>&1 || useradd --create-home --shell /bin/bash catdeploy
install -d -m 755 /opt/catbutler/releases /usr/local/lib/catbutler
install -d -m 700 /etc/catbutler
install -d -o catbutler -g catbutler /var/lib/catbutler /var/lib/catbutler/models /var/lib/catbutler-robot
install -d -o catdeploy -g catdeploy -m 700 /var/lib/catbutler-deploy /home/catdeploy/.ssh
export DEPLOY_PUBLIC_KEY
python3 - <<'PY'
from pathlib import Path
import os
p=Path('/home/catdeploy/.ssh/authorized_keys'); key=os.environ['DEPLOY_PUBLIC_KEY'].strip()
old=p.read_text() if p.exists() else ''
if key not in old.splitlines() and not any(key in line for line in old.splitlines()):
    p.write_text(old+('' if not old or old.endswith('\n') else '\n')+'restrict '+key+'\n')
p.chmod(0o600)
PY
chown -R catdeploy:catdeploy /home/catdeploy/.ssh
install -m 755 deploy/catbutler-release /usr/local/sbin/catbutler-release
install -m 644 deploy/verify-release.py /usr/local/lib/catbutler/verify-release.py
echo 'catdeploy ALL=(root) NOPASSWD: /usr/local/sbin/catbutler-release' > /etc/sudoers.d/catbutler-deploy
chmod 440 /etc/sudoers.d/catbutler-deploy
visudo -cf /etc/sudoers.d/catbutler-deploy
python3 - <<'PY'
from pathlib import Path
import secrets
p=Path('/etc/catbutler/backend.env')
if not p.exists():
    text=Path('deploy/backend.env.example').read_text()
    text=text.replace('replace-with-at-least-32-random-characters',secrets.token_urlsafe(48)).replace('replace-with-a-random-shared-secret',secrets.token_urlsafe(48))
    p.write_text(text);p.chmod(0o600)
PY
install -m 644 deploy/catbutler-backend-actions.service /etc/systemd/system/catbutler-backend.service
install -m 644 deploy/catbutler-robot-actions.service /etc/systemd/system/catbutler-robot.service
systemctl daemon-reload
systemctl enable catbutler-backend
if [[ $nginx_mode == system ]]; then
install -m 644 deploy/nginx-api.conf /etc/nginx/snippets/catbutler-api.conf
if [[ ! -f /etc/nginx/sites-available/catbutler.conf ]]; then
  cat > /etc/nginx/sites-available/catbutler.conf <<'NGINX'
server {
    listen 80;
    server_name cat.yhsun.cn;
    include /etc/nginx/snippets/catbutler-api.conf;
    location / { default_type text/plain; return 200 "Cat Butler API\n"; }
}
NGINX
fi
ln -sf /etc/nginx/sites-available/catbutler.conf /etc/nginx/sites-enabled/catbutler.conf
nginx -t
systemctl enable --now nginx
systemctl reload nginx
fi
if command -v ufw >/dev/null && ufw status | grep -q '^Status: active'; then
  ufw allow 80/tcp
  ufw allow 443/tcp
  ufw allow 3478/tcp
  ufw allow 3478/udp
  ufw allow 49160:49200/udp
fi
if [[ $nginx_mode == bt ]]; then
  bash deploy/setup-nginx-bt.sh
else
  certbot --nginx --non-interactive --agree-tos --register-unsafely-without-email --redirect -d "$domain"
fi
systemctl enable --now certbot.timer
python3 - <<'PY'
from pathlib import Path
import hashlib,re,shutil,time,subprocess
env=dict(line.split('=',1) for line in Path('/etc/catbutler/backend.env').read_text().splitlines() if line and not line.startswith('#') and '=' in line)
p=Path('/etc/turnserver.conf')
old=p.read_text() if p.exists() else ''
active=[l.strip() for l in old.splitlines() if l.strip() and not l.lstrip().startswith('#')]
# Ubuntu's shipped coturn config contains active directives. Compare the
# installed conffile against dpkg's recorded package hash before calling it custom.
package_default=False
if p.exists():
    recorded=subprocess.check_output(['dpkg-query','-W','-f=${Conffiles}','coturn'],text=True)
    for line in recorded.splitlines():
        parts=line.split()
        if len(parts)>=2 and parts[0]==str(p) and re.fullmatch(r'[0-9a-f]{32}',parts[1]):
            package_default=hashlib.md5(p.read_bytes()).hexdigest()==parts[1]
            break
if active and '# Managed by Cat Butler Actions bootstrap' not in old and not package_default:
    raise SystemExit('TURN config differs from the packaged default: /etc/turnserver.conf; retained for manual integration')
if package_default:print('Unmodified packaged coturn config detected; backing up and configuring Cat Butler TURN')
if p.exists():shutil.copy2(p,p.with_name('turnserver.conf.backup-'+str(int(time.time()))))
text='# Managed by Cat Butler Actions bootstrap\n'+Path('deploy/turnserver.conf.example').read_text().replace('REPLACE_WITH_TURN_SECRET_FROM_BACKEND_ENV',env['TURN_SECRET'])
# Alibaba ECS may use private-interface/public-EIP mapping.
local=subprocess.check_output(['ip','-4','route','get','1.1.1.1'],text=True).split()
if 'src' in local:
    address=local[local.index('src')+1]
    if address!='39.106.231.33':text+='\nexternal-ip=39.106.231.33/'+address+'\n'
p.write_text(text);p.chmod(0o640);shutil.chown(p,user='root',group='turnserver')
PY
systemctl enable --now coturn
systemctl restart coturn
certbot renew --cert-name "$domain" --dry-run
echo 'Bootstrap complete; server password is not used by ongoing deployments'
echo 'Pinned host keys for SSH_KNOWN_HOSTS (public data):'
for keyfile in /etc/ssh/ssh_host_*_key.pub; do
  [[ -f $keyfile ]] && awk -v host="$public_ip" '{print host " " $1 " " $2}' "$keyfile"
done
