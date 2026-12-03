"""Brakion CODE: workspace confinado, conflitos, propostas com backup, agente e terminal.

Tudo roda num workspace de demonstração numa pasta temporária (nunca nos projetos reais).
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jarvis.api import code as modulo_code
from jarvis.api.agente import (
    AssistenteCode,
    comandos_da_resposta,
    compactar,
    conferir_rascunho,
    desescapar,
    problemas_novos,
    trocar_trecho,
)
from jarvis.api.armazem import Armazem
from jarvis.api.servidor import Estado, criar_app
from jarvis.api.workspace import CaminhoInvalido, Conflito, Workspace, validar_raiz, versao_de
from jarvis.brain.llm import ChamadasFerramenta, LLMComFallback, TextoParcial, ToolCall
from jarvis.dev.servico import ServicoDev
from jarvis.dev.sintaxe import TYPESCRIPT, erros_de_sintaxe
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


@pytest.fixture
def servidor(cfg, demo: Path, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(modulo_code, "PASTA_BACKUPS", tmp_path / "backups")
    monkeypatch.setattr(modulo_code, "PASTA_RASCUNHOS", tmp_path / "rascunhos")

    def fazer(roteiro: list):
        provedor = ProvedorFalso("falso", roteiro)
        llm = LLMComFallback([provedor], dormir=sem_espera)
        dev = ServicoDev(cfg.programacao, titulos=lambda: [])

        def criar_assistente(registro, confirmar, canal="chat", contexto_extra=None):
            return AssistenteCode(
                cfg, llm, registro=registro, confirmar=confirmar, dormir=sem_espera,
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
        return cliente, ws_id, provedor

    return fazer


def test_rotas_de_arquivo(servidor, demo: Path) -> None:
    cliente, ws_id, _ = servidor([])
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


def _chamar(nome: str, id_: str = "c1", **argumentos) -> ChamadasFerramenta:
    return ChamadasFerramenta([ToolCall(id_, nome, json.dumps(argumentos))])


def _pedir(ws_id: str, texto: str, **extras) -> dict:
    return {
        "tipo": "enviar", "canal": "code", "workspace": ws_id, "texto": texto, **extras,
    }  # fmt: skip


def test_agente_propoe_e_voce_aceita(servidor, demo: Path) -> None:
    edicao = _chamar(
        "editar_arquivo", caminho="src/carrinho.py", trecho="sum(itens)", por="sum(itens) * 0.9"
    )
    cliente, ws_id, provedor = servidor([[edicao], [TextoParcial("Preparei, senhor.")]])
    eventos = _conversar(
        cliente,
        _pedir(ws_id, "dá 10% de desconto no total", modo="assistido",
               contexto=["README.md", ".env"]),
    )  # fmt: skip
    assert eventos[-1]["tipo"] == "fim"
    arquivo = demo / "src" / "carrinho.py"
    assert arquivo.read_text(encoding="utf-8").endswith("sum(itens)\n")  # nada gravado
    proposta = cliente.get(f"/api/code/{ws_id}/propostas").json()[0]
    assert proposta["caminho"] == "src/carrinho.py" and "* 0.9" in proposta["novo"]
    # O agente viu o projeto, o anexo pedido e NUNCA o .env, mesmo anexado.
    sistema = provedor.chamadas[0][0]["content"]
    assert "Brakion CODE" in sistema and "--- README.md" in sistema and "SENHA" not in sistema
    aceita = cliente.post(f"/api/code/{ws_id}/propostas/{proposta['id']}/aceitar").json()
    assert aceita["estado"] == "aceita"
    assert arquivo.read_text(encoding="utf-8").endswith("* 0.9\n")
    conversas = cliente.get(f"/api/code/{ws_id}/conversas").json()
    assert len(conversas) == 1 and cliente.get("/api/conversas").json() == []  # fora da sidebar


def test_modo_consulta_nao_propoe(servidor) -> None:
    chamada = _chamar("escrever_arquivo", caminho="x.py", conteudo="x = 1")
    cliente, ws_id, _ = servidor([[chamada], [TextoParcial("Ok.")]])
    eventos = _conversar(cliente, _pedir(ws_id, "muda", modo="consulta"))
    fim = next(e for e in eventos if e["tipo"] == "ferramenta" and e["estado"] == "fim")
    assert fim["ok"] is False and "Consulta" in fim["mensagem"]
    assert cliente.get(f"/api/code/{ws_id}/propostas").json() == []


def test_agente_constroi_varios_arquivos_no_rascunho_com_plano(servidor, demo: Path) -> None:
    roteiro = [
        [_chamar("definir_plano", etapas=["criar módulo", "usar módulo"])],
        [
            ChamadasFerramenta(
                [
                    ToolCall("a", "escrever_arquivo", json.dumps(
                        {"caminho": "src/desconto.py", "conteudo": "D = 0.9\n"})),
                    ToolCall("b", "ler_arquivo", json.dumps({"caminho": "src/desconto.py"})),
                ]
            )
        ],
        [_chamar("editar_arquivo", caminho="src/desconto.py", trecho="0.9", por="0.8")],
        [TextoParcial("Pronto.")],  # parou cedo: o laço lembra que o plano tem etapas
        [_chamar("concluir_etapa", numeros=[1, 2])],
        [_chamar("sugerir_comandos", comandos=[
            {"comando": "pytest", "motivo": "testar"}, {"comando": "a\nb", "motivo": "x"}])],
        [TextoParcial("Preparei o desconto.")],
    ]  # fmt: skip
    cliente, ws_id, provedor = servidor(roteiro)
    eventos = _conversar(cliente, _pedir(ws_id, "cria desconto"))
    assert eventos[-1]["mensagem"]["conteudo"] == "Preparei o desconto."
    lido = next(e for e in eventos if e.get("nome") == "ler_arquivo" and e["estado"] == "fim")
    assert lido["ok"] and "pendente" in lido["mensagem"]  # o agente vê o próprio rascunho
    assert not (demo / "src" / "desconto.py").exists()
    propostas = cliente.get(f"/api/code/{ws_id}/propostas").json()
    assert len(propostas) == 1 and "0.8" in propostas[0]["novo"]  # edições juntam na mesma
    rascunho = cliente.get(f"/api/code/{ws_id}/rascunho").json()
    assert [e["feita"] for e in rascunho["plano"]] == [True, True]
    # Comando com quebra de linha executaria ao colar: recusado.
    assert [c["comando"] for c in rascunho["comandos"]] == ["pytest"]
    assert any("etapas abertas" in str(m.get("content")) for m in provedor.chamadas[4])

    aceitas = cliente.post(f"/api/code/{ws_id}/propostas/aceitar-todas").json()
    assert [p["estado"] for p in aceitas] == ["aceita"]
    assert (demo / "src" / "desconto.py").exists()


def test_agente_avisado_de_erro_de_sintaxe_sem_executar(servidor) -> None:
    ruim = _chamar("escrever_arquivo", caminho="src/x.py", conteudo="def f(:\n")
    cliente, ws_id, _ = servidor([[ruim], [TextoParcial("Ok.")]])
    eventos = _conversar(cliente, _pedir(ws_id, "cria"))
    fim = next(e for e in eventos if e["tipo"] == "ferramenta" and e["estado"] == "fim")
    assert fim["ok"] is False and "SINTAXE" in fim["mensagem"]


@pytest.mark.parametrize(
    "caminho",
    [".env", ".git/hooks/pre-commit", "instalar.bat", "x.ps1", "../fora.py", "node_modules/a.js",
     "credentials.json"],
)  # fmt: skip
def test_agente_nao_propoe_em_lugar_perigoso(servidor, caminho: str) -> None:
    cliente, ws_id, _ = servidor(
        [[_chamar("escrever_arquivo", caminho=caminho, conteudo="x")], [TextoParcial("Ok.")]]
    )
    eventos = _conversar(cliente, _pedir(ws_id, "cria"))
    fim = next(e for e in eventos if e["tipo"] == "ferramenta" and e["estado"] == "fim")
    assert fim["ok"] is False and cliente.get(f"/api/code/{ws_id}/propostas").json() == []


def test_tarefa_do_projeto_sempre_pede_confirmacao() -> None:
    from jarvis.skills.registry import descobrir_skills

    descobrir_skills()
    assert modulo_code.registro_code().obter("rodar_tarefa").requer_confirmacao is True


def test_agente_espera_quando_os_modelos_estao_no_limite(servidor) -> None:
    from jarvis.brain.llm import LLMErroTransitorio

    cliente, ws_id, _ = servidor(
        [LLMErroTransitorio("429"), LLMErroTransitorio("429"), [TextoParcial("Voltei.")]]
    )
    eventos = _conversar(cliente, _pedir(ws_id, "oi"))
    assert any(e["tipo"] == "status" and "limite" in e["texto"] for e in eventos)
    assert eventos[-1]["mensagem"]["conteudo"] == "Voltei."


def test_desfazer_o_ultimo_lote(ws: Workspace, demo: Path) -> None:
    ws.propor("src/carrinho.py", "a = 1\n", "")
    ws.propor("novo.py", "b = 2\n", "")
    ws.aceitar_todas()
    assert ws.pode_desfazer() == 2
    _criar(demo / "novo.py", "mexi depois\n")
    resultado = ws.desfazer_lote()
    assert resultado == {"voltaram": ["src/carrinho.py"], "mantidos": ["novo.py"]}
    assert "def total" in (demo / "src" / "carrinho.py").read_text(encoding="utf-8")
    assert ws.pode_desfazer() == 0
    with pytest.raises(KeyError):
        ws.desfazer_lote()


def test_rascunho_sobrevive_a_um_reinicio(demo: Path, tmp_path: Path) -> None:
    estado = tmp_path / "code" / "x.json"
    area = Workspace(demo, tmp_path / "b", None, estado)
    area.definir_plano(["um"])
    area.propor("novo.py", "x = 1\n", "novo")
    outra = Workspace(demo, tmp_path / "b", None, estado)
    assert outra.plano == [{"texto": "um", "feita": False}]
    assert outra.ler_virtual("novo.py")["conteudo"] == "x = 1\n"
    assert outra.aceitar_todas()[0].estado == "aceita"
    estado.write_text("{estragado", encoding="utf-8")
    assert Workspace(demo, tmp_path / "b", None, estado).plano == []


def test_aceite_interrompido_pode_ser_repetido(ws: Workspace, demo: Path) -> None:
    ws.propor("README.md", "# Nova\n", "")
    _criar(demo / "README.md", "# Nova\n")  # gravado, mas o app caiu antes de registrar
    assert [p.estado for p in ws.aceitar_todas()] == ["aceita"]


def test_exclusao_proposta(ws: Workspace, demo: Path) -> None:
    ws.propor("README.md", "", "Excluir", excluir=True)
    assert "README.md" not in ws.arquivos_virtuais()
    with pytest.raises(FileNotFoundError):
        ws.ler_virtual("README.md")
    ws.aceitar_todas()
    assert ws.lixeira_usada == [str(demo / "README.md")]  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("texto", "trecho", "por", "todas", "esperado"),
    [
        ("a\nb\n", "b", "c", False, "a\nc\n"),
        ("a\r\nb\r\n", "a\nb", "x\ny", False, "x\r\ny\r\n"),
        ("a  \nb\n", "a\nb", "z", False, "z\n"),  # espaço sobrando no fim da linha
        ("a a", "a", "b", True, "b b"),
        ("a a", "a", "b", False, None),
        ("a", "zzz", "b", False, None),
    ],
)
def test_trocar_trecho(texto, trecho, por, todas, esperado) -> None:
    assert trocar_trecho(texto, trecho, por, todas)[0] == esperado


@pytest.mark.parametrize(
    ("nome", "bom", "ruim"),
    [
        ("a.py", "x = 1\n", "x ="),
        ("a.json", "{}", "{"),
        ("a.yml", "a: 1", "a: [1"),
        ("a.tsx", "export const A = () => <b>oi</b>;", "export const A = () => <b>oi;"),
    ],
)
def test_sintaxe(nome: str, bom: str, ruim: str) -> None:
    if nome.endswith("tsx") and (shutil.which("node") is None or not TYPESCRIPT.is_dir()):
        pytest.skip("sem Node/TypeScript")
    assert erros_de_sintaxe(nome, bom) == [] and erros_de_sintaxe(nome, ruim) != []


precisa_ts = pytest.mark.skipif(
    shutil.which("node") is None or not TYPESCRIPT.is_dir(), reason="sem Node/TypeScript"
)


@precisa_ts
def test_verificar_o_rascunho_inteiro_sem_executar(ws: Workspace, demo: Path) -> None:
    pacote = {"dependencies": {"express": "5"}, "devDependencies": {"vite": "8", "typescript": "5"}}
    opcoes = {"strict": True, "noUnusedLocals": True, "module": "esnext"}
    opcoes["moduleResolution"] = "bundler"
    ws.propor("package.json", json.dumps(pacote), "")
    ws.propor("tsconfig.json", json.dumps({"compilerOptions": opcoes, "include": ["src"]}), "")
    ws.propor("src/a.ts", "export const a = 1;\n", "")
    linhas = [
        'import { a, z } from "./a";',
        'import x from "./naoexiste";',
        'import e from "express";',
        'import r from "react";',
        "export const b: number = a;",
        "console.log(x, e);",
    ]
    ws.propor("src/b.ts", "\n".join(linhas) + "\n", "")
    problemas = "\n".join(conferir_rascunho(ws))
    assert "'z'" in problemas and "naoexiste" in problemas
    assert '"react"' in problemas and "vite/client" in problemas
    assert '"express"' not in problemas  # declarado, só não instalado ainda
    ws.propor("src/b.ts", 'import { a } from "./a";\nexport const b: number = a;\n', "")
    ws.propor("src/vite-env.d.ts", '/// <reference types="vite/client" />\n', "")
    assert conferir_rascunho(ws) == []
    _criar(demo / "src" / "velho.ts", 'import q from "./sumiu";\nconsole.log(q);\n')
    assert "sumiu" in str(conferir_rascunho(ws)) and len(problemas_novos(ws)) == 1
    assert not (demo / "src" / "a.ts").exists()


@precisa_ts
def test_agente_recebe_os_problemas_e_corrige_antes_de_terminar(servidor) -> None:
    ruim = _chamar("escrever_arquivo", caminho="src/x.ts", conteudo='import r from "react";\n')
    pacote = _chamar("escrever_arquivo", caminho="package.json", conteudo="{}")
    boa = _chamar("escrever_arquivo", caminho="src/x.ts", conteudo="export const x = 1;\n")
    cliente, ws_id, provedor = servidor(
        [[pacote], [ruim], [TextoParcial("Pronto.")], [boa], [TextoParcial("Agora sim.")]]
    )
    eventos = _conversar(cliente, _pedir(ws_id, "cria"))
    assert eventos[-1]["mensagem"]["conteudo"] == "Agora sim."
    assert any('"react"' in str(m.get("content")) for m in provedor.chamadas[3])


def test_arquivo_numa_linha_so_com_barra_n_escrito() -> None:
    escapado = "import os\\n\\ndef f():\\n    return os.name\\n"
    assert desescapar("a.py", escapado) == "import os\n\ndef f():\n    return os.name\n"
    certo = 'x = "a\\nb\\nc\\nd\\ne"\n'  # string de verdade com barra-n: não mexe
    assert desescapar("a.py", certo) == certo


def test_comandos_escritos_so_na_resposta_viram_botoes() -> None:
    texto = "Rode:\n```bash\n# instala\ncd backend\n$ npm install\n```\n```ts\nconst x = 1\n```"
    assert [c["comando"] for c in comandos_da_resposta(texto)] == ["cd backend", "npm install"]


def test_compactar_encurta_o_antigo_e_preserva_a_estrutura() -> None:
    turno = [{"role": "user", "content": "pedido"}]
    for i in range(20):
        turno.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": str(i),
                        "function": {
                            "name": "escrever_arquivo",
                            "arguments": json.dumps({"caminho": "a", "conteudo": "x" * 5000}),
                        },
                    }
                ],
            }
        )
        turno.append({"role": "tool", "tool_call_id": str(i), "content": "y" * 5000})
    compactar(turno, 60_000)
    assert len(turno) == 41 and turno[0]["content"] == "pedido"
    assert len(json.dumps(turno)) < 60_000
    assert json.loads(turno[1]["tool_calls"][0]["function"]["arguments"])["caminho"] == "a"
    assert turno[-1]["content"] == "y" * 5000  # o recente fica inteiro


def test_novo_projeto_cria_pasta_vazia(servidor, tmp_path: Path) -> None:
    cliente, _, _ = servidor([])
    corpo = {"pasta": str(tmp_path), "nome": "meu-app"}
    assert cliente.post("/api/code/novo", json=corpo).status_code == 201
    assert list((tmp_path / "meu-app").iterdir()) == []
    assert cliente.post("/api/code/novo", json=corpo).status_code == 409
    for nome in ("../x", "a/b", "C:x", "ponto."):
        ruim = cliente.post("/api/code/novo", json={"pasta": str(tmp_path), "nome": nome})
        assert ruim.status_code == 400


def test_git_status_diff_e_commit(servidor, demo: Path) -> None:
    import subprocess

    shutil.rmtree(demo / ".git")
    cliente, ws_id, _ = servidor([])
    assert cliente.get(f"/api/code/{ws_id}/git").json() == {"git": False}
    for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"],
                 ["add", "README.md"], ["commit", "-qm", "inicio"]):  # fmt: skip
        subprocess.run(["git", *args], cwd=demo, check=True)
    _criar(demo / "README.md", "# Nova\n")
    st = cliente.get(f"/api/code/{ws_id}/git").json()
    assert {"caminho": "README.md", "tipo": "modificado"} in st["arquivos"]
    original = cliente.get(
        f"/api/code/{ws_id}/git/original", params={"caminho": "README.md"}
    ).json()
    assert original["conteudo"].startswith("# Loja")
    feito = cliente.post(f"/api/code/{ws_id}/git/commit", json={"mensagem": "Atualiza o README"})
    assert feito.status_code == 200 and ".env" in feito.json()["fora"]  # segredo nunca entra
    rastreados = subprocess.run(
        ["git", "ls-files"], cwd=demo, capture_output=True, text=True, check=True
    ).stdout
    assert ".env" not in rastreados.splitlines()


def test_agente_nunca_le_segredo(servidor) -> None:
    chamada = ToolCall("c1", "ler_arquivo", '{"caminho": ".env"}')
    cliente, ws_id, _ = servidor([[ChamadasFerramenta([chamada])], [TextoParcial("Não li.")]])
    eventos = _conversar(
        cliente, {"tipo": "enviar", "canal": "code", "workspace": ws_id, "texto": "lê o .env"}
    )
    fim = next(e for e in eventos if e["tipo"] == "ferramenta" and e["estado"] == "fim")
    assert fim["ok"] is False and "senhas" in fim["mensagem"]


def test_code_sem_projeto_aberto_avisa(servidor) -> None:
    cliente, _, _ = servidor([])
    eventos = _conversar(
        cliente, {"tipo": "enviar", "canal": "code", "workspace": "x", "texto": "oi"}
    )
    assert eventos[-1] == {"tipo": "erro", "detalhe": "Abra um projeto no Brakion CODE antes."}


# ================= terminal (de verdade, com cmd) =================


def test_terminal_roda_no_projeto(servidor, demo: Path) -> None:
    cliente, ws_id, _ = servidor([])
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

    cliente, ws_id, _ = servidor([])
    with (
        cliente.websocket_connect("/ws/terminal") as terminal,
        contextlib.suppress(WebSocketDisconnect),
    ):
        terminal.send_json({"tipo": "autenticar", "token": "errado", "workspace": ws_id})
        with pytest.raises(WebSocketDisconnect):
            terminal.receive_json()
