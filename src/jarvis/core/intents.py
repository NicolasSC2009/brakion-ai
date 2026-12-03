"""Atalhos locais: resolve comandos simples e frequentes sem chamar o LLM.

Isso corta a latência de "que horas são" de ~1-2 s (ida e volta ao LLM)
para alguns milissegundos e economiza a cota gratuita da API.

As regras casam a frase INTEIRA de propósito: "que horas são em Tóquio"
não casa e vai para o LLM, que entende o pedido completo.
"""

from __future__ import annotations

import re
import string
from dataclasses import dataclass, field
from typing import Any

from jarvis.core.intents_pc import detectar_intent_pc
from jarvis.skills.base import SkillResult
from jarvis.skills.web import buscar_favorito, normalizar_nome


@dataclass(frozen=True)
class IntentLocal:
    skill: str
    args: dict[str, Any] = field(default_factory=dict)


_PONTUACAO = str.maketrans("", "", string.punctuation + "¿¡")

_HORA = re.compile(
    r"^(?:(?:me )?(?:diz|diga|fala|fale|informa) )?"
    r"(?:que horas sao|que hora e|qual (?:e )?a hora|(?:a|as) horas?)(?: agora)?$"
)
_DATA = re.compile(
    r"^(?:que dia (?:e )?hoje|hoje e que dia|qual (?:e )?a data(?: de hoje)?"
    r"|qual (?:e )?o dia de hoje|que dia e hoje)$"
)
_ABRIR = re.compile(
    r"^(?:abre|abrir|abra|entra no|entra na|vai no|vai na) "
    r"(?:o |a )?(?:site (?:do |da |de )?)?(?P<alvo>.+)$"
)
_ABRIR_PROJETO = re.compile(
    r"^(?:abre|abrir|abra) (?:o |a )?(?P<pasta>pasta (?:do |da )?)?projeto "
    r"(?:do |da )?(?P<nome>.+?)"
    r"(?: no (?P<onde>vs ?code|visual studio code|editor|terminal|explorador))?$"
)
_STATUS_GIT = re.compile(
    r"^(?:(?:qual|como) (?:e |esta |ta )?)?(?:o )?(?:status|estado) do (?:git|repositorio)"
    r"(?: (?:do|da|no|na) (?:projeto )?(?P<projeto>.+))?$"
    r"|^(?:o )?que (?:eu )?mudei(?: (?:no|na) (?:projeto )?(?P<projeto2>.+))?$"
)
# Sem o LLM de propósito: um modelo de reserva fraco poderia dizer "rodando" sem rodar.
_RODAR_TAREFA = re.compile(
    r"^(?:roda|rode|rodar|executa|execute|executar|faz|faca|passa|sobe|liga|inicia)"
    r" (?:o |a |os |as )?(?P<tarefa>testes?|lint|build|servidor|typecheck)"
    r"(?: (?:do|da|no|na|pro|pra) (?:projeto )?(?P<projeto>.+))?$"
)
_SOM = r"(?:o |um pouco o )?(?:volume|som)(?: um pouco)?"
_VOLUME_MAIS = re.compile(rf"^(?:aumenta|aumentar|aumente|sobe|subir|suba) {_SOM}$")
_VOLUME_MENOS = re.compile(
    rf"^(?:abaixa|abaixar|abaixe|diminui|diminuir|diminua|baixa|baixar|baixe) {_SOM}$"
)
_VOLUME_EM = re.compile(
    r"^(?:(?:coloca|coloque|poe|bota|deixa|muda|ajusta) (?:o )?)?volume "
    r"(?:em|no|para|pra|a) (?P<n>\d{1,3})(?: por cento)?$"
)
_MUDO = re.compile(
    r"^(?:muta|mutar|silencia|silenciar)(?: o (?:som|volume|computador))?$"
    r"|^(?:modo )?mudo$|^(?:coloca|poe|bota) no mudo$"
)
_TIRAR_MUDO = re.compile(
    r"^(?:desmuta|desmutar|tira do mudo|tirar do mudo|volta o som|liga o som)$"
)
_TOCAR_PAUSAR = re.compile(
    r"^(?:pausa|pausar|pause|play|toca|tocar|continua|continuar|despausa|retoma)"
    r"(?: (?:a |o )?(?:musica|video|som))?$|^para (?:a |o )?(?:musica|video)$"
)
_PROXIMA = re.compile(r"^(?:proxima|pula|pular|passa)(?: (?:a )?(?:musica|faixa))?$")
_ANTERIOR = re.compile(
    r"^(?:volta|voltar)(?: a)? (?:musica|faixa)$|^(?:musica|faixa) anterior$|^anterior$"
)
_CLIMA_AGORA = re.compile(
    r"^(?:como (?:esta|ta) o (?:tempo|clima)(?: hoje| agora)?"
    r"|qual (?:e )?a previsao(?: do tempo)?(?: para hoje| de hoje| pra hoje)?"
    r"|previsao do tempo|vai chover(?: hoje)?|qual (?:e )?a temperatura(?: agora| la fora)?)$"
)
_CLIMA_AMANHA = re.compile(
    r"^(?:vai chover amanha|como vai (?:estar|ficar|ser) o tempo amanha"
    r"|qual (?:e )?a previsao (?:para|de|pra) amanha|previsao (?:para|de|pra) amanha)$"
)
_NOTICIAS = re.compile(
    r"^(?:quais (?:sao )?(?:as )?|me (?:diz|conta|fala) (?:as )?|(?:as )?)"
    r"(?:principais )?(?:noticias|manchetes)(?: principais)?"
    r"(?: d[eo] (?P<secao>mundo|brasil|esportes|tecnologia|economia|dia|hoje|agora))?$"
)
_NAO_PERTURBE_LIGA = re.compile(
    r"^(?:liga|ligar|ligue|ativa|ativar|ative|entra no|entrar no|coloca no|poe no|bota no)"
    r" (?:o )?(?:modo )?nao perturbe$|^(?:modo )?nao perturbe$"
)
_NAO_PERTURBE_DESLIGA = re.compile(
    r"^(?:desliga|desligar|desligue|desativa|desativar|desative|sai do|sair do|tira do)"
    r" (?:o )?(?:modo )?nao perturbe$"
)
_LEMBRETES = re.compile(
    r"^(?:quais|que) (?:sao )?(?:os )?(?:meus )?(?:lembretes|timers)"
    r"(?: (?:tenho|eu tenho|marcados))?$"
    r"|^(?:lista|listar|mostra|mostrar) (?:os )?(?:meus )?lembretes$|^(?:meus )?lembretes$"
)
# Comandos encadeados: "minimiza tudo e abre a pasta downloads".
_SEPARADOR = re.compile(r"\s+(?:e depois|e entao|e em seguida|depois|e)\s+")
MAX_PASSOS = 3
_HABILIDADES = re.compile(
    r"^(?:o que (?:voce|vc) (?:sabe|consegue|pode) fazer|quais (?:sao )?(?:os )?seus comandos"
    r"|me ajuda|ajuda)$"
)
_DITADO = re.compile(
    r"^(?:(?:entra no |liga o |ativa o )?modo ditado|iniciar ditado|inicia o ditado"
    r"|comecar ditado|comeca o ditado|vamos ditar)$"
)
_REPETIR = re.compile(
    r"^(?:repete|repetir|repita|pode repetir|repete por favor|o que (?:voce )?disse|nao ouvi)$"
)
_PARAR = re.compile(
    r"^(?:para|pare|parar|chega|cancela|cancelar|esquece|deixa pra la|silencio|quieto"
    r"|nada|nao era nada|deixa)$"
)

