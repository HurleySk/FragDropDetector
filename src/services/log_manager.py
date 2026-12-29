"""
Disk usage, cleanup and download of the log files
"""

import gzip
import logging
import shutil
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

MB = 1024 * 1024


class LogManager:
    """
    Manages the files in the logs directory

    Files ending in .log are still being written to, so cleanup only touches rotated ones.
    """

    def __init__(self, logs_dir: Path) -> None:
        self.logs_dir = logs_dir

    def cleanup(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        """
        Compress or delete old rotated logs, then the oldest ones while the directory is over its size limit

        Args:
            settings: The logging.auto_cleanup configuration section

        Returns:
            Counts of deleted_files and compressed_files, and space_freed_mb
        """
        before = self._total_mb()
        deleted = compressed = 0

        cutoff = time.time() - settings['max_age_days'] * 86400
        for path in self._rotated():
            if path.stat().st_mtime >= cutoff:
                continue
            if settings['compress_old_logs'] and path.suffix != '.gz':
                _compress(path)
                compressed += 1
            else:
                path.unlink()
                deleted += 1

        for path in self._rotated():
            if self._total_mb() <= settings['max_total_size_mb']:
                break
            path.unlink()
            deleted += 1

        stats = {
            'deleted_files': deleted,
            'compressed_files': compressed,
            'space_freed_mb': max(before - self._total_mb(), 0)
        }
        if deleted or compressed:
            logger.info(f"Log cleanup: {deleted} deleted, {compressed} compressed, {stats['space_freed_mb']:.2f} MB freed")
        return stats

    def disk_usage(self) -> Dict[str, Any]:
        """Get the total size, the number of files and the oldest file"""
        files = self._files()
        oldest = files[0] if files else None
        return {
            'total_mb': self._total_mb(),
            'file_count': len(files),
            'oldest_file': {
                'name': oldest.name,
                'date': datetime.fromtimestamp(oldest.stat().st_mtime).isoformat()
            } if oldest else None
        }

    def write_archive(self, target: Path) -> None:
        """Write all log files into a zip archive"""
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in self._files():
                archive.write(path, path.relative_to(self.logs_dir.parent))

    def _files(self) -> List[Path]:
        """List all files, oldest first"""
        return sorted((path for path in self.logs_dir.rglob('*') if path.is_file()), key=lambda p: p.stat().st_mtime)

    def _rotated(self) -> List[Path]:
        """List the logs that are no longer written to, oldest first"""
        return [path for path in self._files() if '.log.' in path.name]

    def _total_mb(self) -> float:
        return sum(path.stat().st_size for path in self._files()) / MB


def _compress(path: Path) -> None:
    """Replace a file with a gzipped copy"""
    with open(path, 'rb') as source, gzip.open(path.with_name(f'{path.name}.gz'), 'wb') as target:
        shutil.copyfileobj(source, target)
    path.unlink()
