"""Genera presentation/dominican-express-kafka.pptx: la presentación del Proyect II (Kafka).

    uv run --with python-pptx --with matplotlib --with pillow --with qrcode --with networkx python presentation/build_kafka.py

15 minutos con demo en directo, y Kafka en el centro (lo pidió el profesor). Cada
ponente lleva una parte técnica (feedback de la primera presentación).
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

import anim
import charts
from build import REPO, app_icon, commands, qr_png
from style import (BOTTOM, CARD, H, MARGIN, MONO, MUTED, TOP, VIOLET, W, arrow, box, frame, grid,
                   picture, text)


# Con --static se meten los PNG del último fotograma en vez de los GIF animados
# (para exportar a PDF, que no anima).
STATIC = "--static" in sys.argv


def moving(pair):
    gif, png = pair
    return png if STATIC else gif


def cover(s):
    """Sin grafo (el profesor: «empezáis con un grafo así de repente y no se
    entiende nada»): el título, el subtítulo dibujado en tres cajas y cada
    ponente con su parte técnica."""
    picture(s, app_icon(), x=int(MARGIN), y=int(I(0.6)), max_w=I(0.9), max_h=I(0.9))
    text(s, I(7.73), I(0.88), I(5.0), I(0.4), "Advanced Databases, UFV. Project II", size=16,
         color=MUTED, align=PP_ALIGN.RIGHT)
    text(s, MARGIN, I(1.95), I(12.1), I(1.1), "Dominican Express", size=60, bold=True)
    text(s, MARGIN, I(3.1), I(12.1), I(0.5), "Real-time payments through Kafka into SurrealDB",
         size=26, color=MUTED)
    bw, gap, y, bh = I(2.6), I(0.55), I(4.05), I(0.7)
    for i, (lab, acc) in enumerate([("payments", False), ("Kafka", True), ("SurrealDB", False)]):
        x = MARGIN + i * (bw + gap)
        box(s, x, y, bw, bh, lab, accent=acc, size=20)
        if i:
            arrow(s, x - gap, y + bh // 2, x, y + bh // 2)
    cw, cg, cy, ch = I(3.85), I(0.275), I(5.3), I(1.25)
    for i, (name, part) in enumerate([("Jorge Pérez", "Kafka: KRaft, topics, producer"),
                                      ("Xabier Ariznabarreta", "consumer, live demo, load test"),
                                      ("Javier Pérez", "ordering, ingestion, limits")]):
        x = MARGIN + i * (cw + cg)
        box(s, x, cy, cw, ch, "")
        text(s, x + I(0.25), cy + I(0.22), cw - I(0.5), I(0.4), name, size=19, bold=True)
        text(s, x + I(0.25), cy + I(0.7), cw - I(0.5), I(0.35), part, size=16, color=MUTED)


def build():
    g = charts.all_charts()
    mv = anim.all_anims()
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    num = iter(range(1, 100))

    # ------------------------------------------------------------------ Jorge, 24 s
    s = frame(prs, next(num), None, notes="""
JORGE. Good afternoon. We are Jorge, Xabier and Javier. Today there is no app on screen:
only Kafka and the database behind it, and each of us explains one technical part.
Payments stream through Kafka into SurrealDB, a repeated message never pays twice, and
fraud alerts come back out. Then we run it live and show where it broke.""")
    cover(s)

    # ------------------------------------------------------------------ Jorge, 62 s
    s = frame(prs, next(num), "The pipeline", "Payments from outside come in, fraud alerts go out",
              notes="""
JORGE. This is the whole pipeline. A bank receives payments that do not come from its own
app: the card network, other banks, the Bizum gateway. Our producer plays them and writes
each payment to the topic payments. The consumer group ledger reads them and books each one
in SurrealDB as one transaction: the double entry, the edge in the graph and the
per-payment fraud rules together, which is why this database fits a stream. That is the way in. The way out:
when a fraud rule fires inside the database, a bridge publishes the alert to the topic
fraud-alerts, and the analyst's dashboard reads Kafka, never the database. Why not let
dashboards listen to SurrealDB directly? We measured it: with two subscribers at once on
one node, they received 23 and 24 of 30 notifications, with no error. A topic keeps every
alert, and it can be read again.""")
    # El diagrama es un GIF: un pago recorre la entrada en violeta y una alerta la
    # salida en rosa, y queda el diagrama de siempre (anim.pipeline).
    picture(s, moving(mv["pipeline"]), x=int(MARGIN), y=int(TOP), max_w=I(12.13), max_h=I(4.0))
    text(s, MARGIN + I(0.15), TOP + I(4.4), I(11.8), I(0.45),
         "Live queries, two subscribers on one node: 23 and 24 of 30 notifications",
         size=17, color=MUTED, font=MONO)
    text(s, MARGIN + I(0.15), TOP + I(4.9), I(11.8), I(0.45),
         "The app's own payments skip Kafka: they already commit in one transaction",
         size=17, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Jorge, 50 s
    s = frame(prs, next(num), "The whole pipeline, one command", "Any student can rebuild it from the repository",
              notes="""
