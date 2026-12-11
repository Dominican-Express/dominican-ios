#!/usr/bin/env python3
"""Consume el topic `payments` y aplica cada pago en SurrealDB.

    uv run --with confluent-kafka python3 db/demo/stream_consumer.py [--sweep 2]

Orden de cada mensaje (modo `safe`, el bueno):
    1. fn::stream_apply en SurrealDB: pago + apunte del id, en una transacción
    2. solo con el OK, confirmar el offset en Kafka
Si el proceso muere entre 1 y 2, Kafka vuelve a entregar el mensaje y
fn::stream_apply lo reconoce por su id: no se cobra dos veces.

Dos modos MALOS, para que la prueba (stream_test.py) tenga algo que detectar:
    no-dedup      paga con fn::transfer sin apuntar el id → un fallo entre 1 y 2
                  cobra el pago dos veces
    commit-first  confirma el offset ANTES de pagar → un fallo entre medias
                  pierde el pago
--crash-after N simula ese fallo: el proceso muere en el mensaje N, en el
peor momento de cada modo.

Un mensaje que no se puede leer (no es JSON, le falta un campo, importe mal
escrito) va al topic `payments-dlq` con el motivo en una cabecera, se confirma
y se sigue: sin eso, al arrancar otra vez Kafka lo devolvería y el consumidor
se pararía en él para siempre, con toda la partición detrás.

--sweep S lanza el barrido de anillos (fn::detect_rings) cada S segundos, en un
hilo aparte con su propia conexión. Antes iba en el bucle de consumo y lo
paraba: en el servidor, con 3.000 transferencias, cada barrido tardaba 1,4 s y
se lanzaba cada 2 s, y el retraso medio de los pagos subió de 44 a 336 ms en
cinco minutos. Es idempotente (INSERT IGNORE): repetirlo no duplica alertas.
Los detectores en línea (ráfaga, viaje imposible) ya saltan dentro de cada pago.

Grupo de consumidores `ledger`: si arrancas dos, Kafka les reparte las
particiones. Como la clave es la cuenta de origen, los pagos de una misma
cuenta los procesa siempre el mismo consumidor y en orden.
"""
import argparse
import json
import os
import sys
import threading
import time

from confluent_kafka import Consumer, KafkaError, KafkaException, Producer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stream_common import DLQ, KAFKA, PAYMENTS, Surreal, acc, at_literal, money, parse  # noqa: E402


def apply(db, mode, m, source):
    """Devuelve (estado, motivo, repetido)."""
    if mode == "no-dedup":
        try:
            db.last(f"RETURN fn::transfer({acc(m['from'])}, {acc(m['to'])}, "
                    f"{money(m['amount'])}, {json.dumps(m['kind'])});")
            return "done", None, False
        except RuntimeError as e:
            return "rejected", str(e)[:60], False
    r = db.last(f"RETURN fn::stream_apply({json.dumps(m['id'])}, {acc(m['from'])}, "
                f"{acc(m['to'])}, {money(m['amount'])}, {json.dumps(m['kind'])}, {json.dumps(source)}, "
                f"{at_literal(m)});")
    return r["status"], r.get("reason"), r["duplicate"]


