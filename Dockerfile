FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt google-cloud-storage==3.18.2
COPY scout/ ./scout/
COPY examples/pilot.json ./examples/pilot.json
COPY cloud_entry.py .
USER 65534:65534
RUN python3 -c 'import subprocess; from scout.storage import ffmpeg; subprocess.run([ffmpeg(), "-version"], check=True)'
ENTRYPOINT ["python3", "cloud_entry.py"]
