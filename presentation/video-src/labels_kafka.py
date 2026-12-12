# Captions of the Kafka plan-C video (as used on 2026-12-12): PNG with Pillow + Geist, ffmpeg overlay
# with alpha fades (brew ffmpeg has no drawtext). Same look as labels.py of video 1.
#   uv run --with pillow python3 labels_kafka.py A segA-raw.mp4 segA.mp4
# Input: OpenScreen export 1920x1080 of the 2560x1440 screen. The menu bar (20 px)
# is cropped and the 72 px left empty by the AeroSpace bottom gap become the caption
# band: nothing printed by a terminal is ever covered.
# Times are seconds of the INPUT clip, already trimmed. [..] = TO FILL from the take.
import sys, subprocess, os
from PIL import Image, ImageDraw, ImageFont
F = os.path.expanduser("~/Library/Fonts/")
BG = (0x18, 0x17, 0x21, 240); FG = (0xF5, 0xF5, 0xF7); VI = (0xcb, 0x63, 0xf9); BD = (0x3B, 0x39, 0x48)
BAND_Y = 988            # first row of the caption band after crop
# kind: title | l (band caption) | p (permanent pane tag, x,y given) | r (right-half card of take B, y given)
SEGS = {
 "A": [("title", "Live demo: payments through Kafka into SurrealDB", 0, 5),
       ("p", "consumer: into SurrealDB", 0, 9999, (960, 6)),
       ("p", "dashboard: reads Kafka only", 0, 9999, (1920, 6)),
       ("p", "producer: 10 payments per second", 0, 9999, (960, 650)),
       ("p", "bridge: alerts out to Kafka", 0, 9999, (1920, 650)),
       ("l", "Each consumer line: partition@offset, payment id, done. One transaction in SurrealDB", 6, 32),
       ("l", "First ring: the sweep finds it, and the alerts go out through Kafka to the dashboard", 37, 62),
       ("l", "Next round: a mule of the first ring tries to pay out, but its account is frozen", 64, 93),
       ("l", "Each round also plants a burst of charges: the dashboard shows that alert too", 97, 110),
       ("l", "Ctrl-C: the consumer stops. The producer keeps sending; Kafka keeps the messages", 112, 123),
       ("l", "Restarted: it continues from its committed offset", 125, 150),
       ("l", "Ring alerts keep arriving on the dashboard", 153, 176)],
 "B": [("title", "What the stream left in SurrealDB", 0, 5),
       ("r", "1. The stop: the delay jumps, then back to 15 ms", 7, 22, 95),
       ("r", "2. 6 payments refused: account_frozen", 22, 35, 225),
       ("r", "5. The latest ring over the graph: 900, 880, 860", 36, 51, 650),
       ("r", "6. reconcile_mismatches 0: the ledger balances", 52, 67, 765)],
}
seg, inp, out = sys.argv[1:4]
d = os.path.dirname(os.path.abspath(out)); imgs = []
for i, row in enumerate(SEGS[seg]):
    k, txt, a, b = row[:4]
    size = {"title": 40, "l": 32, "p": 22, "r": 36}[k]
    f = ImageFont.truetype(F + ("Geist-SemiBold.otf" if k in ("title", "p") else "Geist-Medium.otf"), size)
    w = int(f.getlength(txt)); px, py = (30, 18) if k != "p" else (14, 8)
    im = Image.new("RGBA", (w + 2 * px, size + 2 * py + 8), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius=10, fill=BG, outline=BD, width=2)
    dr.text((px, py - 2), txt, font=f, fill=VI if k in ("title", "p") else FG)
    p = f"{d}/lab{seg}_{i}.png"; im.save(p)
    if k == "p":   x, y = row[4][0] - im.width - 10, row[4][1]
    elif k == "r": x, y = 1920 - im.width - 40, row[4]
    else:          x, y = (1920 - im.width) // 2, BAND_Y + (92 - im.height) // 2
    imgs.append((p, a, b, x, y))
dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", inp],
                           capture_output=True, text=True).stdout.strip())
cmd = ["ffmpeg", "-y", "-v", "error", "-i", inp]
for p, a, b, _, _ in imgs: cmd += ["-loop", "1", "-t", str(min(b, dur) + 1), "-i", p]
fc = ["[0:v]crop=1920:988:0:20,pad=1920:1080:0:0:color=0x0D0D12,setsar=1[v0]"]; last = "v0"
for i, (p, a, b, x, y) in enumerate(imgs, 1):
    b = min(b, dur)
    fades = f"fade=t=in:st={a}:d=0.4:alpha=1" + ("" if b >= dur else f",fade=t=out:st={b-0.4}:d=0.4:alpha=1")
    fc.append(f"[{i}:v]format=rgba,{fades}[l{i}]")
    fc.append(f"[{last}][l{i}]overlay=x={x}:y={y}:enable='between(t,{a},{b})'[v{i}]"); last = f"v{i}"
cmd += ["-t", str(dur), "-filter_complex", ";".join(fc), "-map", f"[{last}]", "-an", "-r", "30",
        "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p", out]
subprocess.run(cmd, check=True); print("ok", out)
