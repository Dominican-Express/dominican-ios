#!/usr/bin/env python3
"""Análisis de la prueba de carga: de los registros y CSV de stress/results/ a
cifras (stdout, en markdown) y una figura (results/stress.png).

    uv run --with matplotlib python3 db/stress/analyze.py db/stress/results

Entradas (las deja STRESS.md, sección «Reproduce»):
  consumers.log  `docker compose logs -t consumer`: líneas «N msg/s, T in total»
  load.csv       stress/sample.sh: CPU, memoria, temperatura, lag y disco
  sweep.csv      bench_db.py sweep
  history.csv    bench_db.py history
  queries.csv    bench_db.py queries
"""
import csv
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

R = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "results")


def ts(s):
    """'2026-12-11T11:46:01.123456789Z' (docker logs -t) o '2026-12-11T11:27:13Z' (sample.sh)."""
    s = s.rstrip("Z")
    head, _, frac = s.partition(".")
    return datetime.fromisoformat(head + ("." + frac[:6] if frac else ""))


def consumers():
    """Total aplicado por los tres consumidores a lo largo del tiempo. El
    contador «in total» de cada consumidor vuelve a cero cuando el proceso se
    reinicia (31 veces durante el cuelgue de SurrealDB): se acumula por tramos."""
    pat = re.compile(r"^\S*?(consumer-\d+)\s*\|\s*(\S+)\s+(\d+) msg/s, (\d+) in total")
    lines = []
    for name in ("consumers.log", "consumers2.log"):
        f = R / name
        if f.exists():
            lines += f.read_text().splitlines()
    events = []
    for line in lines:
        m = pat.match(line)
        if m:
            events.append((ts(m.group(2)), m.group(1), int(m.group(4))))
    events.sort()
    base, last, points = defaultdict(int), {}, []
    for t, name, total in events:
        if name in last and total < last[name]:
            base[name] += last[name]
        last[name] = total
        points.append((t, sum(base[k] + last[k] for k in last)))
    return points


