"""Estado do PC, configurações do Windows e copiar/colar texto.

As páginas de configuração vêm de uma lista fixa (o LLM escolhe o nome, nunca
o endereço). Colar texto é recusado quando a janela da frente é um terminal,
porque lá o texto colado poderia virar um comando.
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from pydantic import Field

from jarvis import winapi
from jarvis.pc import status
from jarvis.pc.janelas import TERMINAIS, janelas_abertas
from jarvis.skills.base import SkillResult, skill


@skill("estado_do_pc")
def estado_do_pc() -> SkillResult:
    """Uso do processador, memória, disco e bateria; avisa se algo está no limite."""
    estado = status.ler_estado()
    mensagem = status.frase_estado(estado)
    if avisos := status.alertas(estado):
        mensagem += " Atenção: " + " e ".join(avisos) + "."
    return SkillResult(True, mensagem)


@skill("programas_pesados")
def programas_pesados() -> SkillResult:
    """Os programas que mais usam memória e processador agora (por que o PC está lento)."""
    consumos = status.mais_pesados()
    if not consumos:
        return SkillResult(False, "Não consegui ler os programas abertos.")
    return SkillResult(True, f"Os que mais pesam: {status.frase_consumo(consumos)}")


PAGINAS = {
    "wifi": "ms-settings:network-wifi",
    "rede": "ms-settings:network-status",
    "bluetooth": "ms-settings:bluetooth",
    "som": "ms-settings:sound",
    "tela": "ms-settings:display",
    "energia": "ms-settings:powersleep",
    "bateria": "ms-settings:batterysaver",
    "atualizacoes": "ms-settings:windowsupdate",
    "aplicativos": "ms-settings:appsfeatures",
    "aplicativos_padrao": "ms-settings:defaultapps",
    "inicializacao": "ms-settings:startupapps",
    "armazenamento": "ms-settings:storagesense",
    "notificacoes": "ms-settings:notifications",
    "nao_perturbe": "ms-settings:quiethours",
    "personalizacao": "ms-settings:personalization",
    "papel_de_parede": "ms-settings:personalization-background",
    "cores_tema_escuro": "ms-settings:colors",
    "mouse": "ms-settings:mousetouchpad",
    "teclado": "ms-settings:typing",
    "idioma": "ms-settings:regionlanguage",
    "data_hora": "ms-settings:dateandtime",
    "impressoras": "ms-settings:printers",
    "microfone": "ms-settings:privacy-microphone",
    "camera": "ms-settings:privacy-webcam",
    "contas": "ms-settings:yourinfo",
    "jogos": "ms-settings:gaming-gamebar",
    "sobre": "ms-settings:about",
}
_NOMES_FALADOS = {
    "atualizacoes": "Windows Update",
    "aplicativos_padrao": "aplicativos padrão",
    "inicializacao": "programas que iniciam com o Windows",
    "nao_perturbe": "não perturbe do Windows",
    "papel_de_parede": "papel de parede",
    "cores_tema_escuro": "cores e tema escuro",
    "data_hora": "data e hora",
    "sobre": "informações do sistema",
}


@skill("abrir_configuracao")
def abrir_configuracao(
    pagina: Annotated[Literal[tuple(PAGINAS)], Field(description="Página das Configurações.")],  # type: ignore[valid-type]
) -> SkillResult:
    """Abre uma página das Configurações do Windows (wifi, bluetooth, som, Windows Update...)."""
    winapi.abrir_uri(PAGINAS[pagina])
    return SkillResult(True, f"Configurações de {_NOMES_FALADOS.get(pagina, pagina)} abertas")


def _janela_da_frente_eh_terminal() -> bool:
    em_foco = winapi.janela_em_foco()
    return any(j.hwnd == em_foco and j.processo in TERMINAIS for j in janelas_abertas())


@skill("copiar_texto")
async def copiar_texto(
    texto: Annotated[str, Field(description="O texto pronto.", min_length=1, max_length=20000)],
    colar: Annotated[
        bool, Field(description="Colar (Ctrl+V) na janela da frente, se o usuário pediu.")
    ] = False,
) -> SkillResult:
    """Põe um texto na área de transferência e, se pedido, cola na janela da frente.

    Use depois de resumir, traduzir ou corrigir o texto que o usuário copiou.
    """
    try:
        await asyncio.to_thread(winapi.escrever_area_transferencia, texto)
    except OSError:
        return SkillResult(False, "A área de transferência está ocupada; tente de novo.")
    if not colar:
        return SkillResult(True, "Texto copiado; é só colar com Ctrl V")
    if await asyncio.to_thread(_janela_da_frente_eh_terminal):
        return SkillResult(
            True, "Copiei, mas não colo em terminal: lá o texto poderia virar comando. Cole você"
        )
    await asyncio.sleep(0.2)
    await asyncio.to_thread(winapi.colar)
    return SkillResult(True, "Texto colado")
