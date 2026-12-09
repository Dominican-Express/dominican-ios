#!/usr/bin/env python3
"""Mide la ingesta de punta a punta: productor → Kafka → consumidor → SurrealDB.

    python3 db/demo/stream_init.py                  # base con 2.000 clientes
    python3 db/demo/stream_bench.py                 # ~5 min
    python3 db/demo/stream_bench.py --quick         # menos mensajes, para comprobar que funciona

Dos preguntas distintas, dos medidas:

1. Capacidad: con N mensajes ya esperando en el topic, cuántos por segundo
   aplica el consumidor. Se repite con 1 y 3 consumidores (el topic tiene 3
   particiones) y confirmando el offset en cada mensaje o cada 100.
2. Retraso: a un ritmo fijo, cuánto pasa entre la hora del evento (la pone el
   productor en el mensaje) y la hora en que queda en el libro (`stream_msg.at`).
   Mediana, percentil 95 y máximo.

Cada medida usa un topic y un grupo propios (payments-bench-*), así que no
toca el topic `payments` ni al consumidor de la demo. Los pagos son de verdad
(van al libro): mismos pagadores y cobradores que el productor continuo, sin
fraude plantado. El barrido de anillos va apagado: es trabajo aparte del
consumo y mezclaría las dos cosas.
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time

from confluent_kafka import Producer
from confluent_kafka.admin import AdminClient, NewTopic

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stream_common import KAFKA, Surreal, event_time  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PARTITIONS = int(os.environ.get("KAFKA_PARTITIONS", "3"))


def make_topic(admin, name):
    for f in admin.create_topics([NewTopic(name, num_partitions=PARTITIONS, replication_factor=1)]).values():
        f.result()


def drop_topic(admin, name):
    for f in admin.delete_topics([name]).values():
        try:
            f.result()
        except Exception:  # noqa: BLE001
            pass


def traffic(rng, customers):
    # Los mismos pagadores y cobradores que stream_producer.py live, sin tocar
    # las cuentas reservadas para los anillos.
    half = customers // 2
    rings = max(0, min(100, (customers - half) // 6)) * 3
    src = f"c{rng.randint(1, half):05d}"
    dst = f"c{rng.randint(half + 1, customers - rings):05d}"
    return src, dst, f"{rng.randint(5, 79)}.{rng.randint(0, 99):02d}"


def applied(db, topic):
    return db.last(f"RETURN count(SELECT id FROM stream_msg WHERE string::starts_with(source, '{topic}/'));")


def consumers(topic, group, n, commit_every, idle=4):
    cmd = [sys.executable, os.path.join(HERE, "stream_consumer.py"), "--topic", topic, "--group", group,
           "--quiet", "--until-idle", str(idle), "--commit-every", str(commit_every)]
    return [subprocess.Popen(cmd) for _ in range(n)]


def capacity(admin, db, rng, a, run, n_consumers, commit_every):
    topic = f"payments-bench-{run}-c{n_consumers}-k{commit_every}"
    make_topic(admin, topic)
    p = Producer({"bootstrap.servers": KAFKA, "acks": "all", "enable.idempotence": True,
                  "linger.ms": 5})
    t0 = time.time()
    for i in range(a.messages):
        src, dst, amount = traffic(rng, a.customers)
        body = {"id": f"{topic}-{i:07d}", "from": src, "to": dst, "amount": amount,
                "kind": "transfer", "at": event_time()}
        while True:
            try:
                p.produce(topic, key=src, value=json.dumps(body))
                break
            except BufferError:
                p.poll(0.05)
        p.poll(0)
    p.flush()
    produce_rate = a.messages / (time.time() - t0)

    procs = consumers(topic, f"bench-{topic}", n_consumers, commit_every)
    first = last = None
    deadline = time.time() + 600
    while time.time() < deadline:
        n = applied(db, topic)
        now = time.time()
        if n and first is None:
            first = (now, n)
        if n >= a.messages:
            last = now
            break
        time.sleep(0.25)
    for pr in procs:
        pr.wait(timeout=30)
    drop_topic(admin, topic)
    if last is None:
        raise SystemExit(f"{topic}: only {applied(db, topic)} of {a.messages} applied")
    # Desde el primer mensaje aplicado: el arranque del consumidor y el reparto
    # de particiones no son capacidad de ingesta.
    rate = (a.messages - first[1]) / max(last - first[0], 1e-6)
    return produce_rate, rate


def latency(admin, db, rng, a, run, rate):
    topic = f"payments-bench-{run}-r{rate}"
    make_topic(admin, topic)
    # Esperando al productor: no puede salir por inactividad antes de que llegue nada.
    procs = consumers(topic, f"bench-{topic}", 1, 1, idle=10)
    time.sleep(4)                      # que el grupo tenga sus particiones
    p = Producer({"bootstrap.servers": KAFKA, "acks": "all", "enable.idempotence": True})
    total = int(rate * a.seconds)
    start = time.time()
    for i in range(total):
        src, dst, amount = traffic(rng, a.customers)
        body = {"id": f"{topic}-{i:07d}", "from": src, "to": dst, "amount": amount,
                "kind": "transfer", "at": event_time()}
        p.produce(topic, key=src, value=json.dumps(body))
        p.poll(0)
        time.sleep(max(0.0, start + (i + 1) / rate - time.time()))
    p.flush()
    deadline = time.time() + 300
    while applied(db, topic) < total and time.time() < deadline:
        time.sleep(0.25)
    for pr in procs:
        pr.wait(timeout=30)
    ms = sorted(db.last(f"SELECT VALUE duration::millis(at - event_at) FROM stream_msg "
                        f"WHERE string::starts_with(source, '{topic}/');"))
    drop_topic(admin, topic)
    if not ms:
        raise SystemExit(f"{topic}: nothing applied")
    return ms[len(ms) // 2], ms[int(len(ms) * 0.95) - 1], ms[-1], len(ms)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--customers", type=int, default=2000, help="la población de stream_init.py")
    ap.add_argument("--messages", type=int, default=3000, help="capacidad: mensajes por medida")
    ap.add_argument("--rates", default="10,50,100", help="retraso: mensajes por segundo")
    ap.add_argument("--seconds", type=float, default=20, help="retraso: segundos por ritmo")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--reverse", action="store_true",
                    help="capacidad en orden inverso: la base crece entre medidas y el orden pesa")
    a = ap.parse_args()
    if a.quick:
        a.messages, a.rates, a.seconds = 500, "20", 10

    admin = AdminClient({"bootstrap.servers": KAFKA})
    db = Surreal()
    if not db.last("RETURN record::exists(account:c00001);"):
        raise SystemExit("no population: run python3 db/demo/stream_init.py first")
    rng = random.Random(11)
    run = str(int(time.time()))

    print(f"capacity: {a.messages} messages waiting in a 3-partition topic")
    print(f"{'consumers':>9} {'commit every':>13} {'produced msg/s':>15} {'applied msg/s':>14}")
    configs = [(1, 1), (1, 100), (3, 1), (3, 100)]
    for n_consumers, commit_every in (configs[::-1] if a.reverse else configs):
        prod, cons = capacity(admin, db, rng, a, run, n_consumers, commit_every)
        print(f"{n_consumers:>9} {commit_every:>13} {prod:>15.0f} {cons:>14.0f}", flush=True)

    print(f"\nlatency: event time to ledger, 1 consumer, {a.seconds:.0f} s per rate")
    print(f"{'msg/s':>6} {'p50 ms':>7} {'p95 ms':>7} {'max ms':>7} {'messages':>9}")
    for rate in [int(r) for r in a.rates.split(",")]:
        p50, p95, mx, n = latency(admin, db, rng, a, run, rate)
        print(f"{rate:>6} {p50:>7} {p95:>7} {mx:>7} {n:>9}", flush=True)

    rec = db.last("RETURN fn::reconcile();")
    print(f"\nledger after the benchmark: reconcile() {'empty, balances match' if rec == [] else rec}")


if __name__ == "__main__":
    main()
