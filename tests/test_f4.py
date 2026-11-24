"""F4: skills de sistema, memória, lembretes, clima, ditado e utilitárias.

Nada aqui mexe no sistema de verdade: `winapi`, volume, rede e processos
são substituídos por versões falsas.
"""

from __future__ import annotations

import asyncio
import subprocess
from datetime import datetime, timedelta

import httpx
import numpy as np
import pytest

from jarvis import winapi
from jarvis.brain.llm import LLMComFallback, TextoParcial
from jarvis.brain.prompt import montar_prompt_sistema
from jarvis.core.assistant import Assistente
from jarvis.core.db import Banco
from jarvis.core.intents import (
    IntentLocal,
    detectar_comando_especial,
    detectar_intent,
    resposta_local,
)
from jarvis.core.scheduler import Agendador
from jarvis.core.servicos import frase_do_lembrete
from jarvis.skills import apps as apps_mod
from jarvis.skills import clima as clima_mod
from jarvis.skills import media as media_mod
from jarvis.skills.apps import AppInstalado, IndiceApps, encontrar_processo, filtrar_apps
from jarvis.skills.base import SkillContext, SkillResult
from jarvis.skills.ditado import eh_fim_do_ditado, preparar_ditado
from jarvis.skills.lembretes import calcular_quando, descrever_duracao, descrever_quando
from jarvis.skills.registry import REGISTRO
from jarvis.skills.tela import imagem_para_data_uri
from jarvis.skills.utilitarias import resumo_habilidades
from tests.conftest import ProvedorFalso, sem_espera

AGORA = datetime(2026, 11, 23, 14, 35)  # segunda-feira


@pytest.fixture
def banco():
    b = Banco(":memory:")
    yield b
    b.fechar()


