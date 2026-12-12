# Take B (queries, raw ~76 s). Run only after the gate: at least one mule_ring alert.
import dx
dx.start("take-b.log")
dx.until(4);   dx.cmd("queries", "./db/demo/demo.sh stream-queries")
dx.until(76);  dx.mark("end")