def per_minute(points):
    """(minuto desde el inicio, aplicados en total, msg/s en ese minuto)."""
    if not points:
        return []
    t0 = points[0][0]
    buckets = defaultdict(list)
    for t, total in points:
        buckets[int((t - t0).total_seconds() // 60)].append(total)
    out, prev = [], 0
    for m in sorted(buckets):
        hi = max(buckets[m])
        out.append((m, hi, (hi - prev) / 60))
        prev = hi
    return out


def load():
    rows = []
    for name in ("load.csv", "load2.csv"):
        f = R / name
        if f.exists():
            rows += list(csv.DictReader(f.open()))
    return rows


def read(name):
    p = R / name
    return list(csv.DictReader(p.open())) if p.exists() else []


def main():
    pts = consumers()
    pm = per_minute(pts)
    print("## Capacity against size (3 consumers, sweep off)\n")
    print("| minute | applied so far | applied msg/s in that minute |")
    print("|---|---|---|")
    for m, total, rate in pm[:: max(1, len(pm) // 15)]:
        print(f"| {m} | {total:,} | {rate:.0f} |")
    if pm:
        busy = [r for _, t, r in pm if r > 1]
        print(f"\nfirst 5 busy minutes: {sum(busy[:5]) / max(1, len(busy[:5])):.0f} msg/s; "
              f"last 5: {sum(busy[-5:]) / max(1, len(busy[-5:])):.0f} msg/s; total applied {pm[-1][1]:,}")

    rows = load()
    print("\n## Machine\n")
    peak = defaultdict(float)
    for r in rows:
        peak[r["container"]] = max(peak[r["container"]], float(r["mem_mib"] or 0))
    for k, v in sorted(peak.items()):
        print(f"- peak memory {k}: {v:.0f} MiB")
    temps = [float(r["temp_c"]) for r in rows if r["temp_c"]]
    mhz = [float(r["mhz"]) for r in rows if r["mhz"]]
    if temps:
        print(f"- CPU temperature {min(temps):.0f} to {max(temps):.0f} °C; frequency {min(mhz):.0f} to {max(mhz):.0f} MHz")
    lags = [(r["ts"], int(r["lag"])) for r in rows if r["lag"]]
    if lags:
        print(f"- peak consumer lag {max(l for _, l in lags):,} messages")
    disk = [(r["ts"], int(r["surreal_kib"])) for r in rows if r["surreal_kib"]]
    if disk:
        print(f"- SurrealDB volume {disk[0][1] / 1024:.0f} MB to {disk[-1][1] / 1024:.0f} MB")

    sw = read("sweep.csv")
    if sw:
        print("\n## Ring search against transfers in the window\n")
        print("| transfers | seconds (median) | ms per transfer |")
        print("|---|---|---|")
        by = defaultdict(list)
        for r in sw:
            by[int(r["transfers_in_window"])].append(float(r["seconds"]))
        for n in sorted(by):
            s = sorted(by[n])[len(by[n]) // 2]
            print(f"| {n:,} | {s:.2f} | {s / n * 1000:.3f} |")

    hi = read("history.csv")
    if hi:
        print("\n## One payment against the payer's history\n")
        print("| entries | payment ms | fn::balance alone ms |")
        print("|---|---|---|")
        pay = {int(r["history_entries"]): float(r["seconds_per_payment"]) for r in hi if r["step"] == "single"}
        bal = {int(r["history_entries"]): float(r["seconds_per_payment"]) for r in hi if r["step"] == "balance_only"}
        for n in sorted(pay):
            print(f"| {n:,} | {pay[n] * 1000:.1f} | {bal.get(n, 0) * 1000:.1f} |")

    q = read("queries.csv")
    if q:
        print("\n## Queries on the loaded database\n")
        for r in q:
            print(f"- {r['query']}: {r['seconds']} s ({r['rows']})")

    figure(pm, rows, sw, hi)


def figure(pm, rows, sw, hi):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(2, 2, figsize=(12, 8))
    if pm:
        ax[0][0].plot([t / 1000 for _, t, _ in pm], [r for _, _, r in pm], marker=".")
        ax[0][0].set(title="Applied msg/s against payments already applied", xlabel="payments applied (thousands)",
                     ylabel="msg/s")
    lags = [(ts(r["ts"]), int(r["lag"])) for r in rows if r["lag"]]
    if lags:
        t0 = lags[0][0]
        ax[0][1].plot([(t - t0).total_seconds() / 60 for t, _ in lags], [l / 1000 for _, l in lags])
        ax[0][1].set(title="Consumer lag (producer at 300 msg/s)", xlabel="minutes", ylabel="messages (thousands)")
    if sw:
        xs = [int(r["transfers_in_window"]) for r in sw]
        ys = [float(r["seconds"]) for r in sw]
        ax[1][0].plot(xs, ys, "o")
        ax[1][0].axhline(2, ls="--", lw=1)
        ax[1][0].axhline(60, ls=":", lw=1)
        ax[1][0].set(title="Ring search time against transfers in the window", xlabel="transfers",
                     ylabel="seconds", xscale="log", yscale="log")
    if hi:
        pay = sorted((int(r["history_entries"]), float(r["seconds_per_payment"]) * 1000)
                     for r in hi if r["step"] == "single")
        bal = sorted((int(r["history_entries"]), float(r["seconds_per_payment"]) * 1000)
                     for r in hi if r["step"] == "balance_only")
        ax[1][1].plot(*zip(*pay), marker="o", label="one payment")
        ax[1][1].plot(*zip(*bal), marker="o", label="fn::balance alone")
        ax[1][1].legend()
        ax[1][1].set(title="Cost against the payer's history", xlabel="entries of the paying account",
                     ylabel="ms")
    fig.tight_layout()
    fig.savefig(R / "stress.png", dpi=110)
    print(f"\nfigure: {R / 'stress.png'}")


if __name__ == "__main__":
    main()
