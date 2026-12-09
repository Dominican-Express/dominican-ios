#!/usr/bin/env python3
"""Prepara la entrada por Kafka desde cero: base, esquema, semilla, población y topics.

    python3 db/demo/stream_init.py                    # si la base no existe: todo, con 2.000 clientes
    python3 db/demo/stream_init.py --reset            # borra base y topics y empieza de cero
    python3 db/demo/stream_init.py --reset --customers 0   # solo los 5 clientes de la semilla

Sin --reset no borra nada: si la base ya existe la deja como está y solo crea
los topics que falten. Así un `docker compose up` repetido, o arrancar de
nuevo un solo servicio, no se lleva por delante los datos ni a los
consumidores que ya están leyendo.

Lo usan el contenedor `init` de db/docker-compose.yml y `demo.sh stream-reset`.
Solo necesita Python y confluent-kafka: nada de zsh ni curl, para que funcione
igual dentro de Docker que en el portátil.

La población son clientes sintéticos c00001, c00002... con 2.000 € cada uno,
abonados con fn::credit para que la partida doble cuadre desde el principio.
El productor continuo (stream_producer.py live) reparte esos clientes en
pagadores y cobradores.
"""
import argparse
import glob
import http.client
import json
import os
import sys
import time
from urllib.parse import urlparse

from confluent_kafka.admin import AdminClient, NewTopic

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stream_common import _AUTH, ALERTS, DB, DLQ, KAFKA, NS, PAYMENTS, URL  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = sorted(glob.glob(os.path.join(HERE, "..", "schema", "*.surql")))
SEED = os.path.join(HERE, "01_seed.surql")
TOPICS = (PAYMENTS, ALERTS, DLQ)
PARTITIONS = int(os.environ.get("KAFKA_PARTITIONS", "3"))
START_BALANCE = "2000.00"


def post(sql, db=DB):
    """Manda SurrealQL por HTTP. Con db=None, sin cabeceras de base: en 3.x la
    base no existe hasta que se define, y nombrarla antes da error."""
    u = urlparse(URL)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=300)
    headers = {"Accept": "application/json", "Authorization": _AUTH}
    if db:
        headers.update({"surreal-ns": NS, "surreal-db": db})
    conn.request("POST", "/sql", body=sql.encode(), headers=headers)
    out = json.loads(conn.getresponse().read())
    if isinstance(out, dict):
        raise RuntimeError(out.get("information", out))
    bad = [str(s.get("result"))[:200] for s in out if s.get("status") != "OK"]
    if bad:
        raise RuntimeError("; ".join(bad))
    return out


def wait_for(what, check, timeout=120):
    start = time.time()
    while True:
        try:
            if check():
                return
        except Exception:  # noqa: BLE001  (todavía arrancando)
            pass
        if time.time() - start > timeout:
            raise SystemExit(f"{what} did not answer in {timeout} s")
        time.sleep(1)


def surreal_up():
    u = urlparse(URL)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=3)
    conn.request("GET", "/health")
    return conn.getresponse().status == 200


def population(n, db=DB, batch=200):
    """n clientes sintéticos, por tandas para no mandar una petición enorme."""
    for start in range(1, n + 1, batch):
        stmts = []
        for i in range(start, min(start + batch, n + 1)):
            k = f"c{i:05d}"
            stmts.append(
                f"CREATE customer:{k} SET name = 'Customer {i:05d}', nif = '9{i:07d}Z', "
                f"phone = '+347{i:08d}';"
                f"CREATE account:{k} SET iban = 'ES99{i:020d}';"
                f"UPDATE customer:{k} SET bizum_account = account:{k};"
                f"RELATE customer:{k}->owns->account:{k} SET role = 'titular';"
                f"fn::credit(account:{k}, {START_BALANCE}dec, 'payroll', NONE);")
        post("".join(stmts), db)


def database_exists(db=DB):
    try:
        return post("RETURN record::exists(account:ext);", db)[-1]["result"] is True
    except RuntimeError:      # «The database 'x' does not exist»
        return False


def load_database(db=DB, customers=0, reset=False):
    """Esquema, semilla y población. Sin reset, una base que ya existe se deja."""
    if not reset and database_exists(db):
        print(f"database {NS}/{db} already loaded, kept as it is (--reset to start over)", flush=True)
        return False
    post(f"DEFINE NAMESPACE IF NOT EXISTS {NS}; USE NS {NS}; "
         f"REMOVE DATABASE IF EXISTS {db}; DEFINE DATABASE {db};", None)
    for f in SCHEMA:
        post(open(f).read(), db)
    post(open(SEED).read(), db)
    print(f"database {NS}/{db}: schema ({len(SCHEMA)} files) and seed loaded", flush=True)
    t = time.time()
    population(customers, db)
    if customers:
        print(f"population: {customers} customers with {START_BALANCE} EUR each "
              f"({time.time() - t:.1f} s)", flush=True)
    return True


def reset_topics(admin):
    existing = set(admin.list_topics(timeout=10).topics)
    old = [t for t in TOPICS if t in existing]
    if old:
        for f in admin.delete_topics(old).values():
            f.result()
        # El borrado termina después de que responda la llamada: si se crea
        # antes, el topic nuevo desaparece con el viejo.
        wait_for("topic deletion",
                 lambda: not set(old) & set(admin.list_topics(timeout=10).topics), timeout=60)


def create_topics(admin):
    existing = set(admin.list_topics(timeout=10).topics)
    new = [NewTopic(t, num_partitions=PARTITIONS, replication_factor=1)
           for t in TOPICS if t not in existing]
    if new:
        for f in admin.create_topics(new).values():
            f.result()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--customers", type=int, default=2000,
                    help="clientes sintéticos además de la semilla (0: ninguno)")
    ap.add_argument("--reset", action="store_true", help="borra la base y los topics y empieza de cero")
    a = ap.parse_args()

    print(f"waiting for SurrealDB at {URL} and Kafka at {KAFKA}", flush=True)
    wait_for("SurrealDB", surreal_up)
    admin = AdminClient({"bootstrap.servers": KAFKA})
    wait_for("Kafka", lambda: admin.list_topics(timeout=5) is not None)

    load_database(DB, a.customers, a.reset)

    if a.reset:
        reset_topics(admin)
    create_topics(admin)
    print(f"topics {', '.join(TOPICS)} ready, {PARTITIONS} partitions each", flush=True)


if __name__ == "__main__":
    main()
