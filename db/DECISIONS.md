# Architecture decision records

Each section is one decision: the context, what we chose, what we rejected and
why, the evidence, and what it costs. Numbers come from measurements recorded
in [README.es.md](README.es.md) (Spanish) and [DATASET.md](DATASET.md); where there
is no measurement we write "not measured". SurrealDB concepts used here are
explained in [FUNDAMENTALS.md](FUNDAMENTALS.md); the critical assessment is in
[REFLECTION.md](REFLECTION.md).

| # | Decision |
|---|---|
| 1 | SurrealDB instead of MongoDB, Cassandra, Neo4j, ArangoDB or PostgreSQL |
| 2 | No Java backend: the API lives inside the database |
| 3 | The balance is derived from an append-only ledger |
| 4 | `transfer` duplicates the ledger as a graph edge |
| 5 | Authorization is a graph traversal |
| 6 | PIN step-up through an endpoint, not a function or an event |
| 7 | Two-speed fraud engine |
| 8 | A mule ring is defined by forwarding, not by any cycle |
| 9 | Idempotent sweeps |
| 10 | Proportional response and no tipping-off |
| 11 | Nothing is deleted, it is ended; audit by events |
| 12 | The time machine is an investigation tool, not the evidence store |
| 13 | Tests run on SurrealKV, not in memory |
| 14 | Testing by attacking it (red-team suites) |
| 15 | Calibration on IBM data, two tiers |
| 16 | Lossless prefilter before the graph search |
| 17 | Official SDK for the demo client, standard library for tests |
| 18 | Surrealist instead of a custom dashboard |
| 19 | The cluster runs on TiKV through TiUP, natively, and is not the demo node |
| 20 | HAProxy in front of the SurrealDB nodes, health-checking the node and not the storage |
| 21 | Kafka at the edges for streaming, not Redis Streams |
| 22 | Login attempt limit inside the record access, counted so that parallel attempts cannot skip it |
| 23 | Impossible travel in milliseconds, with a minimum distance; datetimes in indexes do not order fractions |
| 24 | Streamed payments are booked at their event time, carried in the Kafka message |

## 1. SurrealDB instead of the alternatives

**Context.** A bank needs money that never goes out of balance (multi-record
transactions), relationships (a graph, for fraud) and sensitive data
(permissions per record and per field). The course requires a NoSQL database.

**Decision.** SurrealDB 3.2.4, a multi-model database (documents + graph).

**Alternatives considered** (checked against official documentation, October 2026):

| Engine | Why not |
|---|---|
| MongoDB | Multi-document ACID since 4.0, so atomicity does not separate it from SurrealDB. No real graph: `$graphLookup` has a 100 MB limit that ignores `allowDiskUse`. Permissions per collection; per field only through views. Snapshot reads reach only about 5 minutes back by default (`minSnapshotHistoryWindowInSeconds = 300`). |
| Cassandra | Lightweight transactions only within one partition. Multi-partition transactions (Accord, 6.0) are alpha and disabled by default. No graph. Permissions per keyspace and table; column masking since 5.0. |
| Neo4j | A leading graph database, but property-level permissions are Enterprise only. No query into the past. |
| ArangoDB | The serious alternative (documents + graph). Rejected for its permissions: only per database and collection. Full ACID only on a single server. No query into the past. |
| PostgreSQL | Not NoSQL, which the course requires. Its documentation says it "does not currently support system time"; graph queries are recursive CTEs; row-level security is not a graph traversal. |

The licence is not an argument: SurrealDB and ArangoDB are both BSL 1.1.

Time travel also counted in its favour: SurrealDB was the only one of the five
engines compared with queries into the past inside the language
(`SELECT ... VERSION`).

**Evidence.** Feature comparison from documentation. Performance against these
engines: **not measured**. We do not claim SurrealDB is faster than any of
them; a measured comparison against a recursive CTE in PostgreSQL is still
pending (README.es.md, "Pendiente").

