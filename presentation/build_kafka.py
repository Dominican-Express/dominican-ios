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
inside SurrealDB. Today is about how that bank takes in a continuous stream of payments
through Kafka, books every one of them exactly once, and sends its fraud alerts back out.
Then we run it live, and we finish with what we measured.""")
    cover(s)

    # ------------------------------------------------------------------ Jorge, 45 s
    s = frame(prs, next(num), "The bank in one database", "SurrealDB is the source of truth. No backend in between",
              notes="""
JORGE. One minute of context. The whole bank lives inside SurrealDB: the ledger, the
transfer graph, the permissions and the fraud rules. The app talks to the database
directly, through HAProxy, and a payment from the app commits in one transaction across
the cluster, with Raft keeping two of three copies. Keep this in mind, because it decides
where Kafka goes: the database is the source of truth, so Kafka does not sit in the
middle. It sits at the edges.""")
    y0 = TOP + I(0.55)
    box(s, I(0.5), y0 + I(0.75), I(1.75), I(1.0), "iPhone app", size=20)
    box(s, I(2.85), y0 + I(0.75), I(1.95), I(1.0), "HAProxy", sub=":8100", size=20)
    box(s, I(5.45), y0, I(1.85), I(0.9), "Node A", size=20)
    box(s, I(5.45), y0 + I(1.6), I(1.85), I(0.9), "Node B", size=20)
    box(s, I(7.95), y0 + I(0.75), I(1.5), I(1.0), "PD", size=20)
    box(s, I(10.1), y0 + I(0.75), I(2.7), I(1.0), "TiKV x3", sub="Raft 2 of 3", accent=True, size=20)
    arrow(s, I(2.25), y0 + I(1.25), I(2.85), y0 + I(1.25))
    arrow(s, I(4.8), y0 + I(1.25), I(5.45), y0 + I(0.45))
    arrow(s, I(4.8), y0 + I(1.25), I(5.45), y0 + I(2.05))
    arrow(s, I(7.3), y0 + I(0.45), I(7.95), y0 + I(1.25))
    arrow(s, I(7.3), y0 + I(2.05), I(7.95), y0 + I(1.25))
    arrow(s, I(9.45), y0 + I(1.25), I(10.1), y0 + I(1.25))
    for i, (what, sub) in enumerate([("ledger", "double entry"), ("graph", "transfers are edges"),
                                     ("rules", "events, ring sweep"), ("permissions", "per field")]):
        x = I(0.5) + i * I(3.1)
        text(s, x, y0 + I(3.05), I(2.9), I(0.45), what, size=20, font=MONO, color=VIOLET)
        text(s, x, y0 + I(3.5), I(2.9), I(0.45), sub, size=18, color=MUTED)

    # ------------------------------------------------------------------ Jorge, 60 s
    s = frame(prs, next(num), "Why a stream, and why at the edges", "Payments from outside come in, alerts go out",
              notes="""
JORGE. A real bank also receives payments that do not come from its app: the card
network, other banks, the Bizum gateway. They arrive as a continuous stream, and every
one must be booked exactly once and checked for fraud as it happens. That is the way in.
The way out: when the fraud rules fire, every analyst's screen must hear it. SurrealDB
can push changes with live queries, but a live query only sees its own node, keeps
nothing for a client that was not listening, and with two listeners we measured lost
notifications, 23 and 24 out of 30. So the alerts also leave through Kafka. And the app's
own payments do not go through Kafka at all: they already commit in one transaction.""")
    flow(s, TOP + I(0.3), [("Card network, banks", None, False), ("payments", "topic", True),
                           ("SurrealDB", "books, decides", False), ("fraud-alerts", "topic", True),
                           ("Dashboards", "analysts", False)])
    grid(s, MARGIN + I(0.3), TOP + I(1.75), [I(5.4), I(6.2)], I(0.7), [
        ["Why not straight from the database", ""],
        ["LIVE SELECT sees one node", "alerts from the other node never arrive"],
        ["Keeps nothing for late listeners", "a dashboard started later misses them"],
        ["Two listeners: 23 and 24 of 30", "notifications lost, no error"],
    ], size=19, first_col_bold=False)
    text(s, MARGIN + I(0.3), TOP + I(4.75), I(11.8), I(0.5),
         "The app's own payments skip Kafka: one transaction already", size=18, color=MUTED, font=MONO)

    # ------------------------------------------------------------------ Jorge, 60 s
    s = frame(prs, next(num), "Kafka in KRaft mode", "No Zookeeper: the metadata quorum lives inside Kafka",
              notes="""
