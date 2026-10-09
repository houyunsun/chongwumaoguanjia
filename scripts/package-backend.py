"""Create the exact backend deployment artifact; never include credentials/mobile data."""
import argparse
import hashlib
import json
import re
import tarfile
from pathlib import Path


def package(root: Path, output: Path, revision: str):
    if not re.fullmatch(r'[0-9a-f]{40}', revision):
        raise ValueError('revision must be a full commit SHA')
    model = root / 'models/dinov2-small-int8.onnx'
    if hashlib.sha256(model.read_bytes()).hexdigest() != '3afdc8bc63b50558d6e5770f5b799bb82455c2311183a2de43803f343a29d917':
        raise ValueError('model checksum mismatch')
    wheels = list((root / 'backend/dist').glob('*.whl'))
    if len(wheels) != 1:
        raise ValueError('build exactly one backend wheel first')
    files = [root / 'backend/requirements.txt', *wheels]
    for folder in ['backend/app', 'backend/scripts', 'robot-mock', 'models', 'deploy', 'pi-camera']:
        files.extend(p for p in (root / folder).rglob('*') if p.is_file()
                     and '__pycache__' not in p.parts and not p.name.endswith('.pyc')
                     and not p.name.endswith('.env'))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output, 'w:gz') as archive:
        for p in sorted(set(files)):
            if p.is_symlink():
                raise ValueError('symlink is not allowed in deploy artifact')
            archive.add(p, arcname=str(p.relative_to(root)), recursive=False)
        payload = json.dumps({'revision': revision, 'files': {
            str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(set(files))}}).encode()
        import io
        info = tarfile.TarInfo('MANIFEST.json'); info.size = len(payload); info.mode = 0o644
        archive.addfile(info, io.BytesIO(payload))
    print(f'Backend artifact: {output.name}, {output.stat().st_size} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--revision', required=True)
    parser.add_argument('--output', default='backend-release.tar.gz')
    args = parser.parse_args()
    package(Path(__file__).resolve().parents[1], Path(args.output), args.revision)
