FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg
# YOLOX (licencia Apache 2.0): dice si hay alguien en la imagen.
ADD https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx /modelos/
RUN echo "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7  /modelos/yolox_tiny.onnx" | sha256sum -c
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Un solo proceso: comparte la sesión de EZVIZ. Cada vídeo del terreno ocupa un hilo.
CMD ["sh", "-c", "python manage.py migrate -v0 && python manage.py crear_usuario && exec gunicorn camaras.wsgi -b 0.0.0.0:8000 -k gthread --threads 8"]
