FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir pillow   # optional: album-cover colours for the AirPlay visualizer
COPY gamedaylights ./gamedaylights
ENV GAMEDAYLIGHTS_DATA=/data PORT=8080 PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8080
CMD ["python", "-m", "gamedaylights", "serve"]
