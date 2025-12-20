import logging
from telegram import Update
from telegram.ext import (
    ContextTypes, 
    ConversationHandler, 
    MessageHandler, 
    filters,
    CommandHandler  # ← ДОБАВЬТЕ ЭТО!
)
from typing import Optional

from .database import SecretSantaDatabase
from .keyboards import get_main_keyboard, get_confirmation_keyboard
from .config import Config

logger = logging.getLogger(__name__)

# Состояния для ConversationHandler
GET_WISHES = 1

class BotHandlers:
    # ... остальной код остается без изменений ...
    
    def get_conversation_handler(self):
        """Возвращает ConversationHandler для регистрации"""
        return ConversationHandler(
            entry_points=[
                MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_wishes)
            ],
            states={
                GET_WISHES: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_wishes)
                ]
            },
            fallbacks=[CommandHandler("cancel", self.cancel)]  # ← Теперь CommandHandler определен
        )