# Streaming with Kafka: real-time payments into SurrealDB

Dominican Express: Xabier Ariznabarreta, Jorge Pérez and Javier Pérez.

Project II of Advanced Databases. This extends our SurrealDB bank (the rest of
`db/`) with a real-time ingestion pipeline: payments arrive continuously
through Apache Kafka in KRaft mode, a consumer writes each one into SurrealDB
as a ledger transaction, the fraud rules inside the database react to them,
and the alerts leave through Kafka again to the analysts' dashboards.

Everything runs with one command and can be reproduced on any machine with
Docker:

```sh
git clone https://github.com/Dominican-Express/dominican-ios.git
cd dominican-ios/db
docker compose up -d --build        # Kafka (KRaft), SurrealDB and the whole pipeline
docker compose logs -f consumer     # payments landing in SurrealDB
docker compose logs -f dashboard    # fraud alerts read from Kafka
docker compose run --rm queries     # check the data in the database
docker compose run --rm test        # the consumer crash test (section 2)
docker compose down -v              # stop and delete everything
```

From the submitted zip instead of `git clone`: unzip it and `cd db`; the rest
is the same. The zip keeps `db/` as its top folder, so the paths in this guide
do not change.

Contents:
1. [Selected use case](#1-selected-use-case)
2. [System architecture](#2-system-architecture)
3. [Setup and execution guide](#3-setup-and-execution-guide)
4. [Code explanation](#4-code-explanation)
5. [Querying the data](#5-querying-the-data)
6. [Reflection](#6-reflection)

## 1. Selected use case

### The real-time scenario

Payments made in our iOS app go straight into SurrealDB through its API, in one
transaction. A real bank also receives payments from outside: the card
network, other banks, the Bizum gateway. Those arrive as a continuous stream,
thousands per second at a real bank, and each one has to be booked exactly
once, in order for its account, and checked for fraud while it happens. When
the fraud rules fire, every analyst's screen has to hear about it.

So the pipeline has two directions:

- **In:** external payments, topic `payments` → consumer → SurrealDB ledger.
- **Out:** fraud alerts raised inside SurrealDB → topic `fraud-alerts` →
  dashboards that never touch the database.

SurrealDB stays the source of truth. Kafka carries messages in and out; it
never decides whether a payment is valid.

### Why SurrealDB is a good fit for this streaming workload

- **Each message becomes a real transaction.** A payment is not one row: it is
  a ledger entry pair (double entry), two balance updates, a graph edge between
  the two accounts and the record that marks the message as applied. SurrealDB
  does all of it atomically, so a crash can never leave a payment half booked
  (section 2, delivery).
- **The data arrives as a graph and is queried as a graph.** Every payment is a
  `transfer` edge between two accounts. Money-mule rings are cycles in that
  graph, and SurrealDB finds them by traversing the same data the consumer
  writes, with no export to a separate graph database.
- **Rules react per message, inside the database.** Burst and impossible-travel
  detectors are `DEFINE EVENT`s that run in the payment's own transaction, and
  a frozen account refuses the next payment in the same place where it is
  booked.
- **It can push changes out.** `LIVE SELECT` streams new alerts to the bridge
  that publishes them on Kafka.
- **One engine.** Document, graph, relational and real-time features in one
  process: the streaming layer adds Kafka and nothing else.

### Why Kafka and not Redis Streams

Both are append-only logs with consumer groups and both would run this demo.
What separates them is what happens to a message after it is written
(decision 21 in [DECISIONS.md](DECISIONS.md)).

| | Kafka | Redis Streams |
|---|---|---|
| Where messages live | On disk, kept for a retention period (7 days by default) whether or not they were read | In memory, persisted by snapshots or an append file; trimmed by length or id |
| An acknowledged message lost | With `acks=all` and `min.insync.replicas=2` on three brokers, a write is on two brokers before the producer gets its OK | Replication is asynchronous; `WAIT` can ask for copies, but a failover can still lose acknowledged writes |
| Reading again | Any consumer group can rewind its offset and replay the topic | Possible while the entries have not been trimmed |
| Scaling one stream | A topic is split into partitions over brokers; order is kept per key | One stream is one key, so it lives on one node |
| Duplicates from the producer | Idempotent producer: the broker drops a retried copy | Not built in |
| Cost | A JVM process: about 340 MB natively, 614 MB in our container | Very light, often already there as a cache |

We chose Kafka for three reasons, all about money: an accepted payment cannot
disappear, the stream is a log we can read again (like our ledger, where
nothing is deleted), and order per account has to hold while many accounts are
processed in parallel. Redis is the right tool for a cache, rate limiting or
short-lived notifications; we needed none of those.

## 2. System architecture

```
                         docker compose (db/docker-compose.yml)
 ┌──────────────────────────────────────────────────────────────────────────────┐
 │                                                                              │
 │  producer ──► topic payments ──► consumer ──► fn::stream_apply ──► SurrealDB  │
 │  (live: 10      key = source       group         one ACID transaction:       │
 │   msg/s, a      account,           "ledger"      ledger, balances, graph     │
 │   ring every    3 partitions          │          edge, message id            │
 │   30 s)                               │ unreadable              │            │
 │                                       ▼                         │ events and │
 │                               topic payments-dlq                │ ring sweep │
 │                                                                 ▼            │
 │  dashboard ◄── topic fraud-alerts ◄── bridge ◄── LIVE SELECT fraud_alert     │
 │  (analyst)     key = account          (one live query per SurrealDB node)    │
 │                                                                              │
 │  kafka: one process, broker + controller (KRaft)    surrealdb: SurrealKV     │
 └──────────────────────────────────────────────────────────────────────────────┘
        localhost:9092 (Kafka)            localhost:8099 (SurrealDB, Surrealist)
```

### Components

| Component | What it is | Role |
|---|---|---|
| Kafka | `apache/kafka:3.9.1`, one node in KRaft mode | Durable log for the three topics. The same process is broker (stores and serves messages) and controller (keeps the cluster metadata) |
| Producer | `demo/stream_producer.py` | Plays the card network and other banks. `live` sends payments continuously; `demo` is a fixed script for class; `test` feeds the crash test |
| Consumer | `demo/stream_consumer.py`, group `ledger` | Reads `payments`, calls `fn::stream_apply` in SurrealDB for each message, commits the offset after the database answers OK. Every 2 s it runs the ring sweep |
| SurrealDB | `surrealdb/surrealdb:v3.2.4`, SurrealKV storage | The bank: schema in `schema/`, the streaming entry point in `schema/11_stream.surql` |
| Bridge | `demo/alert_bridge.py` | A `LIVE SELECT` on `fraud_alert` per SurrealDB node, published to `fraud-alerts` |
| Dashboard | `demo/alert_feed.py` | An analyst's screen: reads `fraud-alerts` from the beginning, never queries SurrealDB |
| Init | `demo/stream_init.py` | One-off: schema, seed, 2,000 synthetic customers, the three topics |

### KRaft: Kafka without Zookeeper

Kafka needs a small consistent store for its own metadata: which topics exist,
which broker leads each partition. It used to live in Zookeeper, a separate
cluster. In KRaft mode it lives in Kafka itself, in an internal log replicated
with Raft among the controller nodes, the same majority idea that TiKV uses in
our SurrealDB cluster ([CLUSTER.md](CLUSTER.md)). Kafka 4 removed Zookeeper
altogether.

Our compose runs one node with both roles (`KAFKA_PROCESS_ROLES:
broker,controller`); the controller listens on 9093 and the quorum has one
voter, `1@kafka:9093`. A production cluster would run three controllers so that
the metadata survives losing one.

The broker has two listeners: `kafka:29092` for the other containers and
`localhost:9092` for programs on the host. Each client is told the address it
came in through, which is why the same broker works from inside and outside
Docker.

### Topics, keys and message format

| Topic | Key | Partitions | Value |
|---|---|---|---|
| `payments` | source account (`c00472`) | 3 | the payment, JSON below |
| `fraud-alerts` | account the alert is about | 3 | the alert as stored in SurrealDB |
| `payments-dlq` | the original key | 3 | the unreadable message as it came, with `reason` and `source` headers |

```json
{"id": "1796828792-0000132", "from": "c00472", "to": "c01506",
 "amount": "34.94", "kind": "transfer", "at": "2026-12-09T15:06:41.204118Z"}
```

- `id` is the payment's own id, chosen by the sender. It is what makes a
  redelivered copy recognisable (section 4).
- `amount` is text, not a JSON number: a JSON number is a float and money is
  not. The consumer accepts up to 9 digits and 2 decimals, ASCII only.
- `kind` is `transfer`, `bizum` or `payroll`, what can arrive from outside.
- `at` is the **event time**, when the payment happened, in UTC with
  microseconds. It is what goes into the ledger (section 6 explains why).

**Why the source account is the key.** Kafka sends all messages with the same
key to the same partition and keeps them in order inside it. So the payments of
one account are applied in the order they were made, while different accounts
are spread over the partitions and processed in parallel. Order across
partitions is not guaranteed, and that matters (section 6).

Topics are created by `init` with 3 partitions; `auto.create.topics.enable` is
off so that a misspelt topic name fails instead of silently creating a new one.

### Delivery: no payment twice, no payment lost

There are two hops, each with its own guarantee.

**Producer to Kafka.** `acks=all` and the idempotent producer: if the broker's
reply is lost and the producer retries, the broker drops the copy. With one
broker `acks=all` waits for that broker only; with three and
`min.insync.replicas=2` it would wait for two.

**Kafka to SurrealDB.** Kafka delivers at least once. The consumer applies the
payment first and commits the offset only after SurrealDB answers OK. If it
dies in between, Kafka delivers the message again, and `fn::stream_apply`
recognises it: the message id is stored in `stream_msg` in the same
transaction as the payment, so the second copy finds the record and does not
pay. At least once plus an idempotent write gives each payment exactly one
effect.

**Malformed messages** (not JSON, a missing field, an amount like `1.`, an
unknown kind, a bad timestamp) go to `payments-dlq` with the reason in a header,
and their offset is committed. Otherwise Kafka would hand the same message back
after every restart and the partition would be stuck behind it forever.

**Proved by `demo.sh stream-test`** or `docker compose run --rm test` (about
1 min): 2 malformed messages and 60
payments, the consumer killed at message 25 at the worst moment for each mode,
then started again until the topic is empty.

| Consumer mode | Transfers applied | |
|---|---|---|
| `safe`: pay, record the id, then commit | 60 of 60 | correct |
| `no-dedup`: pay without recording the id | 61 of 60 | the redelivered message is paid twice |
| `commit-first`: commit, then pay | 59 of 60 | the message is lost |

In all three the total balance is unchanged, `fn::reconcile()` is empty and
the 2 malformed messages are in `payments-dlq`: the ledger is never half
written, the damage is a whole payment too many or too few. The two wrong modes
are there so that the test is seen failing. Without Kafka, the same test also
sends 8 copies of one message at once (paid once), a different message reusing
an id (`id_reused`) and a kind that only the bank may create (`invalid_kind`).

## 3. Setup and execution guide

### 3.1 With Docker (recommended)

You need Docker with Compose v2 (`docker compose version`) and about 1 GB of
free memory: measured on the server, Kafka uses 614 MB (512 MB of it is the
heap it reserves), SurrealDB 265 MB and each Python service under 40 MB.
Nothing else: Python, Kafka and SurrealDB all run in containers.

```sh
git clone https://github.com/Dominican-Express/dominican-ios.git   # or unzip the submission
cd dominican-ios/db                                                # (from the zip: cd db)
docker compose up -d --build
```

What happens, in order (about a minute the first time, most of it pulling
images):

1. **Kafka starts in KRaft mode.** Service `kafka`, no Zookeeper container. It
   is healthy when `kafka-topics.sh --list` answers.
2. **SurrealDB starts.** Service `surrealdb`, with versioned SurrealKV storage.
3. **`init` loads the database and creates the topics**, then exits with code
   0: schema (`schema/*.surql`), the 5 demo customers, 2,000 synthetic
   customers with 2,000 EUR each, and `payments`, `fraud-alerts` and
   `payments-dlq` with 3 partitions each. If the database already exists
   (a second `up`), it keeps it and only creates missing topics.
4. **The consumer, the bridge and the dashboard start**, and then **the
   producer**, which sends 10 payments per second and plants a money-mule ring
   and a burst of charges every 30 seconds.

The same start, one step at a time, if you want to see each part come up:

```sh
docker compose up -d kafka surrealdb          # 1 and 2: wait until both are healthy
docker compose up init                        # 3: prints what it loaded, exits 0
docker compose up -d consumer bridge dashboard
docker compose up -d producer                 # 4: the stream starts
```

In the third command Compose runs `init` again, because the consumer depends on
it; it finds the database loaded and keeps it (`already loaded, kept as it is`).

Watch it work:

```sh
docker compose ps -a                 # init: exited (0); the rest: running
docker compose logs -f producer      #   sent 102 (10 msg/s) / planted ring c01701 -> ...
docker compose logs -f consumer      #   p2@34  1796828792-0000132  c00472 -> c01506  34.94  done
docker compose logs -f dashboard     #   [0.85]  money-mule ring  account:c01701  (partition 2, offset 0)
```

`init` creates the topics with the Kafka admin API (`stream_init.py`,
`create_topics`). The same thing by hand, with Kafka's own tool:

```sh
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 \
  --create --if-not-exists --topic payments --partitions 3 --replication-factor 1
```

The topics can be inspected with the same tools inside the container:

```sh
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --describe --topic payments
docker compose exec kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --describe --group ledger
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic payments --from-beginning --max-messages 3
```

`kafka-consumer-groups.sh` shows, per partition, the committed offset of the
group `ledger` and its lag: how many messages wait to be applied.

Three consumers instead of one, one per partition (watch the group share them
out with the command above):

```sh
docker compose up -d --scale consumer=3
```

**Verify that the data is in the database:**

```sh
docker compose run --rm queries      # the six queries of section 5
```

or open [Surrealist](https://surrealist.app) and connect to
`ws://localhost:8099`, user `root`, password `root`, namespace `dx`, database
`stream`.

Change the load with environment variables, for example
`RATE=12 FRAUD_EVERY=10 docker compose up -d producer`. Each payer waits 76 s
between payments (section 4), so 2,000 customers (1,000 payers) sustain about
13 payments per second; above that, payers are reused sooner and the burst
detector fires on innocent accounts. For more, start over with a larger
population: `docker compose down -v`, then
`CUSTOMERS=10000 RATE=50 docker compose up -d --build`.

The dashboard uses the fixed group `dashboard`, so it reads the topic from the
beginning only the first time; restarted, it continues where it left off. Any
other group starts from the beginning:
`docker compose run --rm dashboard python3 alert_feed.py --group analyst-2`.

Measure the ingestion rate (section 6) with the producer stopped:

```sh
docker compose stop producer
docker compose run --rm bench        # about 5 minutes
```

Run the crash test of section 2 in Docker (its own databases and topics; about
a minute; the test prints in Spanish, `TODO EN ORDEN` means all correct):

```sh
docker compose run --rm test
```

Stop with `docker compose down` (keeps the data and the messages in volumes)
or `docker compose down -v` (deletes them). Stopping sends Ctrl-C to the Python
services, so the consumer commits what it applied and hands its partitions over
at once.

Ports are published on `127.0.0.1` only, so nothing is open to the network.
They are the same ports as 3.3: run one setup or the other, not both.

### 3.2 On a server

We run the same compose on a home server and drive it from the laptop. On
2026-12-09 we ran it there from a fresh `git clone` of this repository: `init`
loaded the 2,000 customers in 27.3 s and `docker compose run --rm test` printed
`TODO EN ORDEN`. On the server, the steps of 3.1. On the laptop, from the repository root, an SSH
tunnel to the two ports:

```sh
./db/demo/demo.sh tunnel <ssh-host>  # or: ssh -N -L 9092:127.0.0.1:9092 -L 8099:127.0.0.1:8099 <ssh-host>
```

With the tunnel open, `localhost:9092` and `localhost:8099` on the laptop are
the server's Kafka and SurrealDB: `demo.sh stream-alerts`, `stream-queries` and
Surrealist work unchanged. It works because the broker advertises
`localhost:9092`, which the tunnel makes true on the laptop too.

### 3.3 Without Docker

The original setup, Kafka and SurrealDB as local processes, from the
repository root. It needs macOS or Linux with zsh, curl and nc,
[SurrealDB 3.2.4](INSTALL.md), Java 11 or newer and
[uv](https://docs.astral.sh/uv/) (it runs the Python scripts with their
packages, nothing is installed globally). The first `kafka-up` downloads Kafka 3.9.1
from the Apache archive (about 120 MB), checks its SHA-512 and installs it in
`~/.local/share/dominican-express/`. We use 3.9 and not 4.x because 4.x needs
Java 17; KRaft works the same.

```sh
./db/demo/demo.sh up              # SurrealDB on :8099
./db/demo/demo.sh kafka-up        # Kafka on :9092 (KRaft, db/stream/server.properties)
./db/demo/demo.sh stream-reset    # database `stream`, 2,000 customers, empty topics (~45 s)

./db/demo/demo.sh stream-consume  # terminal 1: payments into SurrealDB
./db/demo/demo.sh stream-bridge   # terminal 2: alerts from SurrealDB into Kafka
./db/demo/demo.sh stream-alerts   # terminal 3: a dashboard that reads Kafka
./db/demo/demo.sh stream-live     # terminal 4: continuous payments (or stream-produce: the fixed script)

./db/demo/demo.sh stream-queries  # check the database
./db/demo/demo.sh stream-test     # the crash test of section 2
./db/demo/demo.sh kafka-down && ./db/demo/demo.sh down
```

## 4. Code explanation

### Producer (`demo/stream_producer.py`)

`live` splits the population in two: the first half only pays and the second
half only receives, so random traffic can never close a cycle and look like a
money-mule ring by chance. The last 300 accounts are kept apart for the planted
rings. Each payment picks a payer, a payee, an amount between 5 and 80 EUR and
a kind (30 % Bizum), stamps the event time and sends it with the source account
as key.

- A real person does not make five payments in five minutes, which is what the
  burst detector looks for, so the same payer waits 76 s before paying again.
  Without that wait, the first trial at 20 msg/s over 500 payers raised burst
  alerts on accounts that had done nothing wrong.
- Every `--fraud-every` seconds it plants a ring with three fresh accounts
  (900, 880 and 860 EUR: each hop keeps a commission, as mules do) and a burst
  of six charges from one payer, so the dashboard keeps receiving alerts. In
  the next round one account of the previous ring tries to pay 500 EUR out and
  is refused (`account_frozen`): the freeze is visible in the stream too.
- Each run uses a new random seed (`--seed` repeats one). With a fixed seed a
  restarted producer picked the same burst payers again, and the burst
  detector, which warns once per account every 5 minutes, stayed quiet.
- The producer is configured with `acks=all` and `enable.idempotence=true`. If
  its local queue fills up (rate 0, as fast as possible) it waits for the
  broker instead of failing.

### Consumer (`demo/stream_consumer.py`)

For each message:

1. **Parse** (`stream_common.parse`): JSON object, `id`, `from` and `to` as
   short keys, amount as text, a known kind, an ISO timestamp. Anything else
   goes to `payments-dlq` and the offset is committed.
2. **Apply**: one HTTP request, `RETURN fn::stream_apply(id, from, to, amount,
   kind, source, at)`. A write conflict (two payments into the same account at
   the same instant) is retried with backoff; it is safe because the function
   is idempotent.
3. **Commit** the offset after the OK, or every N messages with
   `--commit-every N`. On a crash Kafka then repeats at most N messages, and
   the function drops them. Pending offsets are also committed when the group
   takes partitions away (`on_revoke`) and on Ctrl-C.

Every 2 s (`--sweep 2`) a background thread, with its own connection, runs
`fn::detect_rings(5)`, the graph search for rings of 2 to 5 accounts in the
last 7 days. Graph search is too expensive to run per message, so it is a
periodic sweep (decision 7), and it runs beside the consumption loop, never
inside it.

The consumer group is `ledger`. Start two consumers and Kafka gives each its
share of the 3 partitions. Stop one with Ctrl-C and it hands its partitions over
at once; if it crashes, the group waits 6 s (`session.timeout.ms`) before giving
them to the other.

It talks to SurrealDB with a session token, signed in once. With user and
password on every request, SurrealDB checks the root password with argon2 each
time: 10.7 ms per request, against 0.12 ms with the token (section 6).

### Inside SurrealDB (`schema/11_stream.surql`)

`fn::stream_apply` is the only entry point:

1. Look up `stream_msg:<id>`. If it exists and its SHA-256 fingerprint
   (accounts, amount, kind, event time) matches, it is a redelivered copy:
   return the stored result, do nothing. If the fingerprint differs, a
   different payment is reusing an id: refuse it as `id_reused`.
2. Validate: accounts exist, not the same account, positive amount, allowed
   kind, event time no more than 7 days old (Kafka's default retention, so a
   topic can still be replayed) and no more than a minute ahead,
   same currency, source not frozen, enough balance. A failed check is stored
   and returned as `rejected`, never thrown: a throw would also undo the
   `stream_msg` record and the copy would be tried again.
3. Book it with `fn::transfer` at the event time: two ledger entries, two
   balance updates, a `transfer` edge. The events of `04_events.surql` run in
   this same transaction (burst of charges, low balance).
4. Create `stream_msg:<id>` with the result, the source (`payments/2@34`), the
   event time and, automatically, the time it was applied.

Two copies arriving at once write the same `stream_msg` record; one is undone
by the write conflict and its retry sees the first.

### Bridge and dashboard

`alert_bridge.py` opens a `LIVE SELECT` on `fraud_alert` for every SurrealDB
node (`SURREAL_WS`, comma separated) and publishes each alert to `fraud-alerts`,
keyed by account. A live query only sees the changes made through its own
node, and with two subscribers we measured lost notifications (23 and 24 of
30), so one bridge per node feeding Kafka is what gives every dashboard every
alert. On start it opens the live query first and then publishes the alerts
already stored, so there is no gap; an alert may be published twice and the
dashboard drops repeated ids.

`alert_feed.py` reads `fraud-alerts` with its own consumer group, so every
dashboard gets every alert (broadcast). Two processes with the same group
would split the alerts between them (a work queue).

### Configuration

| Variable | Default (Docker / local) | Used by |
|---|---|---|
| `KAFKA_BOOTSTRAP` | `kafka:29092` / `127.0.0.1:9092` | all Kafka clients |
| `KAFKA_PAYMENTS`, `KAFKA_ALERTS`, `KAFKA_DLQ` | `payments`, `fraud-alerts`, `payments-dlq` | producer, consumer, bridge |
| `KAFKA_PARTITIONS` | 3 | `stream_init.py`, `stream_bench.py` |
| `SURREAL_URL` | `http://surrealdb:8000` / `http://127.0.0.1:8099` | consumer, init, queries, bench |
| `SURREAL_WS` | `ws://surrealdb:8000/rpc` / `ws://127.0.0.1:8099/rpc` | bridge (comma separated for several nodes) |
| `SURREAL_NS`, `SURREAL_DB` | `dx`, `stream` | all |
| `SURREAL_USER`, `SURREAL_PASS` | `root`, `root` (demo only) | all |
| `CUSTOMERS`, `RATE`, `FRAUD_EVERY` | 2000, 10, 30 | compose and `demo.sh` |

## 5. Querying the data

Run them all with `docker compose run --rm queries` (or
`demo.sh stream-queries`), or paste them into Surrealist. Output below is from
the server run of 2026-12-09, after about ten minutes of traffic. Query 1 looks
at the last 10 minutes, so it is empty if the producer has been stopped longer.
Query 5 needs a ring alert: in the first 30 seconds or so there is none yet, so
`stream_queries.py` prints `(no rows)` and Surrealist shows an error for its `LET`.

**1. What came in through Kafka, minute by minute, and how late.** Event time
against the time the ledger booked it: the end-to-end delay of the pipeline.

```surql
SELECT time::group(at, 'minute') AS minute, count() AS messages,
       math::round(math::mean(duration::millis(at - event_at))) AS avg_delay_ms
FROM stream_msg WHERE event_at != NONE AND at > time::now() - 10m
GROUP BY minute ORDER BY minute;
```
```
avg_delay_ms  messages  minute
44.0          618       2026-12-09T15:29:00Z
96.0          597       2026-12-09T15:30:00Z
213.0         596       2026-12-09T15:31:00Z
319.0         619       2026-12-09T15:32:00Z
454.0         616       2026-12-09T15:33:00Z
331.0         624       2026-12-09T15:34:00Z
17.0          620       2026-12-09T15:35:00Z
17.0          620       2026-12-09T15:36:00Z
```

About 620 messages a minute is the producer's 10 per second. The delay growing
to 454 ms and then dropping to 17 ms is the ring sweep leaving the consumer's
loop at 15:34 (section 6, difficulties).

**2. Why payments were refused.**

```surql
SELECT reason, count() AS messages FROM stream_msg
WHERE status = 'rejected' GROUP BY reason ORDER BY messages DESC;
```
```
messages  reason
1         account_frozen
```

The member of a detected ring that tried to pay 500 EUR out after its account
was frozen.

**3. Alerts raised by the stream, by kind.**

```surql
SELECT kind, count() AS alerts FROM fraud_alert GROUP BY kind ORDER BY alerts DESC;
```
```
alerts  kind
26      velocity
24      mule_ring
```

24 ring alerts are 8 planted rings, one alert per account. The planted bursts
were 8; the other velocity alerts came from payers reused across two producer
restarts in those minutes (the wait between payments lives in the producer's
memory), a known limit of the generator, not of the detector.

**4. Accounts frozen by a ring alert.**

```surql
SELECT id AS account, frozen_at, frozen_by.kind AS because FROM account
WHERE frozen_at != NONE ORDER BY frozen_at DESC LIMIT 10;
```
```
account         because    frozen_at
account:c01835  mule_ring  2026-12-09T15:33:00.842662057Z
account:c01834  mule_ring  2026-12-09T15:33:00.840617454Z
account:c01833  mule_ring  2026-12-09T15:33:00.838021712Z
account:c01832  mule_ring  2026-12-09T15:32:29.913780591Z
...
```

**5. The money path of the latest ring, over the graph.** The alert lists the
ring's members; their `transfer` edges, in event-time order, show the money
going round and shrinking at each hop.

```surql
LET $members = (SELECT VALUE detail.rings[0] FROM fraud_alert WHERE kind = 'mule_ring'
                ORDER BY at DESC LIMIT 1)[0].map(|$s| type::record($s));
SELECT in AS from, out AS to, amount, at FROM transfer
WHERE in IN $members AND out IN $members ORDER BY at;
```
```
amount  at                           from            to
900     2026-12-09T15:32:58.974280Z  account:c01833  account:c01834
880     2026-12-09T15:32:58.974366Z  account:c01834  account:c01835
860     2026-12-09T15:32:58.974422Z  account:c01835  account:c01833
```

**6. The ledger still balances.**

```surql
RETURN {
    frozen_accounts: count(SELECT id FROM account WHERE frozen_at != NONE),
    messages_applied: count(SELECT id FROM stream_msg WHERE status = 'done'),
    reconcile_mismatches: count(fn::reconcile()),
    money_in_customer_accounts: math::sum(SELECT VALUE balance FROM account WHERE kind = 'customer')
};
```

```
frozen_accounts              24
messages_applied             2746
money_in_customer_accounts   4059625.60
reconcile_mismatches         0
```

`fn::reconcile()` compares every materialised balance with the sum of its
ledger entries; zero mismatches after thousands of streamed payments means no
payment was booked twice or half.

## 6. Reflection

### Difficulties encountered

- **Docker was not where we thought.** On our MacBook the `docker` command
  talked to a home server, not to a local engine, so the first Kafka container
  ended up on another machine and the laptop got `Broker transport failure`.
  We ran Kafka natively first (3.9.1, because 4.x needs Java 17 and we had
  Java 11) and then wrote the compose and tested it on a clean server.
- **One bad message blocked a whole partition.** Without a dead-letter topic a
  malformed message made the consumer stop, and on restart Kafka handed back
  the same message. `payments-dlq` fixed it; the crash test was then run against
  the old consumer (0 of 60 applied, stuck) to prove the test sees it.
- **Kafka orders inside a partition, not across.** The three hops of a ring
  leave from three different accounts, so they travel in three partitions. In
  the first continuous run they were applied out of order: the last hop was
  booked 17 ms before the first, the detector saw the amount go up instead of
  down and only raised a "possible ring". Fixed by carrying the event time in
  the message and booking the payment at that time, bounded to 7 days back and
  one minute ahead so no outside sender can rewrite history (decision 24).
- **Authentication cost more than the payment.** Each payment took 15 ms, and a
  plain `RETURN 1` took 10.7 ms: with Basic authentication SurrealDB verifies
  the root password with argon2 on every request. Signing in once and using the
  token brought a payment down to 4.7 ms, three times the throughput.
- **A consumer group waits before it rebalances.** After a crash the second run
  applied nothing for a while: the group waits `session.timeout.ms` before
  giving the dead consumer's partitions to someone else. We lowered it to 6 s
  and start the idle clock when partitions are assigned.
- **The ring sweep blocked the payments.** It first ran inside the consumer's
  loop. On the server, with 3,044 transfers, one sweep took 1.4 s and ran every
  2 s, so the consumer was waiting most of the time: the average delay rose
  from 44 ms to 336 ms in five minutes. Now it runs in its own thread with its
  own connection, and the delay dropped to 17 ms while a sweep took 2.3 s
  beside it. The sweep still grows with the week's transfers; the next step
  would be an incremental sweep over the new transfers only.
- **Live queries do not cross nodes and can lose events**, which is why alerts
  leave through a bridge per node and Kafka, not straight from `LIVE SELECT`.
- **Our own review found more.** An impossible date such as February 30 passed
  our format check, SurrealDB refused to cast it, and the consumer stopped on
  that message forever: now the parser checks the calendar and the message goes
  to the dead-letter topic (the crash test sends one). The first compose kept
  Kafka's log inside the container, and `init` wiped the database on every
  start; both fixed.
- **An engine bug with timestamps.** With an index, SurrealDB 3.2.4 orders a
  datetime without fraction after one with a fraction in the same second
  (decision 23). The producer always writes microseconds, even when they are
  zero.

### Strengths and limitations of Kafka with SurrealDB

Strengths:

- The split of work is clean: Kafka is the durable, replayable, ordered
  transport; SurrealDB is where a payment becomes true, with the ledger, the
  graph and the rules in one transaction.
- Idempotency is easy to get right because the message record and the payment
  commit together. No distributed transaction between Kafka and the database
  is needed: at least once plus an idempotent write is enough.
- The database reacts to the stream by itself (events in the transaction, ring
  sweep over the graph) and pushes its conclusions back out (`LIVE SELECT`).

Limitations:

- SurrealDB's own Kafka import, [Surreal Sync](https://surrealdb.com/docs/build/migrating/from-files-and-streams/kafka),
  decodes each message as Protobuf and turns it into an upsert on a table. A
  payment needs a function call with checks in one transaction, so the consumer
  is our own code, and so are its retries and its dead-letter handling.
- Live queries only see their own node; with several SurrealDB nodes we need a
  bridge per node (cross-node live queries are an Enterprise feature).
- The ring sweep is periodic (every 2 s), not per message, so a ring is
  detected seconds after its last hop. Burst and impossible travel are per
  message.

### Scalability, consistency, performance and ingestion rate

**Ingestion rate, measured** with `demo.sh stream-bench` (local, native) and
`docker compose run --rm bench` (server, Docker). Capacity is how fast a backlog
already in the topic is drained, from the first message applied to the last;
delay is event time to ledger at a fixed rate with one consumer. The ring sweep
is off during the measurement (it is separate work, every 2 s), and the bench
traffic has no wait between payments of the same payer, so it also raises
burst alerts: run it with the producer stopped.

MacBook Air M3, Kafka and SurrealDB native, 2026-12-09:

| Consumers | Offset commit | Produced msg/s | Applied msg/s |
|---|---|---|---|
| 1 | every message | 5,679 | 180 |
| 1 | every 100 | 5,887 | 145 |
| 3 | every message | 5,878 | 276 |
| 3 | every 100 | 5,860 | 294 |

| Rate | p50 delay | p95 delay | max | messages |
|---|---|---|---|---|
| 10 msg/s | 27 ms | 34 ms | 549 ms | 200 |
| 50 msg/s | 13 ms | 34 ms | 673 ms | 1,000 |
| 100 msg/s | 11 ms | 377 ms | 789 ms | 2,000 |

Home server (AMD Ryzen 5 3500U, a 2019 laptop CPU, also running other
services), everything in Docker, same compose, 2026-12-09. Capacity runs in
reverse order (`--reverse`):

| Consumers | Offset commit | Produced msg/s | Applied msg/s |
|---|---|---|---|
| 3 | every 100 | 5,820 | 182 |
| 3 | every message | 26,535 | 115 |
| 1 | every 100 | 5,848 | 38 |
| 1 | every message | 5,868 | 35 |

| Rate | p50 delay | p95 delay | max | messages |
|---|---|---|---|---|
| 10 msg/s | 35 ms | 48 ms | 574 ms | 200 |
| 50 msg/s | 4,531 ms | 8,038 ms | 8,483 ms | 1,000 |
| 100 msg/s | 12,878 ms | 23,714 ms | 24,978 ms | 2,000 |

On the server one payment takes 23 ms instead of 4.7 ms. It is the CPU, not the
disk or the network: a single-record write costs about the same on both
machines (2.65 ms on the server, 3.1 ms on the laptop) and a request round trip
through Docker's network adds only 0.7 ms, but the payment is mostly
computation (functions, validation, the fraud events). So one consumer there
keeps up with 10 payments per second and falls behind at 50, where the queue
grows for the whole run and the delay reaches seconds.

What the numbers say:

- **Kafka is not the bottleneck.** The producer gets about 5,800 messages per
  second acknowledged by the broker with `acks=all`; one consumer applies about
  180. The limit is one SurrealDB transaction per payment: ledger double entry,
  balances, graph edge, the message record and the fraud events, 4.7 ms in all.
- **Partitions are the unit of parallelism.** Three consumers on three
  partitions drain the backlog faster than one (about 60 % on the laptop, three
  to five times on the server, where the CPU had idle cores), not linearly:
  they share one database, and payments into the same account conflict and
  retry.
- **Committing offsets in batches did not help measurably.** The commit is
  cheap next to the transaction. On the laptop the two one-consumer numbers
  cross, and on the server, measured in reverse order, the first run is always
  the fastest: the database grows between measurements, and that weighs more
  than the commit.
- **Delay stays in tens of milliseconds while the consumer keeps up.** At 100
  msg/s one consumer is close to its capacity and a queue starts to form: the
  95th percentile jumps to 377 ms. The occasional maximum of half a second is
  the first messages after the consumer joins the group.
- **The database's CPU sets the ingestion rate.** The same code gave 180
  payments per second per consumer on an M3 (native) and 35 on a 2019 laptop
  CPU (Docker). Sizing this for production means sizing the SurrealDB nodes, not Kafka.

**Under load.** We pushed 400,000 payments over 50,000 customers through this
pipeline on the home server, to find where it breaks:
[stress/STRESS.md](stress/STRESS.md). Kafka kept every message while
SurrealDB 3.2.4 was hung (matching a known storage-engine bug), and the measured limits are the ring
sweep (linear in the week's transfers), the payer's history in each payment,
and `fn::reconcile()` at 72 s on 900,688 entries.

**Scalability.** More throughput means more partitions and more consumers in the
group `ledger`, up to one consumer per partition, and more SurrealDB nodes
behind them: the compute nodes are stateless over TiKV ([CLUSTER.md](CLUSTER.md)),
so they scale out like the consumers. Kafka itself scales by adding brokers and
spreading partitions. The next step on our side would be sending several
payments per HTTP request (each still its own transaction), which removes a
round trip per message.

**Consistency.** Each payment is atomic and isolated in SurrealDB; the ledger is
never half written, which `fn::reconcile()` checks. Order is guaranteed per
account (the key), and event time fixes what partitions do not order. Delivery
is at least once from Kafka and exactly one effect in the database thanks to
the message record. The alert path is weaker on purpose: an alert can reach
the topic twice and dashboards drop the repeat. One exception, found under
load: when SurrealDB 3.2.4 hung and had to be killed, it lost one payment it
had already acknowledged, which matches a known SurrealKV bug. Kafka could not
redeliver it, because its offset was committed; `fn::reconcile()` and
comparing committed offsets with message records found it
([stress/STRESS.md](stress/STRESS.md), section 2).

**Limits of this setup:**

- **One broker.** Every partition has one copy, so this shows topics,
  partitions, groups and offsets, not Kafka's own fault tolerance. Production
  would run three brokers with replication factor 3 and
  `min.insync.replicas=2`.
- **The consumer signs in as root**, like the other bank-side scripts. A
  deployment would give it a database user that can only call
  `fn::stream_apply`.
- **Synthetic traffic.** Payments are generated, with planted fraud; the fraud
  thresholds are illustrative, not calibrated on real data. Payers start with
  2,000 EUR and pay 42 EUR on average, so at 10 msg/s they run out after
  about 80 minutes and payments start coming back `insufficient_funds`.
- **Replay window.** Payments older than 7 days are refused (`invalid_time`),
  which matches Kafka's default retention; replaying an older backup of the
  topic would need that bound raised.