**Consequences and costs.** A young engine: we hit a time-travel bug that
produced false evidence (#7601), lost live deliveries with two subscribers,
functions listed in the docs that do not exist in 3.2.4, and many 3.x renames
(README.es.md traps table). Distributed live queries are Enterprise; versioning is
beta. See [REFLECTION.md](REFLECTION.md).

## 2. No Java backend: the API lives inside the database

**Context.** The original group plan was app, then Java, then database. Java
was a whole layer to maintain, deploy and secure.

**Decision.** The apps talk to SurrealDB directly. **Reads** are ordinary
queries filtered by the database's permissions. **Privileged writes** (moving
money, Bizum, contacts, PIN, cards, unlinking devices) go through endpoints
defined in SurrealQL with `DEFINE API` (`07_api.surql`, `08_cards.surql`,
`10_controls.surql`).

**Alternatives considered.** Keep Java as a thin layer (rejected: duplicates
authentication and permissions that SurrealDB 3 already provides). Put
everything, reads included, behind endpoints (rejected: an endpoint body runs
without permission checks, so protecting the CVV or other people's
accounts would depend on every endpoint repeating the check correctly; left in
permissions, the database applies them always).

**Evidence.** `payments_test.py`: 35 checks (32 without `--race`), verifying
the real effect as root, not just the response. `payments_redteam.py`: 11/11
breaks detected. Payment orders are also the idempotency key: in 10 rounds of
10 copies of the same order, it is paid once and all ten copies get 201.

**Consequences and costs.** Clients can run free read queries; permissions
limit what they see, not what it costs (CPU). In production we would close
this with `--deny-arbitrary-query record` and move reads to endpoints too. A
malformed JSON body gives 500 instead of 400, because SurrealQL has no
try/catch. A write conflict arrives as HTTP 400, so the client must retry by
recognising the text.

## 3. The balance is derived from an append-only ledger

**Context.** A bank must be able to explain every cent.

**Decision.** The truth is `entry`, a double-entry ledger: each movement is two
entries summing to zero, written in one transaction, every field `READONLY`.
An entry is never corrected, only compensated. The invariant lives only in
`fn::transfer`; no client writes entries. `account.balance` is a materialised
value, and `fn::reconcile()` must always return nothing.

**Alternatives considered.** A plain mutable balance (rejected: no history, no
audit). A pure ledger without a materialised balance (rejected after
measuring, see evidence).

**Evidence.** Under snapshot isolation a pure ledger allows overdrafts,
because concurrent transfers insert different records and never conflict. The
`UPDATE account SET balance` creates the write-write conflict that serialises
them. With 10 concurrent full-balance transfers: `fn::transfer` 0/20 rounds
with overdraft, `fn::transfer_unsafe` 13/20 (README.es.md). The schema comment
records another run, 0/30 against 7/30. Two runs on 2026-11-11 gave 11/20 and
12/20, and six runs on 2026-11-13 gave 16, 12, 11, 15, 12 and 12 of 20. The
unsafe count varies from run to run; the safe one has always been 0.

An earlier version of the test gave a false result. It counted any final balance other than 0 as an
overdraft, so on a database where the attack had frozen the account no
transfer went through, the balance stayed at 100, and the safe version showed
"20/20 rounds ended in an overdraft". It now tells apart overdraft (below 0),
correct (0, exactly one transfer) and none (100, reported as a setup error),
and `demo.sh race` uses its own fresh database.

**Consequences and costs.** The balance is written twice (ledger and account),
and every payment rewrites the account record, which is what makes versioning
grow the disk (decision 12). The unsafe function is kept on purpose as the
failing case of the test.

## 4. `transfer` duplicates the ledger as a graph edge

**Context.** Fraud detection needs graph traversals; accounting needs the
ledger.

**Decision.** `fn::transfer` writes the entries and `RELATE
$from->transfer->$to` in the same transaction. The ledger is the accounting
truth; the edge is the graph projection the detectors traverse.

**Alternatives considered.** Traverse the ledger with `WHERE` queries
(rejected: slower and not a graph); an external graph database fed by ETL
(rejected: two systems that can diverge).

**Evidence.** Same transaction, so they cannot diverge; reconciliation stays
empty. Speed gain of edges over ledger queries: **not measured**.

**Consequences and costs.** The fact is stored twice, but both copies
live in one database and are written in one transaction, with no ETL between
them.

## 5. Authorization is a graph traversal

**Context.** Who may see an account is a relationship: owner or joint owner.

**Decision.** Permissions are traversals, for example
`PERMISSIONS FOR select WHERE id IN $auth.customer->owns->account`. The card
has three conditions on one row: visible if the account is yours; PAN and CVV
only for the person who carries it (`holder`); and only with a PIN check less
than 90 seconds old.

