-- Dominican Express: pagos que llegan por Kafka (db/STREAMING.md)
--
-- Los pagos de fuera del banco (red de tarjetas, otros bancos, pasarela de
-- Bizum) llegan al topic `payments`. Un consumidor (demo/stream_consumer.py)
-- los aplica uno a uno llamando a fn::stream_apply.
--
-- Kafka entrega cada mensaje AL MENOS una vez: si el consumidor se cae después
-- de pagar y antes de confirmar el offset, al volver recibe otra vez el mismo
-- mensaje. Para que eso no cobre dos veces, cada mensaje trae su propio id y
-- queda apuntado en `stream_msg` EN LA MISMA TRANSACCIÓN que el pago: o se
-- guardan los dos o ninguno. Una segunda copia encuentra el apunte y no paga.
-- Si dos copias llegan a la vez, escriben el mismo registro y chocan: una se
-- deshace y su reintento ve la primera. Es el mismo mecanismo que la
-- idempotencia de payment_order (07_api) y que el saldo materializado (03).

DEFINE TABLE OVERWRITE stream_msg SCHEMAFULL TYPE NORMAL PERMISSIONS NONE;
DEFINE FIELD OVERWRITE status ON stream_msg TYPE string ASSERT $value IN ['done','rejected'];
DEFINE FIELD OVERWRITE reason ON stream_msg TYPE option<string>;
DEFINE FIELD OVERWRITE from   ON stream_msg TYPE record<account>;
DEFINE FIELD OVERWRITE to     ON stream_msg TYPE record<account>;
DEFINE FIELD OVERWRITE amount ON stream_msg TYPE decimal;
DEFINE FIELD OVERWRITE txn    ON stream_msg TYPE option<record<txn>>;
-- De dónde salió la copia que se aplicó: topic/partición@offset. Sirve para
-- auditar y para ver en la prueba qué copia ganó.
DEFINE FIELD OVERWRITE source ON stream_msg TYPE string;
-- Huella del contenido. Una copia repetida trae la misma; un mensaje DISTINTO
-- con un id ya usado trae otra, y no debe darse por repetido en silencio.
DEFINE FIELD OVERWRITE digest ON stream_msg TYPE string;
DEFINE FIELD OVERWRITE at     ON stream_msg TYPE datetime VALUE time::now() READONLY;
-- Hora del EVENTO (la que trae el mensaje); `at` es cuándo se aplicó. La
-- diferencia es el retraso de punta a punta del flujo (stream_bench.py).
DEFINE FIELD OVERWRITE event_at ON stream_msg TYPE option<datetime>;

-- Aplica un mensaje. Devuelve { status, reason, duplicate }.
-- Los rechazos se GUARDAN y no se lanzan: un THROW desharía también el apunte
-- en stream_msg, y la copia repetida volvería a intentarlo. Por eso las
-- comprobaciones se hacen antes de llamar a fn::transfer, como en
-- fn::place_order. Un rechazo es definitivo para ese id, como un pago hecho:
-- releer el topic no lo reintenta. Un pago que deba repetirse es un mensaje
-- nuevo, con id nuevo.
--
-- `$at` es la hora del EVENTO, la que pone quien emite el pago, y es la que
-- queda en el libro. Sin ella, el apunte llevaba la hora en que el consumidor
-- lo aplicaba, y Kafka solo ordena dentro de una partición: los tres saltos de
-- un anillo salen de cuentas distintas, van a particiones distintas y pueden
-- aplicarse en otro orden. Medido: el último salto quedó 17 ms antes que el
-- primero, el detector vio el importe SUBIR y lo dejó en «posible anillo».
-- Se acota a 7 días hacia atrás, lo que Kafka guarda un topic por defecto
-- (así releerlo sigue funcionando), y a un minuto hacia delante (relojes que no
-- cuadran del todo): nadie de fuera puede apuntar pagos en otra fecha.
DEFINE FUNCTION OVERWRITE fn::stream_apply($key: string, $from: record<account>,
        $to: record<account>, $amount: decimal, $kind: string, $source: string,
        $at: option<datetime>) {
    LET $id = type::record('stream_msg', $key);
    LET $digest = crypto::sha256(<string>[$from, $to, $amount, $kind, $at]);
    LET $prev = (SELECT * FROM ONLY $id);
    IF $prev != NONE {
        IF $prev.digest != $digest {
            RETURN { status: 'rejected', reason: 'id_reused', duplicate: true };
        };
        RETURN { status: $prev.status, reason: $prev.reason, duplicate: true };
    };

    LET $f = (SELECT * FROM ONLY $from);
    LET $t = (SELECT * FROM ONLY $to);
    LET $reason = IF $f = NONE OR $t = NONE {
            'account_not_found'
        } ELSE IF $from = $to {
            'same_account'
        } ELSE IF $amount <= 0dec {
            'invalid_amount'
        } ELSE IF $kind NOT IN ['transfer', 'bizum', 'payroll'] {
            -- Lo que puede llegar de fuera. `card` y `fee` los crea el banco;
            -- sin esto, el ASSERT de txn.kind lanzaría y el consumidor se
            -- quedaría reintentando el mismo mensaje.
            'invalid_kind'
        } ELSE IF $at != NONE AND ($at > time::now() + 1m OR $at < time::now() - 7d) {
            'invalid_time'
        } ELSE IF $f.currency != $t.currency {
            'currency_mismatch'
        } ELSE IF $f.frozen_at != NONE {
            'account_frozen'
        } ELSE IF fn::balance($from) < $amount {
            'insufficient_funds'
        } ELSE {
            NONE
        };

    IF $reason != NONE {
        CREATE $id SET status = 'rejected', reason = $reason, from = $from, to = $to,
            amount = $amount, source = $source, digest = $digest, event_at = $at;
        RETURN { status: 'rejected', reason: $reason, duplicate: false };
    };

    LET $tx = fn::transfer($from, $to, $amount, $kind, NONE, $at);
    CREATE $id SET status = 'done', from = $from, to = $to, amount = $amount,
        txn = $tx, source = $source, digest = $digest, event_at = $at;
    RETURN { status: 'done', reason: NONE, duplicate: false };
} PERMISSIONS NONE;
