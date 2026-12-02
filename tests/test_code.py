"""Spike CODE: workspace confinado, conflitos, propostas com backup, agente e terminal.

Tudo roda num workspace de demonstração numa pasta temporária (nunca nos projetos reais).
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jarvis.api import code as modulo_code
from jarvis.api.armazem import Armazem
from jarvis.api.servidor import Estado, criar_app
from jarvis.api.workspace import CaminhoInvalido, Conflito, Workspace, validar_raiz, versao_de
from jarvis.brain.llm import ChamadasFerramenta, LLMComFallback, TextoParcial, ToolCall
from jarvis.core.assistant import Assistente
from jarvis.dev.programador import Resposta
from jarvis.dev.servico import ServicoDev
from tests.conftest import ProvedorFalso, sem_espera

TOKEN = "token-code"


def _criar(caminho: Path, texto: str) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(texto.encode("utf-8"))
    return caminho


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    raiz = tmp_path / "loja-demo"
    _criar(raiz / "src" / "carrinho.py", "def total(itens):\n    return sum(itens)\n")
    _criar(raiz / "README.md", "# Loja\n")
    _criar(raiz / ".env", "SENHA=nao\n")
    _criar(raiz / ".git" / "HEAD", "ref: refs/heads/main\n")
    _criar(raiz / "node_modules" / "lib" / "index.js", "lixo\n")
    return raiz


@pytest.fixture
def ws(demo: Path, tmp_path: Path) -> Workspace:
    lixeira: list[str] = []
    area = Workspace(demo, tmp_path / "backups", lixeira.append)
    area.lixeira_usada = lixeira  # type: ignore[attr-defined]
    return area


# ================= workspace =================


def test_raiz_nao_pode_ser_disco_sistema_ou_home(tmp_path: Path) -> None:
    for ruim in (
        "C:\\",
        os.environ.get("SYSTEMROOT", "C:\\Windows"),
        str(Path.home()),
        "relativo/x",
    ):
        with pytest.raises(CaminhoInvalido):
            validar_raiz(ruim)
    assert validar_raiz(tmp_path) == tmp_path.resolve()


@pytest.mark.parametrize(
    "ruim", ["../fora.txt", "src/../../fora.txt", "C:/Windows/win.ini", "/etc/x"]
)
def test_nada_sai_da_pasta_do_projeto(ws: Workspace, ruim: str) -> None:
    with pytest.raises(CaminhoInvalido):
        ws.resolver(ruim, deve_existir=False)


def test_arvore_esconde_git_e_marca_pastas_pesadas(ws: Workspace) -> None:
    itens = {i.nome: i for i in ws.listar()}
    assert ".git" not in itens
    assert itens["node_modules"].pesada and not itens["src"].pesada
    assert [i.nome for i in ws.listar()][:2] == ["node_modules", "src"]  # pastas primeiro


def test_ler_salvar_e_conflito(ws: Workspace, demo: Path) -> None:
    lido = ws.ler("src/carrinho.py")
    assert lido["linguagem"] == "python" and lido["conteudo"].startswith("def total")
    nova = ws.salvar("src/carrinho.py", "x = 1\n", lido["versao"])
    assert (demo / "src" / "carrinho.py").read_text(
        encoding="utf-8"
    ) == "x = 1\n" and nova == versao_de(b"x = 1\n")
    # Alguém mudou o arquivo por fora: salvar com a versão antiga não sobrescreve.
    _criar(demo / "src" / "carrinho.py", "mudado por fora\n")
    with pytest.raises(Conflito):
        ws.salvar("src/carrinho.py", "minha versão\n", nova)
    assert (demo / "src" / "carrinho.py").read_text(encoding="utf-8") == "mudado por fora\n"
    with pytest.raises(Conflito):  # sem ter lido, não sobrescreve arquivo existente
        ws.salvar("README.md", "x", None)


def test_binario_e_grande_nao_abrem(ws: Workspace, demo: Path) -> None:
    (demo / "img.png").write_bytes(b"\x89PNG\x00\x00")
    assert (
        ws.ler("img.png")["conteudo"] is None and ws.ler("img.png")["motivo"] == "arquivo binário"
    )


def test_criar_renomear_e_excluir_para_a_lixeira(ws: Workspace, demo: Path) -> None:
    ws.criar("src/utils", "pasta")
    ws.criar("src/utils/datas.py", "arquivo")
    with pytest.raises(FileExistsError):
        ws.criar("src/utils/datas.py", "arquivo")
    ws.renomear("src/utils/datas.py", "src/utils/tempo.py")
    assert (demo / "src" / "utils" / "tempo.py").exists()
    ws.excluir("src/utils/tempo.py")
    assert ws.lixeira_usada == [str(demo / "src" / "utils" / "tempo.py")]  # type: ignore[attr-defined]
    with pytest.raises(CaminhoInvalido):
        ws.excluir("")


def test_busca_por_nome_e_texto_ignora_pesadas(ws: Workspace) -> None:
    assert ws.buscar_nomes("carr") == ["src/carrinho.py"]
    assert ws.buscar_texto("sum(") == [
        {"caminho": "src/carrinho.py", "linha": 2, "texto": "return sum(itens)"}
    ]
    assert ws.buscar_texto("lixo") == []  # node_modules fica de fora


def test_proposta_aceita_guarda_backup(ws: Workspace, demo: Path, tmp_path: Path) -> None:
    proposta = ws.propor(
        "src/carrinho.py", "def total(itens):\n    return sum(itens) * 2\n", "dobra"
    )
    assert proposta.estado == "pendente" and proposta.original.startswith("def total")
    assert (
        (demo / "src" / "carrinho.py").read_text(encoding="utf-8").endswith("sum(itens)\n")
    )  # nada gravado ainda
    aceita = ws.aceitar(proposta.id)
    assert aceita.estado == "aceita" and (demo / "src" / "carrinho.py").read_text(
        encoding="utf-8"
    ).endswith("* 2\n")
    assert (
        Path(aceita.backup).read_text(encoding="utf-8")
        == "def total(itens):\n    return sum(itens)\n"
    )
    assert Path(aceita.backup).is_relative_to(tmp_path / "backups")


def test_proposta_rejeitada_nao_mexe_em_nada(ws: Workspace, demo: Path) -> None:
    antes = (demo / "src" / "carrinho.py").read_text(encoding="utf-8")
    proposta = ws.propor("src/carrinho.py", "outro\n", "x")
    assert ws.rejeitar(proposta.id).estado == "rejeitada"
    assert ws.aceitar(proposta.id).estado == "rejeitada"  # não volta a valer
    assert (demo / "src" / "carrinho.py").read_text(encoding="utf-8") == antes


def test_proposta_vira_conflito_se_o_arquivo_mudou(ws: Workspace, demo: Path) -> None:
    proposta = ws.propor("src/carrinho.py", "da IA\n", "x")
    _criar(demo / "src" / "carrinho.py", "editado por você\n")
    assert ws.aceitar(proposta.id).estado == "conflito"
    assert (demo / "src" / "carrinho.py").read_text(encoding="utf-8") == "editado por você\n"


def test_proposta_de_arquivo_novo(ws: Workspace, demo: Path) -> None:
    proposta = ws.propor("src/cupom.py", "CUPOM = 10\n", "novo")
    assert proposta.original is None and proposta.para_json()["novo_arquivo"]
    assert ws.aceitar(proposta.id).estado == "aceita"
    assert (demo / "src" / "cupom.py").read_text(encoding="utf-8") == "CUPOM = 10\n"


# ================= API e agente =================


class ProgramadorFalso:
    def __init__(self) -> None:
        self.pedidos: list[tuple] = []

    async def alterar(self, caminho, codigo, pedido, contexto):
        self.pedidos.append(("alterar", caminho, pedido, contexto))
        return Resposta(
            "Agora soma com desconto.",
            [(caminho, codigo.replace("sum(itens)", "sum(itens) * 0.9"))],
        )

    async def escrever(self, pedido, contexto, caminho, com_testes):
        self.pedidos.append(("escrever", caminho, pedido))
        return Resposta("Arquivo de cupons.", [(caminho, "CUPONS = {}\n")])


@pytest.fixture
def servidor(cfg, demo: Path, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(modulo_code, "PASTA_BACKUPS", tmp_path / "backups")

    def fazer(roteiro: list):
        provedor = ProvedorFalso("falso", roteiro)
        llm = LLMComFallback([provedor], dormir=sem_espera)
        dev = ServicoDev(cfg.programacao, titulos=lambda: [])
        dev._programador = ProgramadorFalso()

        def criar_assistente(registro, confirmar, canal="chat", contexto_extra=None):
            return Assistente(
                cfg, llm, registro=registro, confirmar=confirmar,
                servicos={"dev": dev}, canal=canal, contexto_extra=contexto_extra,
            )  # fmt: skip

        from jarvis.skills.registry import REGISTRO

        lixeira: list[str] = []
        estado = Estado(
            cfg, TOKEN, Armazem(tmp_path / "s.db"), criar_assistente, REGISTRO, llm,
            dev=dev, lixeira=lixeira.append,
        )  # fmt: skip
        cliente = TestClient(criar_app(estado, pasta_interface=None))
        cliente.headers["Authorization"] = f"Bearer {TOKEN}"
        ws_id = cliente.post("/api/code/workspaces", json={"caminho": str(demo)}).json()["id"]
        return cliente, ws_id, provedor, dev._programador

    return fazer


def test_rotas_de_arquivo(servidor, demo: Path) -> None:
    cliente, ws_id, _, _ = servidor([])
    nomes = [i["nome"] for i in cliente.get(f"/api/code/{ws_id}/arvore").json()]
    assert nomes == ["node_modules", "src", ".env", "README.md"]
    lido = cliente.get(f"/api/code/{ws_id}/arquivo", params={"caminho": "README.md"}).json()
    corpo = {"caminho": "README.md", "conteudo": "# Loja nova\n", "versao": lido["versao"]}
    assert cliente.put(f"/api/code/{ws_id}/arquivo", json=corpo).status_code == 200
    assert cliente.put(f"/api/code/{ws_id}/arquivo", json=corpo).status_code == 409  # versão velha
    fora = cliente.get(f"/api/code/{ws_id}/arquivo", params={"caminho": "../x"})
    assert fora.status_code == 400
    assert cliente.post("/api/code/workspaces", json={"caminho": "C:\\"}).status_code == 400
    assert cliente.get("/api/code/naoexiste/arvore").status_code == 404


def _ws(cliente):
    return cliente.websocket_connect("/ws/chat")


def _conversar(cliente, mensagem: dict) -> list[dict]:
    eventos = []
    with _ws(cliente) as conexao:
        conexao.send_json({"tipo": "autenticar", "token": TOKEN})
        conexao.receive_json()
        conexao.send_json(mensagem)
        while True:
            evento = conexao.receive_json()
            eventos.append(evento)
            if evento["tipo"] in ("fim", "erro"):
                return eventos


def test_agente_propoe_e_voce_aceita(servidor, demo: Path) -> None:
    chamada = ToolCall(
        "c1", "propor_alteracao", '{"caminho": "src/carrinho.py", "pedido": "10% de desconto"}'
    )
    cliente, ws_id, provedor, _programador = servidor(
        [[ChamadasFerramenta([chamada])], [TextoParcial("Preparei a proposta, senhor.")]]
    )
    eventos = _conversar(
        cliente,
        {"tipo": "enviar", "canal": "code", "workspace": ws_id, "modo": "assistido",
         "texto": "dá 10% de desconto no total", "contexto": ["README.md", ".env"]},
    )  # fmt: skip
    assert eventos[-1]["tipo"] == "fim"
    assert (
        (demo / "src" / "carrinho.py").read_text(encoding="utf-8").endswith("sum(itens)\n")
    )  # nada gravado
    proposta = cliente.get(f"/api/code/{ws_id}/propostas").json()[0]
    assert proposta["caminho"] == "src/carrinho.py" and "* 0.9" in proposta["novo"]
    # O agente viu o projeto, o anexo pedido e NUNCA o .env, mesmo anexado.
    sistema = provedor.chamadas[0][0]["content"]
    assert "Spike CODE" in sistema and "--- README.md" in sistema and "SENHA" not in sistema
    assert (
        cliente.post(f"/api/code/{ws_id}/propostas/{proposta['id']}/aceitar").json()["estado"]
        == "aceita"
    )
    assert (demo / "src" / "carrinho.py").read_text(encoding="utf-8").endswith("* 0.9\n")
    conversas = cliente.get(f"/api/code/{ws_id}/conversas").json()
    assert len(conversas) == 1 and cliente.get("/api/conversas").json() == []  # fora da sidebar


def test_modo_consulta_nao_propoe(servidor) -> None:
    chamada = ToolCall(
        "c1", "propor_alteracao", '{"caminho": "src/carrinho.py", "pedido": "x y z"}'
    )
    cliente, ws_id, _, programador = servidor(
        [[ChamadasFerramenta([chamada])], [TextoParcial("Ok.")]]
    )
    eventos = _conversar(
        cliente,
        {
            "tipo": "enviar",
            "canal": "code",
            "workspace": ws_id,
            "modo": "consulta",
            "texto": "muda",
        },
    )
    fim = next(e for e in eventos if e["tipo"] == "ferramenta" and e["estado"] == "fim")
    assert fim["ok"] is False and "Consulta" in fim["mensagem"]
    assert programador.pedidos == [] and cliente.get(f"/api/code/{ws_id}/propostas").json() == []


def test_agente_nunca_le_segredo(servidor) -> None:
    chamada = ToolCall("c1", "ler_arquivo", '{"caminho": ".env"}')
    cliente, ws_id, _, _ = servidor([[ChamadasFerramenta([chamada])], [TextoParcial("Não li.")]])
    eventos = _conversar(
        cliente, {"tipo": "enviar", "canal": "code", "workspace": ws_id, "texto": "lê o .env"}
    )
    fim = next(e for e in eventos if e["tipo"] == "ferramenta" and e["estado"] == "fim")
    assert fim["ok"] is False and "senhas" in fim["mensagem"]


def test_code_sem_projeto_aberto_avisa(servidor) -> None:
    cliente, _, _, _ = servidor([])
    eventos = _conversar(
        cliente, {"tipo": "enviar", "canal": "code", "workspace": "x", "texto": "oi"}
    )
    assert eventos[-1] == {"tipo": "erro", "detalhe": "Abra um projeto no Spike CODE antes."}


# ================= terminal (de verdade, com cmd) =================


def test_terminal_roda_no_projeto(servidor, demo: Path) -> None:
    cliente, ws_id, _, _ = servidor([])
    with cliente.websocket_connect("/ws/terminal") as terminal:
        terminal.send_json(
            {
                "tipo": "autenticar",
                "token": TOKEN,
                "workspace": ws_id,
                "shell": "cmd",
                "cols": 80,
                "rows": 20,
            }
        )
        pronto = terminal.receive_json()
        assert pronto["tipo"] == "pronto" and pronto["pasta"] == str(demo.resolve())
        terminal.send_json({"tipo": "entrada", "dados": "echo spike-ok-%CD%\r\n"})
        saida = ""
        for _ in range(200):
            evento = terminal.receive_json()
            saida += evento.get("dados", "")
            if f"spike-ok-{demo.resolve()}" in saida:
                break
        assert f"spike-ok-{demo.resolve()}" in saida


def test_terminal_sem_token_fecha(servidor) -> None:
    from starlette.websockets import WebSocketDisconnect

    cliente, ws_id, _, _ = servidor([])
    with (
        cliente.websocket_connect("/ws/terminal") as terminal,
        contextlib.suppress(WebSocketDisconnect),
    ):
        terminal.send_json({"tipo": "autenticar", "token": "errado", "workspace": ws_id})
        with pytest.raises(WebSocketDisconnect):
            terminal.receive_json()
