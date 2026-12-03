"""F7: barramento de eventos, HUD, bandeja, ponte entre threads e iniciar com o Windows.

O Qt roda em modo "offscreen": nenhuma janela aparece durante os testes.
"""

from __future__ import annotations

import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from jarvis.core import autostart
from jarvis.core.events import Barramento
from jarvis.ui.hud import APARENCIA, Hud
from jarvis.ui.ponte import Ponte
from jarvis.ui.tray import AcoesBandeja, Bandeja


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


# ================= barramento =================


def test_barramento_entrega_a_todos_e_isola_falhas() -> None:
    barramento = Barramento()
    recebidos: list[tuple[str, object]] = []

    def quebrado(tipo, dados):
        raise RuntimeError("assinante com defeito")

    barramento.assinar(quebrado)
    barramento.assinar(lambda t, d: recebidos.append((t, d)))
    barramento.publicar("usuario", "oi")
    assert recebidos == [("usuario", "oi")]
    barramento.cancelar(quebrado)
    barramento.publicar("status", "x")
    assert len(recebidos) == 2


# ================= sessão de voz publica eventos =================


@pytest.fixture
def sessao_com_eventos(cfg):
    from jarvis.brain.llm import LLMComFallback
    from jarvis.core.voice_loop import Componentes, SessaoVoz
    from tests.conftest import ProvedorFalso, sem_espera
    from tests.test_f3 import _MicrofoneFalso, _ReprodutorFalso, _STTFalso, _TTSFalso, _VADFixo

    def montar(textos: list[str]):
        eventos = Barramento()
        recebidos: list[tuple[str, object]] = []
        eventos.assinar(lambda t, d: recebidos.append((t, d)))
        comp = Componentes(
            microfone=_MicrofoneFalso(),
            reprodutor=_ReprodutorFalso(),
            vad_gravacao=_VADFixo(),
            vad_barge_in=_VADFixo(),
            stt=_STTFalso(textos),
            tts=_TTSFalso(),
            wake=None,
            llm=LLMComFallback([ProvedorFalso("a", [])], dormir=sem_espera),
        )
        return SessaoVoz(cfg, comp, eventos=eventos), recebidos

    return montar


async def test_sessao_publica_o_que_acontece(sessao_com_eventos) -> None:
    from jarvis.core.voice_loop import Pedido

    sessao, recebidos = sessao_com_eventos(["que horas são"])
    await sessao.atender(Pedido("atalho"))
    tipos = [t for t, _ in recebidos]
    assert ("usuario", "que horas são") in recebidos
    assert "resposta_fim" in tipos
    estados = [d[0] for t, d in recebidos if t == "estado"]
    assert estados[:3] == ["ouvindo", "pensando", "falando"]
    assert estados[-1] == "ocioso"


async def test_sessao_publica_ativacao_e_nao_perturbe(sessao_com_eventos) -> None:
    sessao, recebidos = sessao_com_eventos([])
    sessao.definir_nao_perturbe(True)
    await sessao.dormir()
    assert ("nao_perturbe", True) in recebidos
    assert ("estado", ("ocioso", "dormindo")) in recebidos


# ================= HUD =================


def test_hud_mostra_estado_frases_e_tabuleiro(qapp) -> None:
    hud = Hud()
    hud.ao_evento("estado", ("ouvindo", "ativo"))
    assert hud.rotulo_estado.text() == "Ouvindo..."
    assert hud.cor_anel.name() == APARENCIA["ouvindo"][0]

    hud.ao_evento("usuario", "que horas são")
    hud.ao_evento("resposta_inicio", None)
    hud.ao_evento("resposta_parcial", "São 14 ")
    hud.ao_evento("resposta_parcial", "horas, senhor.")
    assert hud.rotulo_usuario.text() == "Você: que horas são"
    assert hud.rotulo_resposta.text() == "São 14 horas, senhor."

    hud.ao_evento("jogo", " X | 2 | 3")
    assert not hud.rotulo_jogo.isHidden()
    hud.ao_evento("jogo", None)
    assert hud.rotulo_jogo.isHidden()


def test_hud_ativacao_tem_prioridade_e_nao_perturbe_aparece(qapp) -> None:
    hud = Hud()
    hud.ao_evento("estado", ("ocioso", "dormindo"))
    assert hud.rotulo_estado.text() == "Descansando"
    hud.ao_evento("nao_perturbe", True)
    assert "não perturbe" in hud.rotulo_estado.text()


