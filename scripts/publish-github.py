"""Publish only after `gh` is authenticated to the intended user's account.

Secret contents go to gh over stdin, never through command arguments or logs.
The server password is read from a private local JSON file, never committed.
"""
import argparse
import base64
import json
import subprocess
from pathlib import Path


def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def secret(repository, name, value):
    run(['gh', 'secret', 'set', name, '--repo', repository], input=value.encode(),
        stdout=subprocess.DEVNULL)
    print('Configured Secret:', name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo-name', default='cat-butler')
    parser.add_argument('--ssh-auth-file', required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    import os
    os.chdir(root)
    run(['gh', 'auth', 'status'], stdout=subprocess.DEVNULL)
    identity = json.loads(subprocess.check_output(['gh', 'api', 'user']))
    owner = identity['login']; repository = owner + '/' + args.repo_name
    auth = json.loads(Path(args.ssh_auth_file).read_text())
    if auth['host'] != '39.106.231.33' or auth['username'] != 'root':
        raise ValueError('SSH configuration differs from authorized target')
    signing = root / 'mobile/signing'
    for filename in ['cat-butler-release.keystore', 'signing.properties']:
        if not (signing / filename).is_file():
            raise ValueError('Restore the original APK signing material first')
    key_path = signing / 'actions-deploy-key'
    if not key_path.exists():
        run(['ssh-keygen', '-t', 'ed25519', '-N', '', '-C', 'catbutler-actions', '-f', str(key_path)],
            stdout=subprocess.DEVNULL)
    if not (root / '.git').exists():
        run(['git', 'init', '-b', 'main'])
    run(['git', 'config', 'user.name', owner])
    run(['git', 'config', 'user.email', f"{identity['id']}+{owner}@users.noreply.github.com"])
    run(['git', 'add', '.'])
    tracked = subprocess.check_output(['git', 'ls-files'], text=True).splitlines()
    if any('/signing/' in path or path.endswith('.env') or path.endswith('.sqlite3') for path in tracked):
        raise ValueError('Credential/data file staged; publication stopped')
    run(['git', 'commit', '-m', 'Build cat robot app, health backend and automated deployment'])
    run(['gh', 'repo', 'create', repository, '--private', '--source=.', '--remote=origin',
         '--description', '宠物猫智能管家：React Native 安卓应用、健康监测与树莓派机器人接口'])
    secret(repository, 'KEYSTORE_BASE64', base64.b64encode((signing / 'cat-butler-release.keystore').read_bytes()).decode())
    secret(repository, 'SIGNING_PROPERTIES_BASE64', base64.b64encode((signing / 'signing.properties').read_bytes()).decode())
    secret(repository, 'SSH_HOST', auth['host'])
    secret(repository, 'SSH_USER', 'catdeploy')
    secret(repository, 'SSH_PRIVATE_KEY', key_path.read_text())
    secret(repository, 'SSH_ROOT_PASSWORD', auth['password'])
    run(['gh', 'variable', 'set', 'SERVER_READY', '--repo', repository, '--body', 'false'])
    run(['gh', 'auth', 'setup-git'])
    run(['git', 'push', '-u', 'origin', 'main'])
    print('Private repository:', 'https://github.com/' + repository)
    print('Next: run bootstrap-server.yml, pin public host keys, delete SSH_ROOT_PASSWORD, set SERVER_READY=true, run build-deploy.yml')


if __name__ == '__main__':
    main()
