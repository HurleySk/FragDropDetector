import os
import time
import zipfile

import pytest

from services.log_manager import MB, LogManager

DAY = 86400


@pytest.fixture
def logs(tmp_path):
    def add(name, age_days=0, size=10):
        path = tmp_path / 'logs' / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'x' * size)
        os.utime(path, (time.time() - age_days * DAY,) * 2)
        return path
    return add


@pytest.fixture
def settings(config):
    return config['logging']['auto_cleanup']


def names(tmp_path):
    return sorted(path.name for path in (tmp_path / 'logs').iterdir())


def test_old_rotated_logs_are_compressed(logs, settings, tmp_path):
    logs('fragdrop.log', 60)
    logs('fragdrop.log.1', 60)
    logs('fragdrop.log.2', 1)
    logs('fragdrop.log.3.gz', 60)
    stats = LogManager(tmp_path / 'logs').cleanup(settings)
    assert (stats['compressed_files'], stats['deleted_files']) == (1, 1)
    assert names(tmp_path) == ['fragdrop.log', 'fragdrop.log.1.gz', 'fragdrop.log.2']


def test_size_limit_deletes_the_oldest_but_never_a_log_in_use(logs, settings, tmp_path):
    settings['max_total_size_mb'] = 3
    logs('systemd.log', 5, 2 * MB)
    logs('fragdrop.log.1', 1, MB)
    logs('fragdrop.log.2', 2, MB)
    LogManager(tmp_path / 'logs').cleanup(settings)
    assert names(tmp_path) == ['fragdrop.log.1', 'systemd.log']


def test_usage_and_archive(logs, tmp_path):
    manager = LogManager(tmp_path / 'logs')
    assert manager.disk_usage() == {'total_mb': 0, 'file_count': 0, 'oldest_file': None}
    logs('new.log')
    logs('old.log', 3)
    usage = manager.disk_usage()
    assert usage['file_count'] == 2 and usage['oldest_file']['name'] == 'old.log'

    manager.write_archive(tmp_path / 'logs.zip')
    assert set(zipfile.ZipFile(tmp_path / 'logs.zip').namelist()) == {'logs/new.log', 'logs/old.log'}
