#!/usr/bin/env python3
"""Главный файл бота Тайного Санты"""

import logging
from telegram.ext import Application, CommandHandler, CallbackQueryHandler

from .config import Config
from .database import SecretSantaDatabase
from .handlers import BotHandlers
from .utils import setup_logging

def main():
    """Основная функция запуска бота"""
    # Настройка конфигурации
    Config.validate()
    
    # Настройка логирования
    logger = setup_logging(Config.LOG_LEVEL)
    logger.info("Запуск бота Тайного Санты...")
    
    # Инициализация базы данных
    db = SecretSantaDatabase(Config.DATA_FILE_PATH)
    logger.info(f"База данных инициализирована: {Config.DATA_FILE_PATH}")
    
    # Инициализация обработчиков
    handlers = BotHandlers(db)
    
    # Создание приложения
    application = Application.builder().token(Config.TELEGRAM_BOT_TOKEN).build()
    
    # Регистрация обработчиков команд
    application.add_handler(CommandHandler("start", handlers.start))
    application.add_handler(CommandHandler("help", handlers.help_command))
    application.add_handler(CommandHandler("stats", handlers.stats_command))
    
    # Регистрация обработчика кнопок
    application.add_handler(CallbackQueryHandler(handlers.handle_button))
    
    # Регистрация ConversationHandler для регистрации
    application.add_handler(handlers.get_conversation_handler())
    
    # Обработчик отмены
    from telegram.ext import CommandHandler as CH
    application.add_handler(CH("cancel", handlers.cancel))
    
    # Запуск бота
    logger.info("Бот запущен и готов к работе!")
    application.run_polling(allowed_updates=['message', 'callback_query'])

if __name__ == "__main__":
    main()