JORGE. How Kafka runs. Kafka needs a small consistent store for its own metadata: which
topics exist and which broker leads each partition. That used to be Zookeeper, a separate
cluster. In KRaft mode it lives inside Kafka, in an internal log replicated with Raft
among the controllers, the same majority idea as TiKV under our database. Kafka 4 removed
Zookeeper completely. We run one node that is both broker and controller, Kafka 3.9.1, in
Docker. It has two doors: kafka 29092 for the other containers and localhost 9092 for the
laptop, and each client is told the address it came through. In production there would
be three controllers, so the metadata survives losing one.""")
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
    s = frame(prs, next(num), "Why Kafka and not Redis Streams", "Both are logs. What happens after the write differs",
              notes="""
JORGE. The course gave us two options, Kafka and Redis Streams, and both would run this
demo. What separates them is what happens to a message after it is written. Redis keeps
the stream in memory and copies it to replicas asynchronously, so a failover can lose a
write it already acknowledged. For a notification that is fine; for a payment it is not.
Kafka writes it to disk, on two of three brokers before saying OK. It keeps messages after
they are read, so we can rewind and read again, like our ledger where nothing is deleted.
And it splits one stream over many nodes by account. Now Xabier explains how the messages
are built.""")
    grid(s, MARGIN + I(0.3), TOP + I(0.3), [I(4.0), I(3.9), I(3.9)], I(0.78), [
        ["", "Kafka", "Redis Streams"],
        ["An accepted payment", "on 2 of 3 brokers first", "in memory, async copies"],
        ["Read it again", "rewind the offset", "until it is trimmed"],
        ["One stream, many nodes", "partitions by account", "one key, one node"],
        ["Retried send", "idempotent producer", "not built in"],
    ], size=20, first_col_bold=False)
    text(s, MARGIN + I(0.3), TOP + I(4.45), I(11.8), I(0.5),
         "Redis fits a cache or notifications. A payment cannot disappear", size=18, color=MUTED,
         font=MONO)

    # ------------------------------------------------------------------ Xabier, 60 s
    s = frame(prs, next(num), "Topics, keys and messages", "Key = source account: order per account, parallel across",
              notes="""
XABIER. Three topics, three partitions each. Payments come in on payments, and the key of
every message is the source account. Kafka sends every message with the same key to the
same partition and keeps them in order there, so the payments of one account are applied
in the order they were made, while different accounts are processed in parallel. The
value is JSON. The amount travels as text, because a JSON number is a float and money is
not. The id is chosen by the sender and is what makes a repeated copy recognisable. And
at is the time the payment happened, which turned out to matter, as Javier will show.
Messages nobody can read go to a dead-letter topic instead of blocking the partition.""")
    grid(s, MARGIN + I(0.3), TOP + I(0.2), [I(3.0), I(3.4), I(1.6), I(3.8)], I(0.66), [
        ["Topic", "Key", "Parts", "Value"],
        ["payments", "source account", "3", "the payment"],
        ["fraud-alerts", "account", "3", "the alert"],
        ["payments-dlq", "original key", "3", "unreadable + reason"],
    ], size=19, first_col_bold=False)
    box(s, MARGIN + I(0.3), TOP + I(3.0), I(11.8), I(1.55),
        '{"id": "1796828792-0000132", "from": "c00472", "to": "c01506",\n'
        ' "amount": "34.94", "kind": "transfer", "at": "2026-12-09T15:06:41.204118Z"}',
        font=MONO, size=19, fill=CARD)

    # ------------------------------------------------------------------ Xabier, 75 s
    s = frame(prs, next(num), "No payment twice, no payment lost", "The message id commits with the payment",
              notes="""
