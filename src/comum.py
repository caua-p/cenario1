import os
import threading
import time
import uuid
import paho.mqtt.client as mqtt

HOST = os.getenv("MQTT_HOST", "mosquitto")
PORT = int(os.getenv("MQTT_PORT", "8883"))
CA = os.getenv("MQTT_CA", "/app/certs/ca.crt")

ZONAS = ["g1", "z1", "z2", "z3", "z4"]
T_SENSOR = "casa/sensor/{}"
T_STATUS = "casa/sensor/{}/status"
T_ESTADO = "casa/atuador/estado"
T_MODO = "casa/alarme/modo"
T_CMD = "casa/alarme/comando"


def cid(prefixo):
    """client_id único (evita derrubar outro cliente com o mesmo id em outro container)."""
    return f"{prefixo}-{uuid.uuid4().hex[:6]}"


def conectar(usuario, client_id=None, senha=None, will_topic=None, will_payload=None, tls=True):
    senha = senha or f"lab-{usuario}-2026"
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id or cid(usuario),
                    protocol=mqtt.MQTTv5)
    c.username_pw_set(usuario, senha)
    if tls:
        c.tls_set(ca_certs=CA)
    if will_topic:
        c.will_set(will_topic, will_payload, qos=1, retain=True)
    return c


def conectar_e_esperar(c, timeout=10, subs=None, tentativas=15):
    """Conecta (com retentativas se o broker ainda está subindo) e devolve o ReasonCode
    do CONNACK, ou None se não conectou. 'subs' = [(topico, qos)] reassinados a cada reconexão."""
    ok = threading.Event()
    res = {}

    def on_connect(client, ud, flags, rc, props=None):
        res["rc"] = rc
        if not rc.is_failure:
            for t, q in subs or []:
                client.subscribe(t, q)
        ok.set()

    c.on_connect = on_connect
    for _ in range(tentativas):
        try:
            c.connect(HOST, PORT, keepalive=30)
            break
        except OSError:
            time.sleep(1)
    else:
        return None
    c.loop_start()
    ok.wait(timeout)
    return res.get("rc")


def publicar(c, topico, payload="{}", qos=1, retain=False, timeout=5):
    """Publica e devolve o ReasonCode do PUBACK (falha = ACL negou)."""
    ev, res = threading.Event(), {}

    def cb(client, ud, mid, rc, props=None):
        res["rc"] = rc
        ev.set()

    c.on_publish = cb
    c.publish(topico, payload, qos=qos, retain=retain)
    ev.wait(timeout)
    return res.get("rc")


def assinar(c, topico, qos=1, timeout=5):
    """Assina e devolve o ReasonCode do SUBACK (falha = ACL negou a leitura)."""
    ev, res = threading.Event(), {}

    def cb(client, ud, mid, rcs, props=None):
        res["rc"] = rcs[0] if rcs else None
        ev.set()

    c.on_subscribe = cb
    c.subscribe(topico, qos)
    ev.wait(timeout)
    return res.get("rc")
