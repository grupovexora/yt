FROM denoland/deno:bin AS deno
FROM python:3.12-slim
COPY --from=deno /deno /usr/local/bin/deno
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir "yt-dlp[default]" && useradd -m play
WORKDIR /app
COPY server.py ./
COPY public ./public
USER play
ENV BIND=0.0.0.0
CMD ["python","server.py"]
