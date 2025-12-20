import logging
from telegram import Update
from telegram.ext import (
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
    """Класс обработчиков бота"""
    
    def __init__(self, db: SecretSantaDatabase):
        self.db = db
    
    async def _show_main_menu(self, update_or_query, user_id: str = None, text: str = "Главное меню:"):
        """Показывает главное меню с кнопками"""
        if user_id is None:
            user_id = str(update_or_query.from_user.id)
        
        is_admin = self.db.is_admin(user_id)
        reply_markup = get_main_keyboard(is_admin)
        
        if hasattr(update_or_query, 'edit_message_text'):
            # Для callback query
            await update_or_query.edit_message_text(text, reply_markup=reply_markup)
        elif hasattr(update_or_query, 'message'):
            # Для Update с message
            await update_or_query.message.reply_text(text, reply_markup=reply_markup)
        else:
            # Для Update без message
            await update_or_query.reply_text(text, reply_markup=reply_markup)
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Обработчик команды /start"""
        user = update.effective_user
        user_id = str(user.id)
        
        is_admin = self.db.is_admin(user_id)
        reply_markup = get_main_keyboard(is_admin)
        
        welcome_text = (
            f"Привет, {user.first_name}! 🎅\n\n"
            "Добро пожаловать в бота для организации Тайного Санты!\n\n"
            "Что ты хочешь сделать?"
        )
        
        await update.message.reply_text(welcome_text, reply_markup=reply_markup)
        return ConversationHandler.END
    
    async def handle_button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Обработчик нажатий на кнопки"""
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
            await self._show_main_menu(query, user_id, "Действие отменено. Что дальше?")
    
    async def _handle_register(self, query, user_id: str):
        """Обработка регистрации"""
        if self.db.is_draw_done():
            await query.edit_message_text(
                "❌ Жеребьевка уже проведена! Новые участники не могут присоединиться.\n"
                "Если нужно начать заново, нажмите 'Сбросить жеребьевку'"
            )
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        participant = self.db.get_participant(user_id)
        if participant:
            await query.edit_message_text(
                f"✅ Вы уже зарегистрированы!\n"
                f"Ваши пожелания: {participant['wishes']}\n\n"
                "Хотите изменить пожелания? Нажмите 'Участвовать в Тайном Санте' еще раз."
            )
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        await query.edit_message_text(
            "🎅 Отлично! Теперь отправьте мне свои пожелания для подарка "
            "(что бы вы хотели получить)."
        )
    
    async def handle_wishes(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Обработчик получения пожеланий"""
        user = update.effective_user
        wishes = update.message.text
        user_id = str(user.id)
        
        if self.db.is_draw_done():
            await update.message.reply_text(
                "❌ Жеребьевка уже проведена! Регистрация закрыта."
            )
            await self._show_main_menu(update, user_id, "Что дальше?")
            return ConversationHandler.END
        
        success = self.db.add_participant(
            user_id=user_id,
            username=user.username,
            first_name=user.first_name,
            wishes=wishes
        )
        
        if success:
            await update.message.reply_text(
                f"✅ Отлично! Вы зарегистрированы как участник Тайного Санты!\n\n"
                f"Ваши пожелания сохранены: {wishes}\n\n"
                f"Когда все запишутся, администратор проведет жеребьевку."
            )
            
            # Уведомляем администратора
            admin_id = self.db.load_data().get("admin_id")
            if admin_id and admin_id != user_id:
                await self._notify_admin(admin_id, user, context)
        else:
            await update.message.reply_text(
                "❌ Произошла ошибка при сохранении данных. Попробуйте еще раз."
            )
        
        # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ РЕГИСТРАЦИИ
        await self._show_main_menu(update, user_id, "Что дальше?")
        return ConversationHandler.END
    
    async def _notify_admin(self, admin_id: str, new_user, context):
        """Уведомляет администратора о новом участнике"""
        try:
            data = self.db.load_data()
            participants = data["participants"]
            
            await context.bot.send_message(
                chat_id=int(admin_id),
                text=f"🎄 Новый участник!\n"
                     f"@{new_user.username or new_user.first_name} ({new_user.first_name}) "
                     f"присоединился к Тайному Санте!\n"
                     f"Всего участников: {len(participants)}"
            )
        except Exception as e:
            logger.error(f"Не удалось уведомить администратора: {e}")
    
    async def _handle_list_participants(self, query):
        """Обработка запроса списка участников"""
        participants = self.db.get_all_participants()
        user_id = str(query.from_user.id)
        
        if not participants:
            await query.edit_message_text("📭 Пока нет участников.")
        else:
            text = "🎄 Список участников:\n\n"
            for uid, info in participants.items():
                status = "✅" if info.get("assigned_to") else "⏳"
                text += f"{status} @{info['username']} ({info['first_name']})\n"
            
            text += f"\nВсего участников: {len(participants)}"
            await query.edit_message_text(text)
        
        # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ СПИСКА
        await self._show_main_menu(query, user_id, "Что дальше?")
    
    async def _handle_do_draw(self, query, user_id: str, is_admin: bool):
        """Обработка жеребьевки"""
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может проводить жеребьевку!")
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        participants = self.db.get_all_participants()
        if len(participants) < 2:
            await query.edit_message_text("❌ Нужно как минимум 2 участника для жеребьевки!")
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        if self.db.is_draw_done():
            await query.edit_message_text("❌ Жеребьевка уже проведена!")
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        # Запрашиваем подтверждение
        await query.edit_message_text(
            f"Вы уверены, что хотите провести жеребьевку?\n\n"
            f"Участников: {len(participants)}\n"
            f"После жеребьевки новые участники не смогут присоединиться.",
            reply_markup=get_confirmation_keyboard("draw")
        )
    
    async def _handle_send_results(self, query, user_id: str, is_admin: bool, context):
        """Обработка рассылки результатов"""
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может рассылать результаты!")
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        if not self.db.is_draw_done():
            await query.edit_message_text("❌ Сначала нужно провести жеребьевку!")
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        # Запрашиваем подтверждение
        participants = self.db.get_all_participants()
        await query.edit_message_text(
            f"Вы уверены, что хотите разослать результаты всем участникам?\n\n"
            f"Будет отправлено {len(participants)} сообщений.",
            reply_markup=get_confirmation_keyboard("send_results")
        )
    
    async def _handle_reset_draw(self, query, user_id: str, is_admin: bool):
        """Обработка сброса жеребьевки"""
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может сбросить жеребьевку!")
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        if not self.db.is_draw_done():
            await query.edit_message_text("❌ Жеребьевка еще не проведена!")
            await self._show_main_menu(query, user_id, "Что дальше?")
            return
        
        await query.edit_message_text(
            "⚠️ Вы уверены, что хотите сбросить результаты жеребьевки?\n\n"
            "Все текущие назначения будут удалены, и можно будет провести жеребьевку заново.",
            reply_markup=get_confirmation_keyboard("reset_draw")
        )
    
    async def _handle_show_stats(self, query, user_id: str, is_admin: bool):
        """Показ статистики"""
        stats = self.db.get_stats()
        
        text = (
            f"📊 Статистика:\n\n"
            f"Участников: {stats['total_participants']}\n"
            f"Жеребьевка проведена: {'✅' if stats['draw_done'] else '❌'}\n"
        )
        
        if is_admin and stats['admin_id']:
            admin_info = self.db.get_participant(stats['admin_id'])
            if admin_info:
                text += f"Администратор: @{admin_info['username']}\n"
        
        if stats.get('created_at'):
            from datetime import datetime
            created = datetime.fromisoformat(stats['created_at'])
            text += f"\nСоздано: {created.strftime('%d.%m.%Y %H:%M')}"
        
        await query.edit_message_text(text)
        # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ СТАТИСТИКИ
        await self._show_main_menu(query, user_id, "Что дальше?")
    
    async def _handle_back_to_main(self, query, is_admin: bool):
        """Возврат в главное меню"""
        user_id = str(query.from_user.id)
        await self._show_main_menu(query, user_id, "Главное меню:")
    
    async def _handle_confirmation(self, query, user_id: str, context):
        """Обработка подтверждения действий"""
        action = query.data.replace('confirm_', '')
        
        if action == 'draw':
            try:
                assignments = self.db.perform_draw()
                success_text = (
                    f"✅ Жеребьевка проведена успешно!\n"
                    f"Участников: {len(assignments)}\n\n"
                    "Теперь можно разослать результаты участникам."
                )
                await query.edit_message_text(success_text)
            except ValueError as e:
                await query.edit_message_text(f"❌ Ошибка: {str(e)}")
            finally:
                # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ ЖЕРЕБЬЕВКИ
                await self._show_main_menu(query, user_id, "Жеребьевка завершена. Что дальше?")
        
        elif action == 'send_results':
            await self._send_results_to_all(context)
            participants = self.db.get_all_participants()
            await query.edit_message_text(
                f"✅ Результаты разосланы!\n"
                f"Отправлено сообщений: {len(participants)}"
            )
            # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ РАССЫЛКИ
            await self._show_main_menu(query, user_id, "Результаты отправлены. Что дальше?")
        
        elif action == 'reset_draw':
            success = self.db.reset_draw()
            if success:
                await query.edit_message_text(
                    "✅ Жеребьевка сброшена! Можно проводить заново."
                )
            else:
                await query.edit_message_text("❌ Ошибка при сбросе жеребьевки.")
            # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ СБРОСА
            await self._show_main_menu(query, user_id, "Что дальше?")
    
    async def _send_results_to_all(self, context):
        """Рассылает результаты всем участникам"""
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
                    
                    await context.bot.send_message(
                        chat_id=int(uid),
                        text=message
                    )
                    logger.info(f"Сообщение отправлено пользователю {uid}")
                except Exception as e:
                    logger.error(f"Не удалось отправить сообщение {uid}: {e}")
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда помощи"""
        user_id = str(update.effective_user.id)
        is_admin = self.db.is_admin(user_id)
        
        if is_admin:
            text = (
                "👑 Команды администратора:\n\n"
                "1. /start - главное меню\n"
                "2. /help - эта справка\n"
                "3. /stats - статистика\n\n"
                "Все действия также доступны через кнопки в меню."
            )
        else:
            text = (
                "🎅 Помощь по боту Тайного Санты:\n\n"
                "1. Нажмите 'Участвовать в Тайном Санте'\n"
                "2. Отправьте свои пожелания\n"
                "3. Ждите жеребьевки от администратора\n\n"
                "Все вопросы к администратору игры!"
            )
        
        await update.message.reply_text(text)
        # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ СПРАВКИ
        await self._show_main_menu(update, user_id, "Что дальше?")
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда статистики"""
        user_id = str(update.effective_user.id)
        is_admin = self.db.is_admin(user_id)
        stats = self.db.get_stats()
        
        text = (
            f"📊 Статистика:\n\n"
            f"Участников: {stats['total_participants']}\n"
            f"Жеребьевка проведена: {'✅' if stats['draw_done'] else '❌'}\n"
        )
        
        if is_admin and stats['admin_id']:
            admin_info = self.db.get_participant(stats['admin_id'])
            if admin_info:
                text += f"Администратор: @{admin_info['username']}\n"
        
        await update.message.reply_text(text)
        # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ СТАТИСТИКИ
        await self._show_main_menu(update, user_id, "Что дальше?")
    
    async def cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Отмена текущего действия"""
        user_id = str(update.effective_user.id)
        await update.message.reply_text("Действие отменено.")
        # ПОКАЗЫВАЕМ МЕНЮ ПОСЛЕ ОТМЕНЫ
        await self._show_main_menu(update, user_id, "Действие отменено. Что дальше?")
        return ConversationHandler.END
    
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
            fallbacks=[CommandHandler("cancel", self.cancel)]
        )