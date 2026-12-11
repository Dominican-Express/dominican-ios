# Prueba de carga: notas de trabajo (2026-12-11, sin terminar)

Run en x-server, `docker compose -p dxstress` con `stress/docker-compose.stress.yml`:
50.000 clientes (init 712,9 s), productor 300 msg/s 1.333 s = 399.901 pagos, 3 consumidores
sin barrido. Parado a las 12:37 UTC con 220.450 mensajes aún en Kafka; volúmenes conservados.

Hallazgos (pruebas en `results/`):
1. 11:53:36 UTC, ~100k pagos aplicados: SurrealDB 3.2.4 deja de responder justo tras
   "WAL rotated and fsynced: 5 -> 6" (surrealdb.log). Vivo, 37 hilos en S, sin espera de disco,
   cgroup sin tocar el límite (surrealdb_hang_state.txt). Coincide con surrealkv#437
   (inversión de cerrojos scan/flush); 3.2.4 lleva surrealkv 0.21.2, con flush_immutable_to_sst
   tomando level_manifest y después immutable_memtables (lsm.rs:329-330) y collect_iter_state
   al revés. Corregido en surrealkv 1.0.0 (SurrealDB 4.0.x lleva 1.2.0; 3.2.6 y 3.3.5 no).
2. Tras `docker restart` (cierre sucio, el proceso no podía cerrar): sano en 36 s; replay
   de WAL 28.544 lotes. reconcile = 2: account:c13685 y c25860 descuadradas en 40,27 €.
   El mensaje 1796989542-0071284 (payments/0@23908) tiene offset confirmado (34.205) pero
   no hay txn, entries, transfer ni stream_msg; solo sobrevivieron los dos saldos.
   Recuento exacto: falta 1 mensaje confirmado de 102.289. Parecido a surrealkv#428, que
   describe pérdida entera, no parcial: no lo damos por explicado.
3. Sin segundo cuelgue en los 6 min siguientes (~77.600 mensajes, ~212 msg/s).
4. Nuestro: el hilo del barrido moría con TimeoutError (>60 s). Arreglado en
   stream_consumer.py; sweeper_timeout_check.py sale 1 con el código viejo y 0 con el nuevo.

Pendiente: vaciar la cola (¿repite el cuelgue?), bench_db.py sweep / history / queries,
analyze.py, STRESS.md, sección en STREAMING.md y REFLECTION.md, diapositiva, decidir si se
reporta a SurrealDB (repo ajeno: necesita visto bueno de Xabier).