@pytest.fixture
def sistema_falso(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    """Substitui todas as chamadas ao Windows e registra o que teria sido feito."""
    feito: dict[str, list] = {
        "executar": [],
        "digitar": [],
        "midia": [],
        "notificar": [],
        "bloquear": [],
    }

    def executar(comando: list[str]) -> subprocess.CompletedProcess[str]:
        feito["executar"].append(comando)
        return subprocess.CompletedProcess(comando, 0, "", "")

    monkeypatch.setattr(winapi, "executar", executar)
    monkeypatch.setattr(winapi, "digitar", lambda t: feito["digitar"].append(t))
    monkeypatch.setattr(winapi, "tecla_de_midia", lambda vk: feito["midia"].append(vk))
    monkeypatch.setattr(winapi, "notificar", lambda t, m: feito["notificar"].append(m))
    monkeypatch.setattr(winapi, "bloquear_tela", lambda: feito["bloquear"].append(True))
    monkeypatch.setattr(winapi, "suspender", lambda: pytest.fail("não pode suspender no teste"))
    return feito


async def _sim(_: str) -> bool:
    return True


async def _nao(_: str) -> bool:
    return False


def _ctx(cfg, banco=None, confirmar=None, **extra) -> SkillContext:
    return SkillContext(cfg, confirmar=confirmar, agora=lambda: AGORA, banco=banco, **extra)


# ================= banco =================


def test_fatos(banco: Banco) -> None:
    banco.adicionar_fato("O time do usuário é o Criciúma")
    banco.adicionar_fato("O usuário prefere café sem açúcar")
    assert [f.texto for f in banco.listar_fatos()] == [
        "O time do usuário é o Criciúma",
        "O usuário prefere café sem açúcar",
    ]
    achados = banco.buscar_fatos("CRICIUMA")  # sem acento e em maiúsculas
    assert len(achados) == 1
    assert banco.remover_fatos([achados[0].id]) == 1
    assert len(banco.listar_fatos()) == 1


def test_lembretes_no_banco(banco: Banco) -> None:
    b = banco.criar_lembrete("b", AGORA + timedelta(hours=2))
    a = banco.criar_lembrete("a", AGORA + timedelta(hours=1), "timer")
    assert [p.texto for p in banco.pendentes()] == ["a", "b"]
    assert banco.obter_lembrete(a).tipo == "timer"
    assert banco.marcar_lembrete(b, "cancelado")
    assert not banco.marcar_lembrete(b, "disparado")  # já não está pendente
    assert [p.id for p in banco.pendentes()] == [a]


def test_banco_persiste_em_arquivo(tmp_path) -> None:
    caminho = tmp_path / "sub" / "jarvis.db"
    b = Banco(caminho)
    b.criar_lembrete("sobrevive", AGORA)
    b.fechar()
    assert [p.texto for p in Banco(caminho).pendentes()] == ["sobrevive"]


# ================= agendador =================


async def test_agendador_dispara_vencidos_e_marca_atrasados(banco: Banco) -> None:
    disparos: list[tuple[str, bool]] = []

    async def ao_disparar(lembrete, atrasado: bool) -> None:
        disparos.append((lembrete.texto, atrasado))

    banco.criar_lembrete("venceu ontem", AGORA - timedelta(days=1))
    banco.criar_lembrete("venceu agora", AGORA - timedelta(seconds=10))
    banco.criar_lembrete("futuro", AGORA + timedelta(minutes=5))
    agendador = Agendador(banco, ao_disparar, agora=lambda: AGORA)
    assert await agendador.disparar_vencidos() == 2
    assert disparos == [("venceu ontem", True), ("venceu agora", False)]
    assert [p.texto for p in banco.pendentes()] == ["futuro"]
    assert agendador.segundos_ate_o_proximo() == pytest.approx(30.0)  # limitado a 30 s


async def test_agendador_acorda_com_lembrete_novo(banco: Banco) -> None:
    disparos: list[str] = []

    async def ao_disparar(lembrete, atrasado: bool) -> None:
        disparos.append(lembrete.texto)

    agendador = Agendador(banco, ao_disparar)
    tarefa = asyncio.create_task(agendador.executar())
    await asyncio.sleep(0.05)
    banco.criar_lembrete("já", datetime.now() + timedelta(milliseconds=100))
    agendador.avisar_mudanca()
    await asyncio.sleep(0.4)
    tarefa.cancel()
    assert disparos == ["já"]


# ================= lembretes =================


@pytest.mark.parametrize(
    ("minutos", "horario", "data", "esperado"),
    [
        (10, None, None, AGORA + timedelta(minutes=10)),
        (None, "18:00", None, datetime(2026, 11, 23, 18, 0)),
        (None, "09:00", None, datetime(2026, 11, 24, 9, 0)),  # já passou hoje → amanhã
        (None, "08:30", "2026-11-28", datetime(2026, 11, 28, 8, 30)),
    ],
)
def test_calcular_quando(minutos, horario, data, esperado) -> None:
    assert calcular_quando(AGORA, minutos, horario, data) == esperado


@pytest.mark.parametrize(
    ("minutos", "horario", "data"),
    [(None, None, None), (None, "25:99", None), (None, "08:00", "2026-01-01"), (-5, None, None)],
)
def test_calcular_quando_invalido(minutos, horario, data) -> None:
    with pytest.raises(ValueError):
        calcular_quando(AGORA, minutos, horario, data)


def test_descricoes() -> None:
    assert descrever_quando(datetime(2026, 11, 23, 18, 0), AGORA) == "hoje às 18h"
    assert descrever_quando(datetime(2026, 11, 24, 9, 5), AGORA) == "amanhã às 9h05"
    assert descrever_quando(datetime(2026, 11, 28, 8, 0), AGORA) == "no sábado às 8h"
    assert descrever_quando(datetime(2026, 11, 27, 8, 0), AGORA) == "na sexta-feira às 8h"
    assert descrever_duracao(5) == "5 minutos"
    assert descrever_duracao(1.5) == "1 minuto e 30 segundos"
    assert descrever_duracao(90) == "1 hora e 30 minutos"


async def test_ciclo_de_lembretes_pelas_skills(cfg, banco: Banco) -> None:
    ctx = _ctx(cfg, banco)
    r = await REGISTRO.executar(
        "criar_lembrete", {"texto": "ligar pra mãe", "daqui_minutos": 10}, ctx
    )
    assert r.ok and "hoje às 14h45" in r.mensagem
    r = await REGISTRO.executar("criar_timer", {"minutos": 5}, ctx)
    assert r.ok and r.mensagem == "Timer de 5 minutos iniciado"
    lista = await REGISTRO.executar("listar_lembretes", {}, ctx)
    assert "ligar pra mãe" in lista.mensagem and "timer de 5 minutos" in lista.mensagem
    id_ = lista.dados["lembretes"][0]["id"]
    assert (await REGISTRO.executar("cancelar_lembrete", {"id": id_}, ctx)).ok
    assert not (await REGISTRO.executar("cancelar_lembrete", {"id": id_}, ctx)).ok
    assert len(banco.pendentes()) == 1


async def test_lembrete_sem_banco(cfg) -> None:
    r = await REGISTRO.executar("criar_timer", {"minutos": 1}, _ctx(cfg))
    assert not r.ok


def test_frase_do_lembrete(banco: Banco) -> None:
    banco.criar_lembrete("timer de 5 minutos", AGORA, "timer")
    banco.criar_lembrete("tomar água", AGORA)
    timer, lembrete = banco.pendentes()
    assert frase_do_lembrete(timer, False, "senhor") == "Senhor, o timer de 5 minutos terminou."
    assert "tomar água" in frase_do_lembrete(lembrete, False, "senhor")
    assert "14:35" in frase_do_lembrete(lembrete, True, "senhor")


# ================= volume e mídia =================


@pytest.mark.parametrize(
    ("atual", "acao", "valor", "novo"),
    [
        (40, "aumentar", None, 50),
        (95, "aumentar", None, 100),
        (5, "diminuir", None, 0),
        (40, "diminuir", 25, 15),
        (40, "definir", 70, 70),
    ],
)
def test_calcular_volume(atual, acao, valor, novo) -> None:
    assert media_mod.calcular_volume(atual, acao, valor) == novo


async def test_skill_volume(cfg, monkeypatch: pytest.MonkeyPatch) -> None:
    estado = {"volume": 40, "mudo": False}
    monkeypatch.setattr(media_mod, "ler_volume", lambda: (estado["volume"], estado["mudo"]))
    monkeypatch.setattr(media_mod, "definir_volume", lambda v: estado.update(volume=v))
    monkeypatch.setattr(media_mod, "definir_mudo", lambda m: estado.update(mudo=m))
    ctx = _ctx(cfg)
    assert (
        await REGISTRO.executar("volume", {"acao": "aumentar"}, ctx)
    ).mensagem == "Volume em 50%"
    await REGISTRO.executar("volume", {"acao": "mudo"}, ctx)
    consulta = await REGISTRO.executar("volume", {"acao": "consultar"}, ctx)
    assert consulta.mensagem == "O volume está em 50% e está no mudo"
    assert not (await REGISTRO.executar("volume", {"acao": "definir"}, ctx)).ok
    assert not (await REGISTRO.executar("volume", {"acao": "definir", "valor": 150}, ctx)).ok


async def test_skill_midia(cfg, sistema_falso) -> None:
    await REGISTRO.executar("midia", {"acao": "proxima"}, _ctx(cfg))
    assert sistema_falso["midia"] == [winapi.VK_MEDIA_NEXT_TRACK]


# ================= clima =================

RESPOSTA_CLIMA = {
    "current": {"temperature_2m": 23.6, "apparent_temperature": 27.2, "weather_code": 2},
    "daily": {
        "weather_code": [2, 61],
        "temperature_2m_max": [28.4, 25.1],
        "temperature_2m_min": [18.6, 17.2],
        "precipitation_probability_max": [40, 80],
    },
}


def test_frase_do_clima() -> None:
    agora = clima_mod.montar_frase("Içara", RESPOSTA_CLIMA, "agora")
    assert agora == (
        "Em Içara agora faz 24 graus, céu parcialmente nublado, com sensação de 27. "
        "Hoje, máxima de 28 e mínima de 19 graus, com 40% de chance de chuva"
    )
    amanha = clima_mod.montar_frase("Içara", RESPOSTA_CLIMA, "amanha")
    assert amanha.startswith("Amanhã em Içara: chuva fraca, máxima de 25")


def _cliente_falso(monkeypatch: pytest.MonkeyPatch, tratador) -> list[httpx.Request]:
    pedidos: list[httpx.Request] = []

    def transporte(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return tratador(pedido)

    original = httpx.AsyncClient

    def fabrica(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(transporte)
        return original(*args, **kwargs)

    monkeypatch.setattr(clima_mod.httpx, "AsyncClient", fabrica)
    return pedidos


async def test_skill_clima_usa_coordenadas_do_config(cfg, monkeypatch) -> None:
    cfg.clima.latitude, cfg.clima.longitude = -28.71, -49.30
    pedidos = _cliente_falso(monkeypatch, lambda p: httpx.Response(200, json=RESPOSTA_CLIMA))
    r = await REGISTRO.executar("clima", {}, _ctx(cfg))
    assert r.ok and r.mensagem.startswith("Em Içara agora faz 24 graus")
    assert len(pedidos) == 1 and "geocoding" not in str(pedidos[0].url)


async def test_skill_clima_sem_internet(cfg, monkeypatch) -> None:
    def falha(pedido):
        raise httpx.ConnectError("sem rede")

    _cliente_falso(monkeypatch, falha)
    r = await REGISTRO.executar("clima", {"cidade": "Içara"}, _ctx(cfg))
    assert not r.ok and "sem internet" in r.mensagem


# ================= apps =================


def test_filtrar_apps_tira_links_e_repetidos() -> None:
    apps = filtrar_apps(
        [
            ("Discord", "https://www.geeks3d.com/discord/"),
            ("Discord", "com.squirrel.Discord.Discord"),
            ("Spotify", "SpotifyAB.SpotifyMusic!Spotify"),
            ("Spotify", "outro"),
            ("", "x"),
        ]
    )
    assert apps == [
        AppInstalado("Discord", "com.squirrel.Discord.Discord"),
        AppInstalado("Spotify", "SpotifyAB.SpotifyMusic!Spotify"),
    ]


@pytest.fixture
def indice() -> IndiceApps:
    i = IndiceApps()
    i.definir(
        [
            AppInstalado("Visual Studio Code", "Microsoft.VisualStudioCode"),
            AppInstalado("Spotify", "Spotify!App"),
            AppInstalado("Steam", "Valve.Steam.Client"),
            AppInstalado("Calculadora", "Microsoft.WindowsCalculator!App"),
            AppInstalado("WhatsApp", "WhatsAppDesktop!App"),
        ]
    )
    return i


@pytest.mark.parametrize(
    ("falado", "esperado"),
    [
        ("spotify", "Spotify"),
        ("Calculadora", "Calculadora"),
        ("whats app", "WhatsApp"),
        ("visual studio", "Visual Studio Code"),
        ("photoshop", None),
    ],
)
def test_busca_aproximada_de_apps(indice: IndiceApps, falado: str, esperado: str | None) -> None:
    achado = indice.buscar(falado, 80)
    assert (achado.nome if achado else None) == esperado


async def test_abrir_app_pelo_menu_iniciar_e_pelo_config(cfg, indice, monkeypatch) -> None:
    abertos: list[str] = []
    monkeypatch.setattr(apps_mod, "_abrir_app_instalado", lambda app: abertos.append(app.nome))
    monkeypatch.setattr(apps_mod, "_abrir_comando", lambda alvo: abertos.append(f"cmd:{alvo}"))
    cfg.apps.atalhos = {"vscode": "code"}
    ctx = _ctx(cfg, apps=indice)
    assert (await REGISTRO.executar("abrir_app", {"nome": "Spotify"}, ctx)).ok
    assert (await REGISTRO.executar("abrir_app", {"nome": "VSCode"}, ctx)).ok
    r = await REGISTRO.executar("abrir_app", {"nome": "programa inexistente"}, ctx)
    assert not r.ok
    assert abertos == ["Spotify", "cmd:code"]


RODANDO = ["chrome.exe", "Code.exe", "explorer.exe", "Spotify.exe", "svchost.exe", "python.exe"]


@pytest.mark.parametrize(
    ("falado", "esperado"),
    [
        ("navegador", "chrome.exe"),  # pelo mapa do config
        ("spotify", "Spotify.exe"),  # pelo nome do processo
        ("explorer", None),  # processo protegido
        ("python", None),  # o próprio Jarvis
        ("discord", None),  # não está rodando
    ],
)
def test_encontrar_processo(falado: str, esperado: str | None) -> None:
    mapa = {"navegador": "chrome.exe", "discord": "Discord.exe"}
    assert encontrar_processo(falado, mapa, RODANDO) == esperado


async def test_fechar_app_pede_confirmacao(cfg, sistema_falso, monkeypatch) -> None:
    import psutil

    class _Proc:
        def __init__(self, nome: str) -> None:
            self.info = {"name": nome}

    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [_Proc(n) for n in RODANDO])
    perguntas: list[str] = []

    async def responde_nao(pergunta: str) -> bool:
        perguntas.append(pergunta)
        return False

    r = await REGISTRO.executar(
        "fechar_app", {"nome": "Spotify"}, _ctx(cfg, confirmar=responde_nao)
    )
    assert not r.ok and sistema_falso["executar"] == []
    assert perguntas == ["Fechar Spotify? Se houver algo não salvo, o programa vai perguntar."]

    r = await REGISTRO.executar("fechar_app", {"nome": "Spotify"}, _ctx(cfg, confirmar=_sim))
    assert r.ok
    # Sem /F: o app recebe o pedido de fechar e pode perguntar se quer salvar.
    assert sistema_falso["executar"] == [["taskkill", "/IM", "Spotify.exe"]]


# ================= sistema =================


@pytest.mark.parametrize(
    ("skill", "comando"),
    [("desligar", ["shutdown", "/s", "/t", "60"]), ("reiniciar", ["shutdown", "/r", "/t", "60"])],
)
async def test_desligar_e_reiniciar_so_com_confirmacao(cfg, sistema_falso, skill, comando) -> None:
    assert not (await REGISTRO.executar(skill, {}, _ctx(cfg))).ok  # sem canal de confirmação
    assert not (await REGISTRO.executar(skill, {}, _ctx(cfg, confirmar=_nao))).ok
    assert sistema_falso["executar"] == []
    assert (await REGISTRO.executar(skill, {}, _ctx(cfg, confirmar=_sim))).ok
    assert sistema_falso["executar"] == [comando]


async def test_todas_as_acoes_de_sistema_exigem_confirmacao() -> None:
    for nome in (
        "bloquear_tela",
        "suspender",
        "reiniciar",
        "desligar",
        "fechar_app",
        "esquecer_fato",
        "descrever_tela",
    ):
        assert REGISTRO.obter(nome).requer_confirmacao, nome
    assert not REGISTRO.obter("cancelar_desligamento").requer_confirmacao


async def test_bloquear_e_cancelar(cfg, sistema_falso) -> None:
    assert (await REGISTRO.executar("bloquear_tela", {}, _ctx(cfg, confirmar=_sim))).ok
    assert sistema_falso["bloquear"] == [True]
    assert (await REGISTRO.executar("cancelar_desligamento", {}, _ctx(cfg))).ok
    assert sistema_falso["executar"] == [["shutdown", "/a"]]


# ================= memória =================


async def test_memoria_pelas_skills_e_no_prompt(cfg, banco: Banco) -> None:
    ctx = _ctx(cfg, banco)
    assert (
        await REGISTRO.executar("lembrar_fato", {"fato": "O time do usuário é o Criciúma"}, ctx)
    ).ok
    prompt = montar_prompt_sistema(cfg, [], AGORA, [f.texto for f in banco.listar_fatos()])
    assert "- O time do usuário é o Criciúma" in prompt
    assert "Içara" in prompt
    negado = await REGISTRO.executar("esquecer_fato", {"trecho": "time"}, _ctx(cfg, banco, _nao))
    assert not negado.ok and len(banco.listar_fatos()) == 1
    apagado = await REGISTRO.executar("esquecer_fato", {"trecho": "time"}, _ctx(cfg, banco, _sim))
    assert apagado.ok and banco.listar_fatos() == []


async def test_memoria_cheia(cfg, banco: Banco) -> None:
    cfg.memoria.max_fatos = 2
    ctx = _ctx(cfg, banco)
    for i in range(2):
        await REGISTRO.executar("lembrar_fato", {"fato": f"fato número {i}"}, ctx)
    assert not (await REGISTRO.executar("lembrar_fato", {"fato": "mais um"}, ctx)).ok


# ================= ditado e digitação =================


def test_eventos_de_texto_unicode() -> None:
    eventos = winapi.eventos_de_texto("ç\n😀")
    assert eventos[0] == (0, ord("ç"), winapi.KEYEVENTF_UNICODE)
    assert eventos[2] == (winapi.VK_RETURN, 0, 0)
    # Emoji fora do plano básico vira um par de surrogates (4 eventos).
    assert len(eventos) == 2 + 2 + 4


@pytest.mark.parametrize(
    ("falado", "digitado"),
    [
        ("Olá, tudo bem?", "Olá, tudo bem? "),
        ("Nova linha.", "\n"),
        ("Primeira parte. Nova linha. Segunda parte.", "Primeira parte.\nSegunda parte. "),
        ("", ""),
    ],
)
def test_preparar_ditado(falado: str, digitado: str) -> None:
    assert preparar_ditado(falado) == digitado


@pytest.mark.parametrize("frase", ["Fim do ditado.", "Jarvis, terminar ditado", "sair do ditado"])
def test_fim_do_ditado(frase: str) -> None:
    assert eh_fim_do_ditado(frase)
    assert not eh_fim_do_ditado("o fim do ditado popular é outro")


async def test_ditado_no_modo_texto_e_recusado(cfg) -> None:
    class _ControleTexto:
        nao_perturbe = False

        def definir_nao_perturbe(self, ativo: bool) -> None: ...

        def iniciar_ditado(self) -> bool:
            return False

    r = await REGISTRO.executar("iniciar_ditado", {}, _ctx(cfg, controle=_ControleTexto()))
    assert not r.ok and "modo voz" in r.mensagem


# ================= tela =================


def test_imagem_reduzida_para_visao() -> None:
    from PIL import Image

    uri = imagem_para_data_uri(Image.new("RGB", (3840, 2160), "white"))
    assert uri.startswith("data:image/jpeg;base64,")
    import base64
    import io

    reduzida = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))
    assert reduzida.size == (1280, 720)