**Alternatives considered.** Permission tables joined at query time; checks in
a backend (rejected with decision 2).

**Evidence.** `access_test.py`: 29 checks acting as Ana, Luis and Marta,
including attacks and the login limit (decision 22). `access_redteam.py`: 16/16. The `holder` condition fixed a real flaw of
the first version: a verified joint owner would have seen the other owner's
PAN.

**Consequences and costs.** Permissions only show when testing as a record
user; root bypasses all of them. The engine warns that the permission on
`customer.bizum_account` has "opaque dependencies"; still to review.

## 6. PIN step-up through an endpoint

**Context.** Opening the 90-second window means writing
`app_user.verified_until`, and a user must not be able to write it (or they
would set it to the year 3000).

**Decision.** `POST /verify-pin` as a `DEFINE API`. After 3 consecutive
failures it locks verification for 15 minutes, rejecting even the correct PIN.
The PIN travels in the request and is never stored.

**Alternatives considered.**
1. `DEFINE FUNCTION`: runs with the caller's permissions, so its `UPDATE` did
   nothing, and it **still returned `true`**.
2. `DEFINE EVENT`: writes with privilege, but rejecting means throwing, and the
   throw also undoes the failure counter. A 4-digit PIN allowed all 10,000
   attempts.
3. `DEFINE API`: rejects by returning 401, so the failure is kept. Chosen.

**Evidence.** `cards_test.py`: 44 checks (PIN limit, cards, notifications,
unblocking only after the PIN); `cards_redteam.py`: 13/13.

**Consequences and costs.** The password login got the same kind of limit
later, inside the record access itself (decision 22).

## 7. Two-speed fraud engine

**Context.** `DEFINE EVENT` runs inside the payment's transaction; if it
throws, the payment is undone, and its cost is added to every write.

**Decision.** In-line detectors run as events (`04_events.surql`) and are
limited to bounded, index-backed checks (velocity, impossible travel, low
balance). Sweeps (`05_detectors.surql`) run outside the payment path and do the
graph traversals and window aggregations (mule rings, shared device,
structuring). Both write to
`fraud_alert`, the one table the dashboard's `LIVE SELECT` listens to.

**Alternatives considered.** Everything in events (rejected: a graph search
per payment, and a bug would block payments). `ASYNC` events (exist, but with
a delay; default interval 5 s).

**Evidence.** At 3,000 customers: impossible travel and charge bursts in-line,
30/30 found each, 0 false positives; sweeps: rings 1.31 s (249/249), shared
device 0.06 s (30/30), structuring 0.33 s (30/30), all with 0 false positives.
Single payments with all events: 692/s at 1,000 customers. The fraud was
planted by us following the detectors' rules, so this proves the
implementation is correct and scales, not that it would catch a real
launderer.

**Consequences and costs.** Synchronous events add cost to every write, a
trade-off accepted on purpose.

## 8. A mule ring is defined by forwarding, not by any cycle

**Context.** The first detector looked for any cycle of 2 to 5 hops.

**Decision.** We redefined the problem before optimising it. A ring is the
same money being forwarded: each hop leaves soon after the previous one arrived
(under 48 h), for a slightly smaller amount (85 to 100 %), through 3 or more
accounts, and back to the origin. Implemented as a recursive function (`fn::ring_from`)
because a `LET` inside a `FOR` does not reassign the outer variable.

**Alternatives considered.** Make the naive cycle search faster (rejected: two
friends paying each other back already form a cycle, and each repeated
transfer multiplies the paths).

**Evidence.** On the same bank of 100 customers: naive version 53 to 54 s
(53 s in the schema comment, 54 s in the README.es.md) and 75 innocent accounts
flagged; new version 0.03 s and 0 false positives. The naive one is kept as
`fn::detect_rings_naive` to repeat the comparison.

**Consequences and costs.** Thresholds were illustrative until decision 15
calibrated them, and independent data showed the strict rule was nearly
blind.

## 9. Idempotent sweeps

**Context.** Sweeps are re-run; with `CREATE`, each pass duplicated the alerts
(22, then 44, then 66 in the 300-customer bank). `bench.py` did not see it
because it deletes alerts before measuring.

