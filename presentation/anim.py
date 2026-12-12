"""Animaciones de la presentación de Kafka, como GIF que se reproduce una vez.

Cada animación se dibuja con matplotlib fotograma a fotograma (20 por segundo)
a tamaño real, en pulgadas, con las mismas fuentes y medidas que las cajas
nativas de style.py, y se monta con ffmpeg (paleta) y gifsicle (sin bucle, el
último fotograma se queda quieto). Se guarda también el último fotograma en
PNG, que es lo que ve preview.py y lo que va al PDF.

Reglas: el primer fotograma ya es una diapositiva con sentido (todas las cajas
están desde el principio; solo se mueve el recorrido). El último es el diagrama
estático en la 2 y la gráfica en la 11; en la 7 se queda con la historia entera
(la cruz de la caída y las dos frases). Los diagramas no llevan cifras: solo las etiquetas
que ya estaban en la diapositiva. La gráfica sale de db/stress/results/.
"""
import csv
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np
from matplotlib.patches import FancyBboxPatch

import charts
from charts import OUT, STRESS, c, plt
from style import BG, CARD, LILAC, LINE, MUTED, ON_ACCENT, PINK, TEXT, VIOLET

SANS, MONO = charts.SANS, charts.MONO
FPS = 20


def animate(name, fig, draw, seconds, dpi=150):
    """draw(u) pone los artistas en el instante u de [0, 1]. Escribe name.gif y name.png."""
    tmp = Path(tempfile.mkdtemp())
    n = int(seconds * FPS)
    for i in range(n + 1):
        draw(i / n)
        fig.savefig(tmp / f"f{i:03d}.png", dpi=dpi, facecolor=c(BG))
    png = OUT / f"{name}.png"
    fig.savefig(png, dpi=200, facecolor=c(BG))
    plt.close(fig)
    src = ["-framerate", str(FPS), "-i", str(tmp / "f%03d.png")]
    subprocess.run(["ffmpeg", "-y", "-v", "error", *src, "-vf",
                    "palettegen=max_colors=96:stats_mode=diff", str(tmp / "pal.png")], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", *src, "-i", str(tmp / "pal.png"), "-lavfi",
                    "paletteuse=dither=none:diff_mode=rectangle", str(tmp / "raw.gif")], check=True)
    gif = OUT / f"{name}.gif"
    subprocess.run(["gifsicle", "-O3", "--no-loopcount", str(tmp / "raw.gif"),
                    "-d5", "#0--2", "-d65535", "#-1", "-o", str(gif)], check=True)
    shutil.rmtree(tmp)
    return gif, png


def ease(u):
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def phase(u, a, b):
    """0 antes de a, 1 después de b, lineal en medio."""
    return min(max((u - a) / (b - a), 0.0), 1.0)


def canvas(w, h):
    """Figura de w x h pulgadas con ejes en pulgadas y el eje y hacia abajo,
    como las coordenadas de la diapositiva."""
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(h, 0)
    ax.axis("off")
    return fig, ax


class Box:
    """La caja de style.box dibujada en matplotlib: título en negrita y
    subtítulo en mono, relleno plano y borde de 1 pt."""

    def __init__(self, ax, x, y, w, h, title, sub=None, accent=False, size=20, sub_size=None):
        self.accent = accent
        self.patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.06",
                                    linewidth=1, edgecolor=c(VIOLET if accent else LINE),
                                    facecolor=c(VIOLET if accent else CARD), zorder=2)
        ax.add_patch(self.patch)
        col, mut = (c(ON_ACCENT), c(ON_ACCENT)) if accent else (c(TEXT), c(MUTED))
        cx, cy = x + w / 2, y + h / 2
        if sub:
            ax.text(cx, cy - 0.13, title, ha="center", va="center", size=size, weight="bold",
                    color=col, family=SANS, zorder=3)
            ax.text(cx, cy + 0.19, sub, ha="center", va="center", size=sub_size or max(size - 4, 16),
                    color=mut, family=MONO, zorder=3)
        else:
            ax.text(cx, cy, title, ha="center", va="center", size=size, weight="bold",
                    color=col, family=SANS, zorder=3)
        self.x, self.y, self.w, self.h = x, y, w, h

    def glow(self, amount, color=VIOLET):
        """Borde más grueso y del color del recorrido mientras el mensaje está dentro."""
        if amount <= 0:
            self.patch.set_linewidth(1)
            self.patch.set_edgecolor(c(VIOLET if self.accent else LINE))
        else:
            self.patch.set_linewidth(1 + 2.5 * amount)
            self.patch.set_edgecolor(c(color))


