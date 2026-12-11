-- Dominican Express — detectores EN LÍNEA
--
-- Estos corren DENTRO de la transacción que los dispara (DEFINE EVENT es
-- síncrono salvo que se marque ASYNC). Por eso solo viven aquí detectores de
-- coste acotado, apoyados en índice. Los detectores de grafo, que son caros,
-- van por barrido: ver 05_detectors.surql.
--
-- Consecuencia a asumir: si el cuerpo del evento lanza, la transacción entera
-- se deshace. Un detector con un bug tumbaría los pagos. De ahí que sean
-- deliberadamente simples.

-- VELOCIDAD: ráfaga de cargos en una misma cuenta.
-- La cláusula de deduplicación es necesaria: sin ella el evento emite una
-- alerta por CADA apunte una vez pasado el umbral (medido: 2 alertas con
-- 6 cargos). Eso es spam, no detección.
--
-- El filtro `account.kind = 'customer'` tampoco es cosmético: sin él, la
-- contrapartida externa dispara velocidad en cuanto se pagan cinco nóminas
-- seguidas. Falso positivo encontrado ejecutando la demo, no leyendo el código.
DEFINE EVENT OVERWRITE velocity ON entry
WHEN $event = "CREATE" AND $after.amount < 0dec
     AND $after.account.kind = 'customer' THEN {
    -- Variable simple y no `$after.account` dentro del WHERE: comparar con el
    -- CAMPO de una variable hace que SurrealDB 3.2 ignore el índice y recorra
    -- la tabla entera (EXPLAIN: TableScan). Ver db/README.es.md, «Volumen».
    LET $acc = $after.account;
    -- La ventana es la de la HORA DEL APUNTE, no la de ahora: un pago que
    -- llega por Kafka se apunta a la hora del evento (decisión 24). Con
    -- `time::now()`, en cuanto la cola iba más de 5 minutos atrasada ningún
    -- cargo caía en la ventana y la ráfaga pasaba sin alerta: en la prueba de
    -- carga se perdieron 32 de 44 (db/stress/STRESS.md). En la app, `at` es
    -- ahora mismo y no cambia nada.
    LET $to = $after.at;
    LET $from = $to - 5m;
    LET $n = count(SELECT id FROM entry
                   WHERE account = $acc AND amount < 0dec
                     AND at > $from AND at <= $to);
    LET $ya = count(SELECT id FROM fraud_alert
                    WHERE kind = 'velocity' AND account = $acc
                      AND at > time::now() - 5m);
    IF $n >= 5 AND $ya = 0 {
        CREATE fraud_alert SET kind = 'velocity', score = 0.6,
            account = $after.account, detail = { count: $n, window: '5m' };
    };
};

-- VIAJE IMPOSIBLE: dos pagos de la misma tarjeta a velocidad no física.
-- geo::distance devuelve METROS (haversine). 250 m/s ~ 900 km/h, techo de
-- un avión comercial.
--  - Milisegundos, no `duration::secs`: redondea hacia abajo, y dos cobros a
--    0,4 s daban 0 s y se saltaban, justo el caso más claro de tarjeta clonada.
--  - `at <= $at` y no `<`: dos cobros con la misma hora también cuentan (el
--    tiempo es 0, la velocidad infinita).
--  - Al menos 1 km: dos terminales de la misma calle a 1 s darían más de
--    250 m/s y no son ningún viaje.
DEFINE EVENT OVERWRITE impossible_travel ON card_payment
WHEN $event = "CREATE" THEN {
    LET $card = $after.card;
    LET $at = $after.at;
    LET $prev = (SELECT * FROM card_payment
                 WHERE card = $card AND at <= $at AND id != $after.id
                 ORDER BY at DESC LIMIT 1)[0];
    IF $prev != NONE {
        LET $m = geo::distance($prev.loc, $after.loc);
        LET $s = duration::millis($after.at - $prev.at) / 1000f;
        IF $m > 1000 AND ($s <= 0 OR ($m / $s) > 250) {
            -- `account` además de `card`: el permiso de lectura de fraud_alert
            -- va por cuenta. Sin él, el titular no vería la alerta sobre su
            -- propia tarjeta.
            CREATE fraud_alert SET kind = 'impossible_travel', score = 0.9,
                card = $after.card, account = $after.card.account,
                detail = { km: $m / 1000, secs: $s, kmh: IF $s > 0 { ($m / $s) * 3.6 } ELSE { NONE } };
        };
    };
};

-- SALDO BAJO tras un cargo. Coste constante, sin consultas extra.
DEFINE EVENT OVERWRITE low_balance ON account
WHEN $event = "UPDATE" AND $after.balance < 50dec AND $before.balance >= 50dec
     AND $after.kind = 'customer' THEN {
    CREATE fraud_alert SET kind = 'low_balance', score = 0.2,
        account = $after.id, detail = { balance: $after.balance };
};