**Decision.** Each alert's ID states what was seen, for example
`['mule_ring', account, members]`, `['shared_device', device, holders]`,
`['structuring', account, day]`, and it is written with `INSERT IGNORE`.

**Alternatives considered.** Check-then-create (racy and more code);
deleting old alerts (loses history).

**Evidence.** `detect_test.py`: repeating the sweep does not duplicate alerts;
`detect_redteam.py`: 9/9.

**Consequences and costs.** A structuring burst that crosses midnight can alert
on two consecutive days (declared assumption).

## 10. Proportional response and no tipping-off

**Context.** Detecting is not enough; the bank must act, and false positives
hurt real people.

**Decision.** An event on `fraud_alert` responds in proportion:

| Alert | Response |
|---|---|
| `mule_ring` (strict) | freeze the account and block its cards |
| `impossible_travel` | block that card |
| `possible_ring`, `shared_device`, `structuring`, `velocity` | "under review" |
| `low_balance` | nothing |

Freezing blocks outgoing money; incoming money still arrives. The API
answers `423 account_frozen` without saying why: telling a suspect of
money laundering that they are being investigated is prohibited (art. 24 of
Spanish Ley 10/2010). For the same reason the customer cannot read the
money-laundering alerts on their account (ring, structuring, shared device)
nor `frozen_by`, whose id names the reason; they only see the alerts that
protect them (impossible travel, burst of charges, low balance). A second
check inside `fn::transfer`, `fn::debit_at` and `fn::charge_card` covers
direct calls and the card: without it, unblocking the card was enough to
spend from a frozen account. Releasing is `fn::release_account(account,
note)`, fraud team only, and audited; cards do not unblock themselves, and
unblocking one needs a fresh PIN check (`/cards/block`).

**Alternatives considered.** Freeze on every alert (rejected: four people
punished for sharing a family tablet). Tell the customer the reason (rejected:
illegal).

**Evidence.** `controls_test.py`: 35 checks; `controls_redteam.py`: 27/27.

**Consequences and costs.** Decisions depend on detector precision, which is
why the uncertain tier goes to an analyst (decision 15).

## 11. Nothing is deleted, it is ended; audit by events

**Context.** After an alert, mules try to erase their trail: unlink the shared
phone, empty the account.

**Decision.** Clients cannot delete anything (permissions), just as they
cannot touch a ledger entry. Unlinking a device goes through
`POST /devices/unlink`, which sets `ended_at` and keeps the edge; the
shared-device detector still counts it. Every change to edges, devices, cards,
accounts and customers writes an `audit_log` row with before, after, when and
who (`actor`, `via`), written by events, so there is no path around it.
A customer cannot write an account, so when one changes during their request
(a burst of transfers puts it under review) the row says `via = system`,
`actor` empty and `trigger` = that user: the bank's rule made the change, the
customer only caused it. The PAN, CVV and NIF never enter it (analysts read it). Balance changes are not
audited: they are already in the immutable ledger and in `payment_order`.

**Alternatives considered.** Soft-delete flags set by the client (bypassable);
auditing in application code (bypassable).

**Evidence.** Demo `coverup.py`: Marta deletes the phone by SQL (no permission,
it stays), withdraws money (423), unlinks the phone (marked, not deleted, and
audited). Same suites as decision 10.

**Consequences and costs.** Root can still delete rows, including from
`audit_log`, and `REMOVE TABLE` cannot be prevented. A real bank copies the
audit trail out of the database to WORM storage with legal retention; that
copy is not built.

## 12. The time machine is an investigation tool, not the evidence store

**Context.** An investigator needs the bank as it was when the alert fired.

**Decision.** Two clocks. **Bank time**: the immutable ledger gives any past
balance (`fn::balance_at`) with no expiry. **System time**: SurrealKV
versioning (30-day retention) for what can change or be deleted;
`fn::investigate(alert)` rebuilds accounts, owners, balances and devices at the
alert instant and lists what changed. It is not the evidence store; the
audit log (decision 11) is.

**Why not evidence.** It keeps 30 days, against 5 years (EU directive
2015/849) and 10 years (Spanish law) of legal retention. It lives on the server
being investigated. It does not record who made a change. And SurrealKV is
beta: bug #7601 returned records deleted before the requested date, which in an
investigation is false evidence.