class Arrow:
    """Flecha fina gris (la de style.arrow) con un trazo de color que crece encima."""

    def __init__(self, ax, x1, y1, x2, y2):
        self.p1, self.p2 = np.array([x1, y1]), np.array([x2, y2])
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), zorder=1,
                    arrowprops=dict(arrowstyle="-|>", color=c(MUTED), lw=1.5,
                                    shrinkA=0, shrinkB=0, mutation_scale=14))
        self.trace, = ax.plot([], [], lw=3.5, solid_capstyle="round", zorder=1.5)

    def at(self, k):
        return self.p1 + (self.p2 - self.p1) * k

    def grow(self, k, color=VIOLET):
        if k <= 0:
            self.trace.set_data([], [])
            return
        end = self.at(min(k, 1))
        self.trace.set_data([self.p1[0], end[0]], [self.p1[1], end[1]])
        self.trace.set_color(c(color))


def path_driver(steps, t0, t1):
    """steps: lista de ('box', Box) y ('arrow', Arrow). Devuelve draw(u, color, fade)
    que recorre los pasos entre t0 y t1 y enciende cada cosa al llegar."""
    n = len(steps)

    def draw(u, color, fade=0.0):
        k = phase(u, t0, t1) * n
        for i, (kind, obj) in enumerate(steps):
            local = min(max(k - i, 0.0), 1.0)
            if kind == "arrow":
                obj.grow(ease(local) * (1 - fade) if fade < 1 else 0, color)
            else:
                obj.glow(min(local * 2, 1.0) * (1 - fade), color)
    return draw


# ----------------------------------------------------------------------------- slide 2
def pipeline():
    """Diapositiva 2: un pago entra (violeta) y una alerta sale (rosa). Mismas
    medidas que la versión nativa de build_kafka.py: columnas a 0,15 + 3,1·i,
    cajas de 2,55 x 0,95, filas a 1,35 y 3,05, payments-dlq arriba."""
    W_, H_ = 12.13, 4.0
    fig, ax = canvas(W_, H_)
    bw, bh, gap = 2.55, 0.95, 0.55
    col = [0.15 + i * (bw + gap) for i in range(4)]
    y_dlq, y1, y2 = 0.05, 1.35, 3.05
    top = [Box(ax, col[i], y1, bw, bh, t, sub=s, accent=a, sub_size=14 if len(s) > 16 else None)
           for i, (t, s, a) in enumerate([("producer", "card network, banks", False),
                                         ("payments", "topic", True),
                                         ("consumer", "group ledger", False),
                                         ("SurrealDB", "books, decides", False)])]
    Box(ax, col[2] + 0.3, y_dlq, bw - 0.6, 0.8, "payments-dlq", sub="unreadable", size=17)
    Arrow(ax, col[2] + bw / 2, y1, col[2] + bw / 2, y_dlq + 0.8)
    a_in = [Arrow(ax, col[i] - gap, y1 + bh / 2, col[i], y1 + bh / 2) for i in (1, 2, 3)]
    bot = {i: Box(ax, col[i], y2, bw, bh, t, sub=s, accent=a, sub_size=14 if len(s) > 16 else None)
           for i, (t, s, a) in [(3, ("bridge", "LIVE SELECT per node", False)),
                                (2, ("fraud-alerts", "topic", True)),
                                (1, ("dashboard", "reads Kafka only", False))]}
    down = Arrow(ax, col[3] + bw / 2, y1 + bh, col[3] + bw / 2, y2)
    a_out = [Arrow(ax, col[i + 1], y2 + bh / 2, col[i] + bw, y2 + bh / 2) for i in (2, 1)]
    way_in = path_driver([("box", top[0]), ("arrow", a_in[0]), ("box", top[1]), ("arrow", a_in[1]),
                          ("box", top[2]), ("arrow", a_in[2]), ("box", top[3])], 0.06, 0.48)
    way_out = path_driver([("arrow", down), ("box", bot[3]), ("arrow", a_out[0]), ("box", bot[2]),
                           ("arrow", a_out[1]), ("box", bot[1])], 0.55, 0.88)

    def draw(u):
        fade = phase(u, 0.9, 1.0)          # al final todo vuelve al diagrama estático
        way_in(u, VIOLET, fade)
        way_out(u, PINK, fade)
    return animate("anim-pipeline", fig, draw, 4.0)


