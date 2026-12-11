#!/usr/bin/env python3
"""Mediciones de la prueba de carga sobre la base ya cargada (db/stress/STRESS.md).

    docker compose -p dxstress -f docker-compose.yml -f stress/docker-compose.stress.yml \\
        run --rm queries python3 /app/db/stress/bench_db.py sweep   > stress/results/sweep.csv
    ... bench_db.py history > stress/results/history.csv
    ... bench_db.py queries > stress/results/queries.csv

sweep    cuánto tarda la búsqueda de anillos (fn::find_rings, la parte cara del
         barrido) según cuántas transferencias hay en la ventana. Ventanas que
         empiezan en la primera transferencia y crecen hasta tenerlas todas.
history  cuánto cuesta un pago según el historial de la cuenta que paga:
         fn::balance suma TODOS sus apuntes, y un pago lo llama.
queries  cada consulta de stream_queries.py y fn::reconcile(), con su tiempo, y
         EXPLAIN de las que filtran stream_msg y account sin índice.

Salida CSV por stdout; el progreso, por stderr. Cliente con 1 h de tiempo de
espera: aquí se busca justo lo que tarda más de los 60 s del consumidor.
"""
import argparse
import http.client
import json
import os
import statistics
import sys
import time

sys.path.insert(0, "/app/db/demo")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "demo"))
from stream_common import Surreal  # noqa: E402
from stream_queries import QUERIES  # noqa: E402


def connect():
    db = Surreal()
    db.conn = http.client.HTTPConnection(db.host, db.port, timeout=3600)
    return db


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def timed(db, sql):
    t = time.perf_counter()
    out = db.sql(sql)
    dt = time.perf_counter() - t
    bad = [s for s in out if s.get("status") != "OK"]
    if bad:
        raise RuntimeError(str(bad[0].get("result"))[:200])
    return dt, out[-1]["result"]


def sweep(db, a):
    first = db.last("RETURN (SELECT VALUE at FROM transfer WHERE in.kind = 'customer' ORDER BY at LIMIT 1)[0];")
    last = db.last("RETURN (SELECT VALUE at FROM transfer WHERE in.kind = 'customer' ORDER BY at DESC LIMIT 1)[0];")
    total = db.last("RETURN count(SELECT id FROM transfer WHERE in.kind = 'customer');")
    log(f"transfers {total}, from {first} to {last}")
    print("target,transfers_in_window,run,seconds,rings_found")
    t0 = time.mktime(time.strptime(first[:19], "%Y-%m-%dT%H:%M:%S"))
    t1 = time.mktime(time.strptime(last[:19], "%Y-%m-%dT%H:%M:%S"))
    span = max(t1 - t0, 1)
    targets = [int(x) for x in a.targets.split(",")] + [total]
    for target in sorted(set(t for t in targets if t <= total)):
        # Ventana desde la primera transferencia; el productor va a ritmo
        # fijo, así que el tiempo es proporcional al número. Se cuenta la real.
        secs = span * target / total + 1
        frm = f"d'{first}' - 1ms"
        to = f"d'{first}' + {int(secs * 1000)}ms"
        n = db.last(f"RETURN count(SELECT id FROM transfer WHERE at > {frm} AND at <= {to} AND in.kind = 'customer');")
        runs = a.repeat if target <= a.repeat_below else 1
        for run in range(1, runs + 1):
            dt, rings = timed(db, f"RETURN count(fn::find_rings({frm}, {to}, 5, $ring_rule));")
            print(f"{target},{n},{run},{dt:.3f},{rings}", flush=True)
            log(f"  {n:>8} transfers: {dt:8.2f} s, {rings} ring paths")
            if dt > a.max_seconds:
                log(f"stop: {dt:.0f} s is over --max-seconds {a.max_seconds}")
                return


