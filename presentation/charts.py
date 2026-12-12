"""Gráficos y capturas de terminal, en PNG, con la paleta de las diapositivas.

Cada cifra sale de db/*.md (lista en presentation/README.md). Las capturas de
terminal son salidas reales guardadas en assets/term/*.txt.
"""
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

from style import BG, CARD, LINE, LILAC, MUTED, ON_ACCENT, PINK, TEXT, VIOLET

HERE = Path(__file__).parent
OUT = HERE / "assets" / "gen"
FONTS = Path.home() / "Library" / "Fonts"
for f in ["Geist-Regular.otf", "Geist-SemiBold.otf", "Geist-Bold.otf",
          "JetBrainsMono-Regular.ttf", "JetBrainsMono-Bold.ttf"]:
    if (FONTS / f).exists():
        font_manager.fontManager.addfont(str(FONTS / f))
SANS, MONO = "Geist", "JetBrains Mono"
plt.rcParams.update({"font.family": SANS, "text.color": "#" + TEXT,
                     "axes.edgecolor": "#" + BG, "figure.facecolor": "#" + BG,
                     "axes.facecolor": "#" + BG, "svg.fonttype": "none"})


def c(hex_):
    return "#" + hex_


def clean(ax):
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xticks([])
    ax.set_yticks([])


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.png"
    fig.savefig(path, dpi=200, facecolor=c(BG))
    plt.close(fig)
    return path


def race():
    """«Consistency under a race»: 10 transferencias simultáneas del saldo entero, 20 rondas."""
    fig, ax = plt.subplots(figsize=(12, 4.6))
    clean(ax)
    rows = [("fn::transfer", 0, 0, VIOLET, "0 of 20"),
            ("fn::transfer_unsafe", 11, 16, PINK, "11 to 16 of 20")]
    for i, (name, lo, hi, col, label) in enumerate(rows):
        y = 1 - i
        ax.barh(y, 20, height=0.42, color=c(CARD), edgecolor=c(LINE), linewidth=1)
        if hi:
            ax.barh(y, lo, height=0.42, color=c(col))
            ax.barh(y, hi - lo, left=lo, height=0.42, color=c(col), alpha=0.45)
        ax.text(-0.4, y + 0.3, name, family=MONO, size=19, color=c(TEXT), va="bottom")
        ax.text(20.4, y, label, family=MONO, size=24, color=c(col if hi else TEXT),
                va="center", weight="bold")
    ax.set_xlim(-0.5, 27)
    ax.set_ylim(-0.6, 1.9)
    ax.text(-0.4, -0.55, "rounds that ended in an overdraft (6 runs on 2026-11-13: 16, 12, 11, 15, 12, 12)",
            size=15, color=c(MUTED))
    return save(fig, "race")


def ibm():
    """«Tested on data we did not make»: ciclos de IBM detectados y precisión; el filtro previo."""
    fig = plt.figure(figsize=(12, 5.0))
    ax = fig.add_axes([0.0, 0.08, 0.56, 0.86])
    clean(ax)
    data = [("HI-Small, calibration", 4.6, [("strict", 6, 54, "100 %", VIOLET), ("wide", 33, 54, "98.6 %", LILAC)]),
            ("LI-Small, held out", 2.3, [("strict", 1, 12, "100 %", VIOLET), ("wide", 8, 12, "86.9 %", LILAC)])]
    for title, top, bars in data:
        ax.text(0, top, title, size=17, color=c(TEXT), weight="bold", va="center")
        for j, (name, found, total, prec, col) in enumerate(bars):
            y = top - 0.75 - j * 0.8
            ax.barh(y, 1, height=0.5, color=c(CARD), edgecolor=c(LINE), linewidth=1)
            ax.barh(y, found / total, height=0.5, color=c(col))
            ax.text(1.03, y + 0.08, f"{found}/{total}", family=MONO, size=19, color=c(TEXT), va="center", weight="bold")
            ax.text(1.03, y - 0.27, f"precision {prec}", family=MONO, size=15, color=c(MUTED), va="center")
            # Dentro de la barra si cabe; si la barra es corta, justo detrás y en
            # texto oscuro: el blanco se perdería sobre el fondo claro.
            if found / total >= 0.3:
                ax.text(0.015, y, name, size=16, color=c(TEXT if col == LILAC else ON_ACCENT), va="center")
            else:
                ax.text(found / total + 0.015, y, name, size=16, color=c(TEXT), va="center")
    ax.set_xlim(0, 1.45)
    ax.set_ylim(-0.3, 5.0)
    ax.text(0, -0.1, "laundering cycles found", size=16, color=c(MUTED))

    ax2 = fig.add_axes([0.62, 0.08, 0.38, 0.86])
    clean(ax2)
    steps = [("4,487,133", "transfers in HI-Small", 1.0, CARD),
             ("381", "after a lossless prefilter", 0.62, CARD),
             ("20 + 191", "accounts: freeze + review", 0.5, VIOLET)]
    for i, (num, label, width, col) in enumerate(steps):
        yy = 2 - i
        ax2.barh(yy, width, left=(1 - width) / 2, height=0.62, color=c(col),
                 edgecolor=c(VIOLET if col == VIOLET else LINE), linewidth=1)
        ax2.text(0.5, yy + 0.07, num, family=MONO, size=21, weight="bold", ha="center", va="center",
                 color=c(ON_ACCENT if col == VIOLET else TEXT))
        ax2.text(0.5, yy - 0.47, label, size=16, ha="center", va="center", color=c(MUTED))
    ax2.set_xlim(0, 1)
    ax2.set_ylim(-0.7, 2.5)
    return save(fig, "ibm")