async def test_descrever_tela_sem_confirmar_nao_captura(cfg, monkeypatch) -> None:
    from jarvis.skills import tela

    monkeypatch.setattr(tela, "capturar_imagem", lambda: pytest.fail("capturou sem confirmar"))
    r = await REGISTRO.executar("descrever_tela", {}, _ctx(cfg, confirmar=_nao))
    assert not r.ok


# ================= utilitárias e atalhos locais =================


def test_resumo_habilidades() -> None:
    assert resumo_habilidades([]) == "Por enquanto, só conversar"
    assert (
        resumo_habilidades(["info", "clima"])
        == "Posso dizer a hora e a data e dar a previsão do tempo"
    )


async def test_nao_perturbe_pela_skill(cfg) -> None:
    class _Controle:
        nao_perturbe = False

        def definir_nao_perturbe(self, ativo: bool) -> None:
            self.nao_perturbe = ativo

        def iniciar_ditado(self) -> bool:
            return True

    controle = _Controle()
    await REGISTRO.executar("nao_perturbe", {"ativar": True}, _ctx(cfg, controle=controle))
    assert controle.nao_perturbe


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        ("Aumenta o volume", IntentLocal("volume", {"acao": "aumentar"})),
        ("abaixa o som um pouco", IntentLocal("volume", {"acao": "diminuir"})),
        ("Jarvis, volume em 30%", IntentLocal("volume", {"acao": "definir", "valor": 30})),
        ("coloca o volume no 80", IntentLocal("volume", {"acao": "definir", "valor": 80})),
        ("muta", IntentLocal("volume", {"acao": "mudo"})),
        ("tira do mudo", IntentLocal("volume", {"acao": "tirar_mudo"})),
        ("pausa a música", IntentLocal("midia", {"acao": "tocar_pausar"})),
        ("próxima música", IntentLocal("midia", {"acao": "proxima"})),
        ("música anterior", IntentLocal("midia", {"acao": "anterior"})),
        ("Como está o tempo?", IntentLocal("clima", {"quando": "agora"})),
        ("vai chover amanhã?", IntentLocal("clima", {"quando": "amanha"})),
        ("O que você sabe fazer?", IntentLocal("listar_habilidades")),
        ("modo ditado", IntentLocal("iniciar_ditado")),
    ],
)
def test_novos_atalhos_locais(frase: str, esperado: IntentLocal) -> None:
    assert detectar_intent(frase, {}) == esperado


