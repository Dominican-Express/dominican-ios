#!/usr/bin/env python3
"""Consultas que comprueban, en SurrealDB, lo que ha entrado por Kafka.

    python3 db/demo/stream_queries.py               # en local
    docker compose run --rm queries                 # dentro de Docker (desde db/)

Cada consulta contesta una pregunta del banco. Las mismas consultas, para
pegarlas en Surrealist, están en db/STREAMING.md (sección 5).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stream_common import Surreal  # noqa: E402

QUERIES = [
    ("1. What came in through Kafka, minute by minute, and how late",
     """SELECT time::group(at, 'minute') AS minute, count() AS messages,
               math::round(math::mean(duration::millis(at - event_at))) AS avg_delay_ms
        FROM stream_msg WHERE event_at != NONE AND at > time::now() - 10m
        GROUP BY minute ORDER BY minute;"""),
    ("2. Why payments were refused",
     """SELECT reason, count() AS messages FROM stream_msg
        WHERE status = 'rejected' GROUP BY reason ORDER BY messages DESC;"""),
    ("3. Alerts raised by the stream, by kind",
     """SELECT kind, count() AS alerts FROM fraud_alert GROUP BY kind ORDER BY alerts DESC;"""),
    ("4. Accounts frozen by a ring alert (the latest 10)",
     """SELECT id AS account, frozen_at, frozen_by.kind AS because FROM account
        WHERE frozen_at != NONE ORDER BY frozen_at DESC LIMIT 10;"""),
    ("5. The money path of the latest ring: three transfers over the graph",
     """LET $members = (SELECT VALUE detail.rings[0] FROM fraud_alert WHERE kind = 'mule_ring'
                        ORDER BY at DESC LIMIT 1)[0].map(|$s| type::record($s));
        SELECT in AS from, out AS to, amount, at FROM transfer
        WHERE in IN $members AND out IN $members ORDER BY at;"""),
    ("6. The ledger still balances",
     """RETURN {
            frozen_accounts: count(SELECT id FROM account WHERE frozen_at != NONE),
            messages_applied: count(SELECT id FROM stream_msg WHERE status = 'done'),
            reconcile_mismatches: count(fn::reconcile()),
            money_in_customer_accounts: math::sum(SELECT VALUE balance FROM account WHERE kind = 'customer')
        };"""),
]


def show(rows):
    if isinstance(rows, dict):
        for k, v in rows.items():
            print(f"    {k:<28} {v}")
        return
    if not rows:
        print("    (no rows)")
        return
    cols = [c for c in rows[0] if not c.startswith("_")]
    width = {c: max(len(c), *(len(str(r.get(c))) for r in rows)) for c in cols}
    print("    " + "  ".join(c.ljust(width[c]) for c in cols))
    for r in rows[:20]:
        print("    " + "  ".join(str(r.get(c)).ljust(width[c]) for c in cols))
    if len(rows) > 20:
        print(f"    ... {len(rows) - 20} more")


def main():
    db = Surreal()
    for title, sql in QUERIES:
        print(f"\n{title}")
        show(db.last(sql))


if __name__ == "__main__":
    main()
