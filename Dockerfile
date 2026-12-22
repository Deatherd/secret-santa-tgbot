ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Копируем зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копируем код
COPY bot/ ./bot/
RUN mkdir -p /app/data && chown 1000:1000 /app/data

USER 1000:1000

# Создаем том для данных
VOLUME /app/data

# Запускаем бота
CMD ["python", "-m", "bot.main"]
