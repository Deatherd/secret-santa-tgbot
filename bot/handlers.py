#!/usr/bin/env python3
"""Обработчики команд бота Тайного Санты"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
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
from .keyboards import get_main_keyboard, get_confirmation_keyboard, get_leave_confirmation_keyboard
from .config import Config

logger = logging.getLogger(__name__)

# Состояния для ConversationHandler
GET_WISHES = 1

class BotHandlers:
    """Класс обработчиков бота"""
    
    def __init__(self, db: SecretSantaDatabase):
        self.db = db
    
    async def _send_menu(self, chat_id, user_id: str, text: str = "Главное меню:", context: ContextTypes.DEFAULT_TYPE = None):
        """Отправляет меню новым сообщением"""
        is_admin = self.db.is_admin(user_id)
        is_registered = self.db.get_participant(user_id) is not None
        reply_markup = get_main_keyboard(is_admin, is_registered)
        
        if context and context.bot:
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=reply_markup
            )
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Обработчик команды /start"""
        user = update.effective_user
        user_id = str(user.id)
        
        is_admin = self.db.is_admin(user_id)
        is_registered = self.db.get_participant(user_id) is not None
        
        if is_registered:
            participant = self.db.get_participant(user_id)
            welcome_text = (
                f"С возвращением, {user.first_name}! 🎅\n\n"
                f"Вы уже участвуете в Тайном Санте!\n"
                f"Ваши пожелания: {participant['wishes']}"
            )
        else:
            welcome_text = (
                f"Привет, {user.first_name}! 🎅\n\n"
                "Добро пожаловать в бота для организации Тайного Санты!"
            )
        
        await update.message.reply_text(welcome_text)
        # Отправляем меню новым сообщением
        await self._send_menu(update.effective_chat.id, user_id, "Что вы хотите сделать?", context)
        return ConversationHandler.END
    
    async def handle_button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Обработчик нажатий на кнопки"""
        query = update.callback_query
        await query.answer()  # Убираем "часики" у кнопки
        
        user_id = str(query.from_user.id)
        is_admin = self.db.is_admin(user_id)
        is_registered = self.db.get_participant(user_id) is not None
        chat_id = query.message.chat_id
        
        if query.data == 'register':
            await self._handle_register(query, user_id, chat_id, context)
        elif query.data == 'change_wishes':
            await self._handle_change_wishes(query, user_id, chat_id, context)
        elif query.data == 'leave_santa':
            await self._handle_leave_santa(query, user_id, is_admin, chat_id, context)
        elif query.data == 'list_participants':
            await self._handle_list_participants(query, user_id, chat_id, context)
        elif query.data == 'do_draw':
            await self._handle_do_draw(query, user_id, is_admin, chat_id, context)
        elif query.data == 'send_results':
            await self._handle_send_results(query, user_id, is_admin, chat_id, context)
        elif query.data == 'reset_draw':
            await self._handle_reset_draw(query, user_id, is_admin, chat_id, context)
        elif query.data == 'show_stats':
            await self._handle_show_stats(query, user_id, is_admin, chat_id, context)
        elif query.data.startswith('confirm_'):
            await self._handle_confirmation(query, user_id, context, is_admin, is_registered)
        elif query.data == 'cancel_action':
            await query.edit_message_text("❌ Действие отменено.")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
        elif query.data == 'cancel_leave':
            await query.edit_message_text("✅ Хорошо, вы остаетесь в игре!")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
    
    async def _handle_register(self, query, user_id: str, chat_id: int, context):
        """Обработка регистрации нового участника"""
        if self.db.is_draw_done():
            await query.edit_message_text(
                "❌ Жеребьевка уже проведена! Новые участники не могут присоединиться.\n\n"
                "Если нужно начать заново, администратор может нажать 'Сбросить жеребьевку'"
            )
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        await query.edit_message_text(
            "🎅 Отлично! Теперь отправьте мне свои пожелания для подарка "
            "(что бы вы хотели получить)."
        )
    
    async def _handle_change_wishes(self, query, user_id: str, chat_id: int, context):
        """Обработка нажатия 'Поменять пожелания'"""
        if self.db.is_draw_done():
            await query.edit_message_text(
                "❌ Жеребьевка уже проведена! Изменить пожелания нельзя."
            )
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        participant = self.db.get_participant(user_id)
        if participant:
            await query.edit_message_text(
                f"✏️ Ваши текущие пожелания: {participant['wishes']}\n\n"
                "Пожалуйста, отправьте мне свои новые пожелания для подарка."
            )
    
    async def _handle_leave_santa(self, query, user_id: str, is_admin: bool, chat_id: int, context):
        """Обработка нажатия 'Покинуть Тайного Санту'"""
        if self.db.is_draw_done():
            await query.edit_message_text(
                "❌ Жеребьевка уже проведена! Покинуть игру нельзя."
            )
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        participant = self.db.get_participant(user_id)
        if not participant:
            await query.edit_message_text("❌ Вы не участвуете в Тайном Санте.")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        if is_admin:
            # Проверяем, может ли администратор выйти
            data = self.db.load_data()
            participants = data["participants"]
            if len(participants) > 1:
                # Есть другие участники - можно выйти
                keyboard = [
                    [
                        InlineKeyboardButton("✅ Да, выйти и передать права", callback_data='confirm_leave_admin'),
                        InlineKeyboardButton("❌ Нет, остаться", callback_data='cancel_leave')
                    ]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    "⚠️ Вы администратор! Если вы выйдете, права администратора перейдут другому участнику.\n\n"
                    "Вы уверены, что хотите покинуть игру?",
                    reply_markup=reply_markup
                )
            else:
                # Администратор единственный участник
                await query.edit_message_text(
                    "❌ Вы единственный участник! Если вы выйдете, игра удалится.\n\n"
                    "Хотите сбросить игру и начать заново?"
                )
                await self._send_menu(chat_id, user_id, "Что дальше?", context)
        else:
            # Обычный участник
            await query.edit_message_text(
                "⚠️ Вы уверены, что хотите покинуть Тайного Санту?\n\n"
                "Вы больше не сможете получить подарок, и кому-то может не достаться подарок от вас.",
                reply_markup=get_leave_confirmation_keyboard()
            )
    
    async def handle_wishes(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Обработчик получения пожеланий"""
        user = update.effective_user
        wishes = update.message.text
        user_id = str(user.id)
        chat_id = update.effective_chat.id
        
        if self.db.is_draw_done():
            await update.message.reply_text(
                "❌ Жеребьевка уже проведена! Изменить пожелания нельзя."
            )
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return ConversationHandler.END
        
        # Проверяем минимальную длину пожеланий
        if len(wishes.strip()) < 3:
            await update.message.reply_text(
                "❌ Пожелания слишком короткие. Напишите хотя бы 3 символа.\n"
                "Пожалуйста, отправьте ваши пожелания еще раз:"
            )
            return GET_WISHES
        
        # Проверяем, регистрируется ли пользователь впервые
        existing_participant = self.db.get_participant(user_id)
        
        success = self.db.add_participant(
            user_id=user_id,
            username=user.username,
            first_name=user.first_name,
            wishes=wishes
        )
        
        if success:
            if existing_participant:
                # Пользователь обновляет пожелания
                message_text = (
                    f"✅ Ваши пожелания обновлены!\n\n"
                    f"Новые пожелания: {wishes}"
                )
            else:
                # Новый пользователь
                message_text = (
                    f"✅ Отлично! Вы зарегистрированы как участник Тайного Санты!\n\n"
                    f"Ваши пожелания сохранены: {wishes}\n\n"
                    f"Когда все запишутся, администратор проведет жеребьевку."
                )
                # Уведомляем администратора о новом участнике
                admin_id = self.db.load_data().get("admin_id")
                if admin_id and admin_id != user_id:
                    await self._notify_admin(admin_id, user, context)
            
            await update.message.reply_text(message_text)
        else:
            await update.message.reply_text(
                "❌ Произошла ошибка при сохранении данных. Попробуйте еще раз."
            )
        
        # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
        await self._send_menu(chat_id, user_id, "Что дальше?", context)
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
    
    async def _handle_list_participants(self, query, user_id: str, chat_id: int, context):
        """Обработка запроса списка участников"""
        participants = self.db.get_all_participants()
        
        if not participants:
            await query.edit_message_text("📭 Пока нет участников.")
        else:
            text = "🎄 Список участников:\n\n"
            for uid, info in participants.items():
                status = "✅" if info.get("assigned_to") else "⏳"
                text += f"{status} @{info['username']} ({info['first_name']})\n"
            
            text += f"\nВсего участников: {len(participants)}"
            await query.edit_message_text(text)
        
        # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
        await self._send_menu(chat_id, user_id, "Что дальше?", context)
    
    async def _handle_do_draw(self, query, user_id: str, is_admin: bool, chat_id: int, context):
        """Обработка жеребьевки"""
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может проводить жеребьевку!")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        participants = self.db.get_all_participants()
        if len(participants) < 2:
            await query.edit_message_text("❌ Нужно как минимум 2 участника для жеребьевки!")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        if self.db.is_draw_done():
            await query.edit_message_text("❌ Жеребьевка уже проведена!")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        # Запрашиваем подтверждение
        await query.edit_message_text(
            f"Вы уверены, что хотите провести жеребьевку?\n\n"
            f"Участников: {len(participants)}\n"
            f"После жеребьевки новые участники не смогут присоединиться.",
            reply_markup=get_confirmation_keyboard("draw")
        )
    
    async def _handle_send_results(self, query, user_id: str, is_admin: bool, chat_id: int, context):
        """Обработка рассылки результатов"""
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может рассылать результаты!")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        if not self.db.is_draw_done():
            await query.edit_message_text("❌ Сначала нужно провести жеребьевку!")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        # Запрашиваем подтверждение
        participants = self.db.get_all_participants()
        await query.edit_message_text(
            f"Вы уверены, что хотите разослать результаты всем участникам?\n\n"
            f"Будет отправлено {len(participants)} сообщений.",
            reply_markup=get_confirmation_keyboard("send_results")
        )
    
    async def _handle_reset_draw(self, query, user_id: str, is_admin: bool, chat_id: int, context):
        """Обработка сброса жеребьевки"""
        if not is_admin:
            await query.edit_message_text("❌ Только администратор может сбросить жеребьевку!")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        if not self.db.is_draw_done():
            await query.edit_message_text("❌ Жеребьевка еще не проведена!")
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
            return
        
        await query.edit_message_text(
            "⚠️ Вы уверены, что хотите сбросить результаты жеребьевки?\n\n"
            "Все текущие назначения будут удалены, и можно будет провести жеребьевку заново.",
            reply_markup=get_confirmation_keyboard("reset_draw")
        )
    
    async def _handle_show_stats(self, query, user_id: str, is_admin: bool, chat_id: int, context):
        """Показ статистики"""
        stats = self.db.get_stats()
        is_registered = self.db.get_participant(user_id) is not None
        
        text = (
            f"📊 Статистика:\n\n"
            f"Участников: {stats['total_participants']}\n"
            f"Жеребьевка проведена: {'✅' if stats['draw_done'] else '❌'}\n"
        )
        
        if is_registered:
            participant = self.db.get_participant(user_id)
            if participant.get('assigned_to'):
                assigned_to = self.db.get_participant(participant['assigned_to'])
                if assigned_to:
                    text += f"\n🎁 Вы дарите подарок: @{assigned_to['username']}\n"
        
        if is_admin and stats['admin_id']:
            admin_info = self.db.get_participant(stats['admin_id'])
            if admin_info:
                text += f"\n👑 Администратор: @{admin_info['username']}"
        
        await query.edit_message_text(text)
        # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
        await self._send_menu(chat_id, user_id, "Что дальше?", context)
    
    async def _handle_confirmation(self, query, user_id: str, context, is_admin: bool, is_registered: bool):
        """Обработка подтверждения действий"""
        action = query.data.replace('confirm_', '')
        chat_id = query.message.chat_id
        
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
                # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
                await self._send_menu(chat_id, user_id, "Жеребьевка завершена. Что дальше?", context)
        
        elif action == 'send_results':
            await self._send_results_to_all(context)
            participants = self.db.get_all_participants()
            await query.edit_message_text(
                f"✅ Результаты разосланы!\n"
                f"Отправлено сообщений: {len(participants)}"
            )
            # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
            await self._send_menu(chat_id, user_id, "Результаты отправлены. Что дальше?", context)
        
        elif action == 'reset_draw':
            success = self.db.reset_draw()
            if success:
                await query.edit_message_text(
                    "✅ Жеребьевка сброшена! Можно проводить заново."
                )
            else:
                await query.edit_message_text("❌ Ошибка при сбросе жеребьевки.")
            # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
        
        elif action == 'leave':
            await self._handle_user_leave(query, user_id, is_admin, chat_id, context)
        
        elif action == 'leave_admin':
            await self._handle_admin_leave(query, user_id, chat_id, context)
    
    async def _handle_user_leave(self, query, user_id: str, is_admin: bool, chat_id: int, context):
        """Обработка выхода обычного пользователя"""
        data = self.db.load_data()
        
        if user_id in data["participants"]:
            # Удаляем пользователя
            del data["participants"][user_id]
            
            # Если это был администратор и есть другие участники
            if is_admin and data["admin_id"] == user_id and data["participants"]:
                # Назначаем нового администратора (первого в списке)
                new_admin_id = next(iter(data["participants"]))
                data["admin_id"] = new_admin_id
            
            # Если участников не осталось, сбрасываем администратора
            if not data["participants"]:
                data["admin_id"] = None
                data["draw_done"] = False
            
            self.db.save_data(data)
            
            await query.edit_message_text(
                "✅ Вы покинули Тайного Санту.\n\n"
                "Можете вернуться в любое время!"
            )
            # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ (теперь как незарегистрированный)
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
    
    async def _handle_admin_leave(self, query, user_id: str, chat_id: int, context):
        """Обработка выхода администратора"""
        data = self.db.load_data()
        
        if user_id in data["participants"]:
            # Удаляем администратора
            del data["participants"][user_id]
            
            # Назначаем нового администратора (если есть участники)
            if data["participants"]:
                new_admin_id = next(iter(data["participants"]))
                data["admin_id"] = new_admin_id
                
                # Уведомляем нового администратора
                new_admin_info = data["participants"][new_admin_id]
                try:
                    await context.bot.send_message(
                        chat_id=int(new_admin_id),
                        text="👑 Вы стали новым администратором Тайного Санты!"
                    )
                except Exception as e:
                    logger.error(f"Не удалось уведомить нового администратора: {e}")
            else:
                data["admin_id"] = None
                data["draw_done"] = False
            
            self.db.save_data(data)
            
            await query.edit_message_text(
                "✅ Вы покинули Тайного Санту и передали права администратора.\n\n"
                "Можете вернуться в любое время!"
            )
            # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ (теперь как незарегистрированный)
            await self._send_menu(chat_id, user_id, "Что дальше?", context)
    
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
        is_registered = self.db.get_participant(user_id) is not None
        chat_id = update.effective_chat.id
        
        if is_registered:
            if is_admin:
                text = (
                    "👑 Команды администратора:\n\n"
                    "1. /start - главное меню\n"
                    "2. /help - эта справка\n"
                    "3. /stats - статистика\n\n"
                    "Вы уже зарегистрированы и являетесь администратором."
                )
            else:
                text = (
                    "🎅 Помощь по боту Тайного Санты:\n\n"
                    "Вы уже зарегистрированы как участник.\n"
                    "Можете изменить пожелания или выйти из игры."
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
        # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
        await self._send_menu(chat_id, user_id, "Что дальше?", context)
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда статистики"""
        user_id = str(update.effective_user.id)
        is_admin = self.db.is_admin(user_id)
        is_registered = self.db.get_participant(user_id) is not None
        stats = self.db.get_stats()
        chat_id = update.effective_chat.id
        
        text = (
            f"📊 Статистика:\n\n"
            f"Участников: {stats['total_participants']}\n"
            f"Жеребьевка проведена: {'✅' if stats['draw_done'] else '❌'}\n"
        )
        
        if is_registered:
            participant = self.db.get_participant(user_id)
            if participant.get('assigned_to'):
                assigned_to = self.db.get_participant(participant['assigned_to'])
                if assigned_to:
                    text += f"\n🎁 Вы дарите подарок: @{assigned_to['username']}\n"
        
        if is_admin and stats['admin_id']:
            admin_info = self.db.get_participant(stats['admin_id'])
            if admin_info:
                text += f"\n👑 Администратор: @{admin_info['username']}"
        
        await update.message.reply_text(text)
        # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
        await self._send_menu(chat_id, user_id, "Что дальше?", context)
    
    async def cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Отмена текущего действия"""
        user_id = str(update.effective_user.id)
        chat_id = update.effective_chat.id
        
        await update.message.reply_text("❌ Действие отменено.")
        # ОТПРАВЛЯЕМ МЕНЮ НОВЫМ СООБЩЕНИЕМ
        await self._send_menu(chat_id, user_id, "Что дальше?", context)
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