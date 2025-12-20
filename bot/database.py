import json
import os
from typing import Dict, List, Optional
from datetime import datetime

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
                    return json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                print(f"Ошибка загрузки данных: {e}")
        
        return {
            "participants": {},
            "admin_id": None,
            "draw_done": False,
            "created_at": datetime.now().isoformat(),
            "last_modified": datetime.now().isoformat()
        }
    
    def save_data(self, data: Dict) -> bool:
        """Сохраняет данные в файл"""
        try:
            data["last_modified"] = datetime.now().isoformat()
            with open(self.file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except IOError as e:
            print(f"Ошибка сохранения данных: {e}")
            return False
    
    def add_participant(self, user_id: str, username: str, 
                       first_name: str, wishes: str) -> bool:
        """Добавляет участника"""
        data = self.load_data()
        
        data["participants"][user_id] = {
            "username": username or first_name,
            "first_name": first_name,
            "wishes": wishes,
            "assigned_to": None,
            "joined_at": datetime.now().isoformat()
        }
        
        # Первый участник становится администратором
        if not data["admin_id"]:
            data["admin_id"] = user_id
        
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
        return data.get("admin_id") == user_id
    
    def is_draw_done(self) -> bool:
        """Проверяет, проведена ли жеребьевка"""
        data = self.load_data()
        return data.get("draw_done", False)
    
    def perform_draw(self) -> Dict[str, str]:
        """Проводит жеребьевку и возвращает распределение"""
        data = self.load_data()
        participants = data["participants"]
        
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
        self.save_data(data)
        
        return assignments
    
    def reset_draw(self) -> bool:
        """Сбрасывает результаты жеребьевки"""
        data = self.load_data()
        data["draw_done"] = False
        for uid in data["participants"]:
            data["participants"][uid]["assigned_to"] = None
        return self.save_data(data)
    
    def get_stats(self) -> Dict:
        """Возвращает статистику"""
        data = self.load_data()
        participants = data["participants"]
        
        return {
            "total_participants": len(participants),
            "draw_done": data.get("draw_done", False),
            "admin_id": data.get("admin_id"),
            "created_at": data.get("created_at"),
            "last_modified": data.get("last_modified")
        }

    def remove_participant(self, user_id: str) -> bool:
        """Удаляет участника"""
        data = self.load_data()
        
        if user_id not in data["participants"]:
            return False
        
        # Удаляем пользователя
        del data["participants"][user_id]
        
        # Если это был администратор и есть другие участники
        if data.get("admin_id") == user_id and data["participants"]:
            # Назначаем нового администратора (первого в списке)
            new_admin_id = next(iter(data["participants"]))
            data["admin_id"] = new_admin_id
        
        # Если участников не осталось, сбрасываем администратора
        if not data["participants"]:
            data["admin_id"] = None
            data["draw_done"] = False
        
        return self.save_data(data)