XABIER. The guarantee. Kafka delivers at least once: if the consumer dies after paying and
before confirming the offset, the same message comes again. So the consumer calls one
function inside SurrealDB, stream apply. It looks up the message id; if it is there and
its SHA-256 fingerprint matches, it is a copy and nothing happens. If not, it validates
and books the payment, and records the id in the same transaction. At least once plus an
idempotent write gives exactly one effect, with no distributed transaction between Kafka
and the database. We proved it by killing the consumer at message 25: 60 of 60. The two
wrong designs are in the test so that it is seen failing: without the id, 61; confirming
the offset before paying, 59.""")
    flow(s, TOP + I(0.25), [("message", "from Kafka", False), ("seen id?", "copy: skip", True),
                            ("validate", "frozen, funds", False), ("book it", "id, same transaction", True),
                            ("commit offset", "after OK", False)], w=I(2.1), gap=I(0.4), size=17)
    grid(s, MARGIN + I(0.3), TOP + I(1.65), [I(6.2), I(2.7), I(2.9)], I(0.72), [
        ["Consumer killed at message 25", "Applied", ""],
        ["Pay, record the id, then commit", "60 of 60", "correct"],
        ["Pay without recording the id", "61 of 60", "paid twice"],
        ["Commit first, then pay", "59 of 60", "lost"],
    ], size=20, first_col_bold=False, highlight_row=1)
    text(s, MARGIN + I(0.3), TOP + I(4.75), I(11.8), I(0.5),
         "8 copies at once: paid once. Same id, other content: id_reused", size=18, color=MUTED,
         font=MONO)

    # ------------------------------------------------------------------ Xabier and Javier, 240 s
    s = frame(prs, next(num), "Live demo", "Running now, nothing recorded", notes="""
XABIER (4 minutes). Everything already started before the talk: stream-reset, then the
consumer, the bridge and the dashboard. Start the producer now.
0:00 Producer: 10 payments per second. Read one consumer line: partition, offset, id,
     done. "Each line is one ACID transaction in SurrealDB."
0:50 The producer plants a ring. The consumer prints the ring sweep; the dashboard shows
     three money-mule alerts. "The alert was born in SurrealDB, left through Kafka, and
     the dashboard never touched the database."
1:50 Ctrl-C on the consumer, wait ten seconds with the producer running, start it again.
     "Kafka kept the messages; the consumer continues from its offset."
JAVIER 2:50 stream-queries: delay per minute, the money path of the ring over the graph,
     and reconcile mismatches 0.
If the consumer shows nothing after 20 seconds, switch to the server (demo.sh tunnel) or
the recorded video, without apologising, and narrate the same.""")
    commands(s, [("demo.sh stream-consume", "payments into SurrealDB"),
                 ("demo.sh stream-bridge", "alerts out to Kafka"),
                 ("demo.sh stream-alerts", "a dashboard reading Kafka"),
                 ("demo.sh stream-live", "10/s, a ring every 30 s"),
                 ("Ctrl-C, then restart", "continues from its offset"),
                 ("demo.sh stream-queries", "what is in SurrealDB")])

    # ------------------------------------------------------------------ Javier, 60 s
    s = frame(prs, next(num), "Kafka orders inside a partition, not across", "So the message carries the event time",
              notes="""
