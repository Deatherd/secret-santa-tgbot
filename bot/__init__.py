"""
Пакет бота для организации Тайного Санты.
"""

from .main import main
from .database import SecretSantaDatabase
from .handlers import BotHandlers
from .config import Config

__version__ = "1.0.0"
__author__ = "Secret Santa Bot"
__description__ = "Telegram бот для организации Тайного Санты"

from .keyboards import get_main_keyboard, get_confirmation_keyboard
from .utils import setup_logging, format_participant_list

__all__ = [
    'main',
    'SecretSantaDatabase',
    'BotHandlers',
    'Config',
    'get_main_keyboard',
    'get_confirmation_keyboard',
    'setup_logging',
    'format_participant_list',
]