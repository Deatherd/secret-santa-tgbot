from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def get_back_keyboard(target='back_main', label='⬅️ Назад'):
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=target)]])


def get_main_keyboard(is_admin=False, is_registered=False):
    keyboard = []
    if is_registered:
        keyboard.extend([
            [InlineKeyboardButton('🎅 Моё участие', callback_data='my_profile'),
             InlineKeyboardButton('🎁 Кому я дарю?', callback_data='my_recipient')],
            [InlineKeyboardButton('✏️ Поменять пожелания', callback_data='change_wishes')],
        ])
    else:
        keyboard.append([InlineKeyboardButton('🎁 Участвовать в Тайном Санте', callback_data='register')])
    keyboard.append([
        InlineKeyboardButton('📋 Список участников', callback_data='list_participants'),
        InlineKeyboardButton('📊 Статистика', callback_data='show_stats'),
    ])
    if is_admin:
        keyboard.extend([
            [InlineKeyboardButton('🎲 Провести жеребьевку', callback_data='do_draw')],
            [InlineKeyboardButton('📤 Разослать результаты', callback_data='send_results')],
            [InlineKeyboardButton('🔄 Сбросить жеребьевку', callback_data='reset_draw')],
            [InlineKeyboardButton('📜 Логи', callback_data='show_logs')],
        ])
    if is_registered:
        keyboard.append([InlineKeyboardButton('🚪 Покинуть Тайного Санту', callback_data='leave_santa')])
    keyboard.append([InlineKeyboardButton('❔ Как это работает', callback_data='show_help')])
    return InlineKeyboardMarkup(keyboard)


def get_confirmation_keyboard(action):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('✅ Да, подтверждаю', callback_data=f'confirm_{action}')],
        [InlineKeyboardButton('❌ Нет', callback_data='cancel_action'),
         InlineKeyboardButton('⬅️ Назад', callback_data='back_main')],
    ])


def get_leave_confirmation_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('✅ Да, выйти', callback_data='confirm_leave')],
        [InlineKeyboardButton('❌ Нет, остаться', callback_data='cancel_leave'),
         InlineKeyboardButton('⬅️ Назад', callback_data='back_main')],
    ])


def get_participants_keyboard(page, total_pages, prefix='participants_page_'):
    rows = []
    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton('← Раньше', callback_data=f'{prefix}{page - 1}'))
    if page + 1 < total_pages:
        navigation.append(InlineKeyboardButton('Дальше →', callback_data=f'{prefix}{page + 1}'))
    if navigation:
        rows.append(navigation)
    rows.append([InlineKeyboardButton('⬅️ Назад', callback_data='back_main')])
    return InlineKeyboardMarkup(rows)