@pytest.mark.parametrize(
    "frase",
    [
        "aumenta o volume do spotify e abre o youtube",
        "como está o tempo em Lisboa",
        "pausa o download",
        "me lembra de ligar pra mãe em dez minutos",
    ],
)
def test_pedidos_complexos_continuam_indo_para_o_llm(frase: str) -> None:
    assert detectar_intent(frase, {}) is None


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        ("Repete", "repetir"),
        ("Jarvis, pode repetir?", "repetir"),
        ("Pare!", "parar"),
        ("cancela", "parar"),
        ("cancela o lembrete das três", None),
        ("para de tocar música", None),
    ],
)
def test_comandos_especiais(frase: str, esperado: str | None) -> None:
    assert detectar_comando_especial(frase) == esperado


def test_resposta_local_das_acoes() -> None:
    vol = IntentLocal("volume", {"acao": "aumentar"})
    assert resposta_local(vol, SkillResult(True, "Volume em 50%"), "senhor") == (
        "Pronto, senhor. Volume em 50%."
    )
    pausar = IntentLocal("midia", {"acao": "tocar_pausar"})
    assert resposta_local(pausar, SkillResult(True, "Pronto"), "senhor") == "Pronto, senhor."
    consulta = IntentLocal("volume", {"acao": "consultar"})
    assert resposta_local(consulta, SkillResult(True, "O volume está em 40%"), "senhor") == (
        "O volume está em 40%, senhor."
    )


