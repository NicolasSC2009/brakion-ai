"""Atalhos locais para gerenciar o PC (janelas, pastas, estado, configurações).

Como os outros atalhos, casam a frase INTEIRA (já normalizada: minúsculas, sem
acento e sem pontuação). O que não casar vai para o LLM.
"""

# ruff: noqa: E501  (regex de frases inteiras ficam mais legíveis numa linha)

from __future__ import annotations

import re
from typing import Any

_PASTAS = r"downloads?|documentos?|imagens|fotos|videos|musicas|area de trabalho"

_AREA_DE_TRABALHO = re.compile(
    r"^(?:mostra|mostrar|mostre|vai para|vai pra|ir para) (?:a )?area de trabalho$"
    r"|^minimiza(?:r)? tudo$|^esconde(?:r)? (?:as janelas|tudo)$"
)
_ABRIR_PASTA = re.compile(
    rf"^(?:abre|abrir|abra) (?:a )?(?:minha )?pasta (?:de |do |da |dos |das )?(?P<pasta>{_PASTAS})$"
    rf"|^(?:abre|abrir|abra) (?:os |as |meus |minhas |a )(?P<pasta2>{_PASTAS})$"
)
_LADO_A_LADO = re.compile(
    r"^(?:coloca|colocar|poe|bota|deixa|deixar|abre|organiza) (?:o |a )?(?P<a>.+?) e (?:o |a )?(?P<b>.+?) lado a lado$"
)
_FOCAR = re.compile(
    r"^(?:muda|mude|mudar|troca|troque|trocar|alterna|alterne|volta|volte) "
    r"(?:para|pra|pro) (?:o |a |janela do |janela da )?(?P<nome>.+)$"
)
_ESTA_JANELA = r"(?: (?:isso|essa janela|esta janela|a janela|janela))?"
_AJUSTAR = re.compile(
    rf"^(?P<acao>minimiza|minimizar|minimize|maximiza|maximizar|maximize|restaura|restaurar)"
    rf"(?:{_ESTA_JANELA}|(?: (?:a janela )?(?:do |da |o |a )?(?P<nome>.+)))?$"
)
_ENCAIXAR = re.compile(
    r"^(?:joga|jogar|coloca|colocar|poe|bota|manda|encaixa|encaixar|move|leva)"
    r"(?: (?:o |a |isso|essa janela|a janela|janela do |janela da )?(?P<nome>.+?))?"
    r" (?:na|pra|para a|para|a|no lado) (?P<lado>esquerda|direita)$"
)
_ESTADO_PC = re.compile(
    r"^(?:como (?:e que )?(?:esta|ta) (?:o )?(?:meu )?(?:pc|computador|desempenho)(?: agora)?"
    r"|(?:qual (?:e )?o )?uso (?:de|da|do) (?:memoria|cpu|ram|processador)"
    r"|(?:status|estado) do (?:pc|computador)|quanto de (?:memoria|ram) (?:esta|ta) (?:em uso|usando))$"
)
_PESADOS = re.compile(
    r"^(?:por ?que|pq) (?:o )?(?:meu )?(?:pc|computador) (?:esta|ta) (?:tao )?(?:lento|travando|pesado)$"
    r"|^o que (?:esta|ta) (?:pesando|deixando (?:o )?(?:pc|computador) lento)(?: (?:o|no) (?:pc|computador))?$"
    r"|^(?:quais (?:sao )?)?(?:os )?programas? (?:mais )?pesados?$"
)
_CONFIG = re.compile(
    r"^(?:abre|abrir|abra|mostra) (?:as |a )?configurac(?:ao|oes) (?:de |do |da |dos |das )?(?P<pagina>.+)$"
)
_ORGANIZAR = re.compile(
    r"^(?:organiza|organizar|organize|arruma|arrumar|arrume) (?:a |os |meus )?(?:minha )?"
    r"(?:pasta (?:de |dos )?)?downloads?$"
)
_DESFAZER = re.compile(r"^desfaz(?:er)? a organizacao(?: (?:dos|da pasta de) downloads)?$")

PAGINAS_FALADAS = {
    "wifi": "wifi", "wi fi": "wifi", "internet sem fio": "wifi", "rede": "rede",
    "internet": "rede", "bluetooth": "bluetooth", "som": "som", "audio": "som",
    "tela": "tela", "monitor": "tela", "video": "tela", "energia": "energia",
    "bateria": "bateria", "atualizacao": "atualizacoes", "atualizacoes": "atualizacoes",
    "windows update": "atualizacoes", "aplicativos": "aplicativos", "apps": "aplicativos",
    "notificacao": "notificacoes", "notificacoes": "notificacoes", "mouse": "mouse",
    "teclado": "teclado", "impressora": "impressoras", "impressoras": "impressoras",
    "armazenamento": "armazenamento", "microfone": "microfone", "camera": "camera",
    "papel de parede": "papel_de_parede", "tema": "cores_tema_escuro",
    "tema escuro": "cores_tema_escuro", "cores": "cores_tema_escuro", "idioma": "idioma",
    "data e hora": "data_hora", "jogos": "jogos", "inicializacao": "inicializacao",
}  # fmt: skip
_ACAO = {"minimiz": "minimizar", "maximiz": "maximizar", "restaur": "restaurar"}
_PRONOMES = {"isso", "essa", "esta", "essa janela", "esta janela", "a janela", "janela"}


def _limpar_nome(nome: str | None) -> str | None:
    if not nome or nome in _PRONOMES:
        return None
    return nome


def detectar_intent_pc(comando: str) -> tuple[str, dict[str, Any]] | None:
    if _AREA_DE_TRABALHO.match(comando):
        return "mostrar_area_de_trabalho", {}
    if pasta := _ABRIR_PASTA.match(comando):
        return "abrir_pasta", {"pasta": pasta["pasta"] or pasta["pasta2"]}
    if _ORGANIZAR.match(comando):
        return "organizar_downloads", {}
    if _DESFAZER.match(comando):
        return "desfazer_organizacao", {}
    if _ESTADO_PC.match(comando):
        return "estado_do_pc", {}
    if _PESADOS.match(comando):
        return "programas_pesados", {}
    if config := _CONFIG.match(comando):
        pagina = PAGINAS_FALADAS.get(config["pagina"])
        return ("abrir_configuracao", {"pagina": pagina}) if pagina else None
    if ajuste := _AJUSTAR.match(comando):
        acao = next(v for k, v in _ACAO.items() if ajuste["acao"].startswith(k))
        args: dict[str, Any] = {"acao": acao}
        if nome := _limpar_nome(ajuste["nome"]):
            args["nome"] = nome
        return "ajustar_janela", args
    if encaixe := _ENCAIXAR.match(comando):
        args = {"acao": encaixe["lado"]}
        if nome := _limpar_nome(encaixe["nome"]):
            args["nome"] = nome
        return "ajustar_janela", args
    if lado := _LADO_A_LADO.match(comando):
        return "lado_a_lado", {"esquerda": lado["a"], "direita": lado["b"]}
    if focar := _FOCAR.match(comando):
        return "focar_janela", {"nome": focar["nome"]}
    return None
