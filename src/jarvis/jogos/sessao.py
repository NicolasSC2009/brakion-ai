"""Sessão de jogo: liga a lógica pura de cada jogo às frases faladas.

Enquanto um jogo está ativo, tudo o que você diz vai primeiro para ele (sem
passar pelo LLM), até ele terminar ou você dizer "sair do jogo". No modo
voz, depois de cada fala do Jarvis ele já volta a ouvir, sem wake word.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Protocol

from jarvis.jogos.adivinhacao import Contradicao, Dica, JarvisPensa, UsuarioPensa
from jarvis.jogos.forca import Forca, interpretar_letra
from jarvis.jogos.ppt import PedraPapelTesoura, interpretar_jogada
from jarvis.jogos.quiz import Quiz, interpretar_resposta
from jarvis.jogos.texto import extrair_numero, normalizar, quer_sair
from jarvis.jogos.velha import NOMES_POSICOES, JogoDaVelha, interpretar_posicao

NOMES_JOGOS = {
    "adivinhacao": "adivinhação",
    "adivinhacao_inversa": "adivinhação ao contrário",
    "quiz": "quiz",
    "forca": "forca",
    "velha": "jogo da velha",
    "pedra_papel_tesoura": "pedra, papel e tesoura",
}


@dataclass
class Resposta:
    texto: str
    terminou: bool = False


class Jogo(Protocol):
    nome: str
    # Palavras esperadas nas respostas: vão como dica para o Whisper.
    vocabulario: str

    def iniciar(self) -> str: ...

    def jogar(self, fala: str) -> Resposta: ...

    def placar(self) -> str: ...


# ---------------- adivinhação ----------------


class JogoAdivinhacao:
    nome = "adivinhacao"
    vocabulario = "Sete. Quarenta e dois. Cinquenta. Oitenta e três. Sair do jogo."

    def __init__(self, rng: random.Random) -> None:
        self.logica = JarvisPensa(1, 100, rng)

    def iniciar(self) -> str:
        return "Pensei num número de 1 a 100. Pode chutar."

    def jogar(self, fala: str) -> Resposta:
        numero = extrair_numero(fala)
        if numero is None:
            return Resposta("Diga um número de 1 a 100.")
        try:
            dica = self.logica.chutar(numero)
        except ValueError as erro:
            return Resposta(str(erro))
        if dica is Dica.ACERTOU:
            vezes = self.logica.tentativas
            return Resposta(
                f"Acertou! Era {numero}, em {vezes} tentativa{'s' if vezes > 1 else ''}.", True
            )
        return Resposta(f"É {dica.value} que {numero}.")

    def placar(self) -> str:
        return f"Você fez {self.logica.tentativas} tentativas. O número era {self.logica.segredo}."


_MAIOR = ("maior", "mais", "acima", "pra cima", "para cima", "sobe")
_MENOR = ("menor", "menos", "abaixo", "pra baixo", "para baixo", "desce")
_ACERTOU = (
    "acertou",
    "isso",
    "e esse",
    "e esse mesmo",
    "sim",
    "correto",
    "exato",
    "certo",
    "na mosca",
)


def interpretar_dica(fala: str) -> Dica | None:
    texto = normalizar(fala)
    if any(texto == a or texto.startswith(a + " ") for a in _ACERTOU):
        return Dica.ACERTOU
    tem_maior = any(p in texto for p in _MAIOR)
    tem_menor = any(p in texto for p in _MENOR)
    if tem_maior == tem_menor:
        return None
    return Dica.MAIOR if tem_maior else Dica.MENOR


class JogoAdivinhacaoInversa:
    nome = "adivinhacao_inversa"
    vocabulario = "Maior. Menor. Acertou. É menor. É maior. Sair do jogo."

    def __init__(self, rng: random.Random) -> None:
        self.logica = UsuarioPensa(1, 100)

    def iniciar(self) -> str:
        return (
            "Pense num número de 1 a 100, sem me contar. Eu chuto e você diz maior, menor "
            f"ou acertou. É {self.logica.palpite}?"
        )

    def jogar(self, fala: str) -> Resposta:
        dica = interpretar_dica(fala)
        if dica is None:
            return Resposta(f"Diga maior, menor ou acertou. É {self.logica.palpite}?")
        try:
            proximo = self.logica.responder(dica)
        except Contradicao:
            return Resposta(
                "Hum, as respostas não batem. Acho que alguém mudou de número no meio do caminho.",
                True,
            )
        if proximo is None:
            return Resposta(f"Acertei em {self.logica.tentativas} palpites!", True)
        return Resposta(f"É {proximo}?")

    def placar(self) -> str:
        return f"Eu dei {self.logica.tentativas} palpites."


# ---------------- quiz ----------------


class JogoQuiz:
    nome = "quiz"
    vocabulario = "Letra A. Letra B. Letra C. A. B. C. Sair do jogo."

    def __init__(self, rng: random.Random, rodadas: int = 5) -> None:
        self.logica = Quiz(rodadas, rng)

    def iniciar(self) -> str:
        return f"Quiz de {len(self.logica.perguntas)} perguntas. {self.logica.enunciado_atual()}"

    def jogar(self, fala: str) -> Resposta:
        escolha = interpretar_resposta(fala, self.logica.atual)
        if escolha is None:
            return Resposta(f"Responda A, B ou C. {self.logica.enunciado_atual()}")
        acertou, correta = self.logica.responder(escolha)
        retorno = "Certo!" if acertou else f"Não, era {correta}."
        if self.logica.terminou:
            return Resposta(f"{retorno} Fim do quiz: {self.placar()}", True)
        return Resposta(f"{retorno} {self.logica.enunciado_atual()}")

    def placar(self) -> str:
        total = self.logica.indice
        return f"você acertou {self.logica.acertos} de {total}."


# ---------------- forca ----------------

# "a palavra é abacaxi", "chuto girafa", "é foguete" (o "é" chega sem acento).
_CHUTE_PALAVRA = re.compile(
    r"^(?:a palavra e|a palavra|palavra|chuto a palavra|chuto|e) (?P<chute>.+)$"
)


class JogoForca:
    nome = "forca"
    vocabulario = (
        "Letra A. Letra B. Letra R. Agá. Jota. Erre. Esse. Cedilha. "
        "A palavra é abacaxi. Sair do jogo."
    )

    def __init__(self, rng: random.Random) -> None:
        self.logica = Forca(rng=rng)

    def iniciar(self) -> str:
        letras = len([c for c in self.logica.palavra if c != " "])
        return (
            f"Forca! A palavra tem {letras} letras. "
            "Diga uma letra, ou 'a palavra é' e o seu chute. "
            f"Você pode errar {self.logica.restantes} vezes."
        )

    def jogar(self, fala: str) -> Resposta:
        texto = normalizar(fala)
        chute = _CHUTE_PALAVRA.match(texto)
        if chute and interpretar_letra(chute["chute"]) is None:
            chute = chute["chute"]
            if self.logica.chutar_palavra(chute):
                return Resposta(f"Isso! A palavra era {self.logica.palavra}.", True)
            return self._depois_do_erro(f"Não é {chute}.")
        if texto in ("como esta", "como ta", "qual a palavra", "repete a palavra"):
            return Resposta(self._situacao())
        letra = interpretar_letra(fala)
        if letra is None:
            return Resposta("Diga uma letra só, por exemplo: letra A.")
        acertou = self.logica.chutar_letra(letra)
        if acertou is None:
            return Resposta(f"A letra {letra.upper()} já foi. {self._situacao()}")
        if acertou:
            if self.logica.ganhou:
                return Resposta(f"Ganhou! A palavra era {self.logica.palavra}.", True)
            return Resposta(f"Tem {letra.upper()}! {self._situacao()}")
        return self._depois_do_erro(f"Não tem {letra.upper()}.")

    def _depois_do_erro(self, inicio: str) -> Resposta:
        if self.logica.perdeu:
            return Resposta(f"{inicio} Enforcado! A palavra era {self.logica.palavra}.", True)
        return Resposta(f"{inicio} Restam {self.logica.restantes} erros. {self._situacao()}")

    def _situacao(self) -> str:
        return f"A palavra está assim: {self.logica.falavel()}."

    def placar(self) -> str:
        return f"A palavra era {self.logica.palavra}."


# ---------------- jogo da velha ----------------


class JogoVelha:
    nome = "velha"
    vocabulario = (
        "Sete. Centro. Canto superior esquerdo. Meio de baixo. Posição três. Sair do jogo."
    )

    def __init__(self, rng: random.Random, dificuldade: str = "normal") -> None:
        self.logica = JogoDaVelha(dificuldade, rng)

    def iniciar(self) -> str:
        return (
            "Jogo da velha! Você é X e começa. "
            "As casas vão de 1 a 9, como num teclado de telefone: "
            "1 é o canto superior esquerdo e 9 o inferior direito. "
            "Também vale dizer 'centro'. Sua vez."
        )

    def jogar(self, fala: str) -> Resposta:
        texto = normalizar(fala)
        if texto in ("como esta", "como ta", "tabuleiro", "como esta o tabuleiro", "descreve"):
            return Resposta(self.logica.descrever())
        posicao = interpretar_posicao(texto)
        if posicao is None:
            return Resposta(
                f"Diga uma casa de 1 a 9. Livres: {', '.join(map(str, self.logica.livres()))}."
            )
        try:
            self.logica.jogar_usuario(posicao)
        except ValueError as erro:
            return Resposta(f"{erro} Livres: {', '.join(map(str, self.logica.livres()))}.")
        if (fim := self._fim()) is not None:
            return fim
        minha = self.logica.jogar_jarvis()
        jogada = f"Joguei no {minha}, {NOMES_POSICOES[minha]}."
        if (fim := self._fim(jogada)) is not None:
            return fim
        return Resposta(f"{jogada} Sua vez.")

    def _fim(self, antes: str = "") -> Resposta | None:
        resultado = self.logica.resultado
        mensagens = {
            "X": "Você venceu! Muito bem jogado.",
            "O": "Venci desta vez.",
            "empate": "Deu velha, empate.",
        }
        if resultado is None:
            return None
        return Resposta(f"{antes} {mensagens[resultado]}".strip(), True)

    def placar(self) -> str:
        return self.logica.descrever()


# ---------------- pedra, papel e tesoura ----------------


class JogoPPT:
    nome = "pedra_papel_tesoura"
    vocabulario = "Pedra. Papel. Tesoura. Pedra. Sair do jogo."

    def __init__(self, rng: random.Random, melhor_de: int = 3) -> None:
        self.logica = PedraPapelTesoura(melhor_de, rng)

    def iniciar(self) -> str:
        return f"Pedra, papel e tesoura, melhor de {self.logica.melhor_de}. Diga a sua jogada."

    def jogar(self, fala: str) -> Resposta:
        sua = interpretar_jogada(fala)
        if sua is None:
            return Resposta("Diga pedra, papel ou tesoura.")
        minha, quem = self.logica.jogar(sua)
        rodada = {
            "voce": f"Eu escolhi {minha}. Ponto seu!",
            "jarvis": f"Eu escolhi {minha}. Ponto meu.",
            "empate": f"Eu também escolhi {minha}. Empate.",
        }[quem]
        if self.logica.terminou:
            final = (
                "Você venceu a partida!"
                if self.logica.pontos_voce > self.logica.pontos_jarvis
                else "Venci a partida."
            )
            return Resposta(f"{rodada} {final} {self.placar()}", True)
        return Resposta(f"{rodada} {self.placar()} Próxima jogada.")

    def placar(self) -> str:
        return f"Placar: você {self.logica.pontos_voce}, eu {self.logica.pontos_jarvis}."


# ---------------- gerenciador ----------------


class GerenciadorJogos:
    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.ativo: Jogo | None = None
        self.ultima_fala = ""

    def iniciar(self, nome: str, melhor_de: int = 3, dificuldade: str = "normal") -> str:
        fabricas = {
            "adivinhacao": lambda: JogoAdivinhacao(self.rng),
            "adivinhacao_inversa": lambda: JogoAdivinhacaoInversa(self.rng),
            "quiz": lambda: JogoQuiz(self.rng),
            "forca": lambda: JogoForca(self.rng),
            "velha": lambda: JogoVelha(self.rng, dificuldade),
            "pedra_papel_tesoura": lambda: JogoPPT(self.rng, melhor_de),
        }
        if nome not in fabricas:
            raise ValueError(f"Não conheço o jogo {nome}.")
        self.ativo = fabricas[nome]()
        self.ultima_fala = self.ativo.iniciar() + " Para parar, diga sair do jogo."
        return self.ultima_fala

    def jogar(self, fala: str) -> Resposta:
        """Encaminha a fala ao jogo ativo (ou trata o 'sair do jogo')."""
        if self.ativo is None:
            raise RuntimeError("Nenhum jogo ativo.")
        if quer_sair(fala):
            placar = self.ativo.placar()
            self.ativo = None
            self.ultima_fala = f"Jogo encerrado. {placar}"
            return Resposta(self.ultima_fala, True)
        resposta = self.ativo.jogar(fala)
        if resposta.terminou:
            self.ativo = None
        self.ultima_fala = resposta.texto
        return resposta

    def vocabulario(self) -> str | None:
        """Dica de vocabulário para o reconhecimento de voz (None = sem jogo)."""
        return self.ativo.vocabulario if self.ativo is not None else None

    def desenho(self) -> str | None:
        """Tabuleiro para exibir na tela (só o jogo da velha tem, por enquanto)."""
        if isinstance(self.ativo, JogoVelha):
            return self.ativo.logica.desenho()
        return None


__all__ = ["NOMES_JOGOS", "GerenciadorJogos", "Resposta", "interpretar_dica"]