def sweeper(every, log):
    """El barrido de anillos, fuera del camino de los pagos: si tarda, el
    consumidor sigue aplicando mensajes mientras tanto."""
    db, rings = None, None
    while True:
        start = time.time()
        try:
            if db is None:
                db = Surreal()
            n = db.last("RETURN fn::detect_rings(5);")
            took = time.time() - start
            if n != rings or took > every:
                # Un barrido más largo que su periodo es el primer aviso de que
                # la ventana tiene demasiadas transferencias (db/stress/STRESS.md).
                log(f"      ring sweep: {n} accounts in rings ({took * 1000:.0f} ms"
                    f"{', longer than its period' if took > every else ''})")
                rings = n
        except Exception as e:             # noqa: BLE001
            # Cualquier error, no solo los de SurrealDB: un barrido de más de
            # 60 s da TimeoutError, que no es RuntimeError, y antes mataba este
            # hilo en silencio mientras los pagos seguían (prueba de carga,
            # 2026-12-11). La conexión puede quedar a medias: se abre otra.
            log(f"      ring sweep failed after {time.time() - start:.0f} s: {type(e).__name__} {str(e)[:80]}")
            # Conexión nueva en el siguiente intento, y una pausa: si el
            # servidor sigue con la consulta abandonada, relanzarla al momento
            # las apilaría.
            db = None
            time.sleep(max(every, 30))
            continue
        time.sleep(max(0.0, every - (time.time() - start)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default=PAYMENTS)
    ap.add_argument("--group", default="ledger")
    ap.add_argument("--mode", choices=["safe", "no-dedup", "commit-first"], default="safe")
    ap.add_argument("--crash-after", type=int, default=0)
    ap.add_argument("--until-idle", type=float, default=0,
                    help="salir tras S segundos sin mensajes (0: no salir nunca)")
    ap.add_argument("--sweep", type=float, default=0)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--commit-every", type=int, default=1,
                    help="safe: confirmar el offset cada N mensajes (y al quedarse sin mensajes). "
                         "Es seguro porque fn::stream_apply descarta las copias; si cae, Kafka "
                         "repite como mucho N mensajes")
    ap.add_argument("--stats", type=float, default=0, help="imprimir mensajes/s cada S segundos")
    a = ap.parse_args()

    db = Surreal()
    c = Consumer({"bootstrap.servers": KAFKA, "group.id": a.group,
                  # el offset se confirma a mano, después de pagar
                  "enable.auto.commit": False,
                  # un grupo nuevo empieza por el principio del topic
                  "auto.offset.reset": "earliest",
                  # si un consumidor muere sin despedirse, el grupo tarda esto
                  # en darlo por muerto y repartir sus particiones (45 s por
                  # defecto; 6 s es el mínimo del broker)
                  "session.timeout.ms": 6000, "heartbeat.interval.ms": 2000})
    # El reloj de inactividad empieza cuando el grupo nos da particiones. Tras
    # una caída, el grupo espera a dar por muerto al consumidor anterior
    # (session.timeout.ms) antes de repartir: hasta entonces no llega nada y
    # no por eso el topic está vacío.
    assigned = []
    # Antes de perder particiones en un reparto, confirmar lo ya aplicado: si
    # no, el consumidor que las reciba repite esos mensajes (sin daño, pero
    # sin necesidad).
    c.subscribe([a.topic], on_assign=lambda _c, parts: assigned.append(time.time()),
                on_revoke=lambda _c, parts: commit_all(revoking=True))
    dlq = Producer({"bootstrap.servers": KAFKA, "acks": "all", "enable.idempotence": True})
    log = (lambda *_: None) if a.quiet else (lambda s: print(s, flush=True))
    log(f"consuming {a.topic} as group {a.group} ({a.mode}); Ctrl-C to stop")

    seen = uncommitted = 0
    idle_since = last_stats = time.time()
    stats_seen = 0

    def commit_all(revoking=False):
        # Sin `message`: confirma la posición de todas las particiones
        # asignadas, que es justo detrás del último mensaje ya aplicado.
        nonlocal uncommitted
        if not uncommitted:
            return
        try:
            c.commit(asynchronous=False)
        except KafkaException as e:
            # Tras un reparto, las particiones nuevas pueden no tener nada que
            # confirmar. Y si estamos perdiendo las particiones, que falle la
            # confirmación solo significa que el siguiente repetirá algunos
            # mensajes, y fn::stream_apply los descarta. Lo demás sí importa.
            if e.args[0].code() != KafkaError._NO_OFFSET and not revoking:
                raise
            log(f"      offset commit skipped: {e.args[0].str()}")
        finally:
            uncommitted = 0

    if a.sweep:
        threading.Thread(target=sweeper, args=(a.sweep, log), daemon=True).start()
    try:
        while True:
            msg = c.poll(0.5)
            now = time.time()
            if a.stats and now - last_stats >= a.stats:
                print(f"      {(seen - stats_seen) / (now - last_stats):.0f} msg/s, {seen} in total", flush=True)
                last_stats, stats_seen = now, seen
            if msg is None:
                commit_all()
                if a.until_idle and assigned and now - max(idle_since, assigned[-1]) >= a.until_idle:
                    break
                continue
            if msg.error():
                # Solo los errores fatales paran el consumidor; los demás
                # (broker caído un momento, topic que aún no existe) los
                # reintenta la propia librería.
                if msg.error().fatal():
                    raise RuntimeError(msg.error())
                if msg.error().code() != KafkaError._PARTITION_EOF:
                    log(f"      kafka: {msg.error().str()}")
                continue
            idle_since = now
            seen += 1
            source = f"{msg.topic()}/{msg.partition()}@{msg.offset()}"
            try:
                m = parse(msg.value())
            except ValueError as e:
                dlq.produce(DLQ, key=msg.key(), value=msg.value(),
                            headers={"reason": str(e), "source": source})
                # Sin la copia en la cola no se confirma: el mensaje se perdería.
                if dlq.flush(10):
                    raise RuntimeError(f"could not write to {DLQ}")
                c.commit(message=msg, asynchronous=False)
                log(f"p{msg.partition()}@{msg.offset():<4} malformed ({e}), sent to {DLQ}")
                continue

            if a.mode == "commit-first":
                c.commit(message=msg, asynchronous=False)
                if seen == a.crash_after:
                    os._exit(3)          # confirmado y sin pagar: se pierde
            status, reason, dup = apply(db, a.mode, m, source)
            if a.mode != "commit-first":
                if seen == a.crash_after:
                    os._exit(3)          # pagado y sin confirmar: vuelve a llegar
                if a.commit_every <= 1:
                    c.commit(message=msg, asynchronous=False)
                else:
                    uncommitted += 1
                    if uncommitted >= a.commit_every:
                        commit_all()

            what = "duplicate, not charged again" if dup else status + (f" ({reason})" if reason else "")
            log(f"p{msg.partition()}@{msg.offset():<4} {m['id']:>16}  {m['from']:>5} -> {m['to']:<5} "
                f"{m['amount']:>8}  {what}")
    except KeyboardInterrupt:
        pass
    finally:
        try:
            commit_all()
        finally:
            c.close()
    log(f"stopped after {seen} messages")


if __name__ == "__main__":
    main()
