"""Driver helpers for the Kafka plan-C video. No keyboard, no Quartz:
commands go to each pane through its FIFO; Ctrl-C is a SIGINT to the exact
PID of the python process running under that pane's shell."""
import os, signal, subprocess, time

S = os.path.dirname(os.path.abspath(__file__))
T0 = None
LOG = None

def start(logname):
    global T0, LOG
    LOG = open(os.path.join(S, logname), "w"); T0 = time.time(); mark("start")

def mark(s):
    LOG.write("%.2f %.3f %s\n" % (time.time() - T0, time.time(), s)); LOG.flush()

def until(t):
    while time.time() - T0 < t: time.sleep(0.01)

def fifo(role): return os.path.join(S, "f-" + role)

def cmd(role, line):
    """Type `line` in the pane of `role` (blocks only if that shell is not reading)."""
    mark("cmd %s: %s" % (role, line))
    with open(fifo(role), "w") as f: f.write(line + "\n")

def leaf(role, needle):
    """PID of the deepest descendant of the pane's shell whose command contains
    `needle`. None if there is none. Never matches by name alone: only inside
    the process tree of the shell this session started."""
    shell = int(open(fifo(role) + ".pid").read())
    rows = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True).stdout.splitlines()
    kids, cmdof = {}, {}
    for r in rows:
        p = r.split(None, 2)
        if len(p) < 3: continue
        pid, ppid = int(p[0]), int(p[1]); kids.setdefault(ppid, []).append(pid); cmdof[pid] = p[2]
    best, stack = None, [(shell, 0)]
    while stack:
        pid, depth = stack.pop()
        for k in kids.get(pid, []):
            if needle in cmdof[k] and (best is None or depth + 1 > best[1]): best = (k, depth + 1)
            stack.append((k, depth + 1))
    return best[0] if best else None

def ctrl_c(role, needle, show=True):
    """What Ctrl-C would do, without a keyboard: print ^C on the pane's tty and
    send SIGINT to the python process (exact PID)."""
    pid = leaf(role, needle)
    if pid is None: mark("ctrl_c %s: NO PROCESS matching %s" % (role, needle)); return None
    if show:
        with open(open(fifo(role) + ".tty").read().strip(), "w") as t: t.write("^C\n")
    os.kill(pid, signal.SIGINT); mark("ctrl_c %s: SIGINT to %d" % (role, pid)); return pid

def gone(pid, timeout=10):
    t = time.time()
    while time.time() - t < timeout:
        try: os.kill(pid, 0)
        except ProcessLookupError: return True
        time.sleep(0.1)
    return False