def redteam():
    """«Don't trust the tool, test it»: roturas a propósito, cazadas por su prueba (86/86)."""
    suites = [("access", 16), ("payments", 11), ("cards", 13), ("detect", 9),
              ("time travel", 10), ("controls", 27)]
    fig, ax = plt.subplots(figsize=(12, 4.8))
    clean(ax)
    for i, (name, n) in enumerate(suites):
        y = len(suites) - i
        ax.barh(y, n, height=0.55, color=c(VIOLET))
        ax.text(-0.4, y, name, size=18, ha="right", va="center", color=c(TEXT))
        ax.text(n + 0.4, y, f"{n}/{n}", family=MONO, size=18, va="center", color=c(TEXT))
    ax.set_xlim(-6, 32)
    ax.set_ylim(0.3, len(suites) + 0.6)
    return save(fig, "redteam")


def terminal(name, highlights=(), width=11.0, size=22):
    """Salida real de terminal a PNG. `highlights`: (regex, color)."""
    lines = (HERE / "assets" / "term" / f"{name}.txt").read_text().rstrip("\n").split("\n")
    line_h = size / 72 * 1.55
    fig = plt.figure(figsize=(width, line_h * len(lines) + 0.6))
    ax = fig.add_axes([0, 0, 1, 1])
    clean(ax)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    fig.patch.set_facecolor(c(CARD))
    step = (1 - 0.3 / fig.get_figheight() * 2) / len(lines)
    y = 1 - 0.3 / fig.get_figheight()
    for line in lines:
        col = MUTED if line.startswith("$") else TEXT
        for pattern, hcol in highlights:
            if re.search(pattern, line):
                col = hcol
        ax.text(0.025, y - step / 2, line, family=MONO, size=size, color=c(col), va="center")
        y -= step
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"term-{name}.png"
    fig.savefig(path, dpi=200, facecolor=c(CARD))
    plt.close(fig)
    return path


def graph(name, w, h, dim=1.0):
    """Grafo real de transferencias de la base `volume`; anillos en violeta.

    Datos: assets/data/volume-graph.json (exportado de la base). Disposición
    por fuerzas con semilla fija: sale igual en cada regeneración.
    """
    import json
    import networkx as nx
    d = json.loads((HERE / "assets" / "data" / "volume-graph.json").read_text())
    ring = set(d["ring"])
    G = nx.Graph()
    for a, b, n in d["edges"]:
        G.add_edge(a, b, n=n)
    pos = nx.spring_layout(G, seed=7, k=0.9 / len(G) ** 0.5, iterations=200)
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    clean(ax)
    for a, b in G.edges:
        hot = a in ring and b in ring
        (x1, y1), (x2, y2) = pos[a], pos[b]
        ax.plot([x1, x2], [y1, y2], color=c(VIOLET if hot else LINE),
                lw=2.2 if hot else 0.6, alpha=(1.0 if hot else 0.9) * dim,
                zorder=3 if hot else 1, solid_capstyle="round")
    xs = [pos[n][0] for n in G if n not in ring]
    ys = [pos[n][1] for n in G if n not in ring]
    ax.scatter(xs, ys, s=10, color=c(MUTED), alpha=0.75 * dim, zorder=2, linewidths=0)
    ax.scatter([pos[n][0] for n in ring], [pos[n][1] for n in ring], s=46,
               color=c(VIOLET), alpha=dim, zorder=4, linewidths=0)
    xs_all = [p[0] for p in pos.values()]
    ys_all = [p[1] for p in pos.values()]
    mx, my = (max(xs_all) - min(xs_all)) * 0.04, (max(ys_all) - min(ys_all)) * 0.04
    ax.set_xlim(min(xs_all) - mx, max(xs_all) + mx)
    ax.set_ylim(min(ys_all) - my, max(ys_all) + my)
    return save(fig, name)


