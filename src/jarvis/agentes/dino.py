"""Agente que joga o Dino do Chrome (chrome://dino), um jogo offline.

NUNCA use agentes em jogos online, multiplayer, competitivos ou com
anti-cheat (veja allowlist.py). O Dino é offline e sem placar online.

Como ele enxerga (tudo em numpy, sem modelos):
1. Calibração: acha a linha do chão (a linha horizontal comprida que
   aparece quando o jogo começa) e o dinossauro, colado no começo dela.
2. A cada quadro: captura só a região do jogo, marca os pixels "diferentes
   do fundo" (funciona no tema claro, no escuro e no modo noite invertido)
   e olha duas faixas à frente do dinossauro:
     - faixa baixa (rente ao chão): cactos e pássaros baixos → PULAR;
     - faixa média (altura da cabeça): pássaros médios → ABAIXAR.
   Pássaros altos passam por cima e são ignorados.
3. A distância de reação cresce com a velocidade do jogo, que aumenta com o tempo.

Medidas em "pixels do canvas" (600 px de largura); a escala real vem da
calibração (largura da linha do chão / 600).
"""

from __future__ import annotations

import logging
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from jarvis import winapi
from jarvis.agentes.base_agent import AgenteDeJogo

log = logging.getLogger(__name__)

CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
LARGURA_CANVAS = 600
DIFERENCA_MINIMA = 50  # quanto um pixel precisa diferir do fundo para contar como objeto
VELOCIDADE_INICIAL = 6.0  # px por quadro (a 60 fps), como no jogo
VELOCIDADE_MAXIMA = 13.0
ACELERACAO = 0.001  # por quadro


@dataclass(frozen=True)
class Calibracao:
    """Posições dentro da imagem em que a calibração foi feita."""

    y_chao: int
    x_inicio: int  # começo da linha do chão
    x_fim: int  # fim da linha do chão
    x_frente_dino: int  # borda direita do dinossauro
    escala: float

    def regiao(self) -> tuple[int, int, int, int]:
        """(x0, y0, x1, y1) da área que interessa: do chão até 150 px acima."""
        topo = max(0, self.y_chao - round(150 * self.escala))
        return self.x_inicio, topo, self.x_fim, self.y_chao + round(6 * self.escala)


def mascara_objetos(cinza: np.ndarray) -> np.ndarray:
    """True onde há algo diferente do fundo (fundo = valor mais comum)."""
    fundo = int(np.median(cinza))
    return np.abs(cinza.astype(np.int16) - fundo) > DIFERENCA_MINIMA


def calibrar(cinza: np.ndarray) -> Calibracao | None:
    """Acha a linha do chão e o dinossauro numa imagem (cinza) com o jogo já começado."""
    objetos = mascara_objetos(cinza)
    # Fecha buracos pequenos na linha (o chão tem relevo e falhas de 1-3 px).
    linhas = objetos.copy()
    for desloc in (1, 2, 3):
        linhas[:, desloc:] |= objetos[:, :-desloc]
    melhor_y, melhor_largura, melhor_x = -1, 0, (0, 0)
    for y in range(linhas.shape[0]):
        x0, largura = _maior_sequencia(linhas[y])
        if largura > melhor_largura:
            melhor_y, melhor_largura, melhor_x = y, largura, (x0, x0 + largura)
    if melhor_largura < 300:
        return None
    # A linha tem falhas (ex.: sob os pés do dinossauro): usa a extensão completa
    # dela, a partir da maior sequência, e não só a sequência em si.
    colunas_linha = np.flatnonzero(linhas[melhor_y])
    x_inicio, x_fim = int(colunas_linha.min()), int(colunas_linha.max()) + 1
    del melhor_x
    escala = (x_fim - x_inicio) / (LARGURA_CANVAS + 20)  # + relevos que passam do canvas
    # Dinossauro: o bloco de pixels logo acima do começo do chão.
    alto = max(0, melhor_y - round(60 * escala))
    janela = objetos[alto : melhor_y - round(3 * escala), x_inicio : x_inicio + round(90 * escala)]
    colunas = np.flatnonzero(janela.sum(axis=0) >= 2)
    if colunas.size == 0:
        return None
    # A primeira sequência de colunas ocupadas é o dinossauro.
    grupos = np.split(colunas, np.flatnonzero(np.diff(colunas) > 3) + 1)
    frente = x_inicio + int(grupos[0][-1])
    return Calibracao(melhor_y, x_inicio, x_fim, frente, escala)