**Evidence.** Disk: 26 MB without versioning, 42 MB with it (+62 %); load time
55 s against 53 s (one run each, noise). The two clocks agree account by
account. `time_travel_test.py`: 20 checks; `time_travel_redteam.py`: 10/10.
Workaround for #7601: traversals give candidates, each confirmed by reading it
by ID (`fn::owners_at`, `fn::users_at`).

**Consequences and costs.** Whether SurrealKV really purges versions older than
the retention is unconfirmed (documented for RocksDB only). Not available on
TiKV.

## 13. Tests run on SurrealKV, not in memory

**Context.** Bug #7601 exists only in SurrealKV. In memory, traversals answer
correctly, so the confirmation traps had nothing to catch: the time-travel red
team dropped to 6/10 without any code change.

**Decision.** `demo.sh server` starts SurrealKV in a temporary folder, and the
time-travel test warns if the engine does not reproduce the bug.

**Alternatives considered.** Memory for speed (rejected: we were testing a
different engine from the one we run).

**Evidence.** 6/10 on memory, 10/10 on SurrealKV. With versioning on, the
other suites also pass, including the payment race, and the live listener gets
the 6 attack alerts.

**Consequences and costs.** Slower test setup: not measured.

## 14. Testing by attacking it

**Context.** If a test has never been seen to fail, nothing shows that it
would catch the bug it was written for.

**Decision.** Every protection has a red-team case: `demo/redteam.py` applies
the real schema with one exact text replaced (for example
`PERMISSIONS NONE` turned into `PERMISSIONS FULL`) and requires the guarding
test to fail. If the text to break disappears from the file, the case counts
as broken. Attacks are verified by their effect as root: a user without
read permission sees `[]` whether the row exists or not.

**Alternatives considered.** Hand-written redefinitions of the broken code
(rejected: they went stale; the impossible-travel one rewrote an event that had
already changed).

**Evidence.** 86/86 breaks detected: access 16/16, payments 11/11, cards 13/13,
detect 9/9, time travel 10/10, controls 27/27. The red teams found tests that
passed with the bug in place (a user who could not read the PIN request table
saw it empty either way) and tests that crashed instead of failing.

**Consequences and costs.** Each suite runs once per break: the full
`test_all.sh` took 206 s on a MacBook Air M3, against about 15 s for `--quick`.

## 15. Calibration on IBM data, two tiers

**Context.** Our own generator can only confirm what we designed. We needed
independent data with a known answer: IBM's synthetic AML dataset
(CDLA-Sharing-1.0), details in [DATASET.md](DATASET.md).

**Decision.** Calibrate with a method fixed in advance (grid of amount bounds
and time gaps, best recall with precision at least 95 %, ties to the
strictest), on HI-Small, then apply it untouched to LI-Small. Two tiers:
strict ring (0.85 to 1.00, 48 h) gives `mule_ring` and freezes; a ring only
the wide rule sees (0.90 to 1.20, 72 h) gives `possible_ring` and goes to
review.

**Evidence.**

| | strict | wide |
|---|---|---|
| HI-Small (calibration) | 6/54 cycles, precision 100 % | 33/54, 98.6 % |
| LI-Small (held out) | 1/12, 100 % | 8/12, 86.9 % |

Our assumption that a mule keeps a commission was wrong on this data: after
currency conversion the amount moves about 9 % and grows half the time. 19 of
the 54 cycles are out of reach of any forwarding rule (14 have only 2
accounts, 2 break the permissive rule, 3 are not in time order).

**Consequences and costs.** Freezing on the wide rule would freeze about 1
innocent in 8, hence review. Synthetic data: real precision would be lower. We
do not recalibrate on LI-Small.

## 16. Lossless prefilter before the graph search

**Context.** One day of IBM data (200,000 transfers) kept the CPU at 100 % for
minutes on a fanless laptop.

**Decision.** `demo/aml_prefilter.py` removes, in a linear pass repeated until
nothing changes, every transfer that cannot be part of a ring under the
most permissive rule: it must have a previous or a next hop under the rule,
and its accounts must be in the same strongly connected component of at least
3 accounts. Only the survivors are loaded.

