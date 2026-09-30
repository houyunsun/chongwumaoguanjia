"""仅在用户按部署文档主动执行时写入 coturn；已有配置先备份。"""
from pathlib import Path
import shutil
import time

env={}
for line in Path('/opt/catbutler/deploy/backend.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key,value=line.split('=',1);env[key]=value
secret=env.get('TURN_SECRET','')
if len(secret)<32:raise RuntimeError('TURN_SECRET 至少 32 个字符')
target=Path('/etc/turnserver.conf')
if target.exists():shutil.copy2(target,target.with_name('turnserver.conf.backup-'+str(int(time.time()))))
text=Path('/opt/catbutler/deploy/turnserver.conf.example').read_text().replace('REPLACE_WITH_TURN_SECRET_FROM_BACKEND_ENV',secret)
target.write_text(text);target.chmod(0o640)
shutil.chown(target,user='root',group='turnserver')
print('TURN 配置已写入；如有云 NAT，请继续设置 external-ip，再重启 coturn')