async def test_repete_e_pare_no_assistente(cfg) -> None:
    provedor = ProvedorFalso("a", [[TextoParcial("A capital é Brasília, senhor.")]])
    assistente = Assistente(cfg, LLMComFallback([provedor], dormir=sem_espera))

    async def resposta(texto: str) -> str:
        return "".join([p async for p in assistente.responder(texto)])

    assert await resposta("repete") == "Ainda não disse nada, senhor."
    await resposta("qual a capital do Brasil?")
    assert await resposta("Jarvis, repete") == "A capital é Brasília, senhor."
    assert await resposta("cancela") == ""
    assert len(provedor.chamadas) == 1  # repete/cancela não gastam LLM


# ================= sessão de voz: ditado, não perturbe e lembretes =================


@pytest.fixture
def sessao(cfg, sistema_falso, banco):
    from jarvis.audio.wakeword import DetectorWakeWord
    from jarvis.core.servicos import Servicos
    from jarvis.core.voice_loop import Componentes, SessaoVoz
    from tests.test_f3 import (
        _MicrofoneFalso,
        _ModeloFalso,
        _ReprodutorFalso,
        _STTFalso,
        _TTSFalso,
        _VADFixo,
    )

    def montar(textos: list[str], notas_wake=()):
        comp = Componentes(
            microfone=_MicrofoneFalso(),
            reprodutor=_ReprodutorFalso(),
            vad_gravacao=_VADFixo(),
            vad_barge_in=_VADFixo(),
            stt=_STTFalso(textos),
            tts=_TTSFalso(),
            wake=DetectorWakeWord(_ModeloFalso(list(notas_wake)), 0.5) if notas_wake else None,
            llm=LLMComFallback([ProvedorFalso("a", [])], dormir=sem_espera),
        )
        servicos = Servicos(banco, IndiceApps(), Agendador(banco))
        return SessaoVoz(cfg, comp, servicos=servicos)

    return montar