**Evidence.** HI-Small: 4,487,133 to 381 transfers (256 accounts); 323 of the
381 are laundering (85 %, against 0.1 % in the set). LI-Small: 6,119,572 to
158. Lossless checked by a Python re-implementation of `fn::ring_from` on the
first 500,000 and 1,500,000 rows; changing *or* to *and* loses every ring and
the check catches it. The committed 4.8 MB sample reproduces the full set
exactly (381 candidates, 7 strict rings over 20 accounts, 36 wide rings over
211 accounts).

**Consequences and costs.** The full dataset never reaches SurrealDB; it goes
to a separate `aml` database with only core, graph and detectors.

## 17. Official SDK for the demo client, standard library for tests

**Decision.** `demo/demo_client.py` uses the official Python SDK
(`surrealdb==3.0.0`): WebSocket, Python types, live queries; it is what a real
application would use. The test suites use only `urllib` from the standard
library, so they depend on nothing outside Python.

**Evidence.** Not applicable (tooling choice).

**Consequences.** Two client styles to maintain; the tests also exercise the
raw HTTP behaviour (status codes, the 400 conflict) that an SDK might hide.

## 18. Surrealist instead of a custom dashboard

**Decision.** Use Surrealist, the official GUI, for the demo: saved queries,
the Graph result mode (draws the ring), and the Live view over WebSocket.

**Alternatives considered.** A custom web dashboard (rejected: work outside the
graded deliverable, which is the database).

**Consequences.** The database persists on disk between sessions (about 32 MB)
so the demo can be prepared in advance. The iOS app still uses mock data.

## 19. The cluster runs on TiKV through TiUP, natively, and is not the demo node

**Context.** The course asks for scalability. SurrealDB distributes by running
stateless nodes on top of TiKV; our laptop has little free disk and no fan.

**Decision.** A local cluster of 1 PD, 3 TiKV and 2 SurrealDB nodes, started
with TiUP playground (`demo.sh cluster-up`), with the 5 GB per-node disk
reservation off and the block cache at 256 MB (`cluster/tikv.toml`). The live
demo and the time machine stay on the single SurrealKV node.

**Alternatives considered.** Docker images (rejected: about 1.1 GB of images
against about 110 MB of native binaries); `tiup cluster` on separate machines
(rejected: we have one laptop each).

