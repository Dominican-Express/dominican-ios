#!/usr/bin/env bash
# Muestrea la máquina durante la prueba de carga, en el servidor que la corre:
#   ./stress/sample.sh results/run.csv [segundos entre muestras, 30]
# Una fila por contenedor y muestra: hora, contenedor, CPU %, memoria (MiB) y,
# para toda la máquina, temperatura de la CPU (°C) y frecuencia media (MHz),
# para distinguir una base que se hace lenta de una CPU que se calienta.
# Cada 4 muestras añade el retraso del grupo `ledger` en Kafka (lag) y el
# tamaño en disco de los dos volúmenes. Ctrl-C para parar.
set -u
OUT=${1:?usage: sample.sh out.csv [interval]}
EVERY=${2:-30}
P=dxstress
mkdir -p "$(dirname "$OUT")"
[ -s "$OUT" ] || echo "ts,container,cpu_pct,mem_mib,temp_c,mhz,lag,surreal_kib,kafka_kib" > "$OUT"
n=0
while true; do
  ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  temp=$(sensors 2>/dev/null | awk '/Tctl|Tdie/ {gsub(/[^0-9.]/,"",$2); print $2; exit}')
  mhz=$(awk '/cpu MHz/ {s+=$4; n++} END {if (n) printf "%.0f", s/n}' /proc/cpuinfo)
  lag="" ; sk="" ; kk=""
  if [ $((n % 4)) -eq 0 ]; then
    lag=$(docker exec ${P}-kafka-1 /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 \
          --describe --group ledger 2>/dev/null | awk '$6 ~ /^[0-9]+$/ {s+=$6} END {print s+0}')
    sk=$(docker run --rm -v ${P}_surreal-data:/d busybox du -sk /d 2>/dev/null | cut -f1)
    kk=$(docker run --rm -v ${P}_kafka-data:/d busybox du -sk /d 2>/dev/null | cut -f1)
  fi
  docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' \
    | grep "^${P}-" | while IFS=, read -r name cpu mem; do
        used=${mem%% /*}
        mib=$(echo "$used" | awk '/GiB/ {printf "%.0f", $1*1024; next} /MiB/ {printf "%.0f", $1; next} /KiB|kB/ {printf "%.1f", $1/1024; next} {print 0}')
        echo "$ts,$name,${cpu%\%},$mib,$temp,$mhz,$lag,$sk,$kk"
      done >> "$OUT"
  n=$((n + 1))
  sleep "$EVERY"
done
