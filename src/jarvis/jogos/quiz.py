"""Quiz de conhecimentos gerais com alternativas A, B e C.

Banco local (funciona sem internet e sem gastar a cota do LLM). Você pode
responder pela letra ("letra B", "bê") ou pelo conteúdo ("Canberra").
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

from jarvis.jogos.forca import interpretar_letra, sem_acento


@dataclass(frozen=True)
class Pergunta:
    enunciado: str
    alternativas: tuple[str, str, str]
    correta: int  # 0, 1 ou 2


BANCO = [
    Pergunta("Qual é a capital da Austrália?", ("Sydney", "Canberra", "Melbourne"), 1),
    Pergunta("Qual é o maior planeta do sistema solar?", ("Júpiter", "Saturno", "Netuno"), 0),
    Pergunta("Quantos lados tem um hexágono?", ("cinco", "seis", "oito"), 1),
    Pergunta("Qual é a capital de Santa Catarina?", ("Joinville", "Blumenau", "Florianópolis"), 2),
    Pergunta("Qual é o maior oceano da Terra?", ("Atlântico", "Índico", "Pacífico"), 2),
    Pergunta("Quem pintou a Mona Lisa?", ("Leonardo da Vinci", "Michelangelo", "Rafael"), 0),
    Pergunta("Qual é o símbolo químico do ouro?", ("Ag", "Au", "Fe"), 1),
    Pergunta("Em que continente fica o Egito?", ("Ásia", "Europa", "África"), 2),
    Pergunta("Quantos minutos tem uma hora e meia?", ("noventa", "oitenta", "cento e vinte"), 0),
    Pergunta("Qual é o menor número primo?", ("um", "dois", "três"), 1),
    Pergunta(
        "Qual gás as plantas absorvem na fotossíntese?",
        ("oxigênio", "nitrogênio", "gás carbônico"),
        2,
    ),
    Pergunta(
        "Qual rio tem o maior volume de água do mundo?", ("Amazonas", "Nilo", "Mississippi"), 0
    ),
    Pergunta("Em que ano o Brasil foi descoberto pelos portugueses?", ("1500", "1492", "1822"), 0),
    Pergunta(
        "Quantos estados tem o Brasil, sem contar o Distrito Federal?",
        ("vinte e seis", "vinte e sete", "vinte e cinco"),
        0,
    ),
    Pergunta(
        "Qual é o planeta conhecido como planeta vermelho?", ("Vênus", "Marte", "Mercúrio"), 1
    ),
    Pergunta(
        "Qual animal é o maior mamífero do mundo?",
        ("elefante africano", "baleia azul", "girafa"),
        1,
    ),
    Pergunta(
        "Qual é a linguagem de marcação usada para criar páginas web?", ("HTML", "Python", "SQL"), 0
    ),
    Pergunta("Quantos bits tem um byte?", ("quatro", "oito", "dezesseis"), 1),
    Pergunta("Qual é a moeda do Japão?", ("iene", "won", "yuan"), 0),
    Pergunta(
        "Quem escreveu Dom Casmurro?", ("José de Alencar", "Machado de Assis", "Monteiro Lobato"), 1
    ),
    Pergunta("Qual é o osso mais longo do corpo humano?", ("fêmur", "tíbia", "úmero"), 0),
    Pergunta(
        "Qual é a velocidade aproximada da luz no vácuo, em quilômetros por segundo?",
        ("trezentos mil", "trinta mil", "três milhões"),
        0,
    ),
    Pergunta(
        "Que país tem a maior população do mundo hoje?", ("Estados Unidos", "Índia", "Rússia"), 1
    ),
    Pergunta("Qual é a capital do Canadá?", ("Toronto", "Ottawa", "Vancouver"), 1),
    Pergunta(
        "Quantos jogadores de cada time ficam em campo numa partida de futebol?",
        ("dez", "onze", "doze"),
        1,
    ),
    Pergunta(
        "Qual é o elemento químico mais abundante no universo?",
        ("hidrogênio", "hélio", "oxigênio"),
        0,
    ),
    Pergunta("Qual destes é um sistema operacional?", ("Linux", "Excel", "Chrome"), 0),
    Pergunta(
        "Qual é o resultado de doze vezes doze?",
        ("cento e quarenta e quatro", "cento e vinte e quatro", "cento e trinta e dois"),
        0,
    ),
    Pergunta(
        "Em que cidade fica o Cristo Redentor?", ("São Paulo", "Rio de Janeiro", "Salvador"), 1
    ),
    Pergunta("Qual é o maior país da América do Sul em área?", ("Argentina", "Brasil", "Peru"), 1),
]
LETRAS = ("A", "B", "C")


def interpretar_resposta(texto: str, pergunta: Pergunta) -> int | None:
    """Índice da alternativa escolhida, pela letra ou pelo conteúdo."""
    base = sem_acento(texto)
    for i, alternativa in enumerate(pergunta.alternativas):
        # Palavra inteira: "um" não pode casar dentro de "número".
        if re.search(rf"\b{re.escape(sem_acento(alternativa))}\b", base):
            return i
    letra = interpretar_letra(texto)
    if letra in ("a", "b", "c"):
        return "abc".index(letra)
    return None


@dataclass
class Quiz:
    rodadas: int = 5
    rng: random.Random = field(default_factory=random.Random)
    acertos: int = field(default=0, init=False)
    indice: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.perguntas = self.rng.sample(BANCO, k=min(self.rodadas, len(BANCO)))

    @property
    def terminou(self) -> bool:
        return self.indice >= len(self.perguntas)

    @property
    def atual(self) -> Pergunta:
        return self.perguntas[self.indice]

    def enunciado_atual(self) -> str:
        p = self.atual
        opcoes = "; ".join(f"{LETRAS[i]}, {a}" for i, a in enumerate(p.alternativas))
        return f"Pergunta {self.indice + 1} de {len(self.perguntas)}: {p.enunciado} {opcoes}."

    def responder(self, escolha: int) -> tuple[bool, str]:
        """Registra a resposta; devolve (acertou, alternativa correta)."""
        p = self.atual
        acertou = escolha == p.correta
        self.acertos += int(acertou)
        self.indice += 1
        return acertou, p.alternativas[p.correta]