**Evidence.** 15 s to start, about 1.1 GB of RAM and 2 % CPU idle, 299 MB of
binaries. Five of six suites pass on TiKV; time travel cannot ("does not
support versioned queries"). A live query on one node got 0 of 5 changes made
on the other. Killing the leader of the written region: writes failed with an
error for 9 to 12 s, none lost or half applied ([CLUSTER.md](CLUSTER.md)).

**Consequences and costs.** Two configurations to explain: a cluster that
survives a dead node but has no time travel or cross-node live queries, and a
single node that has both. On a real cluster the fraud dashboard would have to
listen on every node.

## 20. HAProxy in front of the SurrealDB nodes, health-checking the node and not the storage

**Context.** The SurrealDB nodes keep no state, so any of them can serve any
request. Without a balancer, the app would have to know every node and decide
which one is alive.

**Decision.** HAProxy (`cluster/haproxy.cfg`) on one address, round robin over
the nodes, active health check every second on `/status`, out after 2
failures; retry on the other node only when the connection fails, so a request
is never sent twice; WebSockets pinned to their node.

**Alternatives considered.** nginx, free version (rejected: it only notices a
dead node when a real request fails); Caddy (works, less control over
retries); the app talking to the nodes directly (rejected: every client would
need the node list and its own failover).

**Evidence** ([CLUSTER.md](CLUSTER.md)). Killing SurrealDB node A during 40
writes through HAProxy: 40 of 40 OK in three runs, slowest 52 ms. Our first
health check used `/health`, which also checks the storage: when the TiKV
leader died both nodes failed it, HAProxy removed both, and 22 of 40 writes
failed against 5 to 7 with no balancer. With `/status`, 6 and 7 failed, all
from the storage election. A live query opened through HAProxy received 5 of
10 changes when the writes were spread over both nodes, in three runs.

**Consequences and costs.** One more process, and in this setup a single point
of failure (production runs two balancers on a floating address, with TLS). Live alerts need
one connection per node, or a re-read on reconnect.

## 21. Kafka at the edges for streaming, not Redis Streams

**Context.** Payments from outside the app (card network, other banks, Bizum
gateway) arrive as a stream, and fraud alerts must reach every dashboard. A
`LIVE SELECT` only sees its own node and lost notifications with two
subscribers (23 and 24 of 30, [REFLECTION.md](REFLECTION.md)).

**Decision.** Apache Kafka at the two edges ([STREAMING.md](STREAMING.md)):
topic `payments` in, keyed by source account, applied by a consumer through
`fn::stream_apply`; topic `fraud-alerts` out, filled by a bridge with one live
query per node. SurrealDB stays the source of truth: Kafka never decides
whether a payment is valid. One broker in KRaft mode, Kafka 3.9.1, run either
natively or with `db/docker-compose.yml`, which starts the whole pipeline.

**Alternatives considered.** Redis Streams (rejected: entries live in memory
and replicate asynchronously, so a failover can lose acknowledged writes; one
stream is one key on one node; fine for notifications, not for payments).
Kafka in the payment path of the app (rejected: the app's payments already
commit in one transaction inside SurrealDB, and a broker in between would only
add a hop). No streaming at all, only `LIVE SELECT` (rejected for the delivery
losses and the one-node limit above).

**Evidence.** `demo.sh stream-test`: 60 payments, the consumer killed at
message 25. Paying, recording the message id and then committing: 60 of 60.
Without recording the id: 61. Committing before paying: 59. Total balance
unchanged and `fn::reconcile()` empty in all three; 2 malformed messages sent
to `payments-dlq` instead of stopping the consumer. 8 copies of one message at
once: paid once. Broker memory: about 340 MB. Throughput: not measured.

**Consequences and costs.** One more process with a JVM. A single broker keeps
one copy of each partition, so Kafka's own fault tolerance is not shown and
`acks=all` waits for that one broker only. A rejected message stays rejected
for its id; retrying means a new message. The
ring sweep runs every 2 s from the consumer, not per message. Alerts can reach
the topic twice after a bridge restart; dashboards drop repeated ids.

## 22. Login attempt limit inside the record access, counted so that parallel attempts cannot skip it

**Context.** Only the PIN had an attempt limit; a password could be guessed
without end. The PIN's history (decision 6) suggested the limit could not live
in the access definition, because a rejection that throws also undoes the
counter.

**Decision.** The `SIGNIN` of `DEFINE ACCESS banca` counts failures itself.
Five wrong passwords in a row lock the account for 15 minutes, rejecting even
the right one; a correct password resets the counter. It works because
`SIGNIN` rejects by *returning* `NONE`, not by throwing, so the counter write
is kept (checked on 3.2.4: two failures leave the counter at 2). An unknown
email still runs one argon2 comparison, so response time does not reveal which
emails have an account.

**Attempts in parallel.** Every attempt writes the same `app_user` record, so
snapshot isolation commits one and undoes the rest: 10 wrong passwords at once
counted 1 and 9 came back as `400 signin query failed` instead of `404`. In the
first version a correct password wrote nothing when the counter was 0, so a
400 could only mean "wrong password": nine useful answers for one counted
failure. Now a correct password always writes too (`last_login_at`), so a 400
can come from a right or a wrong password and tells nothing. The answers that
carry information, 404 and a token, are all counted.

**Alternatives considered.** One record per failure (inserts never conflict,
so a burst would never be undone; but the readers in a burst would not see each
other's inserts, the write skew of snapshot isolation, and the whole burst
would get through before the lock). A limit in front of the database, in a
proxy (rejected: it is another piece, and the rule belongs with the data).

**Evidence.** `access_test.py`, section "límite de intentos": 7 checks (4
wrong keep the account open, a correct one resets, 5 lock, locked refuses the
right password, 10 at once leave no uncounted 404, an unknown email is
refused). `access_redteam.py` breaks it four ways (no counting, no lock check,
no reset, success writing only after failures): 4/4 caught.

**Consequences and costs.** Anyone who knows an email can lock that account
for 15 minutes, the same trade-off as the PIN. A locked account and a wrong
password get the same answer, so the app cannot tell the user why. Two real
logins of the same user at the same instant can conflict; the second retries.

## 23. Impossible travel in milliseconds, with a minimum distance; datetimes in indexes do not order fractions

**Context.** A second review read the detector as an attacker would: a cloned
card charged in Madrid and New York 0.4 s apart raised no alert.
`duration::secs` rounds down, so 0.4 s became 0 and the `secs > 0` guard
skipped the pair; two charges with the same timestamp were never compared
(`at < $at`).

**Decision.** The previous charge is the latest with `at <= $at` other than
this one; time is measured in milliseconds; zero time counts as infinite
speed; and the two places must be more than 1 km apart, so two terminals on
the same street a second apart are no journey.

**Engine bug found on the way.** The first test used whole-second literals and
failed for a reason outside our code. With an index on a datetime, SurrealDB
3.2.4 orders the values like their ISO text: inside one second the value
without a fraction sorts after every value with one. Without the index the
answer is right; memory and SurrealKV behave the same.
```surql
DEFINE TABLE p SCHEMAFULL; DEFINE FIELD at ON p TYPE datetime;
DEFINE INDEX ps ON p FIELDS at;
CREATE p:s0 SET at = d'2026-01-10T10:00:00Z';
CREATE p:s05 SET at = d'2026-01-10T10:00:00.5Z';
SELECT VALUE id FROM p WHERE at >= d'2026-01-01' ORDER BY at;  -- [p:s05, p:s0]
SELECT VALUE id FROM p WHERE at < d'2026-01-10T10:00:00.4Z';   -- [] (p:s0 missing)
```
Real timestamps come from `time::now()` and carry a fraction, so the effect on
live data is at most the first second of a window that starts on a whole
second (`time::group(.., 'month')`). The tests use dates with a fraction.

**Alternatives considered.** Storing timestamps as integers (milliseconds) to
dodge the bug (rejected: every query and the time travel would lose the
datetime type for an effect of one second). Keeping whole seconds and only
dropping the `> 0` guard (rejected: 1.9 s read as 1 s doubles the speed; 2.4 km
in 9.9 s is 242 m/s and must not alert, but 267 m/s at 9 s would).

**Evidence.** `access_test.py`: half a second apart, same instant, 300 m in
1 s, 2.4 km in 9.9 s. `access_redteam.py` breaks each of the three changes
and its check falls.

**Consequences and costs.** A real journey under 1 km is never flagged, which
is fine: nobody clones a card to use it on the same street.

## 24. Streamed payments are booked at their event time, carried in the Kafka message

**Context.** The first continuous run of the producer planted a money-mule ring
(three hops, 900, 880 and 860 EUR) and the detector called it only a "possible
ring". The ledger showed why: the last hop was booked 17 ms before the first.
Kafka keeps order inside a partition, the key is the source account, and the
three hops leave from three different accounts, so they travel in different
partitions and the consumer applied them in another order. Each payment was
booked at the time it was applied, so the amounts seemed to go up.

**Decision.** The producer writes the event time in each message (`at`, UTC,
always with microseconds) and `fn::stream_apply` books the payment at that
time. It must be at most 7 days old and at most one minute ahead, so an
outside sender cannot rewrite the past or the future; outside that window the
payment is refused as `invalid_time`. Seven days is Kafka's default retention:
anything still in the topic can be replayed. The first version allowed one day,
which would have refused a replay of the topic after a long outage. `stream_msg` keeps both times, the event
and when it was applied, which also measures the pipeline's delay.

**Alternatives considered.** One partition for everything (rejected: order for
all, parallelism for none). Keying by something shared by the ring's accounts
(rejected: the bank does not know a ring before detecting it). Ignoring it
(rejected: the strict ring rule depends on the order of the hops).

**Evidence.** After the change, three planted rings gave nine `mule_ring`
alerts and no `possible_ring`. `stream_test.py` checks that a payment from an
hour ago is booked at that hour, that one from eight days ago is refused, and
that a malformed time and an impossible date (February 30) go to the
dead-letter topic; each check fails when its code is broken on purpose.

**Consequences and costs.** The ledger now trusts the sender's clock within
the window. The ring sweep looks at the last 7 days, so a payment booked a few
seconds in the past is still seen.

**A consequence found under load (2026-12-11).** Every detector that compares
a booked time with `time::now()` goes blind when the consumers lag. In the
stress test the burst detector counted debits with `at > time::now() - 5m`;
with the queue more than 5 minutes behind, it caught 12 of 44 planted bursts.
It now counts the 5 minutes before the entry's own time, which for an app
payment is the present ([stress/STRESS.md](stress/STRESS.md), section 6;
`stream_test.py` checks a burst that arrives 10 minutes late).
