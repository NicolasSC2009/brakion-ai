"""Estado do computador: CPU, memória, disco, bateria e os programas que mais pesam."""

from __future__ import annotations

import contextlib
import time
from collections import defaultdict
from dataclasses import dataclass

_GIGA = 1 << 30  # o Windows mostra em GiB (16 GB de RAM, não 17)


@dataclass(frozen=True)
class Estado:
    cpu: float
    ram_usada_gb: float
    ram_total_gb: float
    disco_livre_gb: float
    disco_total_gb: float
    bateria: int | None
    na_tomada: bool | None
    ligado_ha_s: float

    @property
    def ram_pct(self) -> float:
        return 100 * self.ram_usada_gb / self.ram_total_gb if self.ram_total_gb else 0


def ler_estado(disco: str = "C:\\") -> Estado:
    import psutil

    memoria = psutil.virtual_memory()
    uso_disco = psutil.disk_usage(disco)
    bateria = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    return Estado(
        cpu=psutil.cpu_percent(interval=0.5),
        ram_usada_gb=(memoria.total - memoria.available) / _GIGA,
        ram_total_gb=memoria.total / _GIGA,
        disco_livre_gb=uso_disco.free / _GIGA,
        disco_total_gb=uso_disco.total / _GIGA,
        bateria=round(bateria.percent) if bateria else None,
        na_tomada=bateria.power_plugged if bateria else None,
        ligado_ha_s=time.time() - psutil.boot_time(),
    )


def _numero(valor: float) -> str:
    return f"{valor:.1f}".replace(".", ",") if valor < 10 else f"{valor:.0f}"


def _duracao(segundos: float) -> str:
    horas = int(segundos // 3600)
    if horas >= 48:
        return f"{horas // 24} dias"
    if horas >= 1:
        return f"{horas} hora{'s' if horas != 1 else ''}"
    return f"{int(segundos // 60)} minutos"


def frase_estado(estado: Estado) -> str:
    partes = [
        f"processador em {estado.cpu:.0f} por cento",
        f"memória com {_numero(estado.ram_usada_gb)} de {_numero(estado.ram_total_gb)} gigas "
        f"em uso ({estado.ram_pct:.0f} por cento)",
        f"disco C com {_numero(estado.disco_livre_gb)} gigas livres",
    ]
    if estado.bateria is not None:
        tomada = ", na tomada" if estado.na_tomada else ""
        partes.append(f"bateria em {estado.bateria} por cento{tomada}")
    frase = "; ".join(partes)
    return f"{frase[0].upper()}{frase[1:]}. Ligado há {_duracao(estado.ligado_ha_s)}."


def alertas(estado: Estado) -> list[str]:
    avisos = []
    if estado.ram_pct >= 85:
        avisos.append("a memória está quase cheia")
    if estado.cpu >= 85:
        avisos.append("o processador está no limite")
    if estado.disco_total_gb and estado.disco_livre_gb / estado.disco_total_gb < 0.1:
        avisos.append("o disco C está com menos de 10 por cento livre")
    return avisos


@dataclass(frozen=True)
class Consumo:
    nome: str
    memoria_mb: float
    cpu: float
    processos: int


# Processos do sistema que não adianta citar como "pesados".
_SISTEMA = {
    "system idle process", "system", "registry", "memory compression", "memcompression",
    "idle", "svchost.exe", "dwm.exe", "csrss.exe", "lsass.exe", "services.exe", "wininit.exe",
    "smss.exe", "fontdrvhost.exe", "msmpeng.exe", "searchindexer.exe", "audiodg.exe",
}  # fmt: skip


def mais_pesados(quantos: int = 5, amostra_s: float = 0.5) -> list[Consumo]:
    """Agrupa por programa (o Chrome tem dezenas de processos) e ordena por memória."""
    import psutil

    processos = list(psutil.process_iter(["name", "memory_info"]))
    for p in processos:  # primeira leitura de CPU: zera o contador
        with contextlib.suppress(psutil.Error):
            p.cpu_percent(None)
    time.sleep(amostra_s)
    memoria: dict[str, float] = defaultdict(float)
    cpu: dict[str, float] = defaultdict(float)
    contagem: dict[str, int] = defaultdict(int)
    nucleos = psutil.cpu_count() or 1
    for p in processos:
        nome = (p.info.get("name") or "").lower()
        if not nome or nome in _SISTEMA:
            continue
        try:
            uso_cpu = p.cpu_percent(None) / nucleos
        except psutil.Error:
            continue
        info = p.info.get("memory_info")
        memoria[nome] += (info.rss if info else 0) / 1e6
        cpu[nome] += uso_cpu
        contagem[nome] += 1
    lista = [Consumo(n, memoria[n], cpu[n], contagem[n]) for n in memoria]
    lista.sort(key=lambda c: c.memoria_mb, reverse=True)
    return lista[:quantos]


def frase_consumo(consumos: list[Consumo]) -> str:
    partes = []
    for c in consumos:
        nome = c.nome.removesuffix(".exe")
        if nome in ("pythonw", "python"):
            nome = "o próprio Jarvis (Python)"
        memoria = (
            f"{c.memoria_mb / 1000:.1f} giga".replace(".", ",")
            if c.memoria_mb >= 1000
            else f"{c.memoria_mb:.0f} mega"
        )
        cpu = f", {c.cpu:.0f} por cento do processador" if c.cpu >= 5 else ""
        partes.append(f"{nome} com {memoria}{cpu}")
    return "; ".join(partes)
