FROM python:3.11-slim

WORKDIR /app

# Устанавливаем системные зависимости
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Копируем зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копируем код
COPY bot/ ./bot/
COPY data/ ./data/

# Создаем том для данных
VOLUME /app/data

# Запускаем бота
CMD ["python", "-m", "bot.main"]