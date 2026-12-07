FROM python:3.12-slim
WORKDIR /app
COPY gamedaylights ./gamedaylights
ENV GAMEDAYLIGHTS_DATA=/data PORT=8080 PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8080
CMD ["python", "-m", "gamedaylights", "serve"]
