FROM python:3.12-slim
WORKDIR /app
COPY . /app/
RUN groupadd --system --gid 10001 officeclass \
 && useradd --system --uid 10001 --gid officeclass --home-dir /app officeclass \
 && mkdir -p /data \
 && chown -R officeclass:officeclass /data /app
USER officeclass
ENV OFFICE_HOST=0.0.0.0
ENV OFFICE_PORT=8000
ENV OFFICE_DATA_DIR=/data
EXPOSE 8000
CMD ["python", "server.py"]