# ----------------------------------------------------------------------------- slide 7
def redelivery():
    """Diapositiva 7: el consumidor cae después de pagar y antes de confirmar;
    Kafka entrega otra vez el mensaje, stream_apply encuentra el id y no paga
    otra vez, y entonces se confirma. Las cajas son las de la fila nativa
    (4 de 2,65 x 0,95 con 0,5 de hueco); los textos de abajo son los de la
    tabla («crash after booking, before the commit» / «redelivered, its id
    found: paid once»). El orden de pagar y confirmar es el de
    stream_consumer.py (modo safe)."""
    W_, H_ = 12.13, 1.85
    fig, ax = canvas(W_, H_)
    bw, bh, gap, y = 2.65, 0.95, 0.5, 0.1
    xs = [0.02 + i * (bw + gap) for i in range(4)]
    boxes = [Box(ax, xs[i], y, bw, bh, t, sub=s, accent=a, size=18)
             for i, (t, s, a) in enumerate([("message", "from Kafka", False),
                                           ("parse", "bad: payments-dlq", False),
                                           ("stream_apply", "pay + id, one tx", True),
                                           ("commit offset", "after OK", False)])]
    arrows = [Arrow(ax, xs[i] - gap, y + bh / 2, xs[i], y + bh / 2) for i in (1, 2, 3)]
    mid = arrows[2].at(0.5)
    cross = [ax.plot([], [], color=c(PINK), lw=3.5, solid_capstyle="round", zorder=4)[0]
             for _ in range(2)]
    # Abajo, en el orden en que pasa: la caída (rosa), una flecha y la reentrega.
    cap1 = ax.text(xs[0], 1.45, "crash after booking, before the commit", ha="left",
                   va="center", size=17, color=c(PINK), family=SANS, alpha=0)
    then = ax.text(4.5, 1.45, "→", ha="center", va="center", size=17, color=c(MUTED),
                   family=SANS, alpha=0)
    cap2 = ax.text(4.85, 1.45, "", ha="left", va="center", size=17, color=c(TEXT), family=SANS,
                   alpha=0)
    first = path_driver([("box", boxes[0]), ("arrow", arrows[0]), ("box", boxes[1]),
                         ("arrow", arrows[1]), ("box", boxes[2])], 0.04, 0.30)
    second = path_driver([("box", boxes[0]), ("arrow", arrows[0]), ("box", boxes[1]),
                          ("arrow", arrows[1]), ("box", boxes[2]), ("arrow", arrows[2]),
                          ("box", boxes[3])], 0.52, 0.86)
    d = 0.11

    def draw(u):
        # primera entrega: hasta stream_apply, la flecha a commit se corta a la mitad
        if u < 0.50:
            first(u, VIOLET)
            arrows[2].grow(0.5 * ease(phase(u, 0.30, 0.36)), VIOLET)
            boxes[3].glow(0)
        else:
            for b in boxes:
                b.glow(0)
            for a in arrows:
                a.grow(0)
            second(u, VIOLET)
        k = phase(u, 0.36, 0.42)              # la cruz se dibuja
        cross[0].set_data([mid[0] - d, mid[0] - d + 2 * d * k], [mid[1] - d, mid[1] - d + 2 * d * k])
        cross[1].set_data([mid[0] + d, mid[0] + d - 2 * d * k], [mid[1] - d, mid[1] - d + 2 * d * k])
        cap1.set_alpha(phase(u, 0.38, 0.44))
        then.set_alpha(phase(u, 0.50, 0.55))
        if u >= 0.50:
            cap2.set_text("redelivered" if u < 0.72 else "redelivered, its id found: paid once")
            cap2.set_alpha(phase(u, 0.50, 0.55))
    return animate("anim-redelivery", fig, draw, 4.4)


