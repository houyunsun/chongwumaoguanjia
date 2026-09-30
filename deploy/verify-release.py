"""Validate the archive before root extracts it. No symlinks, devices or traversal."""
import hashlib
import json
import re
import sys
import tarfile
from pathlib import PurePosixPath


def verify(path, revision):
    if not re.fullmatch(r'[0-9a-f]{40}', revision):
        raise ValueError('invalid revision')
    with tarfile.open(path, 'r:gz') as archive:
        members = archive.getmembers()
        if len(members) > 500 or sum(m.size for m in members) > 100 * 1024 * 1024:
            raise ValueError('artifact exceeds limits')
        names = set()
        for m in members:
            p = PurePosixPath(m.name)
            if (not m.isfile() or p.is_absolute() or '..' in p.parts
                    or m.name in names or not p.parts
                    or p.parts[0] not in {'backend', 'robot-mock', 'models', 'deploy', 'MANIFEST.json'}):
                raise ValueError('unsafe archive member')
            names.add(m.name)
        manifest = json.load(archive.extractfile('MANIFEST.json'))
        if manifest['revision'] != revision or set(manifest['files']) != names - {'MANIFEST.json'}:
            raise ValueError('manifest mismatch')
        for name, digest in manifest['files'].items():
            if hashlib.sha256(archive.extractfile(name).read()).hexdigest() != digest:
                raise ValueError('artifact checksum mismatch')
        model = 'models/dinov2-small-int8.onnx'
        if manifest['files'].get(model) != '3afdc8bc63b50558d6e5770f5b799bb82455c2311183a2de43803f343a29d917':
            raise ValueError('model checksum mismatch')
    return True


if __name__ == '__main__':
    verify(sys.argv[1], sys.argv[2])
    print('Deployment artifact verified')
