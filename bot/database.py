import json
import os
import tempfile
from typing import Dict, List, Optional
from datetime import datetime, timezone

EVENT_NAMES = {
    'bot_started': 'Бот запущен',
    'participant_joined': 'Участник записался в игру',
    'wishes_updated': 'Участник обновил пожелания (текст скрыт)',
    'participant_left': 'Участник вышел из игры',
    'admin_added': 'Выданы права администратора',
    'admin_removed': 'Сняты права администратора',
    'draw_done': 'Жеребьёвка проведена (получатели скрыты)',
    'draw_reset': 'Жеребьёвка сброшена',
    'broadcast_started': 'Начата рассылка результатов',
    'results_delivered': 'Результаты доставлены',
    'results_failed': 'Результаты не доставлены',
    'result_sent': 'Участнику доставлен результат (получатель скрыт)',
    'result_failed': 'Не удалось доставить результат участнику',
    'recovery_failed': 'Введён неверный код восстановления',
    'recovery_locked': 'Ввод кода временно заблокирован',
}

class SecretSantaDatabase:
    """Класс для работы с данными Тайного Санты"""
    
    def __init__(self, file_path: str):
        self.file_path = file_path
        self._ensure_data_directory()
    
    def _ensure_data_directory(self):
        """Создает директорию для данных, если ее нет"""
        directory = os.path.dirname(self.file_path)
        if directory and not os.path.exists(directory):
            os.makedirs(directory)
    
    def load_data(self) -> Dict:
        """Загружает данные из файла"""
        if os.path.exists(self.file_path):
            try:
                with open(self.file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if 'admin_ids' not in data:
                    data['admin_ids'] = [str(data['admin_id'])] if data.get('admin_id') else []
                data['admin_ids'] = list(dict.fromkeys(str(uid) for uid in data['admin_ids']))
                data.setdefault('events', [])
                return data
            except (json.JSONDecodeError, IOError) as e:
                raise RuntimeError("Не удалось прочитать данные игры; файл сохранён без изменений") from e
        
        return {
            "participants": {},
            "admin_id": None,
            "admin_ids": [],
            "events": [],
            "draw_done": False,
            "created_at": datetime.now().isoformat(),
            "last_modified": datetime.now().isoformat()
        }
    
    def save_data(self, data: Dict) -> bool:
        """Сохраняет данные в файл"""
        temporary_path = None
        try:
            # Keep the legacy primary-admin field readable by older tooling.
            data['admin_id'] = next(iter(data['admin_ids']), None)
            data["last_modified"] = datetime.now().isoformat()
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                             dir=os.path.dirname(self.file_path) or '.',
                                             delete=False) as f:
                temporary_path = f.name
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary_path, self.file_path)
            return True
        except IOError as e:
            print(f"Ошибка сохранения данных: {e}")
            return False
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.unlink(temporary_path)
    
    def add_participant(self, user_id: str, username: str, 
                       first_name: str, wishes: str) -> bool:
        """Добавляет участника"""
        data = self.load_data()
        if data.get("draw_done"):
            return False
        first_participant = not data['participants']
        existed = user_id in data['participants']
        
        data["participants"][user_id] = {
            "username": username,
            "first_name": first_name,
            "wishes": wishes,
            "assigned_to": None,
            "joined_at": data['participants'].get(user_id, {}).get('joined_at', datetime.now().isoformat())
        }
        
        # Первый участник становится администратором
        if first_participant and not data["admin_ids"]:
            data["admin_ids"] = [user_id]
            self._append_event(data, 'admin_added', user_id)
        self._append_event(data, 'wishes_updated' if existed else 'participant_joined', user_id)
        
        return self.save_data(data)
    
    def get_participant(self, user_id: str) -> Optional[Dict]:
        """Получает информацию об участнике"""
        data = self.load_data()
        return data["participants"].get(user_id)
    
    def get_all_participants(self) -> Dict:
        """Получает всех участников"""
        data = self.load_data()
        return data["participants"]
    
    def is_admin(self, user_id: str) -> bool:
        """Проверяет, является ли пользователь администратором"""
        data = self.load_data()
        return user_id in data['admin_ids']

    def get_admin_ids(self) -> List[str]:
        return self.load_data()['admin_ids']

    @staticmethod
    def _append_event(data, kind, actor_id=None, count=None):
        """Whitelist-only metadata: never accept wishes, pairs, codes or raw text."""
        if kind not in EVENT_NAMES:
            raise ValueError('Unknown event type')
        event = {'kind': kind, 'at': datetime.now(timezone.utc).isoformat()}
        if actor_id is not None:
            event['actor_id'] = str(int(actor_id))
        if count is not None:
            event['count'] = int(count)
        data.setdefault('events', []).append(event)

    def record_event(self, kind, actor_id=None, count=None):
        data = self.load_data()
        self._append_event(data, kind, actor_id, count)
        return self.save_data(data)

    def get_events(self):
        return self.load_data()['events']

    def add_admin(self, user_id: str) -> bool:
        """Добавляет администратора без изменения участников и жеребьёвки."""
        data = self.load_data()
        if user_id in data['admin_ids']:
            return True
        data['admin_ids'].append(user_id)
        self._append_event(data, 'admin_added', user_id)
        return self.save_data(data)

    def remove_admin(self, user_id: str) -> bool:
        """Снимает права только у выбранного пользователя, не меняя участие."""
        data = self.load_data()
        if user_id not in data['admin_ids']:
            return False
        data['admin_ids'].remove(user_id)
        self._append_event(data, 'admin_removed', user_id)
        return self.save_data(data)
    
    def is_draw_done(self) -> bool:
        """Проверяет, проведена ли жеребьевка"""
        data = self.load_data()
        return data.get("draw_done", False)
    
    def perform_draw(self, actor_id=None) -> Dict[str, str]:
        """Проводит жеребьевку и возвращает распределение"""
        data = self.load_data()
        participants = data["participants"]
        if data.get("draw_done"):
            raise ValueError("Жеребьевка уже проведена")
        
        if len(participants) < 2:
            raise ValueError("Нужно как минимум 2 участника")
        
        user_ids = list(participants.keys())
        shuffled_ids = user_ids.copy()
        
        # Гарантируем, что никто не выберет себя
        import random
        attempts = 0
        while True:
            random.shuffle(shuffled_ids)
            valid = True
            for i in range(len(user_ids)):
                if user_ids[i] == shuffled_ids[i]:
                    valid = False
                    break
            if valid or attempts > 100:
                break
            attempts += 1
        
        if not valid:
            raise ValueError("Не удалось провести жеребьевку")
        
        # Сохраняем результаты
        assignments = {}
        for i, uid in enumerate(user_ids):
            assigned_id = shuffled_ids[i]
            data["participants"][uid]["assigned_to"] = assigned_id
            assignments[uid] = assigned_id
        
        data["draw_done"] = True
        self._append_event(data, 'draw_done', actor_id, len(assignments))
        if not self.save_data(data):
            raise ValueError("Не удалось сохранить результаты жеребьевки")
        
        return assignments
    
    def reset_draw(self, actor_id=None) -> bool:
        """Сбрасывает результаты жеребьевки"""
        data = self.load_data()
        data["draw_done"] = False
        for uid in data["participants"]:
            data["participants"][uid]["assigned_to"] = None
        self._append_event(data, 'draw_reset', actor_id)
        return self.save_data(data)
    
    def get_stats(self) -> Dict:
        """Возвращает статистику"""
        data = self.load_data()
        participants = data["participants"]
        
        return {
            "total_participants": len(participants),
            "draw_done": data.get("draw_done", False),
            "admin_id": data.get("admin_id"),
            "admin_ids": data['admin_ids'],
            "created_at": data.get("created_at"),
            "last_modified": data.get("last_modified")
        }

    def remove_participant(self, user_id: str) -> bool:
        """Удаляет участника"""
        data = self.load_data()
        if data.get("draw_done"):
            return False
        
        if user_id not in data["participants"]:
            return False
        
        # Удаляем пользователя
        del data["participants"][user_id]
        self._append_event(data, 'participant_left', user_id)
        
        # Если это был администратор и есть другие участники
        if user_id in data['admin_ids']:
            data['admin_ids'].remove(user_id)
            self._append_event(data, 'admin_removed', user_id)
            if not data['admin_ids'] and data['participants']:
                data['admin_ids'].append(next(iter(data['participants'])))
                self._append_event(data, 'admin_added', data['admin_ids'][0])
        
        # Если участников не осталось, сбрасываем администратора
        if not data["participants"]:
            data["draw_done"] = False
        
        return self.save_data(data)
