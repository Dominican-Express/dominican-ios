"""Genera presentation/dominican-express-kafka.pptx: la presentación del Proyect II (Kafka).

    uv run --with python-pptx --with matplotlib --with pillow --with qrcode --with networkx python presentation/build_kafka.py

15 minutos con demo en directo, y Kafka en el centro (lo pidió el profesor).
La de la primera presentación sigue en build.py. Cifras: db/STREAMING.md y
db/DECISIONS.md (21 a 24); reparto y tiempos en presentation/README.md.
"""
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches as I

import charts
from build import REPO, app_icon, commands, qr_png
from style import (CARD, H, MARGIN, MONO, MUTED, TOP, VIOLET, W, arrow, box, frame, grid,
                   picture, text)


def cover(s):
    picture(s, charts.graph("graph-right", 6.6, 6.6), x=int(I(6.6)), y=int(I(0.45)),
            max_w=I(6.6), max_h=I(6.6))
    picture(s, app_icon(), x=int(MARGIN), y=int(I(1.05)), max_w=I(1.1), max_h=I(1.1))
    text(s, MARGIN, I(2.55), I(6.0), I(0.9), "Dominican Express", size=42, bold=True)
    text(s, MARGIN, I(3.5), I(6.0), I(0.9), "Real-time payments through Kafka\ninto SurrealDB",
         size=24, color=MUTED)
    text(s, MARGIN, I(4.75), I(6.0), I(1.2), "Jorge Pérez\nXabier Ariznabarreta\nJavier Pérez",
         size=20)
    text(s, MARGIN, I(6.05), I(6.0), I(0.4), "Advanced Databases, UFV. Project II", size=18,
         color=MUTED)


def flow(s, y, steps, w=I(2.05), gap=I(0.45), size=18):
    """Una fila de cajas unidas por flechas: (título, subtítulo, acento)."""
    for i, (title, sub, acc) in enumerate(steps):
        x = MARGIN + i * (w + gap)
        box(s, x, y, w, I(0.95), title, sub=sub, accent=acc, size=size)
        if i:
            arrow(s, x - gap, y + I(0.47), x, y + I(0.47))


