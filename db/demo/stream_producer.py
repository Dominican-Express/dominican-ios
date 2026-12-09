#!/usr/bin/env python3
"""Publica pagos en el topic `payments`: hace de red de tarjetas, otros bancos
y pasarela de Bizum, que es por donde llegan los pagos que no salen de la app.

    uv run --with confluent-kafka python3 db/demo/stream_producer.py demo
    uv run --with confluent-kafka python3 db/demo/stream_producer.py test --count 60
    uv run --with confluent-kafka python3 db/demo/stream_producer.py live --rate 10

Cada mensaje:
    clave  = cuenta de origen   → todos los pagos de una cuenta van a la misma
                                  partición y llegan en el orden en que salieron
    valor  = {"id", "from", "to", "amount", "kind", "at"}, con el importe como
             texto y `at` = hora del pago en UTC (tiempo del evento)

`demo`: un guion fijo con pagos normales, un anillo de mulas (ana → luis →
marta → ana), una ráfaga de sara, un pago repetido por el emisor y dos
intentos de las cuentas ya congeladas. Va despacio a propósito, para verse en
directo.
`test`: N pagos normales sin anillos (stream_test.py).
`live`: tráfico continuo sobre la población de stream_init.py (c00001...), a
`--rate` mensajes por segundo (0: tan rápido como se pueda), durante
`--duration` segundos (0: hasta Ctrl-C). Cada `--fraud-every` segundos planta
un anillo de mulas con tres cuentas nuevas y una ráfaga de cargos, para que el
panel de alertas siga recibiendo avisos mientras corre; en la vuelta siguiente,
una mula del anillo anterior intenta sacar el dinero y se le rechaza
(account_frozen).

Los pagos normales solo salen de jose y sara y nadie les paga a ellos, así que
no pueden cerrar un ciclo por azar: el único anillo es el del guion. En `live`
pasa lo mismo: la primera mitad de la población solo paga y la segunda solo
cobra, y las cuentas de los anillos plantados nunca reciben tráfico normal.
"""
import argparse
import json
import os
import random
import sys
import time

from confluent_kafka import Producer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stream_common import KAFKA, PAYMENTS, event_time  # noqa: E402

SENDERS = {"jose": ["sara", "luis", "marta", "ana"], "sara": ["luis", "marta", "ana"]}


def background(rng):
    src = rng.choice(list(SENDERS))
    return src, rng.choice(SENDERS[src]), f"{rng.randint(1, 20)}.{rng.randint(0, 99):02d}"


