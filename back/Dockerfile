FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Un solo proceso: comparte la sesión de EZVIZ. Cada vídeo del terreno ocupa un hilo.
CMD ["sh", "-c", "python manage.py migrate -v0 && python manage.py crear_usuario && exec gunicorn camaras.wsgi -b 0.0.0.0:8000 -k gthread --threads 8"]
