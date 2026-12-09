import argparse, json, os, random, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from comum import ZONAS, T_SENSOR, T_STATUS, cid, conectar, conectar_e_esperar
from visual import console

TIPO_PADRAO = {"g1": "portao"}


class Sensor:
    """Um dispositivo ESP32 simulado: conecta com LWT, publica eventos com seq/ts/tipo/bateria."""

    def __init__(self, zona, tipo=None):
        self.zona = zona.lower()
        self.tipo = tipo or TIPO_PADRAO.get(self.zona, "pir")
        self.seq = 0
        self.c = conectar(self.zona, cid(f"sensor-{self.zona}"),
                          will_topic=T_STATUS.format(self.zona),
                          will_payload=json.dumps({"zona": self.zona, "status": "offline"}))

    def conectar(self):
        rc = conectar_e_esperar(self.c)
        if rc is None or rc.is_failure:
            raise ConnectionError(f"{self.zona}: falha de conexão/autenticação ({rc})")
        self.status("online")

    def status(self, st):
        # retain=True: quem entrar depois já vê o último status; no LWT também é retain
        self.c.publish(T_STATUS.format(self.zona), json.dumps({"zona": self.zona, "status": st}),
                       qos=1, retain=True).wait_for_publish(5)

    def enviar(self, tipo=None):
        self.seq += 1
        ev = {"seq": self.seq, "ts": time.time(), "zona": self.zona, "tipo": tipo or self.tipo,
              "bateria": round(random.uniform(3.6, 4.2), 2)}
        self.c.publish(T_SENSOR.format(self.zona), json.dumps(ev), qos=1).wait_for_publish(5)
        return ev

    def fechar(self):
        self.status("desligado")  # saída limpa: não é sabotagem (sabotagem = LWT "offline")
        self.c.disconnect()
        self.c.loop_stop()


def main():
    p = argparse.ArgumentParser(description="Simula sensores (g1, z1 a z4)")
    p.add_argument("--zona", choices=ZONAS, help="zona do sensor (obrigatório no cenário normal)")
    p.add_argument("--tipo", choices=["pir", "porta", "janela", "portao"])
    p.add_argument("--cenario", choices=["normal", "nivel2"], default="normal",
                   help="nivel2: z1 e z2 detectam quase juntas (2 votos de zonas diferentes)")
    p.add_argument("--eventos", type=int, default=5)
    p.add_argument("--intervalo", type=float, default=1.0)
    p.add_argument("--sabotar", action="store_true", help="morre sem DISCONNECT (dispara o LWT)")
    a = p.parse_args()

    if a.cenario == "nivel2":
        zs = [Sensor("z1", "pir"), Sensor("z2", "pir")]
        for s in zs:
            s.conectar()
        console.rule("[bold]cenário nível 2: z1 e z2 detectam movimento")
        for s in zs:
            ev = s.enviar("pir")
            console.print(f"[yellow]●[/] {s.zona.upper()} detectou (seq {ev['seq']})")
            time.sleep(0.3)
        time.sleep(0.5)
        for s in zs:
            s.fechar()
        return

    if not a.zona:
        p.error("informe --zona")
    s = Sensor(a.zona, a.tipo)
    try:
        s.conectar()
    except ConnectionError as e:
        sys.exit(str(e))
    console.print(f"[green]●[/] {s.zona.upper()} online ({s.tipo})")
    for _ in range(a.eventos):
        ev = s.enviar()
        console.print(f"[yellow]▶[/] {s.zona.upper()} {ev['tipo']} seq={ev['seq']} bateria={ev['bateria']}V")
        if a.sabotar:
            console.print("[bold red]✖ sabotagem: sensor cai sem DISCONNECT[/]")
            os._exit(1)
        time.sleep(a.intervalo)
    s.fechar()
    console.print(f"[dim]○ {s.zona.upper()} desconectou normalmente[/]")


if __name__ == "__main__":
    main()
