"""F9: gerenciar o PC. Janelas, arquivos, organização dos Downloads, estado e configurações.

Um "Windows falso" registra as chamadas: nada abre, fecha, cola ou apaga de verdade.
Os arquivos são de verdade, numa pasta temporária que faz o papel da pasta do usuário.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from jarvis import winapi
from jarvis.brain import roteador
from jarvis.core.intents import IntentLocal, detectar_intent
from jarvis.pc import arquivos as pc
from jarvis.pc import janelas as pcj
from jarvis.pc import status
from jarvis.skills import arquivos as skill_arquivos
from jarvis.skills import computador
from jarvis.skills.arquivos import MemoriaArquivos
from jarvis.skills.base import SkillContext
from jarvis.skills.registry import REGISTRO

# ================= Windows falso =================


class WindowsFalso:
    def __init__(self) -> None:
        self.chamadas: list[tuple] = []
        self.janelas = [
            (10, "Lista de compras - Bloco de Notas", 1),
            (20, "YouTube - Google Chrome", 2),
            (30, "server.ts - DangerMap - Visual Studio Code", 3),
            (40, "Jarvis", 4),
            (50, "Windows PowerShell", 5),
        ]
        self.processos = dict(
            enumerate(
                ["notepad.exe", "chrome.exe", "code.exe", "pythonw.exe", "windowsterminal.exe"], 1
            )
        )
        self.em_foco = 10
        self.area_transferencia = ""


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> WindowsFalso:
    w = WindowsFalso()

    def registrar(nome):
        return lambda *args, **kw: w.chamadas.append((nome, *args))

    monkeypatch.setattr(winapi, "listar_janelas", lambda: list(w.janelas))
    monkeypatch.setattr(pcj, "_processo_real", lambda pid: w.processos.get(pid, ""))
    monkeypatch.setattr(winapi, "janela_em_foco", lambda: w.em_foco)
    for nome in (
        "focar_hwnd",
        "mostrar_janela",
        "encaixar_hwnd",
        "fechar_hwnd",
        "mostrar_area_de_trabalho",
        "colar",
        "mandar_para_lixeira",
        "abrir_uri",
    ):
        monkeypatch.setattr(winapi, nome, registrar(nome))

    def escrever(texto: str) -> None:
        w.area_transferencia = texto

    monkeypatch.setattr(winapi, "escrever_area_transferencia", escrever)
    monkeypatch.setattr(skill_arquivos.os, "startfile", registrar("startfile"), raising=False)
    monkeypatch.setattr(
        skill_arquivos.subprocess, "Popen", lambda argv, **kw: w.chamadas.append(("popen", *argv))
    )
    return w


class Confirmacao:
    def __init__(self, resposta: bool) -> None:
        self.resposta = resposta
        self.perguntas: list[str] = []

    async def __call__(self, pergunta: str) -> bool:
        self.perguntas.append(pergunta)
        return self.resposta


# ================= janelas =================


def test_busca_janela_pelo_programa_ou_titulo(windows) -> None:
    janelas = pcj.janelas_abertas()
    assert pcj.buscar_janela("chrome", janelas).hwnd == 20
    assert pcj.buscar_janela("o navegador", janelas).hwnd == 20
    assert pcj.buscar_janela("youtube", janelas).hwnd == 20
    assert pcj.buscar_janela("vs code", janelas).hwnd == 30
    assert pcj.buscar_janela("bloco de notas", janelas).hwnd == 10
    assert pcj.buscar_janela("janela do dangermap", janelas).hwnd == 30
    assert pcj.buscar_janela("spotify", janelas) is None
    assert [j.nome for j in janelas[:3]] == ["Bloco", "Chrome", "VS Code"]


async def test_focar_ajustar_e_encaixar(cfg, windows) -> None:
    ctx = SkillContext(cfg)
    r = await REGISTRO.executar("focar_janela", {"nome": "chrome"}, ctx)
    assert r.ok and r.mensagem == "Chrome na frente" and ("focar_hwnd", 20) in windows.chamadas
    r = await REGISTRO.executar("ajustar_janela", {"acao": "minimizar"}, ctx)  # a janela em foco
    assert r.ok and ("mostrar_janela", 10, winapi.SW_MINIMIZE) in windows.chamadas
    r = await REGISTRO.executar("ajustar_janela", {"acao": "esquerda", "nome": "vs code"}, ctx)
    assert r.ok and r.mensagem == "VS Code na metade esquerda"
    assert ("encaixar_hwnd", 30, "esquerda") in windows.chamadas
    r = await REGISTRO.executar("lado_a_lado", {"esquerda": "chrome", "direita": "code"}, ctx)
    assert r.ok and ("encaixar_hwnd", 20, "esquerda") in windows.chamadas
    r = await REGISTRO.executar("ajustar_janela", {"acao": "girar"}, ctx)
    assert not r.ok  # ação fora da lista nem chega à skill
    r = await REGISTRO.executar("focar_janela", {"nome": "spotify"}, ctx)
    assert not r.ok and "Não encontrei" in r.mensagem


async def test_fechar_janela_pede_confirmacao_e_protege_o_jarvis(cfg, windows) -> None:
    nao = Confirmacao(False)
    r = await REGISTRO.executar(
        "fechar_janela", {"nome": "chrome"}, SkillContext(cfg, confirmar=nao)
    )
    assert not r.ok and nao.perguntas == ["Fechar a janela Chrome: YouTube - Google Chrome?"]
    assert not any(c[0] == "fechar_hwnd" for c in windows.chamadas)
    sim = Confirmacao(True)
    r = await REGISTRO.executar(
        "fechar_janela", {"nome": "chrome"}, SkillContext(cfg, confirmar=sim)
    )
    assert r.ok and ("fechar_hwnd", 20) in windows.chamadas
    r = await REGISTRO.executar(
        "fechar_janela", {"nome": "jarvis"}, SkillContext(cfg, confirmar=sim)
    )
    assert not r.ok and "é minha" in r.mensagem


async def test_fechar_outras_mantem_a_atual_e_o_jarvis(cfg, windows) -> None:
    sim = Confirmacao(True)
    r = await REGISTRO.executar("fechar_outras_janelas", {}, SkillContext(cfg, confirmar=sim))
    fechadas = sorted(c[1] for c in windows.chamadas if c[0] == "fechar_hwnd")
    assert r.ok and fechadas == [20, 30, 50]  # nem o bloco de notas (atual) nem o Jarvis (40)
    assert "deixar só o Bloco" in sim.perguntas[0]


async def test_area_de_trabalho(cfg, windows) -> None:
    r = await REGISTRO.executar("mostrar_area_de_trabalho", {}, SkillContext(cfg))
    assert r.ok and windows.chamadas == [("mostrar_area_de_trabalho",)]


# ================= arquivos =================


def _criar(caminho: Path, conteudo: str = "x", idade_s: float = 3600) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(conteudo, encoding="utf-8")
    antigo = time.time() - idade_s
    os.utime(caminho, (antigo, antigo))
    return caminho


@pytest.fixture
def casa(tmp_path: Path) -> Path:
    _criar(tmp_path / "Documents" / "Curriculo Nicolas.pdf", idade_s=100)
    _criar(tmp_path / "Documents" / "TCC" / "curriculo-antigo.docx", idade_s=9000)
    _criar(tmp_path / "Downloads" / "foto praia.jpg")
    _criar(tmp_path / "Downloads" / "boleto.pdf")
    _criar(tmp_path / "Downloads" / "instalador.exe")
    _criar(tmp_path / "Downloads" / "musica.mp3")
    _criar(tmp_path / "Downloads" / "dados.xyz")
    _criar(tmp_path / "Downloads" / "baixando.crdownload")
    _criar(tmp_path / "Downloads" / "agora.png", idade_s=5)  # pode estar baixando ainda
    _criar(tmp_path / "Downloads" / "desktop.ini")
    _criar(tmp_path / "Downloads" / "Imagens" / "foto praia.jpg")  # já existe no destino
    _criar(tmp_path / "Desktop" / "node_modules" / "curriculo.js")
    return tmp_path


@pytest.fixture
def ctx_arquivos(cfg, casa: Path):
    def fazer(resposta: bool = True) -> tuple[SkillContext, Confirmacao]:
        confirmacao = Confirmacao(resposta)
        ctx = SkillContext(
            cfg, confirmar=confirmacao, pc=MemoriaArquivos(pc.pastas_do_usuario(casa))
        )
        return ctx, confirmacao

    return fazer


def test_acha_pastas_pelo_jeito_de_falar(casa: Path) -> None:
    pastas = pc.pastas_do_usuario(casa)
    assert pc.achar_pasta("a pasta de downloads", pastas)[0] == "downloads"
    assert pc.achar_pasta("Área de Trabalho", pastas)[0] == "area de trabalho"
    assert pc.achar_pasta("fotos", pastas)[0] == "imagens"
    assert pc.achar_pasta("Windows", pastas) is None


def test_procura_sem_acento_e_mais_recente_primeiro(casa: Path) -> None:
    achados = pc.procurar("currículo", pc.pastas_do_usuario(casa).values())
    assert [a.caminho.name for a in achados] == ["Curriculo Nicolas.pdf", "curriculo-antigo.docx"]


async def test_procurar_e_abrir_pelo_numero(windows, ctx_arquivos, casa) -> None:
    ctx, _ = ctx_arquivos()
    r = await REGISTRO.executar("procurar_arquivo", {"nome": "curriculo"}, ctx)
    assert r.ok and r.dados["arquivos"][0].startswith("1: Curriculo Nicolas.pdf (em Documents")
    r = await REGISTRO.executar("abrir_arquivo", {"numero": 2}, ctx)
    assert (
        r.ok
        and ("startfile", casa / "Documents" / "TCC" / "curriculo-antigo.docx") in windows.chamadas
    )
    r = await REGISTRO.executar("abrir_arquivo", {"nome": "curriculo"}, ctx)
    assert not r.ok and "Qual deles?" in r.mensagem


async def test_nunca_abre_executavel(windows, ctx_arquivos, casa) -> None:
    ctx, _ = ctx_arquivos()
    r = await REGISTRO.executar("abrir_arquivo", {"nome": "instalador"}, ctx)
    assert r.ok and "não rodo programas" in r.mensagem
    assert not any(c[0] == "startfile" for c in windows.chamadas)
    assert (
        "popen",
        "explorer.exe",
        "/select,",
        str(casa / "Downloads" / "instalador.exe"),
    ) in windows.chamadas


@pytest.mark.parametrize(
    "nome", ["app.exe", "script.py", "x.bat", "atalho.lnk", "y.ps1", "z.msi", "w.vbs"]
)
def test_extensoes_executaveis(nome: str) -> None:
    assert pc.eh_executavel(Path(nome))
    assert not pc.eh_executavel(Path("foto.jpg"))


async def test_apagar_vai_para_a_lixeira_com_confirmacao(windows, ctx_arquivos, casa) -> None:
    ctx, nao = ctx_arquivos(resposta=False)
    r = await REGISTRO.executar("apagar_arquivo", {"nome": "boleto"}, ctx)
    assert not r.ok and nao.perguntas == ["Mandar boleto.pdf (1 bytes) para a Lixeira?"]
    assert not any(c[0] == "mandar_para_lixeira" for c in windows.chamadas)
    ctx, _ = ctx_arquivos(resposta=True)
    r = await REGISTRO.executar("apagar_arquivo", {"nome": "boleto"}, ctx)
    assert r.ok and "Lixeira" in r.mensagem
    assert ("mandar_para_lixeira", str(casa / "Downloads" / "boleto.pdf")) in windows.chamadas


def test_planeja_organizacao_sem_mexer_no_que_nao_deve(casa: Path) -> None:
    plano = pc.planejar_organizacao(casa / "Downloads")
    destinos = {m.origem.name: m.destino.relative_to(casa / "Downloads").as_posix() for m in plano}
    assert destinos == {
        "boleto.pdf": "Documentos/boleto.pdf",
        "dados.xyz": "Outros/dados.xyz",
        "foto praia.jpg": "Imagens/foto praia (2).jpg",  # não sobrescreve o que já está lá
        "instalador.exe": "Instaladores/instalador.exe",
        "musica.mp3": "Audio/musica.mp3",
    }
    assert pc.resumir_plano(plano).count("1 para") == 5


async def test_organiza_e_desfaz(windows, ctx_arquivos, casa, monkeypatch, tmp_path) -> None:
    registro = tmp_path / "registro.json"
    monkeypatch.setattr(skill_arquivos, "REGISTRO_ORGANIZACAO", registro)
    downloads = casa / "Downloads"
    ctx, nao = ctx_arquivos(resposta=False)
    r = await REGISTRO.executar("organizar_downloads", {}, ctx)
    assert (
        not r.ok
        and "Vou mover 5 arquivos" in nao.perguntas[0]
        and (downloads / "boleto.pdf").exists()
    )

    ctx, _ = ctx_arquivos(resposta=True)
    r = await REGISTRO.executar("organizar_downloads", {}, ctx)
    assert r.ok and r.mensagem.startswith("Organizei 5 arquivos")
    assert (downloads / "Documentos" / "boleto.pdf").exists()
    assert (downloads / "Imagens" / "foto praia.jpg").exists() and (
        downloads / "Imagens" / "foto praia (2).jpg"
    ).exists()
    assert (downloads / "baixando.crdownload").exists() and (downloads / "agora.png").exists()

    r = await REGISTRO.executar("desfazer_organizacao", {}, ctx)
    assert r.ok and r.mensagem.startswith("5 arquivos voltaram")
    assert (downloads / "boleto.pdf").exists() and not (downloads / "Documentos").exists()
    assert (downloads / "Imagens" / "foto praia.jpg").exists()  # o que já estava lá fica
    r = await REGISTRO.executar("desfazer_organizacao", {}, ctx)
    assert not r.ok and "Não há organização" in r.mensagem


def test_tamanho_legivel() -> None:
    assert pc.tamanho_legivel(500) == "500 bytes"
    assert pc.tamanho_legivel(1536) == "1,5 KB"
    assert pc.tamanho_legivel(250 * (1 << 20)) == "250 MB"


# ================= estado do PC e configurações =================


def test_frases_do_estado() -> None:
    estado = status.Estado(
        cpu=12, ram_usada_gb=14.2, ram_total_gb=16, disco_livre_gb=8.5, disco_total_gb=476,
        bateria=None, na_tomada=None, ligado_ha_s=3 * 3600 + 60,
    )  # fmt: skip
    frase = status.frase_estado(estado)
    assert frase.startswith("Processador em 12 por cento; memória com 14 de 16 gigas")
    assert "disco C com 8,5 gigas livres" in frase and frase.endswith("Ligado há 3 horas.")
    assert status.alertas(estado) == [
        "a memória está quase cheia",
        "o disco C está com menos de 10 por cento livre",
    ]
    consumo = [status.Consumo("chrome.exe", 2400, 30, 25), status.Consumo("pythonw.exe", 900, 1, 2)]
    assert status.frase_consumo(consumo) == (
        "chrome com 2,4 giga, 30 por cento do processador; o próprio Jarvis (Python) com 900 mega"
    )


async def test_configuracoes_so_da_lista(cfg, windows) -> None:
    r = await REGISTRO.executar("abrir_configuracao", {"pagina": "bluetooth"}, SkillContext(cfg))
    assert r.ok and windows.chamadas == [("abrir_uri", "ms-settings:bluetooth")]
    r = await REGISTRO.executar(
        "abrir_configuracao", {"pagina": "ms-settings:x"}, SkillContext(cfg)
    )
    assert not r.ok and len(windows.chamadas) == 1
    assert all(u.startswith("ms-settings:") for u in computador.PAGINAS.values())


async def test_copiar_e_colar_mas_nunca_em_terminal(cfg, windows) -> None:
    ctx = SkillContext(cfg)
    r = await REGISTRO.executar("copiar_texto", {"texto": "Olá, mundo"}, ctx)
    assert (
        r.ok and windows.area_transferencia == "Olá, mundo" and ("colar",) not in windows.chamadas
    )
    r = await REGISTRO.executar("copiar_texto", {"texto": "Hello", "colar": True}, ctx)
    assert r.ok and r.mensagem == "Texto colado" and ("colar",) in windows.chamadas
    windows.chamadas.clear()
    windows.em_foco = 50  # PowerShell na frente
    r = await REGISTRO.executar("copiar_texto", {"texto": "rm -rf /", "colar": True}, ctx)
    assert r.ok and "não colo em terminal" in r.mensagem and ("colar",) not in windows.chamadas


# ================= atalhos e roteador =================


@pytest.mark.parametrize(
    ("frase", "skill", "args"),
    [
        ("mostra a área de trabalho", "mostrar_area_de_trabalho", {}),
        ("minimiza tudo", "mostrar_area_de_trabalho", {}),
        ("abre a pasta de downloads", "abrir_pasta", {"pasta": "downloads"}),
        ("abre meus documentos", "abrir_pasta", {"pasta": "documentos"}),
        ("muda para o chrome", "focar_janela", {"nome": "chrome"}),
        ("minimiza isso", "ajustar_janela", {"acao": "minimizar"}),
        ("maximiza o spotify", "ajustar_janela", {"acao": "maximizar", "nome": "spotify"}),
        ("joga o chrome pra esquerda", "ajustar_janela", {"acao": "esquerda", "nome": "chrome"}),
        ("joga pra direita", "ajustar_janela", {"acao": "direita"}),
        ("como está o pc?", "estado_do_pc", {}),
        ("por que o computador está lento?", "programas_pesados", {}),
        ("abre as configurações de bluetooth", "abrir_configuracao", {"pagina": "bluetooth"}),
        ("organiza os downloads", "organizar_downloads", {}),
        ("desfaz a organização", "desfazer_organizacao", {}),
        (
            "coloca o chrome e o vs code lado a lado",
            "lado_a_lado",
            {"esquerda": "chrome", "direita": "vs code"},
        ),
    ],
)
def test_atalhos_locais_do_pc(cfg, frase, skill, args) -> None:
    assert detectar_intent(frase, cfg.web.favoritos) == IntentLocal(skill, args)


def test_configuracao_desconhecida_vai_para_o_llm(cfg) -> None:
    assert detectar_intent("abre as configurações de foguete", cfg.web.favoritos) is None


@pytest.mark.parametrize(
    ("frase", "categoria"),
    [
        ("coloca o chrome e o vs code lado a lado", "janelas"),
        ("acha o meu currículo", "arquivos"),
        ("apaga o boleto da pasta downloads", "arquivos"),
        ("traduz o texto que eu copiei e cola", "computador"),
        ("quanto de memória o computador está usando", "computador"),
    ],
)
def test_roteador_do_pc(frase: str, categoria: str) -> None:
    assert categoria in roteador.categorias_do_texto(frase)


def test_lembrete_nao_puxa_ferramentas_do_pc() -> None:
    assert (
        roteador.categorias_do_texto("me lembra de ligar pra minha mãe") & {"janelas", "computador"}
        == set()
    )


async def test_fechar_app_da_store_fecha_pela_janela(cfg, windows, monkeypatch) -> None:
    import psutil

    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [])
    windows.janelas.append((60, "Calculadora", 6))
    windows.processos[6] = "applicationframehost.exe"
    sim = Confirmacao(True)
    r = await REGISTRO.executar(
        "fechar_app", {"nome": "calculadora"}, SkillContext(cfg, confirmar=sim)
    )
    assert r.ok and ("fechar_hwnd", 60) in windows.chamadas
    r = await REGISTRO.executar("fechar_app", {"nome": "jarvis"}, SkillContext(cfg, confirmar=sim))
    assert not r.ok
