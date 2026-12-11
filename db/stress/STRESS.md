# Stress test: 400,000 payments through Kafka into SurrealDB

[REFLECTION.md](../REFLECTION.md) used to say: *"What we could not prove:
scalability beyond 3,000 customers and about 100,000 operations, behaviour on a
disk server under heavy load."* This is that test. We loaded the streaming
pipeline well past those numbers on a disk server, looked for where it breaks,
and measured each part separately.

**Where the numbers come from.** Everything below comes from files in
[`results/`](results/). Outputs that were only printed during the run are
copied verbatim into [`session_outputs.txt`](results/session_outputs.txt).

## Setup

- **Machine.** Our home server: AMD Ryzen 5 3500U (a 2019 laptop CPU), 8
  threads, 6.7 GB of RAM, NVMe disk, also running other services.
- **Stack.** The same [docker-compose.yml](../docker-compose.yml), with
  [docker-compose.stress.yml](docker-compose.stress.yml) on top, as a separate
  project (`-p dxstress`):
  - SurrealDB 3.2.4 on SurrealKV, versioned;
  - Kafka 3.9.1, KRaft, one broker;
  - memory limits on every container, so a failure could only kill our own.
- **Load.**
  - 50,000 synthetic customers with 2,000 EUR each (`init`: 712.9 s). The
    database therefore held 50,000 customers (345 MiB) before the first
    payment.
  - The producer at 300 payments per second for 1,333 s: 399,901 payments,
    plus 439 messages for 44 planted rings, 44 bursts and 43 mule payouts, for
    400,340 in total.
  - 3 consumers with the ring sweep off, to measure booking capacity. The
    sweep is measured on its own (section 4).
- **Sampling.** [`sample.sh`](sample.sh) every 30 s recorded CPU and memory per
  container, CPU temperature and frequency, consumer lag and volume sizes. The
  consumers' `--stats` lines give the applied rate.
- **Design reviewed before running.** The first plan would have broken for
  reasons unrelated to size: a rate above capacity, three sweeps at once, and
  ring accounts and money running out. It was redone in phases: a 10-minute
  smoke run, the load, then measurements on the loaded database.
- **Two pauses, both visible in the logs.**
  - The hang (section 1), from 11:53 to 12:26 UTC.
  - Our own stop, from 12:37 to 14:40, when the queue still held about
    220,000 messages.

## Results at a glance

| What | Result | Breaks? |
|---|---|---|
| SurrealDB under sustained writes | Stopped answering at about 100,000 payments, right after a write-ahead-log (WAL) rotation; did not recover by itself | **yes, engine** |
| One acknowledged payment, after the forced restart | Lost: its transaction, entries, graph edge and message record are gone, while later payments of the same accounts had carried its amount into their balances | **yes, engine** |
| Kafka during the outage | Held the 300,269 messages not yet applied; the pipeline lost nothing | no |
| Booking rate as the database grew | About 220 payments/s in the first minutes, 178 in the last five full minutes | slows down (cause not isolated) |
| Ring search against transfers in the window | 0.29 ms per transfer on this traffic: past its 2 s period at about 7,000 transfers, past 60 s at about 205,000 | **yes, design** |
| One payment against the payer's history | 6.4 ms with 1 entry, 137 ms with 10,000 (worst case) | slows down |
| Burst detector with a lagging consumer | Caught 12 of 44 planted bursts | **yes, our bug (fixed)** |
| `fn::reconcile()` on 900,688 entries | 72.2 s, over the 60 s client timeout | **yes, design** |
| Memory, disk, temperature | SurrealDB peaked at 652 MiB (limit 2 GiB), Kafka at 889 MiB (limit 1 GiB); the volume grew from 345 MiB to 2,436 MiB; CPU 47 to 67 °C | no |

## 1. The engine hangs: SurrealDB stops answering