_DINO_SOZINHO = re.compile(
    r"^(?:joga|jogar|jogue|vai jogar)(?: o)?(?: jogo do)? (?:dino|dinossauro)"
    r"(?: do chrome)?(?: sozinho| pra mim| para mim)?$"
)
_JOGAR = re.compile(
    r"^(?:vamos |quero |bora |vamo |vem )?(?:jogar|joga|brincar de)"
    r"(?: um| uma| o| a)?(?: jogo d[aeo])?(?: partida d[ae])? (?P<jogo>.+?)(?: comigo)?$"
)
# Ordem importa: "adivinha o meu número" é o modo inverso.
_JOGOS: list[tuple[tuple[str, ...], str]] = [
    (("meu numero", "numero que eu pensei", "ao contrario", "inversa"), "adivinhacao_inversa"),
    (("adivinha",), "adivinhacao"),
    (("quiz", "perguntas", "conhecimentos gerais"), "quiz"),
    (("forca",), "forca"),
    (("velha",), "velha"),
    (("pedra", "papel", "tesoura", "jokenpo"), "pedra_papel_tesoura"),
]

# Skills cujo atalho local responde "Pronto, senhor. <mensagem>."
_ACOES = {
    "abrir_site",
    "volume",
    "midia",
    "iniciar_ditado",
    "jogar_sozinho",
    "abrir_projeto",
    "rodar_tarefa",
    "mostrar_area_de_trabalho",
    "abrir_pasta",
    "focar_janela",
    "lado_a_lado",
    "nao_perturbe",
    "ajustar_janela",
    "abrir_configuracao",
    "organizar_downloads",
    "desfazer_organizacao",
}