# ----------------------------------------------------------------------------- slide 11
def stress_lag():
    """Diapositiva 11: la gráfica del lag se dibuja sola. Mismos datos y marcas
    que charts.stress_lag (load.csv; cuelgue 11:53:36-12:27:18; productor
    terminado 12:07:55); el último fotograma es esa gráfica."""
    pts = {}
    for r in csv.DictReader(open(STRESS / "load.csv")):
        if r["lag"]:
            pts.setdefault(r["ts"], int(r["lag"]))
    t = lambda ts: datetime.fromisoformat(ts.replace("Z", "+00:00"))
    t0 = t("2026-12-11T11:45:41Z")
    xs = np.array([(t(k) - t0).total_seconds() / 60 for k in pts])
    ys = np.array([v / 1000 for v in pts.values()])
    hang = ((t("2026-12-11T11:53:36Z") - t0).total_seconds() / 60,
            (t("2026-12-11T12:27:18Z") - t0).total_seconds() / 60)
    done = (t("2026-12-11T12:07:55Z") - t0).total_seconds() / 60
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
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
    band = ax.axvspan(hang[0], hang[0], color=c(LILAC), alpha=0.35, linewidth=0)
    line, = ax.plot([], [], color=c(VIOLET), linewidth=3)
    lab1 = ax.text(32, 215, "SurrealDB\nnot answering", ha="center", size=15, color=c(TEXT), alpha=0)
    lab2 = ax.text(23, 318, "300,269 waiting", size=15, color=c(TEXT), alpha=0)
    vl = ax.axvline(done, color=c(MUTED), linewidth=1, linestyle="--", alpha=0)
    lab3 = ax.text(done + 0.6, 40, "producer\ndone", size=13, color=c(MUTED), alpha=0)

    def fade(x, a, w=2.0):
        return float(np.clip((x - a) / w, 0, 1))

    def draw(u):
        x = 51 * u
        m = xs <= x
        line.set_data(np.append(xs[m], x), np.append(ys[m], np.interp(x, xs, ys)))
        w = max(0.0, min(x, hang[1]) - hang[0])
        if hasattr(band, "set_width"):        # matplotlib 3.9+: axvspan da un Rectangle
            band.set_width(w)
        else:
            band.set_xy([[hang[0], 0], [hang[0], 1], [hang[0] + w, 1], [hang[0] + w, 0]])
        lab1.set_alpha(fade(x, 26))
        lab2.set_alpha(fade(x, done))
        vl.set_alpha(fade(x, done, 0.5))
        lab3.set_alpha(fade(x, done))
    return animate("anim-stress-lag", fig, draw, 2.6)


def all_anims():
    return {"pipeline": pipeline(), "redelivery": redelivery(), "stress_lag": stress_lag()}


if __name__ == "__main__":
    for k, (g, p) in all_anims().items():
        print(k, g, g.stat().st_size // 1024, "KB")