def _maior_sequencia(linha: np.ndarray) -> tuple[int, int]:
    """(início, tamanho) da maior sequência de True."""
    if not linha.any():
        return 0, 0
    preenchida = np.concatenate([[False], linha, [False]])
    bordas = np.flatnonzero(np.diff(preenchida.astype(np.int8)))
    inicios, fins = bordas[::2], bordas[1::2]
    i = int(np.argmax(fins - inicios))
    return int(inicios[i]), int(fins[i] - inicios[i])


def velocidade(segundos: float) -> float:
    """Velocidade do jogo (px/quadro a 60 fps) depois de tantos segundos."""
    return min(VELOCIDADE_INICIAL + ACELERACAO * 60 * segundos, VELOCIDADE_MAXIMA)


def estimar_pontos(segundos: float) -> int:
    """Pontuação aproximada do jogo depois de tantos segundos vivo (0,025 por px)."""
    quadros = int(segundos * 60)
    ate_max = int((VELOCIDADE_MAXIMA - VELOCIDADE_INICIAL) / ACELERACAO)
    q1 = min(quadros, ate_max)
    distancia = VELOCIDADE_INICIAL * q1 + ACELERACAO * q1 * (q1 - 1) / 2
    distancia += VELOCIDADE_MAXIMA * max(0, quadros - ate_max)
    return int(distancia * 0.025)


def distancia_de_decolagem(
    velocidade_jogo: float, escala: float, a: float = 18.5, b: float = -55.0, minima: float = 30.0
) -> int:
    """Distância (px da tela) do obstáculo em que o pulo deve começar."""
    return round(max(minima, a * velocidade_jogo + b) * escala)


@dataclass(frozen=True)
class Leitura:
    """Distâncias (px da tela) da frente do dinossauro até o obstáculo, por faixa."""

    baixo: int | None
    medio: int | None


def ler_obstaculos(objetos_roi: np.ndarray, cal: Calibracao, alcance: int) -> Leitura:
    """Olha as faixas à frente do dinossauro numa máscara da região do jogo."""
    x0, y0, _, _ = cal.regiao()
    e = cal.escala
    frente = cal.x_frente_dino - x0 + round(3 * e)
    chao = cal.y_chao - y0

    def distancia(topo: float, base: float) -> int | None:
        faixa = objetos_roi[
            chao - round(topo * e) : chao - round(base * e), frente : frente + alcance
        ]
        colunas = np.flatnonzero(faixa.sum(axis=0) >= 2)
        return int(colunas[0]) if colunas.size else None

    # Faixa baixa: de 4 a 22 px acima do chão. Faixa média: de 23 a 47 px.
    return Leitura(baixo=distancia(22, 4), medio=distancia(47, 23))


@dataclass
class EstadoDino:
    pulando_ate: float = 0.0  # instante em que solta a tecla de pulo
    no_ar_ate: float = 0.0  # fim aproximado do pulo (não pula de novo antes)
    abaixado: bool = False


def decidir(leitura: Leitura, estado: EstadoDino, agora: float, alcance_pulo: int) -> list[str]:
    """Lista de ações: 'pular', 'soltar_pulo', 'abaixar', 'levantar'."""
    acoes: list[str] = []
    if estado.pulando_ate and agora >= estado.pulando_ate:
        acoes.append("soltar_pulo")
    no_ar = agora < estado.no_ar_ate
    if leitura.baixo is not None and leitura.baixo <= alcance_pulo and not no_ar:
        if estado.abaixado:
            acoes.append("levantar")
        acoes.append("pular")
        return acoes
    passaro_medio = (
        leitura.medio is not None and leitura.medio <= alcance_pulo and leitura.baixo is None
    )
    if passaro_medio and not no_ar and not estado.abaixado:
        acoes.append("abaixar")
    elif not passaro_medio and estado.abaixado:
        acoes.append("levantar")
    return acoes


