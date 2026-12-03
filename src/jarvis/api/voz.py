"""Voz dentro do app: liga e desliga a MESMA sessão de voz que a bandeja usa.

Nasce sempre desligada: o microfone só abre quando você liga no app. Enquanto está
ligada, segura o mesmo "mutex" da bandeja, então as duas nunca ouvem ao mesmo tempo.
O estado que a interface mostra vem dos eventos reais da sessão.
"""

from __future__ import annotations

import ctypes
import gc
import logging
import threading
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from jarvis.core.events import Barramento

log = logging.getLogger(__name__)


class TravaVoz:
    """Mutex do Windows compartilhado com a bandeja (uma voz por vez)."""

    def __init__(self) -> None:
        self._handle: Any = None

    def pegar(self) -> bool:
        from jarvis.ui.app import _NOME_MUTEX, ERROR_ALREADY_EXISTS

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, _NOME_MUTEX)
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
            return False
        self._handle = handle
        return True

    def soltar(self) -> None:
        if self._handle is not None:
            ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(self._handle))
            self._handle = None


def _criar_executor(cfg: Any, eventos: Barramento) -> Any:
    from jarvis.ui.app import ExecutorVoz

    return ExecutorVoz(cfg, eventos)


class ControleVoz:
    """Estados: desligada, inicializando, ligada, desligando, erro."""

    def __init__(
        self,
        cfg: Any,
        criar: Callable[[Any, Barramento], Any] = _criar_executor,
        trava: Any = None,
    ) -> None:
        self.cfg = cfg
        self._criar = criar
        self._trava = trava or TravaVoz()
        self._sync = threading.RLock()
        self._executor: Any = None
        self._limpar()

    def _limpar(self) -> None:
        self.situacao = "desligada"
        self.atividade = "ocioso"
        self.ativacao = "ativo"
        self.voce = ""
        self.resposta = ""
        self.aviso = ""
        self.erro = ""

    def para_json(self) -> dict[str, str]:
        return {
            "situacao": self.situacao,
            "atividade": self.atividade,
            "ativacao": self.ativacao,
            "voce": self.voce,
            "resposta": self.resposta,
            "aviso": self.aviso,
            "erro": self.erro,
            "frase": self.cfg.wake_word.frase,
        }

    def ligar(self) -> None:
        with self._sync:
            if self._executor is not None or self.situacao == "desligando":
                return
            if not self._trava.pegar():
                self.situacao = "erro"
                self.erro = (
                    "A voz já está ligada na bandeja do Windows. Feche-a por lá "
                    "(ícone perto do relógio, Sair) e ligue aqui."
                )
                return
            self._limpar()
            self.situacao = "inicializando"
            eventos = Barramento()
            executor = self._criar(self.cfg, eventos)
            # Eventos atrasados de uma sessão antiga não podem mexer na nova.
            eventos.assinar(lambda t, d: self._ao_evento(executor, t, d))
            self._executor = executor
            executor.iniciar()

    def desligar(self, espera_s: float = 15.0) -> None:
        with self._sync:
            executor, self._executor = self._executor, None
            if executor is None:
                self._limpar()
                return
            self.situacao = "desligando"
        if not executor.parar(espera_s):
            # Nunca dizer "desligada" com o microfone talvez aberto.
            with self._sync:
                self._executor = executor
                self.situacao = "erro"
                self.erro = (
                    "A voz não terminou de desligar e o microfone pode estar aberto. "
                    "Feche este aviso para tentar de novo, ou feche o Brakion.AI."
                )
            return
        if self.ativacao != "ativo":
            # Desligou enquanto descansava: o processo volta à prioridade normal.
            from jarvis.core.economia import _prioridade

            _prioridade(False)
        with self._sync:
            self._trava.soltar()
            self._limpar()
        del executor
        gc.collect()  # devolve a memória dos modelos de voz

    def comando(self, nome: str) -> bool:
        executor = self._executor
        sessao = getattr(executor, "sessao", None)
        if executor is None or sessao is None:
            return False
        funcoes = {
            "falar": sessao.ao_apertar_falar,
            "descansar": sessao.ao_apertar_ativacao,
            "interromper": sessao.falador.interromper,
        }
        executor.chamar(funcoes[nome])
        return True

    def _ao_evento(self, executor: Any, tipo: str, dados: Any) -> None:
        if executor is not self._executor:
            return
        if tipo == "estado":
            estado, ativacao = dados
            self.ativacao = ativacao
            if estado != "carregando":
                self.atividade = estado
                self.situacao = "ligada"
        elif tipo == "usuario":
            self.voce, self.resposta = str(dados), ""
        elif tipo == "resposta_inicio":
            self.resposta = ""
        elif tipo == "resposta_parcial":
            self.resposta += str(dados)
        elif tipo == "resposta_fim":
            self.resposta = str(dados)
        elif tipo == "status":
            self.aviso = str(dados)
        elif tipo == "erro":
            mensagem = str(dados)
            threading.Thread(target=self._falhou, args=(mensagem,), daemon=True).start()
        elif tipo == "encerrar":
            # "pode se desligar" por voz: quem desliga é outra thread (a da voz não
            # pode esperar por ela mesma).
            threading.Thread(target=self.desligar, daemon=True).start()

    def _falhou(self, mensagem: str) -> None:
        self.desligar(5)
        if self.situacao == "desligada":
            self.situacao, self.erro = "erro", mensagem


class LigarVoz(BaseModel):
    ligada: bool


class ComandoVoz(BaseModel):
    comando: str


def criar_rotas_voz(estado: Any, dependencias: list) -> APIRouter:
    rotas = APIRouter(prefix="/api/voz", dependencies=dependencias)

    @rotas.get("")
    def situacao() -> dict:
        return estado.voz.para_json()

    @rotas.put("")
    def ligar(corpo: LigarVoz) -> dict:
        if corpo.ligada:
            estado.voz.ligar()
        else:
            estado.voz.desligar()
        return estado.voz.para_json()

    @rotas.post("/comando")
    def comando(corpo: ComandoVoz) -> dict:
        if corpo.comando not in ("falar", "descansar", "interromper"):
            raise HTTPException(400, "comando desconhecido")
        if not estado.voz.comando(corpo.comando):
            raise HTTPException(409, "a voz não está ligada")
        return estado.voz.para_json()

    return rotas