JORGE. Any other student has to be able to rebuild this, so the whole pipeline is one
compose file and one command. Health checks enforce the order: Kafka is healthy when it
lists its topics, SurrealDB when is-ready answers. Only then init loads the schema and
2,000 synthetic customers, creates the three topics with three partitions each, and exits
with code 0. After that the consumer, the bridge and the dashboard start, and the producer
last. Automatic topic creation is off, so a misspelt topic fails instead of appearing
silently. We tested it from a fresh clone on a second machine, our home server, and it
needs about one gigabyte of memory. The live demo runs the same scripts on the laptop.""")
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

    # ------------------------------------------------------------------ Jorge, 46 s
    s = frame(prs, next(num), "Kafka in KRaft mode", "No Zookeeper: the metadata quorum lives inside Kafka",
              notes="""
JORGE. How Kafka itself runs. Kafka needs a small consistent store for its own metadata:
which topics exist and which broker leads each partition. That used to be Zookeeper, a
separate cluster. In KRaft mode it lives inside Kafka, in an internal log replicated with
Raft among the controllers, and Kafka 4 removed Zookeeper completely. We run Kafka 3.9.1 as
one process that is both broker and controller, so the quorum has one voter. That shows
the mechanism; a production cluster would run three controllers, so the metadata survives
losing one. The broker has two listeners, one for the other containers and one for the
laptop. Now, what goes into it.""")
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

    # ------------------------------------------------------------------ Jorge, 49 s
    s = frame(prs, next(num), "Topics, keys and messages", "Key = source account: order per account, parallel across",
              notes="""
JORGE. Three topics, three partitions each. A partition is an ordered log, and every
message in it has a position, its offset. The key of every payment is the source account.
Kafka sends the same key to the same partition and keeps order inside a partition, so one
account's payments are applied in the order they were made, while different accounts run
in parallel. The value is JSON, with the amount as text, because a JSON number is a float
and money is not. Two fields matter later: id, chosen by the sender, which makes a
repeated copy recognisable, and at, the time the payment happened. A message nobody can
read goes to the third topic, the dead-letter topic.""")
    grid(s, MARGIN + I(0.3), TOP + I(0.2), [I(3.0), I(3.4), I(1.6), I(3.8)], I(0.66), [
        ["Topic", "Key", "Parts", "Value"],
        ["payments", "source account", "3", "the payment"],
        ["fraud-alerts", "account", "3", "the alert"],
        ["payments-dlq", "original key", "3", "original, reason in header"],
    ], size=19, first_col_bold=False)
    box(s, MARGIN + I(0.3), TOP + I(3.0), I(11.8), I(1.55),
        '{"id": "1796828792-0000132", "from": "c00472", "to": "c01506",\n'
        ' "amount": "34.94", "kind": "transfer",\n'
        ' "at": "2026-12-09T15:06:41.204118Z"}',
        font=MONO, size=19, fill=CARD)
    text(s, MARGIN + I(0.3), TOP + I(4.75), I(11.8), I(0.45),
         "same key -> same partition · replication factor 1 · retention 7 days (default)",
         size=17, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Jorge, 58 s
    s = frame(prs, next(num), "The producer", "A continuous stream, with the fraud planted inside",
              notes="""
JORGE. The producer sends ten payments per second until it is stopped. The hard part was
traffic that does not fool our own fraud rules. Payers and payees are separate accounts,
so random payments never close a cycle that looks like a money-mule ring. And a payer
almost always rests 76 seconds before paying again, because five payments in five minutes
is a burst alert: our first trial, 20 per second over 500 payers, flagged innocent
accounts. Every 30 seconds it plants real fraud, a ring of 900, 880 and 860 euros and a
burst of six charges, and in the next round a mule from the previous ring tries to take
500 euros out and is refused. For delivery it uses acks all and the idempotent producer:
if an acknowledgement is lost and it retries, the broker keeps one copy.""")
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

    # ------------------------------------------------------------------ Xabier, 72 s
    s = frame(prs, next(num), "The consumer: one effect per payment", "Commit after booking: at least once. The id: one effect",
              notes="""