def history(db, a):
    # Dos cuentas nuevas, como las crea stream_init.py, fuera de la población.
    for i, k in enumerate(("hista", "histb"), 1):
        if not db.last(f"RETURN record::exists(account:{k});"):
            db.last(f"CREATE customer:{k} SET name = 'History {k}', nif = '8{i:07d}Z', "
                    f"phone = '+346{i:08d}';"
                    f"CREATE account:{k} SET iban = 'ES98{i:020d}';"
                    f"UPDATE customer:{k} SET bizum_account = account:{k};"
                    f"RELATE customer:{k}->owns->account:{k} SET role = 'titular';"
                    f"RETURN fn::credit(account:{k}, 100000000dec, 'payroll', NONE);")
    print("history_entries,step,seconds_per_payment")
    pay = "RETURN fn::transfer(account:hista, account:histb, 1dec, 'transfer', NONE, NONE);"
    entries = lambda: db.last("RETURN count(SELECT id FROM entry WHERE account = account:hista);")
    for target in [int(x) for x in a.checkpoints.split(",")]:
        h = entries()
        while h < target:
            n = min(500, target - h)
            dt, _ = timed(db, f"FOR $i IN 1..={n} {{ {pay[7:]} }};")
            log(f"  filled {n} payments in {dt:.1f} s ({dt / n * 1000:.1f} ms each) at {h} entries")
            print(f"{h},fill,{dt / n:.5f}", flush=True)
            h = entries()
        times = [timed(db, pay)[0] for _ in range(a.samples)]
        bal = statistics.median(timed(db, "RETURN fn::balance(account:hista);")[0] for _ in range(5))
        med = statistics.median(times)
        print(f"{h},single,{med:.5f}", flush=True)
        print(f"{h},balance_only,{bal:.5f}", flush=True)
        log(f"{h:>7} entries: payment {med * 1000:.1f} ms (median of {a.samples}), balance alone {bal * 1000:.1f} ms")
        if med > a.max_seconds:
            log("stop: over --max-seconds")
            return


def queries(db, a):
    print("query,seconds,rows")
    for title, sql in QUERIES:
        try:
            dt, out = timed(db, sql)
        except RuntimeError as e:
            print(f"\"{title}\",,\"error: {str(e)[:80]}\"", flush=True)
            log(f"  error     {title}: {e}")
            continue
        rows = len(out) if isinstance(out, list) else 1
        print(f"\"{title}\",{dt:.3f},{rows}", flush=True)
        log(f"  {dt:8.2f} s  {title}")
    for name, sql in [("reconcile alone", "RETURN count(fn::reconcile());"),
                      ("count stream_msg done", "RETURN count(SELECT id FROM stream_msg WHERE status = 'done');"),
                      ("count entries", "RETURN count(SELECT id FROM entry);")]:
        dt, out = timed(db, sql)
        print(f"\"{name}\",{dt:.3f},{out}", flush=True)
        log(f"  {dt:8.2f} s  {name} = {out}")
    for name, sql in [("explain stream_msg by status",
                       "SELECT id FROM stream_msg WHERE status = 'rejected' EXPLAIN;"),
                      ("explain account frozen",
                       "SELECT id FROM account WHERE frozen_at != NONE EXPLAIN;"),
                      ("explain velocity dedupe",
                       "SELECT id FROM fraud_alert WHERE kind = 'velocity' AND account = account:c00001 "
                       "AND at > time::now() - 5m EXPLAIN;"),
                      ("explain entries of one account",
                       "SELECT VALUE amount FROM entry WHERE account = account:c00001 EXPLAIN;")]:
        _, out = timed(db, sql)
        plan = json.dumps(out)[:300].replace('"', "'")
        print(f"\"{name}\",0,\"{plan}\"", flush=True)
        log(f"  {name}: {plan}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["sweep", "history", "queries"])
    ap.add_argument("--targets", default="1000,3000,10000,30000,100000,200000")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--repeat-below", type=int, default=30000)
    ap.add_argument("--checkpoints", default="0,1000,2000,5000,10000")
    ap.add_argument("--samples", type=int, default=20)
    ap.add_argument("--max-seconds", type=float, default=900)
    a = ap.parse_args()
    db = connect()
    {"sweep": sweep, "history": history, "queries": queries}[a.what](db, a)


if __name__ == "__main__":
    main()
