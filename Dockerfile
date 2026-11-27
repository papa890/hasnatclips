# Hasnat Gujjar — downloader server (real cutter)
# Python + yt-dlp + ffmpeg + node, stdlib-only web server.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg nodejs \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY downloader.py hasnat_gujjar_clipper.py ./
RUN mkdir -p jobs
EXPOSE 8000
CMD ["sh", "-c", "python3 downloader.py --host 0.0.0.0 --port ${PORT:-8000}"]