XABIER. The consumer is where a payment can be lost or paid twice. Consumers in the same
group share the partitions, and the group remembers, for each partition, how far it has
got: its committed offset. We turned automatic commit off: the consumer commits an offset only after
SurrealDB says OK. So if it crashes in between, Kafka delivers the message again: that is
at least once. To make the second copy harmless, one function, stream apply, books the
payment and stores the message id in the same transaction, so the copy finds the id and
does not pay. We tested it by killing the consumer at message 25: 60 payments of 60.
Without the id, 61; committing first, 59. Two more things we found by running it. One
unreadable message used to stop the consumer forever; now it goes to the dead-letter
topic, is committed, and the partition moves on. And if a consumer dies silently, after
six seconds the group gives its partitions to the others. Let us see it run.""")
    # La fila es un GIF: cae después de pagar y antes de confirmar, vuelve a
    # llegar, el id ya está y se confirma (anim.redelivery). Por eso la tabla ya
    # no repite ese caso.
    picture(s, moving(mv["redelivery"]), x=int(MARGIN), y=int(TOP + I(0.1)), max_w=I(12.13),
            max_h=I(1.85))
    grid(s, MARGIN + I(0.3), TOP + I(2.1), [I(5.9), I(5.9)], I(0.6), [
        ["If", "Then"],
        ["unreadable, or 30 February", "to payments-dlq, committed, moves on"],
        ["two consumers write one account at once", "write conflict: retried, up to 8 times"],
        ["a consumer dies silently", "after 6 s the group rebalances"],
    ], size=18, first_col_bold=False)
    text(s, MARGIN + I(0.3), TOP + I(4.8), I(11.8), I(0.45),
         "enable.auto.commit=false · crash test: 60 of 60; 61 without id; 59 commit-first",
         size=17, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Xabier and Javier, 240 s
    s = frame(prs, next(num), "Live demo", "Running now, nothing recorded", notes="""
XABIER (4 minutes). Everything already started before the talk: stream-reset, then the
consumer, the bridge and the dashboard. Start the producer now.
0:00 Producer: 10 payments per second. Read one consumer line: partition, offset, id,
     done. "Each line is one ACID transaction in SurrealDB."
0:30 The producer plants the first ring. The consumer prints the ring sweep; the
     dashboard shows the money-mule alerts. "The alert was born in SurrealDB, left
     through Kafka, and the dashboard never touched the database." The burst rule runs
     inside each payment's transaction; the ring is found by the sweep, seconds after its
     last hop.
1:00 Second ring. From now on a mule of the previous ring tries 500 EUR and the consumer
     prints rejected (account_frozen).
1:50 Ctrl-C on the consumer, wait ten seconds with the producer running, start it again.
     "Kafka kept the messages; the consumer continues from its offset."
JAVIER 2:50 stream-queries: delay per minute (a jump there is the ten-second stop), the
     money path of the ring over the graph, and reconcile mismatches 0.