async def test_ditado_digita_ate_o_fim(sessao, sistema_falso) -> None:
    from jarvis.core.voice_loop import Pedido

    s = sessao(["Olá, mundo.", "Nova linha.", "Fim do ditado."])
    assert s.iniciar_ditado()
    for _ in range(3):
        await s.atender(Pedido("ditado"))
        if not s._pedidos.empty():
            s._pedidos.get_nowait()
            s._pedido_pendente = False
    assert sistema_falso["digitar"] == ["Olá, mundo. ", "\n"]
    assert not s.ditado


async def test_ditado_pelo_atalho_local_comeca_a_ouvir(sessao) -> None:
    from jarvis.core.voice_loop import Pedido

    s = sessao(["modo ditado"])
    await s.atender(Pedido("atalho"))
    assert s.ditado
    assert s._pedidos.get_nowait().origem == "ditado"


async def test_nao_perturbe_desliga_a_wake_word(sessao) -> None:
    s = sessao([], notas_wake=[0.9] * 10)
    s.definir_nao_perturbe(True)
    for numero in range(1, 8):
        s.analisar_bloco(numero, np.zeros(512, np.float32))
    assert s._pedidos.empty()


async def test_lembrete_no_nao_perturbe_vira_so_notificacao(sessao, sistema_falso, banco) -> None:
    s = sessao([])
    s.definir_nao_perturbe(True)
    banco.criar_lembrete("tomar água", AGORA)
    (lembrete,) = banco.pendentes()
    await s.ao_disparar_lembrete(lembrete, atrasado=False)
    assert sistema_falso["notificar"] and "tomar água" in sistema_falso["notificar"][0]
    assert s.reprodutor.tocados == []

    s.definir_nao_perturbe(False)
    await s.ao_disparar_lembrete(lembrete, atrasado=False)
    assert s.reprodutor.tocados  # agora também falou
