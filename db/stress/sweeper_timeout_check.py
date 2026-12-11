#!/usr/bin/env python3
"""Comprueba que el hilo del barrido de anillos sobrevive a un barrido que pasa
del tiempo de espera del cliente (60 s): TimeoutError no es RuntimeError, y
antes mataba el hilo en silencio (db/stress/STRESS.md).

    python3 -I db/stress/sweeper_timeout_check.py [ruta a stream_consumer.py]

Sin Kafka ni SurrealDB: los sustituye por dobles. El primer barrido lanza
TimeoutError; los siguientes contestan. Sale con código 1 si el hilo muere.
"""
import os
import importlib.util, sys, threading, time, types
sys.modules['confluent_kafka'] = types.SimpleNamespace(Consumer=None, KafkaError=None, KafkaException=Exception, Producer=None)
calls = {'n': 0}
class FakeSurreal:
    def last(self, q):
        calls['n'] += 1
        if calls['n'] == 1:
            raise TimeoutError('timed out')
        return 0
common = types.ModuleType('stream_common')
for k in ('DLQ','KAFKA','PAYMENTS','acc','at_literal','money','parse'): setattr(common, k, None)
common.Surreal = FakeSurreal
sys.modules['stream_common'] = common
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "demo", "stream_consumer.py")
spec = importlib.util.spec_from_file_location('c', path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
logs = []
t = threading.Thread(target=m.sweeper, args=(0.05, logs.append), daemon=True); t.start()
time.sleep(0.5)
print(path.split('/')[-1], 'alive' if t.is_alive() else 'DEAD', 'sweeps', calls['n'], logs[:2])
sys.exit(0 if t.is_alive() else 1)