**What happened.**
- Eight minutes into the load, at 11:53:36 UTC, with about 100,000 payments
  applied, SurrealKV logged `WAL rotated and fsynced: 5 -> 6`, and then
  nothing more ([`surrealdb.log`](results/surrealdb.log)).
- After each of the earlier rotations, `Manifest updated atomically` had
  followed in 0.7 to 1.0 s.
- From 11:54:38 the consumers' requests timed out. They restarted again and
  again without committing anything; Docker counted 31 restarts each by 12:25.
- The queue stopped at 300,269 messages ([`load.csv`](results/load.csv)).

**What it was not.**
- **Not a crash:** the process was alive, with all 37 threads sleeping (`S`)
  and none waiting on the disk
  ([`surrealdb_hang_state.txt`](results/surrealdb_hang_state.txt)).
- **Not memory:** the memory cgroup never reached its limit (`max 0`,
  `oom 0`), and Docker reported `OOMKilled=false`. SurrealDB used 560 to
  636 MiB of 2 GiB in `docker stats`, with 435 MiB resident in the process.
- **Not pending writes:** checked live at the time, nothing was waiting to be
  written (`file_dirty 0`, `file_writeback 0`).

**Likely cause: a known SurrealKV deadlock.**
[surrealkv#437](https://github.com/surrealdb/surrealkv/issues/437) is a
deadlock between a range scan and a memtable flush, which take the same locks
in opposite order. It was reported as *"about 100k entries stopped for good
right after a WAL rotation"*.
- SurrealDB 3.2.4 ships surrealkv 0.21.2 (its `Cargo.lock`). In that version
  the scan (`Snapshot::collect_iter_state`) takes `immutable_memtables`, then
  `level_manifest`, and the flush (`flush_immutable_to_sst`, `lsm.rs:329-330`)
  takes them the other way round.
- Every payment runs range scans: `fn::balance` reads the payer's entries.
- The WAL replay on restart found 176 batches in segment 6, so commits
  continued for a moment after the rotation and then stopped. That fits a
  flush blocked against scans.
- We did not take a stack trace (it needs root on the server), so this is a
  match on symptoms and code, not a proof.

**Is it fixed?** The lock order is fixed in surrealkv 1.0.0, which SurrealDB
4.0.x ships (1.2.0). The latest 3.x releases still ship the 0.21 line: 3.2.6
has 0.21.2 and 3.3.5 has 0.21.4. We did not re-run the test on 4.0.

**Recovery.**
- The process could not shut down, so `docker restart -t 30` ended with a
  kill.
- SurrealDB answered its health check 36 s later, after replaying 28,544 WAL
  batches in about 1 s
  ([`surrealdb_after_restart.log`](results/surrealdb_after_restart.log)).
- The consumers resumed and drained the queue (with our pause, above). There
  was no second hang.

## 2. One acknowledged payment was lost in the forced restart

After the restart `fn::reconcile()` found two accounts out of balance by
exactly 40.27 EUR, one each way ([`session_outputs.txt`](results/session_outputs.txt);
the same pair at the end of the test in
[`integrity_after_drain.txt`](results/integrity_after_drain.txt)):

| Account | Materialised balance | Sum of its entries |
|---|---|---|
| `c13685` | 1,752.27 | 1,792.54 |
| `c25860` | 2,146.43 | 2,106.16 |

**The payment.** It is message `1796989542-0071284`, 40.27 EUR from `c13685` to
`c25860`, at `payments` partition 0, offset 23,908.
- Its offset was committed (partition 0 at 34,205), and the consumer commits
  only after SurrealDB answers OK. The database acknowledged it.
- After the restart its `txn`, its two entries, its `transfer` edge and its
  `stream_msg` are all missing. Partition 0 has 34,204 records for 34,205
  committed offsets; the only gap is 23,908.

**Why the balances still show it.** The payment was not half applied; it was
lost whole. Each payment rewrites the whole account record with the new
balance, and both accounts had a later payment that survived:
- `c13685` paid 67.72 EUR at 11:52:36 (offset 29,711);
- `c25860` received 15.35 EUR at 11:53:13.

Those later records already included the −40.27 and +40.27. So the ledger lost
the payment, but the balances kept it.

**Matches a known bug.** [surrealkv#428](https://github.com/surrealdb/surrealkv/issues/428):
the commit that triggers a memtable rotation is lost after an unclean
shutdown. A comment on that issue reproduces it on SurrealDB 3.2.0 /
surrealkv 0.21.2: *"one acknowledged commit lost per SIGKILL, none on
SIGINT"*. Our timing fits:
- the three consumers were at 23,682 to 23,878 messages at 11:51:01–02
  ([`consumers.log`](results/consumers.log));
- the WAL rotation 4 → 5 is at 11:51:02.757;
- the memtable that held the commit was never flushed, because the next flush
  is the one that hung;
- the restart ended with a kill.

**The final count** ([`integrity_after_drain.txt`](results/integrity_after_drain.txt)):
- Kafka committed 400,340 messages. SurrealDB holds 400,339 `stream_msg`,
  400,339 transactions and 400,339 `transfer` edges, and 900,688 entries.
- The only missing message is offset 23,908. The two messages in flight
  during the hang were each applied once (partitions 1 and 2 have no gaps and
  no extras).
- Total customer money is unchanged (100,059,625.60 EUR), because the lost
  payment's amount is still in both balances.

**Our checks caught it.** Two checks found it: `fn::reconcile()`, and
comparing committed offsets with message records. Without them this would be a
silent hole in a bank's ledger.

**A warning for operations.** Restarting a hung 3.2.4 with a kill is what
loses the commit. Automatic restarts make sense only once the engine has the
fix.

## 3. Booking rate as the database grew

Three consumers, from their `--stats` lines ([`consumers.log`](results/consumers.log),
[`consumers2.log`](results/consumers2.log)). Applied per second, by minute:

| Phase | Payments applied | Per minute (msg/s) |
|---|---|---|
| Start | 13,405 to 79,107 | 223, 229, 222, 208, 232, 204 |
| Just before the hang | 90,019 to 98,988 | 182, 149 |
| After the restart | 110,517 to 174,610 | 161, 209, 204, 228, 214, 212 |
| After our pause | 194,333 to 297,540 | 202, 198, 189, 180, 194, 205, 203, 189, 184, 178 |
| End | 307,862 to 390,781 | 172, 174, 153, 162, 161, 184, 190, 170, 187 |

**The trend.** About 220 payments per second at the start, and 178 over the
last five full minutes: a drop of about 20 %. We do not attribute it to the
database size alone:
- **The CPU ran slower.** In the last phase its mean frequency under load was
  2,562 MHz, against 2,737 and 2,888 MHz in the earlier phases, at the same
  temperature (62 to 67 °C).
- **The rate had already fallen once, before the hang.** It dropped from about
  74–76 to 64–66 messages per second per consumer at 11:51:11, right after a WAL
  rotation.

**Kafka was never the limit.** The producer kept its 300 messages per second,
and Kafka held what the consumers could not take.

**An open question.** This run gave about 70 messages per second per consumer
on the server. The earlier server benchmark gave 35 with one consumer
([STREAMING.md](../STREAMING.md), section 6), and we have not explained the
difference.

## 4. The ring sweep grows with the week's transfers

`fn::find_rings` is the search inside the sweep. We timed it on the loaded,
idle database over windows holding more and more transfers, three runs up to
30,000 ([`sweep.csv`](results/sweep.csv)):

| Transfers in the window | Seconds (median) | ms per transfer | Ring paths found |
|---|---|---|---|
| 1,299 | 0.38 | 0.30 | 0 |
| 3,297 | 0.90 | 0.27 | 0 |
| 10,298 | 3.21 | 0.31 | 1 |
| 30,297 | 8.55 | 0.28 | 3 |
| 100,299 | 28.95 | 0.29 | 11 |
| 200,299 | 58.64 | 0.29 | 22 |
| 400,339 | 114.23 | 0.29 | 44 |

**Why it breaks.** The search starts from every transfer of the last 7 days,
and its cost grew linearly here. At 0.29 ms per transfer:
- the 2 s sweep period is exceeded at about 7,000 transfers in the window;
- the 60 s client timeout at about 205,000.

**These numbers are a best case.**
- The generator's normal payers never receive normal payments, so most
  searches stop after one hop. Real traffic, where money flows on, would cost
  more per transfer.
- At 10 payments per second a week holds about 6 million transfers, which at
  this best-case cost would already take about half an hour per sweep.
- The 44 ring paths match the 44 planted rings in number; we did not check
  them one by one.

**The fix is a design change, not tuning:** sweep only the transfers that
arrived since the last sweep, plus a margin for how long a ring may take (the
strict rule allows 48 h per hop). That incremental sweep is already the next
step in [STREAMING.md](../STREAMING.md).

**A second failure this exposed in our consumer, now fixed.** A sweep longer
than 60 s raised `TimeoutError`.
- It is not a `RuntimeError`, so the sweep thread died silently while payments
  continued with no ring detection.
- The thread now catches any error, waits, reconnects and logs sweeps longer
  than their period.
- [`sweeper_timeout_check.py`](sweeper_timeout_check.py) exits with 1 against
  the old consumer and 0 against the new one. It checks only that the thread
  survives.
- A sweep that is too long still never finishes. The real fix is the
  incremental sweep.

## 5. One payment against the payer's history

We took one fresh account and paid from it until it had 10,000 entries,
timing 20 single payments at each checkpoint
([`history.csv`](results/history.csv)):

| Entries of the paying account | One payment | `fn::balance` alone |
|---|---|---|
| 1 | 6.4 ms | 1.9 ms |
| 1,000 | 44.4 ms | 7.5 ms |
| 2,000 | 77.5 ms | 19.8 ms |
| 5,000 | 117.6 ms | 22.6 ms |
| 10,000 | 137.1 ms | 63.3 ms |

**Two things grow with the history.**
- **The funds check**, `fn::balance`, sums every entry of the account: from 17 %
  to 46 % of the payment's time here.
- **The burst detector**, which counts the account's debits in the last
  5 minutes, accounts for most of the rest. In this test all 10,000 entries
  are recent, so the detector walks all of them. That is the worst case: real
  accounts spread their history over years, and in the load above each payer
  had about 17 entries.

**What would help.** Checking funds against `account.balance`, which every
payment already updates, would remove the first part. We have not made that
change: it touches the core payment path and needs its own tests.

## 6. The burst detector went blind when the consumers lagged

**What happened.** We planted 44 bursts, each six charges from one payer in a
few seconds ([`planted_bursts.txt`](results/planted_bursts.txt)). Only 12
raised an alert: 109 velocity alerts, minus 97 on other accounts (below). The
12 are the bursts consumed before the hang, while the lag was still under
5 minutes.

**The cause, our bug.**
- The detector counted the payer's debits with `at > time::now() - 5m`.
- A payment from Kafka is booked at its event time
  ([DECISIONS.md](../DECISIONS.md) 24).
- Once the consumers were more than 5 minutes behind, no debit fell inside
  that window, and every burst passed.

**Fixed.** [`04_events.surql`](../schema/04_events.surql) now counts the
5 minutes before the entry's own time, which for an app payment is the present.
- `stream_test.py` gained a check: five debits with an event time 10 minutes
  ago must raise one alert. It gave 0 alerts with the old schema and passes
  with the new one.
- `test_all.sh` still passes, with 86 of 86 deliberate breaks caught.
- We did not re-run the load with the fix.
- The detector still deduplicates alerts by wall-clock time, so two separate
  late bursts on one account, applied within 5 minutes of each other, give one
  alert.

**The other 97 alerts were the generator's fault, not the detector's**
([`velocity_false_positives.txt`](results/velocity_false_positives.txt)).
- All 97 accounts really did have five or more debits within 5 minutes.
- At 300 payments per second the producer ran close to its own ceiling:
  25,000 payers / 76 s of rest ≈ 329 per second.
- Its 20 random tries to find a rested payer failed about 16 % of the time
  (0.912^20), and it then reused one. 304 of the 1,625 gaps between those
  accounts' debits are under 76 s.
- The detector was right; the rate we chose was too close to the generator's
  limit.

## 7. Checks over the whole database

On 400,339 payments and 900,688 entries ([`queries.csv`](results/queries.csv)):

| Query | Seconds |
|---|---|
| 1. Delay per minute (`stream_msg`, last 10 minutes) | 0.96 |
| 2. Refused payments by reason | 0.82 |
| 3. Alerts by kind | 0.00 |
| 4. Frozen accounts | 0.20 |
| 5. Money path of the latest ring | failed: no ring alert exists (the sweep was off), and our query does not handle that |
| 6. The ledger balances (includes `fn::reconcile()`) | 76.69 |
| `fn::reconcile()` alone | 72.23 |
| Count of `stream_msg` | 3.09 |
| Count of `entry` | 5.62 |

- **Plans:** `EXPLAIN` shows full table scans for the queries on
  `stream_msg.status` and `account.frozen_at` (no index), still under a second
  at this size. The entry lookup per account and the alert lookup by time use
  their indexes.
- **`fn::reconcile()`** sums every account's entries. At 72 s it no longer
  fits a 60 s request, so it belongs in a scheduled job, not an interactive
  check.

## Caveats

- **One run on one machine.** The hang happened once in about 400,000
  payments and did not repeat during the rest.
- **The causes in sections 1 and 2 are matches with known issues** on
  symptoms, timing and code, without a stack trace or a re-run on SurrealDB
  4.0.
- **Synthetic traffic,** with the generator close to its limit (section 6) and
  a graph where normal payments never flow on (section 4).
- **The history test is a deliberate worst case** (section 5).

## What we would change

1. **Upgrade to SurrealDB 4.0.x** (surrealkv 1.2.0), where both issues are
   fixed, and repeat this test to confirm.
2. **Incremental ring sweep,** over the transfers since the last sweep.
3. **Funds check on the materialised balance** instead of summing the ledger.
4. **Run `fn::reconcile()` as a scheduled job,** and keep the
   committed-offsets-against-records check from this test as an alarm: it is
   what caught the lost payment.
5. **Watch the engine, not only the process.** Docker marked the container
   unhealthy but left it running for 33 minutes, from 11:53 to the restart at
   12:26, while it answered nothing. An automatic restart would have shortened
   the outage, but on 3.2.4 a kill loses a commit (section 2). Kafka is what
   made the outage safe.

## Reproduce

```sh
cd db
# load (about 35 min on the server, plus 12 min of init)
CUSTOMERS=50000 STRESS_RATE=300 STRESS_SECONDS=1333 \
  docker compose -p dxstress -f docker-compose.yml -f stress/docker-compose.stress.yml \
  up -d --build --scale consumer=3
./stress/sample.sh stress/results/load.csv 30 &        # on the server; stop it with kill <pid>
# after the lag reaches 0: measurements on the loaded database
C="docker compose -p dxstress -f docker-compose.yml -f stress/docker-compose.stress.yml"
$C stop consumer bridge dashboard
$C run --rm -T queries python3 /app/db/stress/bench_db.py sweep   > stress/results/sweep.csv
$C run --rm -T queries python3 /app/db/stress/bench_db.py queries > stress/results/queries.csv
$C run --rm -T queries python3 /app/db/stress/bench_db.py history > stress/results/history.csv
docker compose -p dxstress logs -t --no-color consumer > stress/results/consumers.log
uv run --with matplotlib python3 stress/analyze.py stress/results
# clean up: removes the stress project's data, not the demo's
$C down -v
```
