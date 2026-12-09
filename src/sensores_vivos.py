"""Mantém os 5 sensores online (heartbeat retido) para a apresentação e o painel."""
import os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from comum import ZONAS
from sensor_sim import Sensor
from visual import console

sensores = {z: Sensor(z) for z in ZONAS}
for s in sensores.values():
    s.conectar()
console.print("[green]●[/] g1, z1 a z4 online (heartbeat a cada 5 s)")
try:
    while True:
        time.sleep(5)
        for s in sensores.values():
            s.status("online")
except KeyboardInterrupt:
    for s in sensores.values():
        s.fechar()