class AgenteDino(AgenteDeJogo):
    nome = "dino"
    TITULO = "chrome://dino"
    # Segurar a tecla mais tempo = pulo mais alto e mais longo (até o máximo do jogo).
    SEGURAR_PULO_S = 0.20
    DURACAO_PULO_S = 0.50
    # Distância de decolagem em unidades do canvas: d = A * velocidade + B.
    # Vem da física do jogo: o pulo completo dura ~33 quadros, então o ideal é
    # decolar quando o obstáculo está a ~metade do trecho percorrido no ar, menos
    # a largura do dinossauro e do obstáculo, mais ~2 quadros de latência.
    DECOLAGEM_A = 18.5
    DECOLAGEM_B = -55.0
    DECOLAGEM_MINIMA = 30.0

    def __init__(self, *args, abrir_jogo: bool = True, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.abrir_jogo = abrir_jogo
        self.cal: Calibracao | None = None
        self.estado = EstadoDino()
        self._origem = (0, 0)  # canto da janela na tela
        self._tela = None
        self._ultimo: np.ndarray | None = None
        self._parado_desde: float | None = None
        self.ultima_leitura = Leitura(None, None)
        self.pulos: list[tuple[float, int | None]] = []  # (instante, distância) para ajuste
        self.ultimo_quadro: np.ndarray | None = None

    # ---------- preparação ----------

    def _abrir(self) -> None:
        if any(self.TITULO in t for t in winapi.titulos_de_janelas()):
            return
        guia = _janela_nova_guia()
        if guia is None:
            # Modo visitante: pula a escolha de perfil e não mexe nos seus perfis.
            subprocess.Popen([str(CHROME), "--guest"])
            for _ in range(30):
                time.sleep(0.2)
                if (guia := _janela_nova_guia()) is not None:
                    break
        if guia is None:
            raise RuntimeError("Não consegui abrir o Chrome.")
        self._clicar_no_meio(guia)
        winapi.tecla_baixo(0x11)
        winapi.tecla_baixo(0x4C)  # Ctrl+L: barra de endereço
        winapi.tecla_cima(0x4C)
        winapi.tecla_cima(0x11)
        time.sleep(0.3)
        winapi.digitar("chrome://dino\n")
        time.sleep(1.5)

    def _clicar_no_meio(self, titulo: str) -> tuple[int, int, int, int]:
        winapi.focar_janela(titulo)
        retangulo = winapi.retangulo_janela(titulo)
        if retangulo is None:
            raise RuntimeError("Janela do jogo sumiu.")
        esq, _, dir_, base = retangulo
        # Área vazia da página: o clique dá foco ao conteúdo e fecha menus.
        winapi.clicar((esq + dir_) // 2, base - 80)
        return retangulo

    def preparar(self) -> None:
        import mss

        if self.abrir_jogo:
            self._abrir()
        titulo = next((t for t in winapi.titulos_de_janelas() if self.TITULO in t), None)
        if titulo is None:
            raise RuntimeError("Abra chrome://dino no Chrome antes de começar.")
        esq, topo, dir_, base = self._clicar_no_meio(titulo)
        self._tela = mss.MSS()
        regiao_janela = {
            "left": max(esq, 0),
            "top": max(topo, 0),
            "width": dir_ - max(esq, 0),
            "height": base - max(topo, 0),
        }
        # Começa (ou recomeça) a partida com um toque curto.
        inicio = time.perf_counter()
        self.teclado.apertar(winapi.VK_UP)
        time.sleep(0.08)
        self.teclado.soltar_todas()
        # Na primeira partida o canvas se estica até a largura da janela (animação
        # de ~1 s) e muda de lugar. Só vale calibrar quando a linha do chão parar
        # de mudar entre duas capturas seguidas.
        anterior: Calibracao | None = None
        for _ in range(25):
            time.sleep(0.2)
            cinza = self._capturar_cinza(regiao_janela)
            self.imagem_calibracao = cinza
            atual = calibrar(cinza)
            if atual is not None and anterior is not None and _mesma_posicao(atual, anterior):
                self.cal = atual
                break
            anterior = atual
        if self.cal is None:
            raise RuntimeError("Não encontrei o jogo na tela. Deixe a janela do Dino visível.")
        self._origem = (regiao_janela["left"], regiao_janela["top"])
        self._inicio_partida = inicio
        log.info("Dino calibrado: %s", self.cal)

    def _capturar_cinza(self, regiao: dict[str, int]) -> np.ndarray:
        bruto = np.asarray(self._tela.grab(regiao))  # BGRA
        return (0.114 * bruto[..., 0] + 0.587 * bruto[..., 1] + 0.299 * bruto[..., 2]).astype(
            np.uint8
        )

    # ---------- laço ----------

    def capturar(self) -> np.ndarray:
        x0, y0, x1, y1 = self.cal.regiao()
        ox, oy = self._origem
        return self._capturar_cinza(
            {"left": ox + x0, "top": oy + y0, "width": x1 - x0, "height": y1 - y0}
        )

    def alcance(self, segundos: float) -> int:
        """Distância (px da tela) em que o pulo começa, para a velocidade atual."""
        return distancia_de_decolagem(
            velocidade(segundos),
            self.cal.escala,
            self.DECOLAGEM_A,
            self.DECOLAGEM_B,
            self.DECOLAGEM_MINIMA,
        )

    def passo(self, quadro: np.ndarray, agora: float) -> str | None:
        self.ultimo_quadro = quadro
        if self._fim_de_jogo(quadro, agora):
            return "fim de jogo"
        segundos = time.perf_counter() - self._inicio_partida
        alcance = self.alcance(segundos)
        objetos = mascara_objetos(quadro)
        self.ultima_leitura = ler_obstaculos(
            objetos, self.cal, alcance + round(40 * self.cal.escala)
        )
        for acao in decidir(self.ultima_leitura, self.estado, agora, alcance):
            self._agir(acao, agora)
        return None

    def _agir(self, acao: str, agora: float) -> None:
        if acao == "pular":
            self._pular_agora(agora)
        elif acao == "soltar_pulo":
            self.teclado.soltar(winapi.VK_UP)
            self.estado.pulando_ate = 0.0
        elif acao == "abaixar":
            self.teclado.apertar(winapi.VK_DOWN)
            self.estado.abaixado = True
        elif acao == "levantar":
            self.teclado.soltar(winapi.VK_DOWN)
            self.estado.abaixado = False

    def _pular_agora(self, agora: float) -> None:
        self.pulos.append((round(agora, 2), self.ultima_leitura.baixo))
        self.teclado.apertar(winapi.VK_UP)
        self.estado.pulando_ate = agora + self.SEGURAR_PULO_S
        self.estado.no_ar_ate = agora + self.DURACAO_PULO_S

    def _fim_de_jogo(self, quadro: np.ndarray, agora: float) -> bool:
        """Sem nenhuma mudança na tela por 1 s = o dinossauro bateu (o jogo congela)."""
        if self._ultimo is not None and self._ultimo.shape == quadro.shape:
            mudou = np.mean(np.abs(quadro.astype(np.int16) - self._ultimo)) > 0.3
            if mudou:
                self._parado_desde = None
            elif self._parado_desde is None:
                self._parado_desde = agora
            elif agora - self._parado_desde > 1.0:
                return True
        self._ultimo = quadro
        return False

    def mostrar_debug(self, quadro: np.ndarray) -> None:
        import cv2

        imagem = cv2.cvtColor(quadro, cv2.COLOR_GRAY2BGR)
        x0, y0, _, _ = self.cal.regiao()
        e = self.cal.escala
        frente = self.cal.x_frente_dino - x0
        chao = self.cal.y_chao - y0
        alcance = self.alcance(time.perf_counter() - self._inicio_partida)
        cv2.rectangle(
            imagem,
            (frente, chao - round(22 * e)),
            (frente + alcance, chao - round(4 * e)),
            (0, 0, 255),
            1,
        )
        cv2.rectangle(
            imagem,
            (frente, chao - round(47 * e)),
            (frente + alcance, chao - round(23 * e)),
            (0, 200, 255),
            1,
        )
        cv2.imshow(
            "Jarvis - visão do agente (F12 para parar)", cv2.resize(imagem, None, fx=2, fy=2)
        )
        cv2.waitKey(1)


def _mesma_posicao(a: Calibracao, b: Calibracao) -> bool:
    return (
        abs(a.y_chao - b.y_chao) <= 2
        and abs(a.x_inicio - b.x_inicio) <= 4
        and abs(a.x_fim - b.x_fim) <= 4
    )


def _janela_nova_guia() -> str | None:
    return next(
        (t for t in winapi.titulos_de_janelas() if t.startswith(("Nova guia", "New Tab"))), None
    )
