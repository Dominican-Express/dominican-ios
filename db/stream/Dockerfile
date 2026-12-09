# Imagen de los scripts del flujo de Kafka: inicialización, productor,
# consumidor, puente de alertas, panel y medición. Una sola imagen para todos:
# cambia el comando, no el código (db/docker-compose.yml).
#
#   docker build -f db/stream/Dockerfile -t dominican-stream db
FROM python:3.12-slim

# Versiones fijas, las mismas con las que se midió (db/STREAMING.md).
RUN pip install --no-cache-dir confluent-kafka==2.16.2 websockets==17.4

WORKDIR /app/db
COPY schema/ schema/
COPY demo/stream_common.py demo/stream_init.py demo/stream_producer.py \
     demo/stream_consumer.py demo/stream_bench.py demo/stream_queries.py demo/stream_test.py \
     demo/alert_bridge.py demo/alert_feed.py demo/01_seed.surql demo/
WORKDIR /app/db/demo
ENV PYTHONUNBUFFERED=1
