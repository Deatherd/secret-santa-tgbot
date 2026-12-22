"""Личные сообщения, меню и управление одной игрой Тайного Санты."""
import asyncio
import logging
import time
from hmac import compare_digest
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, RetryAfter, TelegramError

from .config import Config
from .database import EVENT_NAMES
from .keyboards import (
    get_back_keyboard, get_main_keyboard, get_confirmation_keyboard,
    get_leave_confirmation_keyboard, get_participants_keyboard,
)
from .utils import validate_wishes

logger = logging.getLogger(__name__)


def person(uid, info):
    name = escape(info.get('first_name') or 'Участник')
    username = info.get('username')
    if username and username != info.get('first_name'):
        return f'{name} · @{escape(username)}'
    return f'<a href="tg://user?id={int(uid)}">{name}</a>'


class BotHandlers:
    CODE_TIMEOUT = 120
    CODE_ATTEMPTS = 5
    CODE_COOLDOWN = 300
    PAGE_SIZE = 10

    def __init__(self, db):
        self.db = db

    @staticmethod
    def _clear_input(context):
        context.user_data.pop('awaiting_wishes', None)
        context.user_data.pop('awaiting_admin_code', None)

    async def _screen(self, update, text, keyboard=None):
        markup = keyboard if keyboard is not None else get_back_keyboard()
        kwargs = dict(text=text, reply_markup=markup, parse_mode='HTML')
        if update.callback_query:
            try:
                await update.callback_query.edit_message_text(**kwargs)
            except BadRequest as exc:
                if 'message is not modified' not in str(exc).lower():
                    raise
        else:
            await update.message.reply_text(**kwargs)

    def _menu_text(self, user):
        uid = str(user.id)
        data = self.db.load_data()
        participant = data['participants'].get(uid)
        phase = '🎁 Жеребьёвка проведена' if data['draw_done'] else '📝 Запись участников открыта'
        role = '👑 Администратор' if uid in data['admin_ids'] else '🎅 Участник' if participant else '✨ Гость'
        text = (
            f'🎄 <b>Тайный Санта</b>\n\nПривет, {escape(user.first_name)}!\n'
            f'{phase}\n👥 Участников: {len(data["participants"])}\n{role}\n\n'
        )
        if participant:
            text += f'<b>Ваши пожелания</b>\n{escape(participant["wishes"])}\n\n'
        else:
            text += 'Запишитесь, расскажите о пожеланиях — и ждите праздничного сюрприза.\n\n'
        return text + 'Выберите действие ↓'

    async def _show_menu(self, update, context, notice=None):
        self._clear_input(context)
        uid = str(update.effective_user.id)
        text = self._menu_text(update.effective_user)
        if notice:
            text = notice + '\n\n' + text
        await self._screen(update, text, get_main_keyboard(self.db.is_admin(uid), self.db.get_participant(uid) is not None))

    async def start(self, update, context):
        await self._show_menu(update, context)

    async def cancel(self, update, context):
        await self._show_menu(update, context, '↩️ Действие отменено.')

    async def handle_button(self, update, context):
        query = update.callback_query
        if update.effective_chat is None or update.effective_chat.type != 'private':
            await query.answer('Откройте личный чат с ботом', show_alert=True)
            return
        await query.answer()
        self._clear_input(context)
        action = query.data or ''
        uid = str(update.effective_user.id)
        if action in {'back_main', 'cancel_action', 'cancel_leave'}:
            await self._show_menu(update, context)
        elif action in {'register', 'change_wishes'}:
            await self._request_wishes(update, context, action)
        elif action == 'list_participants' or action.startswith('participants_page_'):
            raw_page = action.removeprefix('participants_page_')
            page = int(raw_page) if raw_page.isascii() and raw_page.isdecimal() and len(raw_page) < 8 else 0
            await self._participants(update, page)
        elif action == 'my_profile':
            await self._profile(update)
        elif action == 'my_recipient':
            await self._screen(update, self._recipient_text(uid))
        elif action == 'show_stats':
            await self.stats_command(update, context)
        elif action == 'show_help':
            await self.help_command(update, context)
        elif action == 'show_logs' or action.startswith('logs_page_'):
            raw_page = action.removeprefix('logs_page_')
            page = int(raw_page) if raw_page.isascii() and raw_page.isdecimal() and len(raw_page) < 8 else 0
            await self._logs(update, page)
        elif action in {'do_draw', 'send_results', 'reset_draw', 'leave_santa', 'deadmin'}:
            await self._request_action(update, context, action)
        elif action.startswith('confirm_'):
            await self._confirm(update, context, action.removeprefix('confirm_'))
        else:
            await self._show_menu(update, context, 'Эта кнопка устарела. Вот актуальное меню.')

    async def _request_wishes(self, update, context, action):
        uid = str(update.effective_user.id)
        if self.db.is_draw_done():
            await self._screen(update, '🎁 <b>Жеребьёвка уже проведена</b>\n\nМенять пожелания и присоединяться пока нельзя.')
            return
        participant = self.db.get_participant(uid)
        text = '🎁 <b>Пожелания для подарка</b>\n\n'
        if participant:
            text += f'Сейчас записано:\n{escape(participant["wishes"])}\n\n'
        elif action == 'change_wishes':
            await self._screen(update, 'Сначала запишитесь в игру через главное меню.')
            return
        text += 'Что вас порадует? Расскажите об интересах, любимых вещах или идеях подарка.\n\nОтправьте 3–1000 символов. «Назад» или /cancel отменят ввод.'
        context.user_data['awaiting_wishes'] = True
        await self._screen(update, text)

    async def handle_wishes(self, update, context):
        if context.user_data.get('awaiting_admin_code') is not None:
            await self._check_admin_code(update, context)
            return
        if not context.user_data.get('awaiting_wishes'):
            await self._show_menu(update, context, 'Выберите действие в меню, чтобы продолжить.')
            return
        if self.db.is_draw_done():
            self._clear_input(context)
            await self._screen(update, '🎁 Жеребьёвка уже проведена. Изменить пожелания нельзя.')
            return
        wishes = update.message.text.strip()
        valid, error = validate_wishes(wishes)
        if not valid:
            await self._screen(update, f'✏️ {escape(error)}.\n\nПопробуйте ещё раз или нажмите «Назад».')
            return
        user = update.effective_user
        uid = str(user.id)
        existed = self.db.get_participant(uid) is not None
        if not self.db.add_participant(uid, user.username, user.first_name, wishes):
            await self._screen(update, 'Не удалось сохранить пожелания. Попробуйте ещё раз.')
            return
        self._clear_input(context)
        await self._show_menu(update, context, '✅ Пожелания обновлены!' if existed else '🎉 Вы в игре! Пожелания сохранены.')
        if not existed:
            for admin in self.db.get_admin_ids():
                if admin == uid:
                    continue
                try:
                    await context.bot.send_message(
                        chat_id=int(admin),
                        text=f'🎄 <b>Новый участник!</b>\n{person(uid, self.db.get_participant(uid))}\n👥 Всего участников: {len(self.db.get_all_participants())}',
                        parse_mode='HTML', reply_markup=get_back_keyboard(label='🏠 Главное меню'),
                    )
                except TelegramError as exc:
                    logger.warning('Admin notification failed: %s', type(exc).__name__)

    async def _participants(self, update, page):
        items = list(self.db.get_all_participants().items())
        pages = max(1, (len(items) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        page = max(0, min(page, pages - 1))
        text = f'🎄 <b>Список участников</b>\n👥 Всего: {len(items)}\n\n'
        for index, (uid, info) in enumerate(items[page * self.PAGE_SIZE:(page + 1) * self.PAGE_SIZE], page * self.PAGE_SIZE + 1):
            text += f'{index}. {person(uid, info)}\n'
        if not items:
            text += 'Пока никого нет. Станьте первым участником!\n'
        if pages > 1:
            text += f'\nСтраница {page + 1} из {pages}'
        await self._screen(update, text, get_participants_keyboard(page, pages))

    async def _profile(self, update):
        uid = str(update.effective_user.id)
        participant = self.db.get_participant(uid)
        if not participant:
            await self._screen(update, '🎅 Вы пока не участвуете. Запишитесь через главное меню.')
            return
        await self._screen(update, f'🎅 <b>Моё участие</b>\n\n{person(uid, participant)}\n\n<b>Ваши пожелания</b>\n{escape(participant["wishes"])}')

    def _recipient_text(self, uid):
        data = self.db.load_data()
        participant = data['participants'].get(uid)
        recipient = data['participants'].get(participant.get('assigned_to')) if participant else None
        if not participant:
            return '🎁 Чтобы узнать, кому вы дарите подарок, сначала запишитесь в игру.'
        if not data['draw_done'] or not recipient:
            return '⏳ <b>Пока это секрет</b>\n\nАдминистратор ещё не провёл жеребьёвку. Возвращайтесь позже!'
        return f'🎁 <b>Вы дарите подарок</b>\n\n{person(participant["assigned_to"], recipient)}\n\n<b>Пожелания</b>\n{escape(recipient["wishes"])}\n\nПусть подарок станет приятным сюрпризом! 🎄'

    async def stats_command(self, update, context):
        self._clear_input(context)
        uid = str(update.effective_user.id)
        stats = self.db.get_stats()
        phase = 'Проведена ✅' if stats['draw_done'] else 'Ещё впереди ⏳'
        text = f'📊 <b>Статистика игры</b>\n\n👥 Участников: {stats["total_participants"]}\n🎲 Жеребьёвка: {phase}'
        if self.db.is_admin(uid):
            text += f'\n👑 Администраторов: {len(stats["admin_ids"])}'
        if stats['draw_done'] and self.db.get_participant(uid):
            text += '\n\n' + self._recipient_text(uid)
        await self._screen(update, text)

    async def help_command(self, update, context):
        self._clear_input(context)
        text = (
            '❔ <b>Как работает Тайный Санта</b>\n\n'
            '1. Нажмите «Участвовать в Тайном Санте».\n'
            '2. Расскажите, какой подарок вас порадует.\n'
            '3. Дождитесь жеребьёвки — у каждого будет свой получатель.\n'
            '4. Узнайте своего получателя в «Кому я дарю?» и приготовьте сюрприз!\n\n'
            'До жеребьёвки можно менять пожелания и выходить из игры. После — состав фиксируется.\n\n'
            '<b>Команды</b>\n/start — главное меню\n/help — эта справка\n/stats — статистика\n/cancel — отменить ввод\n\n'
            'Администраторов может быть несколько. Они проводят и сбрасывают жеребьёвку, рассылают результаты.'
        )
        if self.db.is_admin(str(update.effective_user.id)):
            text += '\n\n<b>Администратору</b>\n/readmin — получить права по коду\n/deadmin — снять с себя права\n📜 Логи — события игры без пожеланий и назначений получателей.'
        await self._screen(update, text)

    async def _logs(self, update, page=0):
        # Check permissions on every page, including old buttons after /deadmin.
        if not self.db.is_admin(str(update.effective_user.id)):
            await self._screen(update, '🔒 Логи доступны только администраторам.')
            return
        events = self.db.get_events()
        page_size = 8
        pages = max(1, (len(events) + page_size - 1) // page_size)
        page = max(0, min(page, pages - 1))
        text = f'📜 <b>Логи игры</b>\nСобытий: {len(events)} · время UTC\nПожелания, коды и назначения получателей не записываются.\n\n'
        for event in list(reversed(events))[page * page_size:(page + 1) * page_size]:
            stamp = escape(event['at'][:19].replace('T', ' '))
            label = EVENT_NAMES.get(event['kind'], 'Событие игры')
            text += f'<b>{stamp}</b>\n{label}'
            if 'actor_id' in event:
                text += f' · ID <code>{escape(event["actor_id"])}</code>'
            if 'count' in event:
                text += f' · количество: {event["count"]}'
            text += '\n\n'
        if not events:
            text += 'События появятся после обновления. Старые действия не восстанавливаются.\n'
        text += f'Страница {page + 1} из {pages}'
        await self._screen(update, text, get_participants_keyboard(page, pages, prefix='logs_page_'))

    async def _request_action(self, update, context, action):
        uid = str(update.effective_user.id)
        if action == 'leave_santa':
            if self.db.is_draw_done():
                await self._screen(update, '🎁 Жеребьёвка проведена. Сейчас выйти нельзя, чтобы никто не остался без подарка.')
                return
            if not self.db.get_participant(uid):
                await self._screen(update, 'Вы пока не участвуете в игре.')
                return
            text = '🚪 <b>Покинуть Тайного Санту?</b>\n\nВаши пожелания будут удалены. До жеребьёвки можно записаться снова.'
            if self.db.is_admin(uid):
                text += '\n\nВы также снимете с себя права администратора. Остальные администраторы сохранят права; если их нет, права перейдут другому участнику.'
            await self._screen(update, text, get_leave_confirmation_keyboard())
            return
        if not self.db.is_admin(uid):
            await self._screen(update, '🔒 Это действие доступно только администраторам.')
            return
        data = self.db.load_data()
        if action == 'do_draw':
            if data['draw_done']:
                await self._screen(update, '🎲 Жеребьёвка уже проведена. Результаты сохранены.')
                return
            if len(data['participants']) < 2:
                await self._screen(update, '🎲 Для жеребьёвки нужно хотя бы два участника.')
                return
            text = f'🎲 <b>Провести жеребьёвку?</b>\n\nУчастников: {len(data["participants"])}. После жеребьёвки менять состав и пожелания нельзя.'
            target = 'draw'
        elif action in {'send_results', 'reset_draw'}:
            if not data['draw_done']:
                await self._screen(update, '⏳ Сначала проведите жеребьёвку.')
                return
            text = (f'📤 <b>Разослать результаты?</b>\n\nКаждый из {len(data["participants"])} участников узнает своего получателя подарка и его пожелания. Повторная рассылка отправит те же результаты.'
                    if action == 'send_results' else '🔄 <b>Сбросить жеребьёвку?</b>\n\nТекущие назначения получателей будут удалены. Участники и пожелания сохранятся. Если результаты уже отправлены, предупредите участников о сбросе.')
            target = action
        else:
            text = '👑 <b>Снять с себя права администратора?</b>\n\nВаше участие, пожелания и назначенный получатель подарка сохранятся. Права остальных администраторов останутся.'
            if len(data['admin_ids']) == 1:
                text += '\n\nВы последний администратор. Для дальнейшего управления нужно будет получить права через /readmin.'
            target = 'deadmin'
        await self._screen(update, text, get_confirmation_keyboard(target))

    async def _confirm(self, update, context, action):
        uid = str(update.effective_user.id)
        if action in {'draw', 'send_results', 'reset_draw', 'deadmin', 'leave_admin'} and not self.db.is_admin(uid):
            await self._screen(update, '🔒 Это действие доступно только администраторам.')
            return
        if action in {'leave', 'leave_admin'}:
            if self.db.is_draw_done():
                await self._screen(update, '🎁 Жеребьёвка уже проведена. Покинуть игру нельзя.')
                return
            if self.db.remove_participant(uid):
                await self._show_menu(update, context, '✅ Вы вышли из игры. До жеребьёвки можно вернуться!')
            else:
                await self._screen(update, 'Не удалось выйти из игры. Возможно, вы уже вышли.')
        elif action == 'draw':
            try:
                assignments = self.db.perform_draw(actor_id=uid)
            except ValueError as exc:
                await self._screen(update, f'🎲 {escape(str(exc))}')
                return
            await self._show_menu(update, context, f'🎉 Получатели подарков определены! Участников: {len(assignments)}. Теперь можно разослать результаты.')
        elif action == 'send_results':
            if not self.db.is_draw_done():
                await self._screen(update, '⏳ Сначала проведите жеребьёвку.')
                return
            await self._screen(update, '📤 Отправляю результаты участникам…')
            self.db.record_event('broadcast_started', uid)
            sent, failed = await self._send_results_to_all(context)
            self.db.record_event('results_delivered', uid, sent)
            self.db.record_event('results_failed', uid, failed)
            await self._screen(update, f'📬 <b>Рассылка завершена</b>\n\n✅ Доставлено: {sent}\n⚠️ Не доставлено: {failed}\n\nЕсли сообщение не дошло, участник может открыть «Кому я дарю?» в меню.')
        elif action == 'reset_draw':
            if self.db.reset_draw(actor_id=uid):
                await self._show_menu(update, context, '🔄 Жеребьёвка сброшена. Участники и пожелания сохранены.')
            else:
                await self._screen(update, 'Не удалось сохранить сброс жеребьёвки. Попробуйте ещё раз.')
        elif action == 'deadmin':
            if self.db.remove_admin(uid):
                await self._show_menu(update, context, '✅ Права администратора сняты. Ваше участие сохранено.')
            else:
                await self._screen(update, 'Не удалось снять права. Попробуйте ещё раз.')
        else:
            await self._show_menu(update, context, 'Эта кнопка устарела.')

    async def deadmin(self, update, context):
        self._clear_input(context)
        await self._request_action(update, context, 'deadmin')

    async def readmin(self, update, context):
        self._clear_input(context)
        if not Config.READMIN_CODE:
            await self._screen(update, '🔒 Восстановление прав пока не настроено. Обратитесь к владельцу бота.')
            return
        if self.db.is_admin(str(update.effective_user.id)):
            await self._show_menu(update, context, '👑 У вас уже есть права администратора.')
            return
        if time.monotonic() < context.user_data.get('admin_code_locked_until', 0):
            await self._screen(update, '⏳ Слишком много попыток. Попробуйте через несколько минут.')
            return
        context.user_data['awaiting_admin_code'] = time.monotonic()
        await self._screen(update, '🔐 <b>Права администратора</b>\n\nОтправьте код следующим сообщением в течение 2 минут.\n\n«Назад» или /cancel отменят ввод.')

    async def _check_admin_code(self, update, context):
        now = time.monotonic()
        pending = context.user_data.get('awaiting_admin_code')
        if pending is None or now - pending > self.CODE_TIMEOUT:
            self._clear_input(context)
            await self._screen(update, '⌛ Время ввода истекло. Запустите /readmin ещё раз.')
            return
        if now < context.user_data.get('admin_code_locked_until', 0):
            self._clear_input(context)
            await self._screen(update, '⏳ Слишком много попыток. Попробуйте через несколько минут.')
            return
        try:
            await update.message.delete()
        except TelegramError:
            pass
        if not Config.READMIN_CODE or not compare_digest(update.message.text.strip().encode(), Config.READMIN_CODE.encode()):
            self.db.record_event('recovery_failed', str(update.effective_user.id))
            started = context.user_data.get('admin_code_window', 0)
            attempts = context.user_data.get('admin_code_attempts', 0) if now - started < self.CODE_COOLDOWN else 0
            if not attempts:
                context.user_data['admin_code_window'] = now
            attempts += 1
            context.user_data['admin_code_attempts'] = attempts
            if attempts >= self.CODE_ATTEMPTS:
                self.db.record_event('recovery_locked', str(update.effective_user.id))
                context.user_data['admin_code_locked_until'] = now + self.CODE_COOLDOWN
                self._clear_input(context)
                await self._screen(update, '🔒 Пять неверных попыток. Ввод заблокирован на 5 минут.')
            else:
                await self._screen(update, f'🔐 Код не подошёл. Осталось попыток: {self.CODE_ATTEMPTS - attempts}.\n\nПопробуйте ещё раз или нажмите «Назад».')
            return
        if not self.db.add_admin(str(update.effective_user.id)):
            await self._screen(update, 'Не удалось сохранить права. Попробуйте ещё раз.')
            return
        for key in ('admin_code_attempts', 'admin_code_window', 'admin_code_locked_until'):
            context.user_data.pop(key, None)
        await self._show_menu(update, context, '👑 Готово! Вы администратор. Права остальных администраторов сохранены.')

    async def _send_results_to_all(self, context):
        sent = failed = 0
        for uid in self.db.get_all_participants():
            try:
                kwargs = dict(chat_id=int(uid), text=self._recipient_text(uid), parse_mode='HTML', reply_markup=get_back_keyboard(label='🏠 Главное меню'))
                try:
                    await context.bot.send_message(**kwargs)
                except RetryAfter as exc:
                    delay = exc.retry_after.total_seconds() if hasattr(exc.retry_after, 'total_seconds') else exc.retry_after
                    await asyncio.sleep(delay + 0.1)
                    await context.bot.send_message(**kwargs)
                sent += 1
                self.db.record_event('result_sent', uid)
            except Exception as exc:
                failed += 1
                self.db.record_event('result_failed', uid)
                logger.warning('Result delivery failed for %s: %s', uid, type(exc).__name__)
            await asyncio.sleep(0.05)
        return sent, failed