def normalizar_comando(texto: str, nome_assistente: str = "jarvis") -> str:
    """Minúsculas, sem acento, sem pontuação e sem o nome do assistente no início."""
    texto = normalizar_nome(texto.translate(_PONTUACAO))
    # `nome_assistente` pode trazer vários nomes separados por "|" (nome, apelidos
    # e a palavra de ativação): qualquer um deles é tirado do começo.
    nomes = "|".join(re.escape(normalizar_nome(n)) for n in nome_assistente.split("|") if n.strip())
    # Tira a chamada do começo: "hey brakion", "ei jarvis", "oi spike", "brakion".
    # O Whisper às vezes escreve "hey" como "ei", "hei" ou "rei".
    texto = re.sub(rf"^(?:(?:hey|hei|ei|oi|ola|rei)\s+)?(?:{nomes})(?:\s+|$)", "", texto)
    return texto.strip()


def detectar_intent(
    texto: str, favoritos: dict[str, str], nome_assistente: str = "jarvis"
) -> IntentLocal | None:
    comando = normalizar_comando(texto, nome_assistente)
    if _HORA.match(comando):
        return IntentLocal("hora_atual")
    if _DATA.match(comando):
        return IntentLocal("data_atual")
    if projeto := _ABRIR_PROJETO.match(comando):
        onde = "vscode"
        if projeto["pasta"] or projeto["onde"] == "explorador":
            onde = "pasta"
        elif projeto["onde"] == "terminal":
            onde = "terminal"
        return IntentLocal("abrir_projeto", {"nome": projeto["nome"], "onde": onde})
    if status_git := _STATUS_GIT.match(comando):
        alvo = status_git["projeto"] or status_git["projeto2"]
        return IntentLocal("status_git", {"projeto": alvo} if alvo else {})
    if tarefa := _RODAR_TAREFA.match(comando):
        args = {"tarefa": tarefa["tarefa"]}
        if tarefa["projeto"]:
            args["projeto"] = tarefa["projeto"]
        return IntentLocal("rodar_tarefa", args)
    if pc := detectar_intent_pc(comando):
        return IntentLocal(*pc)
    abrir = _ABRIR.match(comando)
    # Só atalha favoritos conhecidos; "abre o site da faculdade" vai para o LLM.
    if abrir and buscar_favorito(abrir.group("alvo"), favoritos):
        return IntentLocal("abrir_site", {"site": abrir.group("alvo")})

    if _VOLUME_MAIS.match(comando):
        return IntentLocal("volume", {"acao": "aumentar"})
    if _VOLUME_MENOS.match(comando):
        return IntentLocal("volume", {"acao": "diminuir"})
    if volume_em := _VOLUME_EM.match(comando):
        return IntentLocal("volume", {"acao": "definir", "valor": min(100, int(volume_em["n"]))})
    if _MUDO.match(comando):
        return IntentLocal("volume", {"acao": "mudo"})
    if _TIRAR_MUDO.match(comando):
        return IntentLocal("volume", {"acao": "tirar_mudo"})
    if _TOCAR_PAUSAR.match(comando):
        return IntentLocal("midia", {"acao": "tocar_pausar"})
    if _PROXIMA.match(comando):
        return IntentLocal("midia", {"acao": "proxima"})
    if _ANTERIOR.match(comando):
        return IntentLocal("midia", {"acao": "anterior"})
    if _CLIMA_AGORA.match(comando):
        return IntentLocal("clima", {"quando": "agora"})
    if _CLIMA_AMANHA.match(comando):
        return IntentLocal("clima", {"quando": "amanha"})
    if noticias := _NOTICIAS.match(comando):
        secao = noticias["secao"]
        if secao in (None, "dia", "hoje", "agora"):
            secao = "principais"
        return IntentLocal("noticias", {"secao": secao})
    if _NAO_PERTURBE_LIGA.match(comando):
        return IntentLocal("nao_perturbe", {"ativar": True})
    if _NAO_PERTURBE_DESLIGA.match(comando):
        return IntentLocal("nao_perturbe", {"ativar": False})
    if _LEMBRETES.match(comando):
        return IntentLocal("listar_lembretes")
    if _HABILIDADES.match(comando):
        return IntentLocal("listar_habilidades")
    if _DITADO.match(comando):
        return IntentLocal("iniciar_ditado")
    if _DINO_SOZINHO.match(comando):
        return IntentLocal("jogar_sozinho", {"jogo": "dino"})
    if jogar := _JOGAR.match(comando):
        return _intent_de_jogo(jogar["jogo"])
    return None