def live(a, send, p):
    """Tráfico continuo. Pagadores: primera mitad de la población; cobradores:
    la segunda, menos las últimas cuentas, reservadas para los anillos."""
    rng = random.Random(a.seed)
    half = a.customers // 2
    rings = max(0, min(100, (a.customers - half) // 6)) * 3   # cuentas de anillo
    payers = [f"c{i:05d}" for i in range(1, half + 1)]
    payees = [f"c{i:05d}" for i in range(half + 1, a.customers - rings + 1)]
    ring_pool = [f"c{i:05d}" for i in range(a.customers - rings + 1, a.customers + 1)]
    # Las cuentas de un anillo quedan congeladas. Si el productor arrancara
    # siempre por la primera, tras reiniciarlo sus anillos serían rechazados
    # (account_frozen) en vez de detectados. Empieza en un trío distinto según
    # la hora y recorre la reserva en círculo.
    trios = len(ring_pool) // 3
    next_trio = int(time.time() // max(a.fraud_every, 1)) % trios if trios else 0
    if not payers or not payees:
        raise SystemExit("live needs a population: python3 stream_init.py --customers 1000")
    interval = 1 / a.rate if a.rate > 0 else 0
    # Una persona de verdad no hace cinco pagos en cinco minutos, que es lo que
    # dispara la alerta de ráfaga (04_events). Con 76 s entre pagos del mismo
    # pagador se queda en cuatro; si no hay pagadores libres (poca población
    # para el ritmo pedido), se usa uno cualquiera y saltarán ráfagas falsas.
    cooldown, last_paid = 76.0, {}

    def pick_payer(now):
        for _ in range(20):
            who = rng.choice(payers)
            if now - last_paid.get(who, -1e9) >= cooldown:
                break
        last_paid[who] = now
        return who

    start = last_report = next_at = time.time()
    next_fraud = start + a.fraud_every if a.fraud_every else float("inf")
    last_ring = None
    sent = since_report = planted = 0
    print(f"live: {len(payers)} payers, {len(payees)} payees, "
          f"{'max' if not a.rate else a.rate} msg/s, Ctrl-C to stop", flush=True)
    try:
        while not a.duration or time.time() - start < a.duration:
            amount = f"{rng.randint(5, 79)}.{rng.randint(0, 99):02d}"
            kind = "bizum" if rng.random() < 0.3 else "transfer"
            send(pick_payer(time.time()), rng.choice(payees), amount, kind=kind)
            sent += 1
            since_report += 1
            now = time.time()
            if now >= next_fraud:
                note = ""
                if last_ring:
                    # Una mula del anillo anterior intenta sacar el dinero: su
                    # cuenta ya está congelada y el pago vuelve rechazado.
                    send(last_ring, rng.choice(payees), "500.00")
                    note = f"{last_ring} tries to pay out (frozen); "
                if trios:
                    a1, a2, a3 = ring_pool[3 * next_trio:3 * next_trio + 3]
                    next_trio = (next_trio + 1) % trios
                    for src, dst, amt in [(a1, a2, "900.00"), (a2, a3, "880.00"), (a3, a1, "860.00")]:
                        send(src, dst, amt)
                    note += f"ring {a1} -> {a2} -> {a3} -> {a1} and "
                    last_ring = a1
                burst = rng.choice(payers)
                for i in range(6):
                    send(burst, rng.choice(payees), f"{30 + i}.00")
                planted += 1
                print(f"  planted {note}a burst from {burst}", flush=True)
                next_fraud = now + a.fraud_every
            if now - last_report >= 5:
                print(f"  sent {sent} ({since_report / (now - last_report):.0f} msg/s)", flush=True)
                last_report, since_report = now, 0
            if interval:
                next_at += interval
                time.sleep(max(0.0, next_at - time.time()))
    except KeyboardInterrupt:
        pass
    p.flush()
    elapsed = time.time() - start
    print(f"done: {sent} payments in {elapsed:.1f} s ({sent / elapsed:.0f} msg/s), "
          f"{planted} rings planted", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["demo", "test", "live"])
    ap.add_argument("--topic", default=PAYMENTS)
    ap.add_argument("--count", type=int, default=60, help="test: número de pagos")
    ap.add_argument("--run", default=str(int(time.time())), help="prefijo de los ids")
    ap.add_argument("--pause", type=float, default=0.5, help="demo: segundos entre mensajes")
    ap.add_argument("--customers", type=int, default=2000, help="live: tamaño de la población")
    ap.add_argument("--rate", type=float, default=10, help="live: mensajes por segundo (0: sin límite)")
    ap.add_argument("--duration", type=float, default=0, help="live: segundos (0: hasta Ctrl-C)")
    ap.add_argument("--fraud-every", type=float, default=30, help="live: segundos entre fraudes (0: nunca)")
    ap.add_argument("--seed", type=int, default=None,
                    help="live: semilla del tráfico (por defecto, una nueva en cada arranque: si no, "
                         "tras reiniciar se repetirían los mismos pagadores y sus ráfagas no darían "
                         "alerta, que es una por cuenta cada 5 minutos)")
    a = ap.parse_args()

    # acks=all + idempotencia del productor: si el broker no confirma y el
    # productor reintenta, el broker descarta la copia. Eso cubre el tramo
    # productor → Kafka. El tramo Kafka → SurrealDB lo cubre fn::stream_apply.
    p = Producer({"bootstrap.servers": KAFKA, "acks": "all", "enable.idempotence": True})
    failed = []

    def delivered(err, _msg):
        # Solo cuenta lo que el broker rechazó de verdad (tras sus reintentos).
        if err is not None:
            failed.append(err)
            print(f"  NOT delivered: {err}", flush=True)
    rng = random.Random(7)
    n = 0

    def send(src, dst, amount, pause=0.0, msg_id=None, note="", kind="transfer"):
        nonlocal n
        if msg_id is None:
            n += 1
            msg_id = f"{a.run}-{n:07d}" if a.scenario == "live" else f"{a.run}-{n:04d}"
        body = {"id": msg_id, "from": src, "to": dst, "amount": amount, "kind": kind,
                "at": event_time()}
        while True:
            try:
                p.produce(a.topic, key=src, value=json.dumps(body), on_delivery=delivered)
                break
            except BufferError:      # cola local llena: esperar a que el broker confirme
                p.poll(0.1)
        p.poll(0)
        if a.scenario == "demo":
            print(f"sent  {msg_id}  {src:>5} -> {dst:<5} {amount:>8}  {note}", flush=True)
            p.flush()
            time.sleep(pause)
        return msg_id

    if a.scenario == "live":
        live(a, send, p)
        if failed:
            raise SystemExit(f"{len(failed)} messages not delivered")
        return

    if a.scenario == "test":
        for _ in range(a.count):
            send(*background(rng))
        p.flush()
        print(f"{a.count} pagos publicados en {a.topic}")
        return

    # Guion fijo. La alerta de ráfaga salta con 5 cargos de una cuenta en 5
    # minutos (04_events): jose se queda en 3 y sara llega a 5 dentro de la ráfaga.
    for src, dst, amount in [("jose", "sara", "18.12"), ("sara", "ana", "12.64"),
                             ("jose", "luis", "9.55")]:
        send(src, dst, amount, a.pause)
    send("ana", "luis", "900.00", a.pause, note="ring 1/3")
    send("luis", "marta", "880.00", a.pause, note="ring 2/3")
    send("marta", "ana", "860.00", a.pause, note="ring 3/3")
    send("jose", "ana", "19.73", a.pause)
    send("sara", "marta", "7.30", a.pause * 4)
    first = None
    for i in range(5):
        mid = send("sara", "luis", f"{40 + i}.00", 0.3, note="burst")
        first = first or mid
    send("sara", "luis", "40.00", a.pause, msg_id=first, note="same id again (sender retried)")
    send("ana", "jose", "50.00", a.pause, note="from a ring account")
    send("luis", "jose", "40.00", a.pause, note="from a ring account")
    p.flush()
    print(f"done: {n} payments and 1 repeated message on {a.topic}", flush=True)


if __name__ == "__main__":
    main()