JAVIER. Something we only found by running it. A money-mule ring is three payments: A to B,
B to C, C to A, each one a bit smaller because the mule keeps a commission. Three source
accounts, so three keys, so they travel in three different partitions, and Kafka does not
order across partitions. In our first continuous run the last hop was booked 17
milliseconds before the first. The detector saw the amount go up instead of down and only
called it a possible ring. The fix: the producer writes the time the payment happened in
the message, and the database books it at that time, accepted only within seven days
back, Kafka's retention, and one minute ahead. After that, three planted rings gave nine ring alerts and no
possible ones.""")
    for i, (hop, part, amt) in enumerate([("A to B", "partition 0", "900"), ("B to C", "partition 2", "880"),
                                          ("C to A", "partition 1", "860")]):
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
JAVIER. How fast is it? We measured it end to end. Kafka accepts about 5,800 messages per
second with acks all. One consumer books 180 payments per second into SurrealDB, and three
consumers on the three partitions about 290: partitions are the unit of parallelism, but
the three share one database. The delay from the moment a payment happens to the moment it
is in the ledger stays in tens of milliseconds while the consumer keeps up, and at 100 per
second, close to the capacity of one consumer, the 95th percentile jumps to 377
milliseconds: a queue is forming. The limit is one SurrealDB transaction per payment, with
the double entry, the graph edge and the fraud events inside it.""")
    picture(s, g["ingestion"], y=int(TOP - I(0.2)), max_h=I(2.9))
    grid(s, MARGIN + I(1.3), TOP + I(2.85), [I(2.4), I(2.4), I(2.4), I(2.4)], I(0.48), [
        ["Rate", "p50 delay", "p95 delay", "messages"],
        ["10 msg/s", "27 ms", "34 ms", "200"],
        ["50 msg/s", "13 ms", "34 ms", "1,000"],
        ["100 msg/s", "11 ms", "377 ms", "2,000"],
    ], size=17, first_col_bold=False)

    # ------------------------------------------------------------------ Javier, 45 s
    s = frame(prs, next(num), "Where the time goes", "One transaction per payment, and its CPU", notes="""
JAVIER. Where the time goes. At first each payment took 15 milliseconds, and a plain
RETURN 1 took 10.7. With a user and password on every request, SurrealDB checks the root
password with argon2 each time, which is slow on purpose. Signing in once and sending the
token: 0.12 milliseconds per request, and a payment went down to 4.7, three times the
throughput. Committing the offset every 100 messages instead of every one changed nothing
measurable. And the same compose on our home server, a 2019 laptop CPU, gives 23
milliseconds per payment and 35 per second: the database's CPU sets the rate, not Kafka
and not the disk.""")
    grid(s, MARGIN + I(0.3), TOP + I(0.3), [I(6.4), I(2.7), I(2.7)], I(0.85), [
        ["Measured", "Before", "After"],
        ["Request with user and password, then token", "10.7 ms", "0.12 ms"],
        ["One payment, end to end", "15 ms", "4.7 ms"],
        ["Offset commit every message, every 100", "180/s", "no gain"],
        ["Same compose, M3 laptop, 2019 server CPU", "4.7 ms", "23 ms"],
    ], size=20, first_col_bold=False, highlight_row=2)

    # ------------------------------------------------------------------ Javier, 45 s
    s = frame(prs, next(num), "Kafka with SurrealDB", "What the pair does well, what it does not", notes="""
JAVIER. So, Kafka with SurrealDB. The split is clean: Kafka is the durable, ordered,
replayable transport, and SurrealDB is where a payment becomes true, with the ledger, the
graph and the rules in one transaction, which is what makes idempotency simple. The
database reacts to the stream by itself and pushes its conclusions back out. The limits:
there is no ready Kafka Connect sink for SurrealDB, so the consumer is our own code; live
queries only see their node, so the bridge runs one per node; the ring sweep runs every
two seconds, not per message; and with one broker we show the mechanism, not Kafka's own
fault tolerance, which needs three brokers and min in-sync replicas of two.""")
    for i, (head, items, acc) in enumerate([
            ("Does well", ["Durable transport + ACID booking", "Idempotency in one transaction",
                           "Rules react inside the database"], True),
            ("Limits", ["No Kafka Connect sink: own consumer", "Live queries see one node",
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

    out = HERE / "dominican-express-kafka.pptx"
    prs.save(out)
    return out


if __name__ == "__main__":
    print(build())
