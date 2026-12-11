FROM python:3.12-slim
WORKDIR /app
# optional: album-cover colours for the AirPlay visualizer (skipped where no wheel exists; everything else works)
RUN pip install --no-cache-dir --only-binary=:all: pillow || echo "no Pillow here: album colours off"
COPY gamedaylights ./gamedaylights
ENV GAMEDAYLIGHTS_DATA=/data PORT=8080 PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8080
CMD ["python", "-m", "gamedaylights", "serve"]
