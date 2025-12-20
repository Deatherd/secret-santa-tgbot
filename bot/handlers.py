# Удалите старый файл
rm bot/handlers.py

# Создайте новый
cat > bot/handlers.py << 'EOF'
#!/usr/bin/env python3
"""Обработчики команд бота Тайного Санты"""

import logging
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ConversationHandler,
    MessageHandler,
    filters,
    ContextTypes
)
from typing import Optional

from .database import SecretSantaDatabase
from .keyboards import get_main_keyboard, get_confirmation_keyboard
from .config import Config

logger = logging.getLogger(__name__)

# Состояния для ConversationHandler
GET_WISHES = 1

class BotHandlers:
    def __init__(self, db: SecretSantaDatabase):
        self.db = db
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        user = update.effective_user
        user_id = str(user.id)
        is_admin = self.db.is_admin(user_id)
        reply_markup = get_main_keyboard(is_admin)
        await update.message.reply_text(
            f"Привет, {user.first_name}! 🎅\n\nДобро пожаловать в бота для организации Тайного Санты!\n\nЧто ты хочешь сделать?",
            reply_markup=reply_markup
        )
        return ConversationHandler.END
    
    async def handle_button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await query.answer()
        user_id = str(query.from_user.id)
        is_admin = self.db.is_admin(user_id)
        
        if query.data == 'register':
            await self._handle_register(query, user_id)
        elif query.data == 'list_participants':
            await self._handle_list_participants(query)
        elif query.data == 'do_draw':
            await self._handle_do_draw(query, user_id, is_admin)
        elif query.data == 'send_results':
            await self._handle_send_results(query, user_id, is_admin, context)
        elif query.data == 'reset_draw':
            await self._handle_reset_draw(query, user_id, is_admin)
        elif query.data == 'show_stats':
            await self._handle_show_stats(query, user_id, is_admin)
        elif query.data == 'back_to_main':
            await self._handle_back_to_main(query, is_admin)
        elif query.data.startswith('confirm_'):
            await self._handle_confirmation(query, user_id, context)
        elif query.data == 'cancel_action':
            await query.edit_message_text("Действие отменено.")
    
    async def _handle_register(self, query, user_id: str):
        if self.db.is_draw_done():
            await query.edit_message_text("❌ Жеребьевка уже проведена! Новые участники не могут присоединиться.\nЕсли нужно начать заново, нажмите 'Сбросить жеребьевку'")
            return
        participant = self.db.get_participant(user_id)
        if participant:
            await query.edit_message_text(f"✅ Вы уже зарегистрированы!\nВаши пожелания: {participant['wishes']}\n\nХотите изменить пожелания? Нажмите 'Участвовать в Тайном Санте' еще раз.")
            return
        await query.edit_message_text("🎅 Отлично! Теперь отправьте мне свои пожелания для подарка (что бы вы хотели получить).")
    
    async def handle_wishes(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        user = update.effective_user
        wishes = update.message.text
        user_id = str(user.id)
        if self.db.is_draw_done():
            await update.message.reply_text("❌ Жеребьевка уже проведена! Регистрация закрыта.")
            return ConversationHandler.END
        success = self.db.add_participant(user_id=user_id, username=user.username, first_name=user.first_name, wishes=wishes)
        if success:
            await update.message.reply_text(f"✅ Отлично! Вы зарегистрированы как участник Тайного Санты!\n\nВаши пожелания сохранены: {wishes}\n\nКогда все запишутся, администратор проведет жеребьевку.")
            admin_id = self.db.load_data().get("admin_id")
            if admin_id and admin_id != user_id:
                await self._notify_admin(admin_id, user, context)
        else:
            await update.message.reply_text("❌ Произошла ошибка при сохранении данных. Попробуйте еще раз.")
        return ConversationHandler.END
    
    async def _notify_admin(self, admin_id: str, new_user, context):
        try:
            data = self.db.load_data()
            participants = data["participants"]
            await context.bot.send_message(
                chat_id=int(admin_id),
                text=f"🎄 Новый участник!\n@{new_user.username or new_user.first_name} ({new_user.first_name}) присоединился к Тайному Санте!\nВсего участников: {len(participants)}"
            )
        except Exception as e:
            logger.error(f"Не удалось уведомить администратора: {e}")
    
    async def _handle_list_participants(self, query):
        participants = self.db.get_all_participants()
        if not participants:
            await query.edit_message_text("📭 Пока нет участников.")
            return
        text = "🎄 Список участников:\n\n"
        for uid, info in participants.items():
            status = "✅" if info.get("assigned_to") else "⏳"
            text += f"{status} @{info['username']} ({info['first_name']})\n"
        text += f"\nВсего участников: {len(participants)}"
        await query.edit_message_text(text)
    
    async def _handle_do_draw(self, query, user_id: str, is_admin: bool):
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может проводить жеребьевку!")
            return
        participants = self.db.get_all_participants()
        if len(participants) < 2:
            await query.edit_message_text("❌ Нужно как минимум 2 участника для жеребьевки!")
            return
        if self.db.is_draw_done():
            await query.edit_message_text("❌ Жеребьевка уже проведена!")
            return
        await query.edit_message_text(
            f"Вы уверены, что хотите провести жеребьевку?\n\nУчастников: {len(participants)}\nПосле жеребьевки новые участники не смогут присоединиться.",
            reply_markup=get_confirmation_keyboard("draw")
        )
    
    async def _handle_send_results(self, query, user_id: str, is_admin: bool, context):
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может рассылать результаты!")
            return
        if not self.db.is_draw_done():
            await query.edit_message_text("❌ Сначала нужно провести жеребьевку!")
            return
        participants = self.db.get_all_participants()
        await query.edit_message_text(
            f"Вы уверены, что хотите разослать результаты всем участникам?\n\nБудет отправлено {len(participants)} сообщений.",
            reply_markup=get_confirmation_keyboard("send_results")
        )
    
    async def _handle_reset_draw(self, query, user_id: str, is_admin: bool):
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может сбросить жеребьевку!")
            return
        if not self.db.is_draw_done():
            await query.edit_message_text("❌ Жеребьевка еще не проведена!")
            return
        await query.edit_message_text(
            "⚠️ Вы уверены, что хотите сбросить результаты жеребьевки?\n\nВсе текущие назначения будут удалены, и можно будет провести жеребьевку заново.",
            reply_markup=get_confirmation_keyboard("reset_draw")
        )
    
    async def _handle_show_stats(self, query, user_id: str, is_admin: bool):
        stats = self.db.get_stats()
        text = f"📊 Статистика:\n\nУчастников: {stats['total_participants']}\nЖеребьевка проведена: {'✅' if stats['draw_done'] else '❌'}\n"
        if is_admin and stats['admin_id']:
            admin_info = self.db.get_participant(stats['admin_id'])
            if admin_info:
                text += f"Администратор: @{admin_info['username']}\n"
        if stats.get('created_at'):
            from datetime import datetime
            created = datetime.fromisoformat(stats['created_at'])
            text += f"\nСоздано: {created.strftime('%d.%m.%Y %H:%M')}"
        await query.edit_message_text(text)
    
    async def _handle_back_to_main(self, query, is_admin: bool):
        reply_markup = get_main_keyboard(is_admin)
        await query.edit_message_text("Главное меню:", reply_markup=reply_markup)
    
    async def _handle_confirmation(self, query, user_id: str, context):
        action = query.data.replace('confirm_', '')
        if action == 'draw':
            try:
                assignments = self.db.perform_draw()
                await query.edit_message_text(f"✅ Жеребьевка проведена успешно!\nУчастников: {len(assignments)}\n\nТеперь можно разослать результаты участникам.")
            except ValueError as e:
                await query.edit_message_text(f"❌ Ошибка: {str(e)}")
        elif action == 'send_results':
            await self._send_results_to_all(context)
            participants = self.db.get_all_participants()
            await query.edit_message_text(f"✅ Результаты разосланы!\nОтправлено сообщений: {len(participants)}")
        elif action == 'reset_draw':
            success = self.db.reset_draw()
            if success:
                await query.edit_message_text("✅ Жеребьевка сброшена! Можно проводить заново.")
            else:
                await query.edit_message_text("❌ Ошибка при сбросе жеребьевки.")
    
    async def _send_results_to_all(self, context):
        data = self.db.load_data()
        participants = data["participants"]
        for uid, info in participants.items():
            assigned_to_id = info.get("assigned_to")
            if assigned_to_id and assigned_to_id in participants:
                assigned_info = participants[assigned_to_id]
                try:
                    message = (
                        f"🎅 Добро пожаловать в Тайного Санту!\n\n"
                        f"Вы дарите подарок: @{assigned_info['username']} ({assigned_info['first_name']})\n"
                        f"🎁 Пожелания этого человека: {assigned_info['wishes']}\n\n"
                        f"Желаем удачи в выборе подарка! 🎄"
                    )
                    await context.bot.send_message(chat_id=int(uid), text=message)
                    logger.info(f"Сообщение отправлено пользователю {uid}")
                except Exception as e:
                    logger.error(f"Не удалось отправить сообщение {uid}: {e}")
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = str(update.effective_user.id)
        is_admin = self.db.is_admin(user_id)
        if is_admin:
            text = "👑 Команды администратора:\n\n1. /start - главное меню\n2. /help - эта справка\n3. /stats - статистика\n\nВсе действия также доступны через кнопки в меню."
        else:
            text = "🎅 Помощь по боту Тайного Санты:\n\n1. Нажмите 'Участвовать в Тайном Санте'\n2. Отправьте свои пожелания\n3. Ждите жеребьевки от администратора\n\nВсе вопросы к администратору игры!"
        await update.message.reply_text(text)
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = str(update.effective_user.id)
        is_admin = self.db.is_admin(user_id)
        stats = self.db.get_stats()
        text = f"📊 Статистика:\n\nУчастников: {stats['total_participants']}\nЖеребьевка проведена: {'✅' if stats['draw_done'] else '❌'}\n"
        if is_admin and stats['admin_id']:
            admin_info = self.db.get_participant(stats['admin_id'])
            if admin_info:
                text += f"Администратор: @{admin_info['username']}\n"
        await update.message.reply_text(text)
    
    async def cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        await update.message.reply_text("Действие отменено.")
        return ConversationHandler.END
    
    def get_conversation_handler(self):
        return ConversationHandler(
            entry_points=[MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_wishes)],
            states={GET_WISHES: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_wishes)]},
            fallbacks=[CommandHandler("cancel", self.cancel)]
        )
EOF