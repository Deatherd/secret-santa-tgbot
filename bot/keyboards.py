from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def get_main_keyboard(is_admin: bool = False) -> InlineKeyboardMarkup:
    """Основная клавиатура"""
    keyboard = [
        [InlineKeyboardButton("🎁 Участвовать в Тайном Санте", callback_data='register')],
        [InlineKeyboardButton("📋 Список участников", callback_data='list_participants')],
    ]
    
    if is_admin:
        keyboard.extend([
            [InlineKeyboardButton("🎲 Провести жеребьевку", callback_data='do_draw')],
            [InlineKeyboardButton("📤 Разослать результаты", callback_data='send_results')],
            [InlineKeyboardButton("🔄 Сбросить жеребьевку", callback_data='reset_draw')],
            [InlineKeyboardButton("📊 Статистика", callback_data='show_stats')]
        ])
    
    return InlineKeyboardMarkup(keyboard)

def get_admin_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура администратора"""
    keyboard = [
        [InlineKeyboardButton("🎲 Провести жеребьевку", callback_data='do_draw')],
        [InlineKeyboardButton("📤 Разослать результаты", callback_data='send_results')],
        [InlineKeyboardButton("🔄 Сбросить жеребьевку", callback_data='reset_draw')],
        [InlineKeyboardButton("📊 Статистика", callback_data='show_stats')],
        [InlineKeyboardButton("🔙 Назад", callback_data='back_to_main')]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_confirmation_keyboard(action: str) -> InlineKeyboardMarkup:
    """Клавиатура подтверждения действия"""
    keyboard = [
        [
            InlineKeyboardButton("✅ Да", callback_data=f'confirm_{action}'),
            InlineKeyboardButton("❌ Нет", callback_data='cancel_action')
        ]
    ]
    return InlineKeyboardMarkup(keyboard)