def raft():
    """«Raft in action»: líderes por TiKV y escrituras mientras muere el TiKV
    líder. Datos medidos con db/cluster/leaders_trace.py (assets/data/leaders.csv)."""
    import csv
    rows = list(csv.DictReader(open(HERE / "assets" / "data" / "leaders.csv")))
    kill = next(r for r in rows if r["kind"] == "kill")
    t_kill = float(kill["t"])
    killed = re.search(r"store (\d+)", kill["state"]).group(1)
    series = {}
    for r in rows:
        if r["kind"] == "leaders" and r["value"] != "":
            series.setdefault(r["id"], []).append((float(r["t"]) - t_kill, int(r["value"])))
    writes = [(float(r["t"]) - t_kill, r["state"] == "ok") for r in rows if r["kind"] == "write"]

    fig = plt.figure(figsize=(12, 5.0))
    ax = fig.add_axes([0.07, 0.36, 0.78, 0.56])
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(c(LINE))
    ax.tick_params(colors=c(MUTED), labelsize=13)
    others = iter([VIOLET, LILAC])
    for sid in sorted(series):
        pts = series[sid]
        col = PINK if sid == killed else next(others)
        ax.step([p[0] for p in pts], [p[1] for p in pts], where="post", color=c(col), linewidth=3)
        ax.text(pts[-1][0] + 0.4, pts[-1][1], f"TiKV {sid}" + (" (killed)" if sid == killed else ""),
                size=15, color=c(col), va="center", weight="bold")
    ax.axvline(0, color=c(TEXT), linewidth=1.2, linestyle=(0, (4, 3)))
    ax.text(0.25, 5.45, f"TiKV {killed} killed", size=14, color=c(TEXT), weight="bold", va="center")
    ax.set_ylabel("leaders, as PD sees them", size=14, color=c(MUTED))
    ax.set_yticks(range(0, 6))
    x0, x1 = writes[0][0] - 0.5, writes[-1][0] + 0.5
    ax.set_xlim(x0, x1 + 4.5)
    ax.set_ylim(-0.3, 5.6)
    ax.set_xticks([])

    ax2 = fig.add_axes([0.07, 0.12, 0.78, 0.14])
    clean(ax2)
    for t, ok in writes:
        ax2.add_patch(plt.Rectangle((t - 0.09, 0), 0.18, 1, color=c(LINE if ok else PINK)))
    ax2.axvline(0, color=c(TEXT), linewidth=1.2, linestyle=(0, (4, 3)))
    ax2.set_xlim(x0, x1 + 4.5)
    ax2.set_ylim(0, 1)
    bad = [t for t, ok in writes if not ok]
    ax2.text(x1 + 0.6, 0.5, f"{sum(ok for _, ok in writes)} ok\n{len(bad)} errors",
             size=13, family=MONO, color=c(TEXT), va="center")
    ax2.text(x0, -0.7, f"a write every 0.25 s through HAProxy: errors from {bad[0]:.1f} to "
             f"{bad[-1]:.1f} s after the kill, then OK", size=13, color=c(MUTED))
    return save(fig, "raft")


def ingestion():
    """«Ingestion rate, measured»: lo que acepta Kafka frente a lo que aplica
    SurrealDB (db/STREAMING.md, sección 6; MacBook Air M3, 2026-12-09)."""
    fig, ax = plt.subplots(figsize=(12, 3.1))
    clean(ax)
    rows = [("Producer, acks=all", 5800, "about 5,800 msg/s", LINE),
            ("1 consumer into SurrealDB", 180, "180 msg/s", VIOLET),
            ("3 consumers, 3 partitions", 276, "276 msg/s", VIOLET)]
    for i, (name, v, label, col) in enumerate(rows):
        y = len(rows) - i
        ax.barh(y, v, height=0.5, color=c(col))
        ax.text(-60, y, name, size=21, ha="right", va="center", color=c(TEXT))
        ax.text(v + 60, y, label, family=MONO, size=20, va="center", color=c(TEXT))
    ax.set_xlim(-3300, 9000)
    ax.set_ylim(0.4, len(rows) + 0.6)
    return save(fig, "ingestion")


