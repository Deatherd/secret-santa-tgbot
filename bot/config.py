import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Конфигурация приложения"""
    TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
    DATA_FILE_PATH = os.getenv('DATA_FILE_PATH', 'data/secret_santa_data.json')
    LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
    READMIN_CODE = os.getenv('READMIN_CODE', '')
    
    @classmethod
    def validate(cls):
        """Проверка обязательных переменных окружения"""
        if not cls.TELEGRAM_BOT_TOKEN:
            raise ValueError("TELEGRAM_BOT_TOKEN не установлен в .env файле")
        return True
