"""
What the routes share
"""

from functools import lru_cache

from fastapi import Depends

from config.store import PROJECT_ROOT, ConfigStore
from models.database import Database
from services.log_manager import LogManager
from services.parfumo_updater import ParfumoUpdater


@lru_cache
def get_store() -> ConfigStore:
    """Get the configuration file"""
    return ConfigStore()


@lru_cache
def get_database() -> Database:
    """Get the database, opened once for all requests"""
    return Database(PROJECT_ROOT / get_store().load()['database']['path'])


@lru_cache
def get_log_manager() -> LogManager:
    """Get the log manager"""
    return LogManager(PROJECT_ROOT / 'logs')


@lru_cache
def _updater_for(db: Database) -> ParfumoUpdater:
    return ParfumoUpdater(db)


def get_parfumo_updater(db: Database = Depends(get_database)) -> ParfumoUpdater:
    """Get the Parfumo updater, which remembers whether an update is running"""
    return _updater_for(db)