STRESS = HERE.parent / "db" / "stress" / "results"


def stress_lag():
    """«400,000 payments»: mensajes esperando en Kafka (lag del grupo) durante la
    prueba de carga. db/stress/results/load.csv (ts, lag; una muestra por ts con
    lag); cuelgue de 11:53:36 (STRESS.md §1) a 12:27:18, cuando SurrealDB vuelve a
    escuchar (surrealdb_after_restart.log); productor terminado a las 12:07:55
    (producer.log)."""
    import csv
    from datetime import datetime
    pts = {}
    for r in csv.DictReader(open(STRESS / "load.csv")):
        if r["lag"]:
            pts.setdefault(r["ts"], int(r["lag"]))
    t = lambda ts: datetime.fromisoformat(ts.replace("Z", "+00:00"))
    t0 = t("2026-12-11T11:45:41Z")
    xs = [(t(k) - t0).total_seconds() / 60 for k in pts]
    ys = [v / 1000 for v in pts.values()]
    hang = ((t("2026-12-11T11:53:36Z") - t0).total_seconds() / 60,
            (t("2026-12-11T12:27:18Z") - t0).total_seconds() / 60)
    done = (t("2026-12-11T12:07:55Z") - t0).total_seconds() / 60
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    ax.axvspan(*hang, color=c(LILAC), alpha=0.35, linewidth=0)
    ax.text(32, 215, "SurrealDB\nnot answering", ha="center", size=15,
            color=c(TEXT))
    ax.plot(xs, ys, color=c(VIOLET), linewidth=3)
    ax.axvline(done, color=c(MUTED), linewidth=1, linestyle="--")
    ax.text(done + 0.6, 40, "producer\ndone", size=13, color=c(MUTED))
    ax.text(23, 318, "300,269 waiting", size=15, color=c(TEXT))
    ax.set_xlim(0, 51)
    ax.set_ylim(0, 350)
    ax.set_xlabel("minutes", size=14, color=c(MUTED))
    ax.set_ylabel("messages waiting (thousands)", size=14, color=c(MUTED))
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(c(LINE))
    ax.tick_params(colors=c(MUTED), labelsize=12)
    fig.tight_layout()
    return save(fig, "stress-lag")


def stress_sweep():
    """«The same test, on our own design»: tiempo del barrido de anillos frente a
    las transferencias de la ventana. db/stress/results/sweep.csv (mediana de las
    repeticiones); 2 s es el periodo (--sweep 2), 60 s el timeout del cliente
    (stream_common.py)."""
    import csv
    import statistics
    runs = {}
    for r in csv.DictReader(open(STRESS / "sweep.csv")):
        runs.setdefault(int(r["transfers_in_window"]), []).append(float(r["seconds"]))
    xs = sorted(runs)
    ys = [statistics.median(runs[x]) for x in xs]
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    ax.set_xscale("log")
    ax.set_yscale("log")
    for y, label, x, ha in [(2, "2 s: the sweep period", 450000, "right"),
                            (60, "60 s: client timeout", 1100, "left")]:
        ax.axhline(y, color=c(MUTED), linewidth=1, linestyle="--")
        ax.text(x, y * 1.15, label, size=13, color=c(MUTED), ha=ha)
    ax.plot(xs, ys, color=c(VIOLET), linewidth=3, marker="o", markersize=8)
    ax.set_xlabel("transfers in the window", size=14, color=c(MUTED))
    ax.set_ylabel("seconds per sweep", size=14, color=c(MUTED))
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(c(LINE))
    from matplotlib.ticker import FuncFormatter, NullFormatter
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g} s"))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.tick_params(colors=c(MUTED), labelsize=12, which="both")
    fig.tight_layout()
    return save(fig, "stress-sweep")


def all_charts():
    return {
        "race": race(),
        "ibm": ibm(),
        "redteam": redteam(),
        "raft": raft(),
        "ingestion": ingestion(),
        "stress_lag": stress_lag(),
        "stress_sweep": stress_sweep(),
        "install": terminal("install", [(r"ALL PASSED", VIOLET)]),
    }


if __name__ == "__main__":
    for k, v in all_charts().items():
        print(k, v)
