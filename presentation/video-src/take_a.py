# Take A (pipeline, raw ~180 s). Before: consumer, bridge and dashboard already
# running in their panes, producer pane with an empty prompt, recording started.
# Video time V = raw time - 3 s (the head is trimmed in post).
import dx
dx.start("take-a.log")
dx.until(4);    dx.cmd("producer", "./db/demo/demo.sh stream-live")        # V 0:01, producer up at V ~0:05
dx.until(113);  pid = dx.ctrl_c("consumer", "stream_consumer.py")          # V 1:50
dx.mark("consumer gone: %s" % (dx.gone(pid) if pid else "n/a"))
dx.until(123);  dx.cmd("consumer", "./db/demo/demo.sh stream-consume")     # V 2:00, lines again at V ~2:05
dx.until(178);  dx.mark("end")                                             # V 2:55 (cut at 2:50 + 0.7 xfade)
