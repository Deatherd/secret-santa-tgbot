import logging
from typing import Optional

def setup_logging(level: str = "INFO") -> logging.Logger:
    """Настройка логирования"""
    log_level = getattr(logging, level.upper())
    
    logging.basicConfig(
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        level=log_level
    )
    # HTTP request URLs contain the Telegram bot token.
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    
    return logging.getLogger(__name__)

def format_participant_list(participants: dict) -> str:
    """Форматирует список участников для отображения"""
    if not participants:
        return "📭 Пока нет участников."
    
    text = "🎄 Список участников:\n\n"
    for uid, info in participants.items():
        status = "✅" if info.get("assigned_to") else "⏳"
        text += f"{status} @{info['username']} ({info['first_name']})\n"
    
    text += f"\nВсего участников: {len(participants)}"
    return text

def validate_wishes(wishes: str) -> tuple[bool, Optional[str]]:
    """Проверяет корректность пожеланий"""
    if not wishes or not wishes.strip():
        return False, "Пожелания не могут быть пустыми"
    
    if len(wishes.strip()) < 3:
        return False, "Пожелания слишком короткие"
    
    if len(wishes) > 1000:
        return False, "Пожелания слишком длинные (максимум 1000 символов)"
    
    return True, None
