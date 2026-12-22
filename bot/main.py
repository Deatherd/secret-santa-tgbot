"""Запуск Telegram-бота Тайного Санты."""
import logging

from telegram import BotCommand
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters

from .config import Config
from .database import SecretSantaDatabase
from .handlers import BotHandlers
from .utils import setup_logging


async def configure_commands(application):
    await application.bot.set_my_commands([
        BotCommand('start', 'Главное меню'),
        BotCommand('help', 'Как работает Тайный Санта'),
        BotCommand('stats', 'Статистика игры'),
        BotCommand('cancel', 'Отменить ввод'),
        BotCommand('readmin', 'Получить права администратора по коду'),
        BotCommand('deadmin', 'Снять с себя права администратора'),
    ])


async def handle_error(update, context):
    # Do not log updates: messages can contain the recovery code or wishes.
    logging.getLogger(__name__).error('Update failed: %s', type(context.error).__name__)


def build_application(db):
    handlers = BotHandlers(db)
    application = Application.builder().token(Config.TELEGRAM_BOT_TOKEN).post_init(configure_commands).build()
    for name, callback in (
        ('start', handlers.start), ('help', handlers.help_command),
        ('stats', handlers.stats_command), ('cancel', handlers.cancel),
        ('readmin', handlers.readmin), ('deadmin', handlers.deadmin),
    ):
        application.add_handler(CommandHandler(name, callback, filters=filters.ChatType.PRIVATE))
    application.add_handler(CallbackQueryHandler(handlers.handle_button))
    application.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, handlers.handle_wishes
    ))
    application.add_error_handler(handle_error)
    return application


def main():
    Config.validate()
    logger = setup_logging(Config.LOG_LEVEL)
    db = SecretSantaDatabase(Config.DATA_FILE_PATH)
    db.load_data()
    if not db.record_event('bot_started'):
        raise RuntimeError('Cannot write game event log')
    logger.info('Starting Secret Santa; data file: %s', Config.DATA_FILE_PATH)
    application = build_application(db)
    application.run_polling(allowed_updates=['message', 'callback_query'])


if __name__ == '__main__':
    main()