def test_hud_corta_resposta_longa_e_alterna_visibilidade(qapp) -> None:
    hud = Hud()
    hud.ao_evento("resposta_fim", "palavra " * 100)
    assert len(hud.rotulo_resposta.text()) <= 220
    hud.show()
    hud.ao_evento("hud_alternar", None)
    assert not hud.isVisible()
    hud.ao_evento("hud_alternar", None)
    assert hud.isVisible()
    hud.hide()


# ================= bandeja =================


@pytest.fixture
def bandeja(qapp):
    chamadas: list[tuple[str, object]] = []
    acoes = AcoesBandeja(
        alternar_ativacao=lambda: chamadas.append(("ativacao", None)),
        definir_nao_perturbe=lambda v: chamadas.append(("nao_perturbe", v)),
        mostrar_hud=lambda v: chamadas.append(("hud", v)),
        abrir_logs=lambda: chamadas.append(("logs", None)),
        abrir_config=lambda: chamadas.append(("config", None)),
        iniciar_com_windows=lambda v: chamadas.append(("windows", v)),
        inicia_com_windows=lambda: False,
        sair=lambda: chamadas.append(("sair", None)),
    )
    return Bandeja(acoes), chamadas


def test_menu_da_bandeja_chama_as_acoes(bandeja) -> None:
    b, chamadas = bandeja
    b.acao_ativacao.trigger()
    b.acao_nao_perturbe.trigger()
    b.acao_hud.trigger()  # estava marcado: desmarca
    b.acao_logs.trigger()
    b.acao_config.trigger()
    b.acao_windows.trigger()
    b.acao_sair.trigger()
    assert chamadas == [
        ("ativacao", None),
        ("nao_perturbe", True),
        ("hud", False),
        ("logs", None),
        ("config", None),
        ("windows", True),
        ("sair", None),
    ]


def test_bandeja_reflete_o_estado_sem_disparar_acoes(bandeja) -> None:
    b, chamadas = bandeja
    b.ao_evento("estado", ("ocioso", "dormindo"))
    assert b.acao_ativacao.text() == "Reativar escuta"
    assert "Descansando" in b.toolTip()
    b.ao_evento("nao_perturbe", True)  # ligado por voz: só marca o menu
    assert b.acao_nao_perturbe.isChecked()
    assert chamadas == []


# ================= ponte entre threads =================


def test_ponte_entrega_na_thread_da_interface(qapp) -> None:
    barramento = Barramento()
    ponte = Ponte(barramento)
    recebidos: list[tuple[str, object, bool]] = []
    principal = threading.current_thread()
    ponte.evento.connect(
        lambda t, d: recebidos.append((t, d, threading.current_thread() is principal))
    )
    t = threading.Thread(target=lambda: barramento.publicar("usuario", "oi"))
    t.start()
    t.join()
    for _ in range(20):
        qapp.processEvents()
        if recebidos:
            break
    assert recebidos == [("usuario", "oi", True)]
    ponte.desligar()


# ================= iniciar com o Windows =================


def test_atalho_de_inicializacao(tmp_path) -> None:
    import sys
    from pathlib import Path

    assert not autostart.esta_ativo(tmp_path)
    atalho = autostart.ativar(tmp_path, executavel=Path(sys.executable))
    assert atalho.exists() and atalho.name == "Brakion (voz).lnk"
    assert autostart.esta_ativo(tmp_path)
    assert autostart.desativar(tmp_path)
    assert not autostart.esta_ativo(tmp_path)
    assert not autostart.desativar(tmp_path)
    # O atalho com o nome antigo ainda conta, e sai ao desligar.
    (tmp_path / "Jarvis.lnk").write_bytes(b"")
    assert autostart.esta_ativo(tmp_path)
    assert autostart.desativar(tmp_path) and not (tmp_path / "Jarvis.lnk").exists()


def test_pythonw_do_mesmo_ambiente() -> None:
    caminho = autostart.pythonw()
    assert caminho.exists()
    assert caminho.name.lower() in ("pythonw.exe", "python.exe")


def test_trava_de_instancia_unica() -> None:
    from jarvis.ui.app import ja_esta_rodando

    ja_esta_rodando()  # a primeira chamada cria o mutex (ou ele já existia)
    assert ja_esta_rodando()  # agora com certeza existe
