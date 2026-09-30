"""One-time bootstrap from GitHub runner when local SSH is unavailable.

This first connection uses TOFU to the explicitly configured server IP; the
resulting public host keys must be pinned in SSH_KNOWN_HOSTS for normal deploys.
"""
import os
import shlex
import tarfile
import tempfile
from pathlib import Path

import paramiko
import importlib.util

spec = importlib.util.spec_from_file_location('actions_deploy', Path(__file__).with_name('actions-deploy.py'))
deployment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deployment)


def main():
    if os.environ.get('GITHUB_REF') != 'refs/heads/main':
        raise ValueError('Bootstrap must run on main')
    root = Path(__file__).resolve().parents[1]
    key = deployment.private_key(os.environ['SSH_PRIVATE_KEY'])
    public_key = key.get_name() + ' ' + key.get_base64()
    if key.get_name() != 'ssh-ed25519':
        raise ValueError('Use a dedicated Ed25519 deployment key')
    host = os.environ['SSH_HOST']
    if host != '39.106.231.33':
        raise ValueError('Bootstrap target differs from the authorized server')
    client = paramiko.SSHClient()
    known = os.getenv('SSH_KNOWN_HOSTS', '').strip()
    with tempfile.TemporaryDirectory() as folder:
        if known:
            hosts = Path(folder) / 'known_hosts'; hosts.write_text(known)
            client.load_host_keys(str(hosts)); client.set_missing_host_key_policy(paramiko.RejectPolicy())
        else:
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(hostname=host, port=int(os.getenv('SSH_PORT', '22')), username='root',
                       password=os.environ['SSH_ROOT_PASSWORD'], timeout=30,
                       allow_agent=False, look_for_keys=False)
        client.get_transport().set_keepalive(20)
        try:
            archive = Path(folder) / 'bootstrap.tar.gz'
            with tarfile.open(archive, 'w:gz') as bundle:
                for path in sorted((root / 'deploy').iterdir()):
                    if path.is_file() and not path.name.endswith('.env'):
                        bundle.add(path, arcname='deploy/' + path.name)
            with client.open_sftp() as sftp:
                sftp.put(str(archive), '/root/catbutler-bootstrap.tar.gz')
                sftp.chmod('/root/catbutler-bootstrap.tar.gz', 0o600)
            command = ('install -d -m 700 /root/catbutler-bootstrap && '
                       'tar xzf /root/catbutler-bootstrap.tar.gz -C /root/catbutler-bootstrap && '
                       'DEPLOY_PUBLIC_KEY=' + shlex.quote(public_key) +
                       ' bash /root/catbutler-bootstrap/deploy/bootstrap-actions.sh')
            channel = client.get_transport().open_session(); channel.exec_command(command)
            import time
            while not channel.exit_status_ready() or channel.recv_ready() or channel.recv_stderr_ready():
                if channel.recv_ready(): print(channel.recv(32768).decode(), end='', flush=True)
                if channel.recv_stderr_ready(): print(channel.recv_stderr(32768).decode(), end='', flush=True)
                time.sleep(.1)
            if channel.recv_exit_status() != 0:
                raise RuntimeError('Bootstrap stopped; check preflight or certificate output')
        finally:
            client.close()


if __name__ == '__main__':
    main()
