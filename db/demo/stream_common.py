"""Piezas comunes de la entrada por Kafka (stream_*.py, alert_*.py).

Kafka: un broker local (db/stream/server.properties, `demo.sh kafka-up`). SurrealDB: por HTTP,
como el resto de scripts. El consumidor es un servicio del banco, no un
cliente de la app: entra como root, igual que aml_load.py.
"""
import base64
import http.client
import json
import os
import re
import time
from urllib.parse import urlparse

KAFKA = os.environ.get("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
PAYMENTS = os.environ.get("KAFKA_PAYMENTS", "payments")
ALERTS = os.environ.get("KAFKA_ALERTS", "fraud-alerts")
# Cola de mensajes muertos: lo que no se puede ni leer va aquí, para que un
# solo mensaje roto no pare la partición entera.
DLQ = os.environ.get("KAFKA_DLQ", "payments-dlq")

URL = os.environ.get("SURREAL_URL", "http://127.0.0.1:8099")
NS = os.environ.get("SURREAL_NS", "dx")
DB = os.environ.get("SURREAL_DB", "stream")
_AUTH = "Basic " + base64.b64encode(
    f"{os.environ.get('SURREAL_USER', 'root')}:{os.environ.get('SURREAL_PASS', 'root')}".encode()).decode()


class Surreal:
    """Una conexión HTTP que se reutiliza: abrir una por mensaje costaba más
    que el propio pago.

    Con token y no con usuario y contraseña en cada petición: con Basic, el
    servidor comprueba la contraseña de root con argon2 (lento a propósito)
    en CADA petición. Medido en local: 10,7 ms por petición con Basic, 0,12 ms
    con token. El consumidor tardaba 15 ms por pago, y 10 eran eso."""

    def __init__(self, db=DB):
        u = urlparse(URL)
        self.host, self.port, self.db = u.hostname, u.port, db
        self.conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        self.auth = self._signin()

    def _signin(self):
        body = json.dumps({"user": os.environ.get("SURREAL_USER", "root"),
                           "pass": os.environ.get("SURREAL_PASS", "root")})
        try:
            self.conn.request("POST", "/signin", body=body.encode(),
                              headers={"Accept": "application/json", "Content-Type": "application/json"})
            tok = json.loads(self.conn.getresponse().read()).get("token")
            tok = tok.get("access") if isinstance(tok, dict) else tok
            if tok:
                return f"Bearer {tok}"
        except (http.client.HTTPException, ConnectionError, ValueError):
            self.conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        return _AUTH          # si no hay token, como antes

    def sql(self, text, _renewed=False):
        headers = {"Accept": "application/json", "Authorization": self.auth,
                   "surreal-ns": NS, "surreal-db": self.db}
        # Un reintento si la conexión se cortó (el servidor cierra las que
        # llevan rato quietas). Repetir es seguro: fn::stream_apply es
        # idempotente. Si vuelve a fallar, el consumidor se para SIN confirmar
        # el offset, y al arrancar otra vez Kafka le devuelve el mismo mensaje.
        for attempt in (1, 2):
            try:
                self.conn.request("POST", "/sql", body=text.encode(), headers=headers)
                resp = self.conn.getresponse()
                raw, status = resp.read(), resp.status
                break
            except (http.client.HTTPException, ConnectionError):
                self.conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
                if attempt == 2:
                    raise
        # El token caduca (root: 1 h por defecto) y el servidor contesta 401 en
        # texto plano: se pide otro y se repite la petición una vez.
        if status == 401 and not _renewed and self.auth.startswith("Bearer"):
            self.auth = self._signin()
            return self.sql(text, _renewed=True)
        try:
            out = json.loads(raw)
        except ValueError:
            raise RuntimeError(f"respuesta que no es JSON: {raw[:120]!r}")
        if isinstance(out, dict):
            raise RuntimeError(f"error del servidor: {out}")
        return out

    def last(self, text, retries=8):
        """Resultado de la última sentencia. Reintenta solo los conflictos de
        escritura (dos transacciones tocaron el mismo registro y una se deshizo
        entera): repetir es seguro porque fn::stream_apply es idempotente.
        Cualquier otro error se lanza."""
        for attempt in range(retries + 1):
            st = self.sql(text)[-1]
            if st["status"] == "OK":
                return st["result"]
            msg = str(st["result"])
            if "conflict" in msg.lower() and attempt < retries:
                time.sleep(0.01 * (2 ** attempt))
                continue
            raise RuntimeError(msg)


def acc(name):
    """Referencia a una cuenta a partir de su clave (`ana` → account:⟨ana⟩).
    La clave viene de un mensaje externo: se escapa como texto, nunca se pega
    en la consulta tal cual."""
    return f"type::record('account', {json.dumps(name)})"


_KEY = re.compile(r"[A-Za-z0-9_-]{1,64}")
_AMOUNT = re.compile(r"[0-9]{1,9}(\.[0-9]{1,2})?")
KINDS = ("transfer", "bizum", "payroll")   # lo que llega de fuera (txn.kind)
# Hora del evento en UTC, siempre con fracción: SurrealDB 3.2.4 ordena mal en
# los índices una hora sin fracción frente a otra con ella (DECISIONS.md, 23).
_AT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{1,9}Z")


def event_time(t=None):
    """Hora del evento para el mensaje: ISO en UTC con microsegundos siempre
    (isoformat() los quita cuando valen 0)."""
    import datetime
    t = datetime.datetime.now(datetime.timezone.utc) if t is None else t
    return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def at_literal(m):
    """La hora del mensaje como valor SurrealQL, o NONE si no trae."""
    return f"<datetime>{json.dumps(m['at'])}" if m.get("at") else "NONE"


def money(s):
    """El importe viaja como TEXTO en el JSON (un número JSON es coma flotante
    y el dinero no lo es). Solo dígitos ASCII: `str.isdigit()` aceptaría
    también «²» o cifras árabes, que SurrealDB no entiende."""
    if not isinstance(s, str) or not _AMOUNT.fullmatch(s):
        raise ValueError(f"importe no válido: {s!r}")
    return f"{s}dec"


def parse(raw):
    """Lee un mensaje de `payments`. Lanza ValueError con el motivo si no es
    un pago bien formado: entonces va a la cola de mensajes muertos."""
    try:
        m = json.loads(raw) if raw is not None else None
    except ValueError:
        raise ValueError("not_json")
    if not isinstance(m, dict):
        raise ValueError("not_an_object")
    for field in ("id", "from", "to"):
        if not isinstance(m.get(field), str) or not _KEY.fullmatch(m[field]):
            raise ValueError(f"bad_{field}")
    try:
        money(m.get("amount"))
    except ValueError:
        raise ValueError("bad_amount")
    m.setdefault("kind", "transfer")   # los mensajes sin tipo son transferencias
    if m["kind"] not in KINDS:
        raise ValueError("bad_kind")
    if m.get("at") is not None and not _valid_at(m["at"]):
        raise ValueError("bad_at")
    return m


def _valid_at(at):
    """Forma ISO Y fecha que existe: «2026-02-30» encaja en la forma, SurrealDB
    no la puede convertir, y el consumidor se pararía en ese mensaje para
    siempre. Aquí va a la cola de mensajes muertos."""
    import datetime
    if not isinstance(at, str) or not _AT.fullmatch(at):
        return False
    try:
        datetime.datetime.strptime(at.split(".")[0], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return False
    return True
