from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def get_main_keyboard(is_admin: bool = False, is_registered: bool = False) -> InlineKeyboardMarkup:
    """Основная клавиатура с учетом статуса регистрации"""
    keyboard = []
    
    if is_registered:
        # У зарегистрированного пользователя другие кнопки
        keyboard.extend([
            [InlineKeyboardButton("✏️ Поменять пожелания", callback_data='change_wishes')],
            [InlineKeyboardButton("🚪 Покинуть Тайного Санту", callback_data='leave_santa')],
            [InlineKeyboardButton("📋 Список участников", callback_data='list_participants')],
        ])
    else:
        # У незарегистрированного пользователя
        keyboard.extend([
            [InlineKeyboardButton("🎁 Участвовать в Тайном Санте", callback_data='register')],
            [InlineKeyboardButton("📋 Список участников", callback_data='list_participants')],
        ])
    
    if is_admin:
        keyboard.extend([
            [InlineKeyboardButton("🎲 Провести жеребьевку", callback_data='do_draw')],
            [InlineKeyboardButton("📤 Разослать результаты", callback_data='send_results')],
            [InlineKeyboardButton("🔄 Сбросить жеребьевку", callback_data='reset_draw')],
            [InlineKeyboardButton("📊 Статистика", callback_data='show_stats')]
        ])
    elif is_registered:
        # У обычного зарегистрированного участника тоже есть статистика
        keyboard.append([InlineKeyboardButton("📊 Статистика", callback_data='show_stats')])
    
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

def get_leave_confirmation_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура подтверждения выхода из Тайного Санты"""
    keyboard = [
        [
            InlineKeyboardButton("✅ Да, выйти", callback_data='confirm_leave'),
            InlineKeyboardButton("❌ Нет, остаться", callback_data='cancel_leave')
        ]
    ]
    return InlineKeyboardMarkup(keyboard)