def build():
    g = charts.all_charts()
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    num = iter(range(1, 100))

    # ------------------------------------------------------------------ Jorge, 20 s
    s = frame(prs, next(num), None, notes="""
JORGE. Good afternoon. We are Jorge, Xabier and Javier. Last time we showed a bank built
inside SurrealDB. Today is only about Kafka: how that bank takes in a continuous stream of
payments, books every one of them exactly once, and sends its fraud alerts back out. Then
we run it live, and we finish with what we measured.""")
    cover(s)

    # ------------------------------------------------------------------ Jorge, 60 s
    s = frame(prs, next(num), "The pipeline", "Payments from outside come in, fraud alerts go out",
              notes="""
JORGE. Last time you saw the bank inside SurrealDB, so today is only what goes around it.
A bank also receives payments that do not come from its app: the card network, other
banks, the Bizum gateway. Here the producer plays them and writes them to the topic
payments. The consumer group ledger reads them and books each one in SurrealDB, in one
transaction; a message nobody can read goes to payments-dlq instead of blocking the rest.
The way out: when the fraud rules fire inside the database, a bridge publishes the alert
to fraud-alerts, and the analyst's dashboard reads Kafka, never the database. Why not let
dashboards listen to SurrealDB directly? With two listeners on one node we measured 23 and
24 of 30 notifications, with no error, and a topic keeps every alert to be read again.
The app's own payments skip Kafka: they already commit in one transaction.""")
    bw, gap = I(2.55), I(0.55)
    col = [MARGIN + I(0.15) + i * (bw + gap) for i in range(4)]
    y_dlq, y1, y2 = TOP + I(0.05), TOP + I(1.35), TOP + I(3.05)
    bh = I(0.95)
    for i, (title, sub, acc) in enumerate([("producer", "card network, banks", False),
                                           ("payments", "topic", True),
                                           ("consumer", "group ledger", False),
                                           ("SurrealDB", "books, decides", False)]):
        box(s, col[i], y1, bw, bh, title, sub=sub, accent=acc, size=20)
        if i:
            arrow(s, col[i] - gap, y1 + bh // 2, col[i], y1 + bh // 2)
    box(s, col[2] + I(0.3), y_dlq, bw - I(0.6), I(0.8), "payments-dlq", sub="unreadable", size=17)
    arrow(s, col[2] + bw // 2, y1, col[2] + bw // 2, y_dlq + I(0.8))
    for i, (title, sub, acc) in [(3, ("bridge", "LIVE SELECT per node", False)),
                                 (2, ("fraud-alerts", "topic", True)),
                                 (1, ("dashboard", "reads Kafka only", False))]:
        box(s, col[i], y2, bw, bh, title, sub=sub, accent=acc, size=20)
        if i < 3:
            arrow(s, col[i + 1], y2 + bh // 2, col[i] + bw, y2 + bh // 2)
    arrow(s, col[3] + bw // 2, y1 + bh, col[3] + bw // 2, y2)
    text(s, MARGIN + I(0.15), TOP + I(4.4), I(11.8), I(0.45),
         "Live queries, two listeners on one node: 23 and 24 of 30 notifications",
         size=17, color=MUTED, font=MONO)
    text(s, MARGIN + I(0.15), TOP + I(4.9), I(11.8), I(0.45),
         "The app's own payments skip Kafka: they already commit in one transaction",
         size=17, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Jorge, 55 s
    s = frame(prs, next(num), "The whole pipeline, one command", "Any student can rebuild it from the repository",
              notes="""
JORGE. The assignment asks that any other student can reproduce it, so the whole pipeline
is one docker compose file and one command. Health checks enforce the order: Kafka is
healthy when it answers a topic list, SurrealDB when is-ready answers. Only then init loads
the schema and 2,000 synthetic customers with 2,000 euros each, creates the three topics
with three partitions, and exits with code 0. Then the consumer, the bridge and the
dashboard start, and the producer after the consumer. Automatic topic creation is off, so
a misspelt topic fails instead of appearing silently. We tested it from a fresh clone on a
second machine, our home server. It needs about one gigabyte of memory, most of it Kafka.
The live demo runs the same scripts on the laptop without Docker.""")
    box(s, MARGIN + I(0.3), TOP + I(0.05), I(11.8), I(0.65),
        "git clone ... && cd dominican-ios/db && docker compose up -d --build", font=MONO, size=19,
        fill=CARD)
    grid(s, MARGIN + I(0.3), TOP + I(0.95), [I(3.4), I(4.3), I(4.1)], I(0.5), [
        ["Service", "What runs", "Starts when"],
        ["kafka", "apache/kafka:3.9.1, KRaft", "first; healthy: lists topics"],
        ["surrealdb", "surrealdb v3.2.4", "first; healthy: is-ready"],
        ["init", "schema, 2,000 customers, topics", "both healthy; exits 0"],
        ["consumer, bridge, dashboard", "one Python image", "init succeeded"],
        ["producer", "live, 10 msg/s", "consumer started"],
        ["queries, bench, test", "on demand", "docker compose run --rm"],
    ], size=17, first_col_bold=False)
    text(s, MARGIN + I(0.3), TOP + I(4.65), I(11.8), I(0.45),
         "Tested from a fresh clone on a second machine. About 1 GB of memory",
         size=17, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Jorge, 60 s
    s = frame(prs, next(num), "Kafka in KRaft mode", "No Zookeeper: the metadata quorum lives inside Kafka",
              notes="""
JORGE. How Kafka runs. Kafka needs a small consistent store for its own metadata: which
topics exist and which broker leads each partition. That used to be Zookeeper, a separate
cluster. In KRaft mode it lives inside Kafka, in an internal log replicated with Raft
among the controllers, the same majority idea as the TiKV cluster we showed last time. Kafka 4 removed
Zookeeper completely. We run one node that is both broker and controller, Kafka 3.9.1, in
Docker. It has two doors: kafka 29092 for the other containers and localhost 9092 for the
laptop, and each client is told the address it came through. In production there would
be three controllers, so the metadata survives losing one. Now, what goes into it.""")
    box(s, I(1.2), TOP + I(0.25), I(10.9), I(0.95), "One Kafka process: broker + controller",
        sub="KAFKA_PROCESS_ROLES: broker,controller", accent=True, size=22)
    cols = [("Broker", "stores and serves", ":29092 containers, :9092 host"),
            ("Controller", "cluster metadata", ":9093, Raft quorum of 1"),
            ("No Zookeeper", "metadata log inside Kafka", "production: 3 controllers")]
    for i, (head, line1, line2) in enumerate(cols):
        x = I(1.2) + i * I(3.75)
        box(s, x, TOP + I(1.75), I(3.4), I(0.9), head, size=22)
        box(s, x, TOP + I(2.85), I(3.4), I(0.85), line1, size=19)
        box(s, x, TOP + I(3.9), I(3.4), I(0.85), line2, size=17, font=MONO, fill=CARD)
        arrow(s, I(6.65), TOP + I(1.2), x + I(1.7), TOP + I(1.75))

    # ------------------------------------------------------------------ Jorge, 60 s
    s = frame(prs, next(num), "The producer", "A continuous stream, with the fraud planted inside",
              notes="""
JORGE. The producer plays the card network and the other banks: ten payments per second
until it is stopped, each keyed by the source account and stamped with the time of the
payment. The hard part was making traffic that does not fool our own fraud rules. Normal
payers and payees are separate accounts, so random payments never close a cycle that looks
like a money-mule ring. A payer almost always rests 76 seconds before paying again,
because five payments in five minutes is a burst alert: our first run, 20 per
second over 500 payers, flagged innocent accounts. Every 30 seconds it plants real fraud,
a ring of 900, 880 and 860 euros and a burst of six charges, and in the next round a mule
of the previous ring tries to take 500 euros out and is refused. Finally, acks all with an
idempotent producer: a retried send is stored once. With one broker, all means that one.""")
    grid(s, MARGIN + I(0.3), TOP + I(0.15), [I(6.5), I(5.3)], I(0.62), [
        ["What it does", "Why"],
        ["10 payments per second, until stopped", "the continuous stream"],
        ["Normal payers and payees are separate", "random traffic never closes a ring"],
        ["A payer almost always rests 76 s", "5 payments in 5 min is a burst alert"],
        ["Every 30 s: ring 900, 880, 860 EUR + burst", "the dashboard keeps getting alerts"],
        ["Next round: a mule tries 500 EUR out", "refused: account_frozen"],
        ["acks=all, idempotent producer", "a retried send is stored once"],
    ], size=18, first_col_bold=False)
    text(s, MARGIN + I(0.3), TOP + I(4.75), I(11.8), I(0.45),
         "stream_producer.py live --customers 2000 --rate 10 --fraud-every 30", size=17,
         color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Xabier, 60 s
    s = frame(prs, next(num), "Topics, keys and messages", "Key = source account: order per account, parallel across",
              notes="""
XABIER. Three topics, three partitions each. The key of every payment is the source
account: the producer sends the same key to the same partition, and Kafka keeps order
inside a partition, so one account's payments are applied in the order they were made
while different accounts run in parallel. The value is JSON with the amount as text. Two
fields matter for Kafka: id, chosen by the sender, makes a repeated copy recognisable, and
at is the time the payment happened, which turned out to matter, as Javier will show. A
message nobody can read goes to the dead-letter topic with the reason in a header, instead
of blocking its partition.""")
    grid(s, MARGIN + I(0.3), TOP + I(0.2), [I(3.0), I(3.4), I(1.6), I(3.8)], I(0.66), [
        ["Topic", "Key", "Parts", "Value"],
        ["payments", "source account", "3", "the payment"],
        ["fraud-alerts", "account", "3", "the alert"],
        ["payments-dlq", "original key", "3", "original, reason in header"],
    ], size=19, first_col_bold=False)
    box(s, MARGIN + I(0.3), TOP + I(3.0), I(11.8), I(1.55),
        '{"id": "1796828792-0000132", "from": "c00472", "to": "c01506",\n'
        ' "amount": "34.94", "kind": "transfer", "at": "2026-12-09T15:06:41.204118Z"}',
        font=MONO, size=19, fill=CARD)

    # ------------------------------------------------------------------ Xabier, 75 s
    s = frame(prs, next(num), "The consumer: one effect per payment", "Commit after booking: at least once. The id: one effect",
              notes="""
XABIER. Last time you saw the result, 60 of 60. Today, what the consumer does when things
go wrong. It commits the offset only after SurrealDB says OK, so a crash means the message
comes again: at least once. One function, stream apply, books the payment and records the
message id with a SHA-256 fingerprint of its content, in the same transaction, so a copy is
skipped and the same id with different content is refused as id reused. Before the
dead-letter topic, one bad message stopped the consumer forever: now anything unreadable, even the
30th of February, goes to the dead-letter topic, is committed, and the partition moves on.
With several consumers, two payments into one account at once are a write conflict: the
consumer retries up to eight times, which is safe because the function is idempotent. And if a consumer dies silently, after 6 seconds the group
gives its partitions to the others.""")
    flow(s, TOP + I(0.2), [("message", "from Kafka", False), ("parse", "bad: payments-dlq", False),
                           ("stream_apply", "pay + id, one tx", True), ("commit offset", "after OK", False)],
         w=I(2.65), gap=I(0.5), size=18)
    grid(s, MARGIN + I(0.3), TOP + I(1.5), [I(5.9), I(5.9)], I(0.6), [
        ["If", "Then"],
        ["same id, different content", "refused: id_reused"],
        ["unreadable, or 30 February", "to payments-dlq, committed, moves on"],
        ["two consumers write one account at once", "write conflict: retried, up to 8 times"],
        ["a consumer dies silently", "after 6 s the group rebalances"],
    ], size=18, first_col_bold=False)
    text(s, MARGIN + I(0.3), TOP + I(4.8), I(11.8), I(0.45),
         "Last time: killed at message 25, 60 of 60; 61 without id; 59 commit-first",
         size=17, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Xabier and Javier, 240 s
    s = frame(prs, next(num), "Live demo", "Running now, nothing recorded", notes="""
XABIER (4 minutes). Everything already started before the talk: stream-reset, then the
consumer, the bridge and the dashboard. Start the producer now.
0:00 Producer: 10 payments per second. Read one consumer line: partition, offset, id,
     done. "Each line is one ACID transaction in SurrealDB."
0:30 The producer plants the first ring. The consumer prints the ring sweep; the
     dashboard shows the money-mule alerts. "The alert was born in SurrealDB, left
     through Kafka, and the dashboard never touched the database."
1:00 Second ring. From now on a mule of the previous ring tries 500 EUR and the consumer
     prints rejected (account_frozen).
1:50 Ctrl-C on the consumer, wait ten seconds with the producer running, start it again.
     "Kafka kept the messages; the consumer continues from its offset."
JAVIER 2:50 stream-queries: delay per minute (a jump there is the ten-second stop), the
     money path of the ring over the graph, and reconcile mismatches 0.
PLAN B, if the consumer shows nothing after 20 seconds, without apologising. The server
runs the whole compose, reset (down -v, then up) less than 45 minutes before the talk:
after 50 minutes every planted ring hits frozen accounts, and after about 80 the payers
run out of money. Here: demo.sh kafka-down and demo.sh down (the tunnel needs ports 9092
and 8099 free), then demo.sh tunnel to the server. Through the tunnel use stream-alerts,
stream-queries and Surrealist only; for the consumer and the producer, ssh to the server
and run docker compose logs -f consumer and producer. Do not start a local consumer or
producer: they would join the server's group and double the traffic.""")
    commands(s, [("demo.sh stream-consume", "payments into SurrealDB"),
                 ("demo.sh stream-bridge", "alerts out to Kafka"),
                 ("demo.sh stream-alerts", "a dashboard reading Kafka"),
                 ("demo.sh stream-live", "10/s, a ring every 30 s"),
                 ("Ctrl-C, then restart", "continues from its offset"),
                 ("demo.sh stream-queries", "what is in SurrealDB")])

    # ------------------------------------------------------------------ Javier, 60 s
    s = frame(prs, next(num), "Kafka orders inside a partition, not across", "So the message carries the event time",
              notes="""
JAVIER. Something we only found by running it. A money-mule ring is three payments: A to
B, B to C, C to A, each a bit smaller because the mule keeps a commission. Three source
accounts are three keys, which can land in different partitions, and Kafka gives no order
across partitions. In our first continuous run the last hop was booked 17 milliseconds
before the first. The detector saw the amount go up instead of down and only called it a
possible ring. The fix: the producer writes the time the payment happened in the message,
and the database books it at that time, accepted only within seven days back, Kafka's
default retention, and one minute ahead. After that, three planted rings gave nine ring
alerts and no possible ones.""")
    for i, (hop, part, amt) in enumerate([("A to B", "key A", "900"), ("B to C", "key B", "880"),
                                          ("C to A", "key C", "860")]):
        x = MARGIN + I(0.3) + i * I(4.0)
        box(s, x, TOP + I(0.25), I(3.6), I(0.95), hop, sub=part, size=20)
        text(s, x, TOP + I(1.25), I(3.6), I(0.45), f"{amt} EUR", size=18, font=MONO, color=MUTED,
             align=PP_ALIGN.CENTER)
    grid(s, MARGIN + I(0.3), TOP + I(2.0), [I(5.9), I(5.9)], I(0.72), [
        ["Booked at processing time", "Booked at event time"],
        ["last hop booked 17 ms before the first", "hops in the order they happened"],
        ["amount seems to grow: possible ring", "3 rings planted: 9 ring alerts"],
        ["", "outside 7 days back, 1 min ahead: refused"],
    ], size=19, first_col_bold=False)

    # ------------------------------------------------------------------ Javier, 75 s
    s = frame(prs, next(num), "Ingestion rate, measured", "Kafka is not the bottleneck", notes="""
JAVIER. How fast is it? We measured it end to end. Our producer got about 5,800 messages
per second acknowledged with acks all. One consumer books 180 payments per second into
SurrealDB, and three consumers on the three partitions 276, both committing every message:
partitions are the unit of parallelism, but the three share one database. The delay from
the moment a payment happens to the moment it is in the ledger stays in tens of
milliseconds while the consumer keeps up; at 100 per second a queue starts to form and the
95th percentile jumps to 377 milliseconds. The limit is one SurrealDB transaction per
payment, with the double entry, the graph edge and the fraud events inside it. One fix
mattered more than any other: signing in once with a token instead of sending the password
on every request took a payment from 15 to 4.7 milliseconds.""")
    picture(s, g["ingestion"], y=int(TOP - I(0.2)), max_h=I(2.9))
    grid(s, MARGIN + I(1.3), TOP + I(2.85), [I(2.4), I(2.4), I(2.4), I(2.4)], I(0.48), [
        ["Rate", "p50 delay", "p95 delay", "messages"],
        ["10 msg/s", "27 ms", "34 ms", "200"],
        ["50 msg/s", "13 ms", "34 ms", "1,000"],
        ["100 msg/s", "11 ms", "377 ms", "2,000"],
    ], size=17, first_col_bold=False)

    # ------------------------------------------------------------------ Javier, 70 s
    s = frame(prs, next(num), "Where it breaks: 400,000 payments",
              "50,000 customers, 300 msg/s into Kafka, home server", notes="""
JAVIER. Then we tried to break it: 50,000 customers and 300 payments per second into
Kafka for 22 minutes on our home server, 400,000 payments. The first thing to break was
the engine. At about 100,000 payments SurrealDB 3.2.4 stopped answering, right after
rotating its write-ahead log, and never came back by itself; it matches a known deadlock
in its storage engine, fixed in SurrealDB 4. Restarting it meant killing it, and that lost
one payment the database had already acknowledged, another known bug. Our reconcile check
caught it, because the balances still carried the amount. Kafka, meanwhile, held all
300,000 waiting messages, so the pipeline itself lost nothing. The test also broke our own
design: the ring sweep costs 0.29 milliseconds per transfer of the week and passes a minute
at about 205,000; the burst detector went blind while the queue lagged, which we fixed; and
reconcile takes 72 seconds.""")
    grid(s, MARGIN + I(0.3), TOP + I(0.15), [I(3.8), I(8.0)], I(0.68), [
        ["What broke", "What happened"],
        ["SurrealDB 3.2.4 engine", "hung at ~100,000 payments after a WAL rotation: matches a known bug"],
        ["The forced restart", "lost one acknowledged payment (known bug); reconcile caught it"],
        ["Kafka", "held 300,269 waiting messages: the pipeline lost nothing"],
        ["Ring sweep (our design)", "0.29 ms per transfer of the week: past 60 s at ~205,000"],
        ["Burst detector (our bug)", "blind while the queue lagged: 12 of 44 bursts; fixed"],
        ["fn::reconcile()", "72 s on 900,688 entries: a nightly job, not a live check"],
    ], size=17, first_col_bold=False, highlight_row=2)
    text(s, MARGIN + I(0.3), TOP + I(5.0), I(11.8), I(0.45),
         "db/stress/STRESS.md: every number, with its log", size=17, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Javier, 45 s
    s = frame(prs, next(num), "Kafka with SurrealDB", "What the pair does well, what it does not", notes="""
JAVIER. So, Kafka with SurrealDB. The split is clean: Kafka is the durable, ordered,
replayable transport, and SurrealDB is where a payment becomes true, with the ledger, the
graph and the rules in one transaction, which is what makes idempotency simple. To scale
we would add consumers, up to one per partition, and SurrealDB nodes over TiKV; we
measured only one database, where three consumers gave 276 per second against 180. Adding
partitions later moves keys, so per-account order would need care during the change. The
limits: SurrealDB's own Kafka import, Surreal Sync, expects Protobuf and turns each
message into an upsert on a table, while our messages are JSON and a payment needs a
function with checks, so the consumer is our own code; live queries only see their node,
so the bridge runs one per node; and with one broker we show the mechanism, not Kafka's
own fault tolerance, which needs three brokers and min in-sync replicas of two.""")
    for i, (head, items, acc) in enumerate([
            ("Does well", ["Durable transport + ACID booking", "Idempotency in one transaction",
                           "Rules react inside the database"], True),
            ("Limits", ["Kafka import: Protobuf to upserts", "Live queries see one node",
                        "One broker: mechanism, not HA"], False)]):
        x = MARGIN + I(0.3) + i * I(6.1)
        box(s, x, TOP + I(0.2), I(5.6), I(0.85), head, accent=acc, size=24)
        for j, item in enumerate(items):
            box(s, x, TOP + I(1.35) + j * I(1.05), I(5.6), I(0.85), item, size=20)

    # ------------------------------------------------------------------ Javier, 15 s
    s = frame(prs, next(num), None, notes="""
JAVIER. Kafka carries, SurrealDB decides. Everything you saw, the compose, the code and
every number, is in the public repository and starts with one command. Thank you.
Questions?""")
    text(s, MARGIN, I(2.0), I(7.2), I(1.6), "Kafka carries,\nSurrealDB decides", size=44, bold=True)
    text(s, MARGIN, I(3.95), I(7.2), I(1.0), "cd db && docker compose up -d --build", size=20,
         font=MONO, color=MUTED)
    text(s, MARGIN, I(5.2), I(7), I(0.5), REPO, size=20, font=MONO, color=VIOLET)
    picture(s, qr_png(), x=int(I(8.6)), y=int(I(1.8)), max_w=I(3.8), max_h=I(3.8))

    # ------------------------------------------------------------------ backup, not timed
    s = frame(prs, next(num), "Backup: two queries, recorded", "Only if the live demo fails. Server run of 2026-12-09",
              notes="""
JAVIER. Backup, only if the live demo failed: the same queries, recorded on our server on
9 December after about ten minutes of traffic. The first follows the latest ring over the
graph: the transfer edges between its members, in event-time order, 900, 880 and 860, the
money going round and shrinking at each hop. The second checks the ledger: 2,746 payments
applied through Kafka, 24 accounts frozen by ring alerts, and reconcile, which compares
every balance with the sum of its ledger entries, finds zero mismatches.""")
    box(s, MARGIN + I(0.3), TOP + I(0.0), I(11.8), I(0.95),
        "-- $members: the accounts of the latest mule_ring alert\n"
        "SELECT in AS from, out AS to, amount, at FROM transfer\n"
        "WHERE in IN $members AND out IN $members ORDER BY at;", font=MONO, size=15, fill=CARD)
    grid(s, MARGIN + I(0.3), TOP + I(1.0), [I(1.6), I(4.2), I(3.0), I(3.0)], I(0.42), [
        ["amount", "at", "from", "to"],
        ["900", "2026-12-09T15:32:58.974280Z", "account:c01833", "account:c01834"],
        ["880", "2026-12-09T15:32:58.974366Z", "account:c01834", "account:c01835"],
        ["860", "2026-12-09T15:32:58.974422Z", "account:c01835", "account:c01833"],
    ], size=15, first_col_bold=False)
    box(s, MARGIN + I(0.3), TOP + I(2.8), I(11.8), I(0.7),
        "RETURN { frozen_accounts: count(...), messages_applied: count(...),\n"
        "         reconcile_mismatches: count(fn::reconcile()), ... };",
        font=MONO, size=15, fill=CARD)
    grid(s, MARGIN + I(0.3), TOP + I(3.6), [I(5.0), I(3.0)], I(0.4), [
        ["field", "value"],
        ["messages_applied", "2746"],
        ["frozen_accounts", "24"],
        ["reconcile_mismatches", "0"],
    ], size=15, first_col_bold=False)

    out = HERE / "dominican-express-kafka.pptx"
    prs.save(out)
    return out


if __name__ == "__main__":
    print(build())
