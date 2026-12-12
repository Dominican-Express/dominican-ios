# Cleanup / between takes: SIGINT by exact PID to whatever runs under each pane.
import dx
dx.start("stop.log")
for role, needle in [("producer", "stream_producer.py"), ("consumer", "stream_consumer.py"),
                     ("bridge", "alert_bridge.py"), ("dashboard", "alert_feed.py")]:
    pid = dx.ctrl_c(role, needle, show=False)
    print(role, pid, dx.gone(pid) if pid else "not running")