PLAN C, if neither the laptop nor the server works: type 16 and Enter to jump to the
recorded demo, and 9 and Enter to come back.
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

    # ------------------------------------------------------------------ Javier, 53 s
    s = frame(prs, next(num), "Kafka orders inside a partition, not across", "So the message carries the event time",
              notes="""
JAVIER. One thing we only found by running it. A money-mule ring is three payments: A to
B, B to C, C to A, each a bit smaller because the mule keeps a commission. Three source
accounts are three keys, so they can land in different partitions, and Kafka gives no
order across partitions. In our first continuous run the last hop was booked 17
milliseconds before the first, the detector saw the amount go up, and it only called it a
possible ring. The fix: the message carries the time the payment happened, and the
database books it at that time, accepted only within seven days back, Kafka's default
retention, and one minute ahead. After that, three planted rings gave nine ring alerts and
no possible ones.""")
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

    # ------------------------------------------------------------------ Javier, 55 s
    s = frame(prs, next(num), "Ingestion rate, measured", "Kafka is not the bottleneck", notes="""
JAVIER. How fast is it? On the laptop, the producer got about 5,800 messages per second
acknowledged with acks all. One consumer books 180 payments per second into SurrealDB, and
three consumers on the three partitions, 276: partitions are the unit of parallelism, but
the three share one database. So Kafka is not the bottleneck; the limit is one SurrealDB
transaction per payment. The delay from a payment happening to the ledger stays in tens of
milliseconds while the consumer keeps up; at 100 per second a queue starts to form and the
95th percentile jumps to 377 milliseconds. One fix mattered most: signing in once with a
token, instead of sending the password on every request, took a payment from 15 to 4.7
milliseconds. Xabier ran the test that breaks it.""")
    picture(s, g["ingestion"], y=int(TOP - I(0.2)), max_h=I(2.9))
    grid(s, MARGIN + I(1.3), TOP + I(2.85), [I(2.4), I(2.4), I(2.4), I(2.4)], I(0.48), [
        ["Rate", "p50 delay", "p95 delay", "messages"],
        ["10 msg/s", "27 ms", "34 ms", "200"],
        ["50 msg/s", "13 ms", "34 ms", "1,000"],
        ["100 msg/s", "11 ms", "377 ms", "2,000"],
    ], size=17, first_col_bold=False)
    text(s, MARGIN + I(0.3), TOP + I(5.0), I(11.8), I(0.45),
         "MacBook Air M3, Kafka and SurrealDB native, 2026-12-09", size=17, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Xabier, 62 s
    s = frame(prs, next(num), "Where it broke: 400,000 payments",
              "SurrealDB stopped, Kafka held the queue: 300 msg/s, home server", notes="""
XABIER. We loaded it on purpose with more than it could take: 50,000 customers and 300
payments per second for 22 minutes, 400,000 payments, on our home server. This line is the
consumer lag, the messages waiting in Kafka. Eight minutes in, at about 100,000 payments,
SurrealDB 3.2.4 stopped answering, right after rotating its write-ahead log. It never came
back by itself: it stayed like that for 33 minutes, until we restarted it. It matches a
known deadlock in its storage engine, fixed in the engine version that SurrealDB 4 ships;
we have not repeated the test there. Meanwhile the producer never noticed, and Kafka held
300,269 messages. After the restart the consumers continued from their offsets and drained
them. The restart had to be a kill, and that cost one payment the database had already
acknowledged, another known engine bug. The reconcile query Javier just ran is what found
it.""")
    picture(s, moving(mv["stress_lag"]), x=int(MARGIN), y=int(TOP - I(0.1)), max_w=I(6.4), max_h=I(4.6))
    for j, (head, sub, acc) in enumerate([
            ("SurrealDB 3.2.4", "stopped answering at ~100,000 payments; 33 min until our restart", False),
            ("Kafka", "held 300,269 waiting messages and lost none", True),
            ("The forced restart", "lost 1 acknowledged payment; reconcile found it", False)]):
        box(s, I(7.35), TOP + I(0.1) + j * I(1.45), I(5.35), I(1.2), head, sub=sub, accent=acc, size=20)
    text(s, MARGIN, TOP + I(4.65), I(12.1), I(0.45),
         "matches surrealkv #437 and #428 · db/stress/STRESS.md: every number, with its log",
         size=16, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Javier, 46 s
    s = frame(prs, next(num), "The same test, on our own design", "Measured, fixed, or next", notes="""
JAVIER. The same test also measured our own design. The ring search starts from every
transfer of the last seven days, and its cost grew in a straight line: 0.29 milliseconds
per transfer, so it passes its two-second period at about 7,000 transfers and one minute
at about 205,000. The fix is a design change, an incremental sweep over the new transfers
only. The burst detector counted the last five minutes from now, not from the payment's own
time, so with the queue behind it caught 12 of 44 planted bursts; that is fixed and has a
test. And reconcile takes 72 seconds on 900,000 entries, so it becomes a scheduled job.""")
    picture(s, g["stress_sweep"], x=int(MARGIN), y=int(TOP - I(0.1)), max_w=I(6.4), max_h=I(4.6))
    grid(s, I(7.2), TOP + I(0.1), [I(1.75), I(2.25), I(1.55)], I(1.05), [
        ["What", "Measured", "Status"],
        ["Ring sweep", "0.29 ms per transfer: 60 s at ~205,000", "next: incremental"],
        ["Burst detector", "window from now: 12 of 44 while lagging", "fixed, with a test"],
        ["fn::reconcile()", "72 s on 900,688 entries", "a scheduled job"],
    ], size=15, first_col_bold=False)

    # ------------------------------------------------------------------ Javier, 52 s
    s = frame(prs, next(num), "Kafka with SurrealDB", "What the pair does well, what it does not", notes="""
JAVIER. So, Kafka with SurrealDB. The split is clean: Kafka is the durable, ordered,
replayable transport, and SurrealDB is where a payment becomes true, with the ledger, the
graph and the rules in one transaction, which is what makes idempotency simple. To scale
we add consumers, up to one per partition, and SurrealDB nodes over TiKV; we measured only
one database. The limits: SurrealDB's own Kafka import, Surreal Sync, expects Protobuf and
turns each message into an upsert, and a payment needs a function with checks, so the
consumer is our own code. Live queries only see their node, so the bridge runs one per
node. And with one broker we show the mechanism, not Kafka's fault tolerance, which needs
three brokers and two in-sync replicas.""")
    for i, (head, items, acc) in enumerate([
            ("Does well", [("Durable transport + ACID booking", None),
                           ("Idempotency in one transaction", None),
                           ("Rules react inside the database", None)], True),
            ("Limits", [("Kafka import: Protobuf to upserts", "so the consumer is our own code"),
                        ("Live queries see one node", "so one bridge per node"),
                        ("One broker: mechanism, not HA", "production: 3 brokers, min.insync.replicas=2")],
             False)]):
        x = MARGIN + I(0.3) + i * I(6.1)
        box(s, x, TOP + I(0.2), I(5.6), I(0.85), head, accent=acc, size=24)
        for j, (item, sub) in enumerate(items):
            box(s, x, TOP + I(1.3) + j * I(1.2), I(5.6), I(1.0), item, sub=sub, size=20)

    # ------------------------------------------------------------------ Javier, 12 s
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
    box(s, MARGIN + I(0.3), TOP - I(0.2), I(11.8), I(1.05),
        "LET $members = (SELECT VALUE detail.rings[0] FROM fraud_alert WHERE kind = 'mule_ring'\n"
        "    ORDER BY at DESC LIMIT 1)[0].map(|$s| type::record($s));\n"
        "SELECT in AS from, out AS to, amount, at FROM transfer\n"
        "WHERE in IN $members AND out IN $members ORDER BY at;", font=MONO, size=13, fill=CARD)
    grid(s, MARGIN + I(0.3), TOP + I(0.95), [I(1.6), I(4.2), I(3.0), I(3.0)], I(0.36), [
        ["amount", "at", "from", "to"],
        ["900", "2026-12-09T15:32:58.974280Z", "account:c01833", "account:c01834"],
        ["880", "2026-12-09T15:32:58.974366Z", "account:c01834", "account:c01835"],
        ["860", "2026-12-09T15:32:58.974422Z", "account:c01835", "account:c01833"],
    ], size=15, first_col_bold=False)
    box(s, MARGIN + I(0.3), TOP + I(2.5), I(11.8), I(1.2),
        "RETURN { frozen_accounts: count(SELECT id FROM account WHERE frozen_at != NONE),\n"
        "  messages_applied: count(SELECT id FROM stream_msg WHERE status = 'done'),\n"
        "  reconcile_mismatches: count(fn::reconcile()),\n"
        "  money_in_customer_accounts: math::sum(SELECT VALUE balance FROM account WHERE kind = 'customer') };",
        font=MONO, size=13, fill=CARD)
    grid(s, MARGIN + I(0.3), TOP + I(3.8), [I(5.0), I(3.0)], I(0.33), [
        ["messages_applied", "2746"],
        ["frozen_accounts", "24"],
        ["reconcile_mismatches", "0"],
        ["money_in_customer_accounts", "4059625.60"],
    ], header=False, size=13, first_col_bold=False)

    # ------------------------------------------------------------------ backup, not timed
    s = frame(prs, next(num), "Backup: the live demo, recorded",
              "Only if the live demo fails. Recorded on this laptop, 2026-12-12", notes="""
XABIER and JAVIER. Plan C, only if neither the laptop nor the server works: the same demo
recorded on this laptop on 12 December, 4 minutes, with the same script as slide 8, so
the narration is the same. Two takes joined with a fade: the pipeline (producer,
consumer, bridge, dashboard; the first ring just after 0:35, the frozen mule just after
1:05, the Ctrl-C at 1:52, the consumer back at about 2:04), and the queries from 2:57: the delay jumps
to 896 and 636 ms in the minutes of the stop and returns to 15, 6 payments refused as
account_frozen, the latest ring over the graph 900, 880 and 860, and reconcile mismatches
0. Back to the talk: type 9 and Enter.""")
    video = HERE / "assets" / "video" / "kafka-demo.mp4"
    poster = HERE / "assets" / "video" / "kafka-poster.png"
    vh = BOTTOM - TOP                     # 16:9 exacto y centrado, para que no se estire
    vw = int(vh * 16 / 9)
    if STATIC or not video.exists():
        picture(s, poster, x=int((W - vw) / 2), y=int(TOP), max_w=vw, max_h=vh)
    else:
        s.shapes.add_movie(str(video), int((W - vw) / 2), TOP, vw, vh,
                           poster_frame_image=str(poster), mime_type="video/mp4")

    out = HERE / ("dominican-express-kafka-static.pptx" if STATIC else "dominican-express-kafka.pptx")
    prs.save(out)
    return out


if __name__ == "__main__":
    print(build())
