"""Voz ligada e desligada pelo app (sem microfone: o executor é falso)."""

from __future__ import annotations

import time

from jarvis.api.voz import ControleVoz


class TravaFalsa:
    def __init__(self, livre: bool = True) -> None:
        self.livre = livre
        self.presa = False

    def pegar(self) -> bool:
        self.presa = self.livre
        return self.livre

    def soltar(self) -> None:
        self.presa = False


class ExecutorFalso:
    def __init__(self, cfg, eventos) -> None:
        self.eventos = eventos
        self.sessao = None
        self.parado = False

    def iniciar(self) -> None:
        self.eventos.publicar("estado", ("carregando", "ativo"))

    def parar(self, espera_s: float) -> None:
        self.parado = True

    def chamar(self, funcao) -> None:
        funcao()


def _montar(cfg, livre: bool = True):
    criados: list[ExecutorFalso] = []

    def criar(c, eventos):
        criados.append(ExecutorFalso(c, eventos))
        return criados[-1]

    trava = TravaFalsa(livre)
    return ControleVoz(cfg, criar, trava), criados, trava


def test_nasce_desligada_e_liga_so_quando_pedem(cfg) -> None:
    voz, criados, trava = _montar(cfg)
    assert voz.situacao == "desligada" and criados == []
    voz.ligar()
    voz.ligar()  # ligar de novo não cria outra sessão
    assert voz.situacao == "inicializando" and len(criados) == 1 and trava.presa
    criados[0].eventos.publicar("estado", ("ouvindo", "ativo"))
    criados[0].eventos.publicar("usuario", "que horas são")
    criados[0].eventos.publicar("resposta_fim", "São dez horas.")
    assert voz.para_json()["situacao"] == "ligada" and voz.atividade == "ouvindo"
    assert (voz.voce, voz.resposta) == ("que horas são", "São dez horas.")


def test_desligar_solta_tudo_e_ignora_eventos_atrasados(cfg) -> None:
    voz, criados, trava = _montar(cfg)
    voz.ligar()
    voz.desligar()
    assert criados[0].parado and not trava.presa and voz.situacao == "desligada"
    criados[0].eventos.publicar("estado", ("falando", "ativo"))
    assert voz.situacao == "desligada"
    voz.ligar()
    assert len(criados) == 2


def test_bandeja_aberta_nao_deixa_ligar(cfg) -> None:
    voz, criados, _ = _montar(cfg, livre=False)
    voz.ligar()
    assert voz.situacao == "erro" and "bandeja" in voz.erro and criados == []


def test_se_desligar_por_voz_ou_erro_de_audio(cfg) -> None:
    for tipo, situacao in (("encerrar", "desligada"), ("erro", "erro")):
        voz, criados, trava = _montar(cfg)
        voz.ligar()
        criados[0].eventos.publicar(tipo, "sem microfone")
        fim = time.monotonic() + 3
        while voz.situacao != situacao and time.monotonic() < fim:
            time.sleep(0.01)
        assert voz.situacao == situacao and criados[0].parado and not trava.presa


def test_comando_sem_voz_ligada(cfg) -> None:
    voz, _, _ = _montar(cfg)
    assert voz.comando("falar") is False