def detectar_sequencia(
    texto: str, favoritos: dict[str, str], nome_assistente: str = "jarvis"
) -> list[IntentLocal] | None:
    """Vários atalhos numa frase só, ligados por "e" ou "depois".

    Só vale se TODAS as partes forem atalhos: "abre o spotify e toca algo do Queen"
    tem uma parte que precisa do LLM, então a frase inteira vai para ele.
    """
    # Divide ANTES de tirar os acentos: senão o "é" de "que dia é hoje" vira "e"
    # e a frase é cortada no meio. Cada parte é normalizada pelo detectar_intent.
    comando = texto.translate(_PONTUACAO).lower().strip()
    partes = [p for p in _SEPARADOR.split(comando) if p.strip()]
    if not 2 <= len(partes) <= MAX_PASSOS:
        return None
    intents = [detectar_intent(p, favoritos, nome_assistente) for p in partes]
    if any(i is None for i in intents):
        return None
    return intents  # type: ignore[return-value]


def resposta_sequencia(
    intents: list[IntentLocal], resultados: list[SkillResult], tratamento: str
) -> str:
    """Uma frase só: "Pronto, senhor. Área de trabalho à mostra. Pasta downloads aberta."."""
    if all(r.ok for r in resultados) and all(i.skill in _ACOES for i in intents):
        partes = [_maiuscula(r.mensagem.rstrip(".")) for r in resultados if r.mensagem]
        return f"Pronto, {tratamento}. " + ". ".join(partes) + "."
    return " ".join(
        resposta_local(i, r, tratamento) for i, r in zip(intents, resultados, strict=True)
    )


def _intent_de_jogo(descricao: str) -> IntentLocal | None:
    """'forca' → forca; 'pedra papel e tesoura melhor de 5' → ppt com melhor_de=5."""
    for palavras, jogo in _JOGOS:
        if any(p in descricao for p in palavras):
            args: dict[str, Any] = {"jogo": jogo}
            melhor = re.search(r"melhor de (\d+)", descricao)
            if jogo == "pedra_papel_tesoura" and melhor:
                args["melhor_de"] = int(melhor.group(1))
            return IntentLocal("iniciar_jogo", args)
    return None


def detectar_comando_especial(texto: str, nome_assistente: str = "jarvis") -> str | None:
    """'repetir' ou 'parar' (não são skills: mexem na própria conversa)."""
    comando = normalizar_comando(texto, nome_assistente)
    if _REPETIR.match(comando):
        return "repetir"
    if _PARAR.match(comando):
        return "parar"
    return None


def resposta_local(intent: IntentLocal, resultado: SkillResult, tratamento: str) -> str:
    """Monta a frase falada para um atalho local, no mesmo tom do LLM."""
    if resultado.ok and resultado.dados.get("falar_literal"):
        return resultado.mensagem
    mensagem = resultado.mensagem.rstrip(".")
    if not resultado.ok:
        return f"Desculpe, {tratamento}. {mensagem}."
    if intent.skill == "noticias":
        return f"As principais manchetes agora, {tratamento}: {mensagem}."
    acao = intent.skill in _ACOES and intent.args.get("acao") != "consultar"
    if acao:
        if not mensagem or mensagem == "Pronto":
            return f"Pronto, {tratamento}."
        return f"Pronto, {tratamento}. {_maiuscula(mensagem)}."
    return f"{mensagem}, {tratamento}."


def _maiuscula(texto: str) -> str:
    return texto[:1].upper() + texto[1:]
