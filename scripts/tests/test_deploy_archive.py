import importlib.util
import io
import tarfile
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('verify_release', Path(__file__).resolve().parents[2] / 'deploy/verify-release.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_reject_path_traversal_before_extracting(tmp_path):
    archive = tmp_path / 'bad.tar.gz'
    with tarfile.open(archive, 'w:gz') as bundle:
        info = tarfile.TarInfo('../outside'); info.size = 1
        bundle.addfile(info, io.BytesIO(b'x'))
    with pytest.raises(ValueError, match='unsafe'):
        module.verify(archive, 'a' * 40)
    assert not (tmp_path.parent / 'outside').exists()


def test_reject_symlink_before_extracting(tmp_path):
    archive = tmp_path / 'bad.tar.gz'
    with tarfile.open(archive, 'w:gz') as bundle:
        info = tarfile.TarInfo('backend/link'); info.type = tarfile.SYMTYPE; info.linkname = '/etc'
        bundle.addfile(info)
    with pytest.raises(ValueError, match='unsafe'):
        module.verify(archive, 'a' * 40)
