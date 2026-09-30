"""Deploy a tested artifact via pinned SSH host key. Secrets are environment-only."""
import io
import json
import os
import re
import shlex
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import paramiko


def private_key(value):
    for key_type in (paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey):
        try:
            return key_type.from_private_key(io.StringIO(value))
        except paramiko.SSHException:
            pass
    raise ValueError('SSH_PRIVATE_KEY has an unsupported key format')


def main():
    revision = os.environ['GITHUB_SHA']
    if not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('invalid revision')
    repository = os.environ.get('GITHUB_REPOSITORY')
    token = os.environ.get('GITHUB_TOKEN')
    if repository and token:
        request = urllib.request.Request(f'https://api.github.com/repos/{repository}/git/ref/heads/main',
                                         headers={'Authorization': 'Bearer ' + token,
                                                  'Accept': 'application/vnd.github+json'})
        with urllib.request.urlopen(request, timeout=20) as response:
            latest = json.load(response)['object']['sha']
        if latest != revision:
            print('A newer main commit exists; stale deployment skipped')
            return
    artifact = Path(sys.argv[1])
    if not artifact.is_file():
        raise ValueError('backend artifact is missing')
    with tempfile.TemporaryDirectory() as directory:
        hosts = Path(directory) / 'known_hosts'
        hosts.write_text(os.environ['SSH_KNOWN_HOSTS']); hosts.chmod(0o600)
        client = paramiko.SSHClient(); client.load_host_keys(str(hosts))
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
        client.connect(hostname=os.environ['SSH_HOST'], port=int(os.getenv('SSH_PORT', '22')),
                       username=os.getenv('SSH_USER', 'catdeploy'),
                       pkey=private_key(os.environ['SSH_PRIVATE_KEY']), timeout=30,
                       look_for_keys=False, allow_agent=False)
        client.get_transport().set_keepalive(20)
        remote = f'/var/lib/catbutler-deploy/{revision}.tar.gz'
        try:
            with client.open_sftp() as sftp:
                sftp.put(str(artifact), remote + '.part'); sftp.chmod(remote + '.part', 0o600)
                sftp.posix_rename(remote + '.part', remote)
                robot_token = os.getenv('ROBOT_DEVICE_TOKEN', '').strip()
                if robot_token:
                    if not re.fullmatch(r'[A-Za-z0-9_-]{20,200}', robot_token):
                        raise ValueError('Invalid ROBOT_DEVICE_TOKEN')
                    token_path = f'/var/lib/catbutler-deploy/{revision}.robot-token'
                    with sftp.open(token_path, 'w') as file: file.write(robot_token)
                    sftp.chmod(token_path, 0o600)
            command = 'sudo -n /usr/local/sbin/catbutler-release ' + shlex.quote(remote) + ' ' + revision
            channel = client.get_transport().open_session(); channel.exec_command(command)
            while not channel.exit_status_ready() or channel.recv_ready() or channel.recv_stderr_ready():
                if channel.recv_ready(): print(channel.recv(32768).decode(), end='', flush=True)
                if channel.recv_stderr_ready(): print(channel.recv_stderr(32768).decode(), end='', flush=True)
                time.sleep(.1)
            if channel.recv_exit_status() != 0:
                raise RuntimeError('Remote deployment failed; inspect preceding output')
        finally:
            client.close()
    with urllib.request.urlopen('https://cat.yhsun.cn/api/healthz', timeout=20) as response:
        body = json.load(response)
    if not body.get('ok') or body.get('release') != revision:
        raise RuntimeError('Public HTTPS release verification failed')
    print('Public HTTPS release verified:', revision)


if __name__ == '__main__':
    main()
