import tempfile
import json
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bot.database import SecretSantaDatabase
from bot.handlers import BotHandlers
from bot.config import Config
from bot.main import build_application


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'game.json'
        self.db = SecretSantaDatabase(str(self.path))

    def join(self, uid):
        self.assertTrue(self.db.add_participant(uid, 'user' + uid, 'Name', 'Books'))

    def test_draw_is_bijection_without_self_assignments(self):
        for count in (2, 3, 10, 50):
            with self.subTest(count=count):
                self.path.unlink(missing_ok=True)
                for uid in map(str, range(count)):
                    self.join(uid)
                assignments = self.db.perform_draw()
                self.assertEqual(set(assignments), set(assignments.values()))
                self.assertTrue(all(uid != recipient for uid, recipient in assignments.items()))
                reopened = SecretSantaDatabase(str(self.path))
                self.assertTrue(reopened.is_draw_done())
                for uid, recipient in assignments.items():
                    self.assertEqual(reopened.get_participant(uid)['assigned_to'], recipient)

    def test_draw_blocks_membership_changes_and_repeat(self):
        self.join('1')
        self.join('2')
        self.db.perform_draw()
        original = self.path.read_bytes()
        self.assertFalse(self.db.add_participant('3', 'new', 'New', 'Tea'))
        self.assertFalse(self.db.remove_participant('1'))
        with self.assertRaises(ValueError):
            self.db.perform_draw()
        self.assertEqual(original, self.path.read_bytes())
        self.assertTrue(self.db.reset_draw())
        self.assertFalse(self.db.is_draw_done())
        self.assertTrue(all(p['assigned_to'] is None for p in self.db.get_all_participants().values()))

    def test_admin_transfer_and_last_participant_leave(self):
        self.join('1')
        self.join('2')
        self.assertTrue(self.db.remove_participant('1'))
        self.assertTrue(self.db.is_admin('2'))
        self.assertTrue(self.db.remove_participant('2'))
        self.assertIsNone(self.db.load_data()['admin_id'])

    def test_corrupt_data_cannot_be_silently_overwritten(self):
        self.path.write_text('{broken', encoding='utf-8')
        with self.assertRaises(RuntimeError):
            self.join('1')
        self.assertEqual(self.path.read_text(), '{broken')

    def test_failed_atomic_replace_keeps_previous_data(self):
        self.join('1')
        original = self.path.read_bytes()
        with patch('bot.database.os.replace', side_effect=OSError('test disk error')):
            self.assertFalse(self.db.add_participant('2', 'other', 'Other', 'Tea'))
        self.assertEqual(original, self.path.read_bytes())
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [self.path])

    def test_failed_draw_save_does_not_report_success(self):
        self.join('1')
        self.join('2')
        with patch.object(self.db, 'save_data', return_value=False):
            with self.assertRaises(ValueError):
                self.db.perform_draw()
        self.assertFalse(self.db.is_draw_done())

    def test_legacy_admin_migration_preserves_draw(self):
        self.join('1')
        self.join('2')
        self.db.perform_draw()
        legacy = self.db.load_data()
        legacy.pop('admin_ids')
        self.path.write_text(json.dumps(legacy), encoding='utf-8')
        self.assertTrue(self.db.is_admin('1'))
        self.assertTrue(self.db.add_admin('3'))
        self.assertEqual(self.db.get_admin_ids(), ['1', '3'])
        current = self.db.load_data()
        self.assertEqual(current['participants'], legacy['participants'])
        self.assertTrue(current['draw_done'])
        self.assertEqual(current['created_at'], legacy['created_at'])

    def test_multiple_admins_and_self_removal_preserve_participation(self):
        self.join('1')
        self.join('2')
        self.assertTrue(self.db.add_admin('2'))
        participants = self.db.get_all_participants()
        self.assertTrue(self.db.remove_admin('1'))
        self.assertFalse(self.db.is_admin('1'))
        self.assertTrue(self.db.is_admin('2'))
        self.assertEqual(participants, self.db.get_all_participants())
        self.assertTrue(self.db.remove_admin('2'))
        self.assertFalse(self.db.remove_admin('2'))
        self.assertTrue(self.db.add_participant('1', 'user1', 'Name', 'Updated wishes'))
        self.assertEqual(self.db.get_admin_ids(), [])

    def test_leaving_admin_preserves_others_and_external_admins(self):
        self.join('1')
        self.join('2')
        self.db.add_admin('2')
        self.db.add_admin('3')
        self.db.remove_participant('1')
        self.assertEqual(self.db.get_admin_ids(), ['2', '3'])
        self.db.remove_participant('2')
        self.assertEqual(self.db.get_admin_ids(), ['3'])

    def test_duplicate_admin_is_idempotent(self):
        self.db.add_admin('1')
        self.db.add_admin('1')
        self.assertEqual(self.db.get_admin_ids(), ['1'])

    def test_wish_update_preserves_join_date(self):
        self.join('1')
        joined = self.db.get_participant('1')['joined_at']
        self.db.add_participant('1', None, 'New Name', 'Tea')
        self.assertEqual(joined, self.db.get_participant('1')['joined_at'])


class HandlerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = SecretSantaDatabase(str(Path(self.tmp.name) / 'game.json'))
        self.handlers = BotHandlers(self.db)
        self.context = SimpleNamespace(user_data={}, bot=SimpleNamespace(send_message=AsyncMock()))
        self.user = SimpleNamespace(id=1, username='user', first_name='Name')
        self.query = SimpleNamespace(
            from_user=self.user, message=SimpleNamespace(chat_id=1),
            answer=AsyncMock(), edit_message_text=AsyncMock(), data='register'
        )
        self.update = SimpleNamespace(
            effective_user=self.user, effective_chat=SimpleNamespace(id=1, type='private'),
            message=SimpleNamespace(text='Books', reply_text=AsyncMock(), delete=AsyncMock()), callback_query=self.query
        )

    async def test_registration_requires_button_and_cancel_stops_it(self):
        await self.handlers.handle_wishes(self.update, self.context)
        self.assertIsNone(self.db.get_participant('1'))
        await self.handlers.handle_button(self.update, self.context)
        await self.handlers.cancel(self.update, self.context)
        await self.handlers.handle_wishes(self.update, self.context)
        self.assertIsNone(self.db.get_participant('1'))
        await self.handlers.handle_button(self.update, self.context)
        await self.handlers.handle_wishes(self.update, self.context)
        self.assertEqual(self.db.get_participant('1')['wishes'], 'Books')
        self.assertFalse(self.context.user_data.get('awaiting_wishes'))

    async def test_overlong_wishes_rejected(self):
        self.context.user_data['awaiting_wishes'] = True
        self.update.message.text = 'x' * 1001
        await self.handlers.handle_wishes(self.update, self.context)
        self.assertIsNone(self.db.get_participant('1'))

    async def test_admin_confirmations_check_current_permissions(self):
        self.db.add_participant('2', 'admin', 'Admin', 'Tea')
        self.db.add_participant('1', 'user', 'User', 'Books')
        original = self.db.load_data()
        for action in ('draw', 'reset_draw', 'send_results', 'leave_admin'):
            self.query.data = 'confirm_' + action
            await self.handlers.handle_button(self.update, self.context)
            self.assertEqual(original, self.db.load_data())
        self.context.bot.send_message.assert_not_awaited()

    async def test_stale_leave_confirmation_cannot_change_completed_draw(self):
        self.db.add_participant('1', 'admin', 'Admin', 'Tea')
        self.db.add_participant('2', 'user', 'User', 'Books')
        self.db.perform_draw()
        original = self.db.load_data()
        self.query.data = 'confirm_leave'
        await self.handlers.handle_button(self.update, self.context)
        self.assertEqual(original, self.db.load_data())

    async def test_group_buttons_do_not_reveal_results(self):
        self.update.effective_chat.type = 'group'
        await self.handlers.handle_button(self.update, self.context)
        self.query.edit_message_text.assert_not_awaited()
        self.query.answer.assert_awaited_once()

    async def test_delivery_failure_is_counted(self):
        self.db.add_participant('1', 'admin', 'Admin', 'Tea')
        self.db.add_participant('2', 'user', 'User', 'Books')
        self.db.perform_draw()
        self.context.bot.send_message.side_effect = [None, RuntimeError('blocked')]
        self.assertEqual(await self.handlers._send_results_to_all(self.context), (1, 1))

    async def test_recovery_adds_admin_without_joining_or_replacing_others(self):
        self.db.add_participant('2', 'admin', 'Admin', 'Tea')
        self.db.add_participant('3', 'user', 'User', 'Books')
        self.db.perform_draw()
        participants = self.db.get_all_participants()
        self.update.callback_query = None
        with patch.object(Config, 'READMIN_CODE', 'test-recovery-code'):
            await self.handlers.readmin(self.update, self.context)
            self.update.message.text = 'test-recovery-code'
            await self.handlers.handle_wishes(self.update, self.context)
        self.assertTrue(self.db.is_admin('1'))
        self.assertTrue(self.db.is_admin('2'))
        self.assertIsNone(self.db.get_participant('1'))
        self.assertTrue(self.db.is_draw_done())
        self.assertEqual(participants, self.db.get_all_participants())
        self.update.message.delete.assert_awaited_once()
        self.assertNotIn('awaiting_admin_code', self.context.user_data)

    async def test_recovery_code_without_command_does_not_grant_rights(self):
        self.update.callback_query = None
        self.update.message.text = 'test-recovery-code'
        with patch.object(Config, 'READMIN_CODE', 'test-recovery-code'):
            await self.handlers.handle_wishes(self.update, self.context)
        self.assertFalse(self.db.is_admin('1'))

    async def test_recovery_lockout_survives_start_and_cancel(self):
        self.update.callback_query = None
        with patch.object(Config, 'READMIN_CODE', 'test-recovery-code'):
            await self.handlers.readmin(self.update, self.context)
            self.update.message.text = 'wrong'
            for _ in range(5):
                await self.handlers.handle_wishes(self.update, self.context)
            self.assertNotIn('awaiting_admin_code', self.context.user_data)
            await self.handlers.start(self.update, self.context)
            await self.handlers.cancel(self.update, self.context)
            await self.handlers.readmin(self.update, self.context)
            self.assertNotIn('awaiting_admin_code', self.context.user_data)
            self.update.message.text = 'test-recovery-code'
            await self.handlers.handle_wishes(self.update, self.context)
            self.assertFalse(self.db.is_admin('1'))
            self.context.user_data['admin_code_locked_until'] = time.monotonic() - 1
            self.context.user_data['admin_code_window'] = time.monotonic() - 301
            await self.handlers.readmin(self.update, self.context)
            await self.handlers.handle_wishes(self.update, self.context)
            self.assertTrue(self.db.is_admin('1'))

    async def test_recovery_timeout_and_disabled_code(self):
        self.update.callback_query = None
        with patch.object(Config, 'READMIN_CODE', ''):
            await self.handlers.readmin(self.update, self.context)
            self.assertNotIn('awaiting_admin_code', self.context.user_data)
        with patch.object(Config, 'READMIN_CODE', 'test-recovery-code'):
            await self.handlers.readmin(self.update, self.context)
            self.context.user_data['awaiting_admin_code'] = time.monotonic() - 121
            self.update.message.text = 'test-recovery-code'
            await self.handlers.handle_wishes(self.update, self.context)
            self.assertFalse(self.db.is_admin('1'))

    async def test_back_cancels_both_inputs(self):
        for state in ('awaiting_wishes', 'awaiting_admin_code'):
            self.context.user_data[state] = time.monotonic()
            self.query.data = 'back_main'
            await self.handlers.handle_button(self.update, self.context)
            self.assertNotIn(state, self.context.user_data)
        self.update.callback_query = None
        self.update.message.text = 'test-recovery-code'
        await self.handlers.handle_wishes(self.update, self.context)
        self.assertFalse(self.db.is_admin('1'))
        self.assertIsNone(self.db.get_participant('1'))

    async def test_deadmin_confirmation_removes_only_sender_and_preserves_draw(self):
        self.db.add_participant('1', 'one', 'One', 'Books')
        self.db.add_participant('2', 'two', 'Two', 'Tea')
        self.db.add_admin('2')
        self.db.perform_draw()
        participants = self.db.get_all_participants()
        self.update.callback_query = None
        await self.handlers.deadmin(self.update, self.context)
        self.assertTrue(self.db.is_admin('1'))
        self.update.callback_query = self.query
        self.query.data = 'confirm_deadmin'
        await self.handlers.handle_button(self.update, self.context)
        self.assertFalse(self.db.is_admin('1'))
        self.assertTrue(self.db.is_admin('2'))
        self.assertTrue(self.db.is_draw_done())
        self.assertEqual(participants, self.db.get_all_participants())

    async def test_last_admin_can_deadmin_then_recover(self):
        self.db.add_admin('1')
        self.query.data = 'confirm_deadmin'
        await self.handlers.handle_button(self.update, self.context)
        self.assertEqual(self.db.get_admin_ids(), [])
        self.update.callback_query = None
        with patch.object(Config, 'READMIN_CODE', 'test-recovery-code'):
            await self.handlers.readmin(self.update, self.context)
            self.update.message.text = 'test-recovery-code'
            await self.handlers.handle_wishes(self.update, self.context)
        self.assertTrue(self.db.is_admin('1'))

    async def test_html_escaping_and_pagination(self):
        for uid in map(str, range(25)):
            self.db.add_participant(uid, None, '<Name & friend>', '<b>Books</b> & tea')
        self.query.data = 'participants_page_1'
        await self.handlers.handle_button(self.update, self.context)
        screen = self.query.edit_message_text.call_args.kwargs
        self.assertIn('Страница 2 из 3', screen['text'])
        self.assertNotIn('<Name', screen['text'])
        self.assertIn('&lt;Name &amp; friend&gt;', screen['text'])
        callbacks = [button.callback_data for row in screen['reply_markup'].inline_keyboard for button in row]
        self.assertIn('back_main', callbacks)
        self.assertIn('participants_page_0', callbacks)
        self.assertIn('participants_page_2', callbacks)
        self.query.data = 'my_profile'
        await self.handlers.handle_button(self.update, self.context)
        self.assertIn('&lt;b&gt;Books&lt;/b&gt; &amp; tea', self.query.edit_message_text.call_args.kwargs['text'])

    async def test_old_buttons_remain_supported(self):
        self.db.add_participant('1', 'user', 'Name', 'Books')
        self.db.add_participant('2', 'other', 'Other', 'Tea')
        for action in ('register', 'change_wishes', 'list_participants', 'show_stats', 'do_draw', 'send_results', 'reset_draw', 'leave_santa', 'cancel_action', 'cancel_leave'):
            with self.subTest(action=action):
                self.query.data = action
                await self.handlers.handle_button(self.update, self.context)
                markup = self.query.edit_message_text.call_args.kwargs['reply_markup']
                callbacks = [button.callback_data for row in markup.inline_keyboard for button in row]
                if action not in ('cancel_action', 'cancel_leave'):
                    self.assertIn('back_main', callbacks)

    async def test_both_admins_can_access_draw_confirmation(self):
        self.db.add_participant('1', 'one', 'One', 'Books')
        self.db.add_participant('2', 'two', 'Two', 'Tea')
        self.db.add_admin('2')
        for uid in (1, 2):
            self.user.id = uid
            self.query.data = 'do_draw'
            await self.handlers.handle_button(self.update, self.context)
            markup = self.query.edit_message_text.call_args.kwargs['reply_markup']
            self.assertIn('confirm_draw', [button.callback_data for row in markup.inline_keyboard for button in row])

    async def test_application_registers_private_admin_commands(self):
        from telegram import Update
        with patch.object(Config, 'TELEGRAM_BOT_TOKEN', '123456:TEST'):
            app = build_application(self.db)
        command_handlers = {next(iter(h.commands)): h for h in app.handlers[0] if hasattr(h, 'commands')}
        for command in ('readmin', 'deadmin'):
            for chat_type in ('private', 'group'):
                update = Update.de_json({
                    'update_id': 1,
                    'message': {'message_id': 1, 'date': 1,
                                'chat': {'id': 1, 'type': chat_type},
                                'from': {'id': 1, 'is_bot': False, 'first_name': 'Name'},
                                'text': '/' + command,
                                'entities': [{'type': 'bot_command', 'offset': 0, 'length': len(command) + 1}]}}, app.bot)
                self.assertEqual(bool(command_handlers[command].filters.check_update(update)), chat_type == 'private')

    async def test_player_help_and_stats_hide_admin_details(self):
        self.db.add_admin('2')
        self.update.callback_query = None
        await self.handlers.help_command(self.update, self.context)
        player_help = self.update.message.reply_text.call_args.kwargs['text']
        self.assertNotIn('/readmin', player_help)
        self.assertNotIn('/deadmin', player_help)
        await self.handlers.stats_command(self.update, self.context)
        self.assertNotIn('Администраторов:', self.update.message.reply_text.call_args.kwargs['text'])
        self.db.add_admin('1')
        await self.handlers.help_command(self.update, self.context)
        self.assertIn('/readmin', self.update.message.reply_text.call_args.kwargs['text'])
        await self.handlers.stats_command(self.update, self.context)
        self.assertIn('Администраторов: 2', self.update.message.reply_text.call_args.kwargs['text'])

    async def test_logs_are_admin_only_and_stale_pages_are_denied(self):
        from bot.keyboards import get_main_keyboard
        for role in (False, True):
            keyboard = get_main_keyboard(role, True)
            callbacks = [b.callback_data for row in keyboard.inline_keyboard for b in row]
            self.assertEqual('show_logs' in callbacks, role)
        self.db.add_admin('2')
        for action in ('show_logs', 'logs_page_1'):
            self.query.data = action
            with patch.object(self.db, 'get_events', side_effect=AssertionError('Player must not read logs')):
                await self.handlers.handle_button(self.update, self.context)
            self.assertIn('только администраторам', self.query.edit_message_text.call_args.kwargs['text'])
        self.db.add_admin('1')
        for _ in range(12):
            self.db.record_event('bot_started')
        self.query.data = 'show_logs'
        await self.handlers.handle_button(self.update, self.context)
        self.assertIn('Страница 1 из 2', self.query.edit_message_text.call_args.kwargs['text'])
        self.query.data = 'logs_page_1'
        await self.handlers.handle_button(self.update, self.context)
        self.assertIn('Страница 2 из 2', self.query.edit_message_text.call_args.kwargs['text'])
        self.db.remove_admin('1')
        await self.handlers.handle_button(self.update, self.context)
        self.assertIn('только администраторам', self.query.edit_message_text.call_args.kwargs['text'])

    async def test_event_journal_never_contains_wishes_pairs_or_recovery_code(self):
        self.db.add_participant('1', 'user', 'Name', 'PRIVATE_WISH_ONE')
        self.db.add_participant('2', 'other', 'Other', 'PRIVATE_WISH_TWO')
        self.db.add_participant('2', 'other', 'Other', 'PRIVATE_WISH_CHANGED')
        self.db.perform_draw(actor_id='1')
        await self.handlers._send_results_to_all(self.context)
        self.update.callback_query = None
        self.user.id = 3
        with patch.object(Config, 'READMIN_CODE', 'PRIVATE_RECOVERY_CODE'):
            await self.handlers.readmin(self.update, self.context)
            self.update.message.text = 'PRIVATE_WRONG_CODE'
            await self.handlers.handle_wishes(self.update, self.context)
        events = self.db.get_events()
        encoded = json.dumps(events)
        for secret in ('PRIVATE_WISH', 'PRIVATE_RECOVERY', 'PRIVATE_WRONG', 'assigned_to'):
            self.assertNotIn(secret, encoded)
        for event in events:
            self.assertLessEqual(set(event), {'kind', 'at', 'actor_id', 'count'})
        kinds = {event['kind'] for event in events}
        self.assertTrue({'participant_joined', 'wishes_updated', 'draw_done', 'result_sent', 'recovery_failed'} <= kinds)
        self.user.id = 1
        self.update.callback_query = self.query
        pages = (len(events) + 7) // 8
        for page in range(pages):
            await self.handlers._logs(self.update, page)
            rendered = self.query.edit_message_text.call_args.kwargs['text']
            self.assertNotIn('PRIVATE_', rendered)
            self.assertNotIn('assigned_to', rendered)


if __name__ == '__main__':
    unittest.main()
