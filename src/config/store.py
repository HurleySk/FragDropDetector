"""
Reads and saves the configuration: defaults first, then .env, then what the YAML file has saved
"""

import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Union

import yaml
from dotenv import set_key

from config.settings import AppSettings

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / 'config' / 'config.yaml'
ENV_PATH = PROJECT_ROOT / '.env'


class ConfigFileError(Exception):
    """The YAML configuration file exists but can't be used"""


class ConfigStore:
    """The YAML configuration file"""

    def __init__(self, path: Union[str, Path] = CONFIG_PATH) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def load(self) -> Dict[str, Any]:
        """
        Load the full configuration, with every section and key present

        Raises:
            ConfigFileError: If the file exists but can't be read or parsed
        """
        config = AppSettings().model_dump()
        # Older installs keep these in .env; the YAML file wins when it has them too
        if os.getenv('SUBREDDIT'):
            config['reddit']['subreddit'] = os.environ['SUBREDDIT']
        if os.getenv('CHECK_INTERVAL'):
            config['reddit']['check_interval'] = int(os.environ['CHECK_INTERVAL'])
        if os.getenv('POST_LIMIT'):
            config['reddit']['post_limit'] = int(os.environ['POST_LIMIT'])
        return _merge(config, self._read())

    @contextmanager
    def edit(self) -> Iterator[Dict[str, Any]]:
        """
        Change what is saved in the file; nothing is written if the block raises

        Raises:
            ConfigFileError: If the file exists but can't be read, so a save can't wipe what it holds
        """
        with self._lock:
            saved = self._read()
            yield saved
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # Swapped in whole, so the monitor never reads a half-written file
            temp_path = self.path.with_name(self.path.name + '.tmp')
            temp_path.write_text(yaml.safe_dump(saved, allow_unicode=True), encoding='utf-8')
            os.replace(temp_path, self.path)

    def update_section(self, name: str, values: Dict[str, Any]) -> None:
        """Save values into a section, keeping its other keys"""
        with self.edit() as saved:
            saved[name] = {**(saved.get(name) or {}), **values}

    def _read(self) -> Dict[str, Any]:
        """Read only what is saved, without defaults"""
        if not self.path.exists():
            return {}
        try:
            saved = yaml.safe_load(self.path.read_text(encoding='utf-8')) or {}
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            raise ConfigFileError(f"{self.path.name} can't be read: {e}") from e
        if not isinstance(saved, dict):
            raise ConfigFileError(f"{self.path.name} doesn't contain settings sections")
        return saved


def get_credential(name: str) -> Optional[str]:
    """Get a value from the environment, or None if it's empty or still the .env.example placeholder"""
    value = os.getenv(name)
    return value if value and 'your_' not in value.lower() else None


def save_credentials(values: Dict[str, str], path: Path = ENV_PATH) -> None:
    """Save values to the .env file and apply them to this process"""
    for name, value in values.items():
        set_key(path, name, value)
        os.environ[name] = value


def _merge(base: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    """Merge overrides into base section by section; lists and plain values are replaced"""
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        elif value is not None or key not in base:
            base[key] = value
    return base
