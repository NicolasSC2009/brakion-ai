"""F8: programação. Projetos, git, tarefas do projeto, código e área de transferência.

Os repositórios de teste são criados com git de verdade numa pasta temporária.
Nada abre o VS Code, terminal ou Explorador: essas funções são trocadas por falsas.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from jarvis.brain import roteador
from jarvis.brain.prompt import montar_prompt_sistema
from jarvis.config import ProgramacaoCfg
from jarvis.core.intents import IntentLocal, detectar_intent
from jarvis.dev import arquivos, git
from jarvis.dev.executor import (
    Execucao,
    ProgramaNaoPermitido,
    limpar_saida,
    resolver_programa,
    resumir_saida,
    rodar,
    validar_argumentos,
)
from jarvis.dev.projetos import buscar_projeto, descobrir_projetos, projeto_do_titulo
from jarvis.dev.servico import ServicoDev
from jarvis.dev.tarefas import Tarefa, detectar_tarefas, escolher_tarefa
from jarvis.skills import programacao, tela
from jarvis.skills.base import SkillContext
from jarvis.skills.registry import REGISTRO

# ================= descoberta de projetos =================


def _criar(caminho: Path, conteudo: str = "") -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(conteudo, encoding="utf-8")
    return caminho


@pytest.fixture
def area(tmp_path: Path) -> Path:
    """Pasta com projetos: App (git) com frontend e backend, Site, e coisas a ignorar."""
    (tmp_path / "App" / ".git").mkdir(parents=True)
    _criar(tmp_path / "App" / "frontend" / "package.json", "{}")
    _criar(tmp_path / "App" / "backend" / "pyproject.toml", "")
    _criar(tmp_path / "App" / "frontend" / "node_modules" / "lib" / "package.json", "{}")
    _criar(tmp_path / "Site" / "package.json", "{}")
    _criar(tmp_path / ".oculta" / "package.json", "{}")
    _criar(tmp_path / "Fotos" / "foto.txt", "")
    _criar(tmp_path / "a" / "b" / "c" / "d" / "fundo" / "package.json", "{}")
    return tmp_path


def test_descobre_projetos_e_subprojetos(area: Path) -> None:
    projetos = descobrir_projetos([area], profundidade=3)
    rotulos = [p.rotulo for p in projetos]
    assert rotulos == ["App", "Site", "App backend", "App frontend"]
    assert all("node_modules" not in str(p.caminho) for p in projetos)


def test_busca_projeto_pelo_nome_falado(area: Path) -> None:
    projetos = descobrir_projetos([area])
    assert buscar_projeto("app", projetos).rotulo == "App"
    assert buscar_projeto("o frontend do app", projetos).rotulo == "App frontend"
    assert buscar_projeto("frontend", projetos).rotulo == "App frontend"
    assert buscar_projeto("projeto site", projetos).rotulo == "Site"
    assert buscar_projeto("banana", projetos) is None


def test_busca_junta_palavras_separadas() -> None:
    projetos = descobrir_projetos([])
    from jarvis.dev.projetos import Projeto

    projetos = [Projeto("DangerMap", Path("x")), Projeto("rota-sc", Path("y"))]
    assert buscar_projeto("danger map", projetos).nome == "DangerMap"
    assert buscar_projeto("rota sc", projetos).nome == "rota-sc"


def test_projeto_do_titulo_do_vscode() -> None:
    assert projeto_do_titulo("app.py - jarvis - Visual Studio Code") == "jarvis"
    assert projeto_do_titulo("jarvis - Visual Studio Code") == "jarvis"
    assert projeto_do_titulo("x.ts - api [WSL: Ubuntu] - Visual Studio Code") == "api"
    assert projeto_do_titulo("YouTube - Google Chrome") is None


# ================= git: interpretação =================


def test_interpreta_status_do_git() -> None:
    saida = (
        "## main...origin/main [ahead 2, behind 1]\n"
        " M src/app.py\n"
        "M  README.md\n"
        "A  novo.py\n"
        " D velho.py\n"
        "R  antigo.py -> renomeado.py\n"
        "UU conflito.py\n"
        "?? rascunho.txt\n"
    )
    status = git.interpretar_status(saida)
    assert status.ramo == "main" and status.upstream == "origin/main"
    assert (status.a_frente, status.atras) == (2, 1)
    assert status.modificados == ["src/app.py", "README.md", "renomeado.py"]
    assert status.novos_adicionados == ["novo.py"]
    assert status.apagados == ["velho.py"]
    assert status.conflitos == ["conflito.py"]
    assert status.nao_rastreados == ["rascunho.txt"]
    frase = git.frase_status(status, "App")
    assert frase.startswith("App, ramo main: 1 arquivo em conflito, 3 modificados")
    assert "2 commits não enviados e 1 commit para baixar" in frase


def test_status_limpo_e_repositorio_sem_commits() -> None:
    status = git.interpretar_status("## No commits yet on main\n")
    assert status.ramo == "main" and status.limpo
    assert "nada mudou" in git.frase_status(status, "App")


def test_historico_e_tempo_relativo() -> None:
    commits = git.interpretar_log("abc1234\x1fAna\x1f1000\x1fCorrige login\nlixo\n")
    assert len(commits) == 1 and commits[0].assunto == "Corrige login"
    assert git.frase_historico(commits, agora=1000 + 7200) == "Corrige login (Ana, há 2 horas)."
    assert git.ha_quanto_tempo(30) == "agora há pouco"
    assert git.ha_quanto_tempo(86400 * 3) == "há 3 dias"
    assert git.ha_quanto_tempo(60) == "há 1 minuto"


@pytest.mark.parametrize(
    ("caminho", "segredo"),
    [
        (".env", True),
        ("backend/.env.local", True),
        (".env.example", False),
        ("chaves/servidor.pem", True),
        ("id_rsa", True),
        ("credentials.json", True),
        ("src/app.py", False),
        ("environment.ts", False),
    ],
)
def test_detecta_arquivos_de_segredo(caminho: str, segredo: bool) -> None:
    assert git.parece_segredo(caminho) is segredo


def test_mensagem_de_commit_validada() -> None:
    assert git.validar_mensagem("  Corrige   o login ") == "Corrige o login"
    for ruim in ("ok", "x" * 201, "linha\x00"):
        with pytest.raises(ValueError):
            git.validar_mensagem(ruim)


@pytest.mark.parametrize(
    ("codigo", "saida", "trecho"),
    [
        (0, "Already up to date.\n", "Já estava tudo atualizado"),
        (0, " 3 files changed, 10 insertions(+)\n", "3 arquivos mudaram"),
        (1, "fatal: Not possible to fast-forward, aborting.", "merge feito por você"),
        (1, "error: Your local changes would be overwritten", "mudanças locais"),
        (None, "", "demorou demais"),
    ],
)
def test_frase_do_pull(codigo, saida, trecho) -> None:
    assert trecho in git.frase_pull(Execucao(codigo, saida, 1.0))


# ================= executor (lista fechada) =================


def test_programa_fora_da_lista_e_recusado() -> None:
    for programa in ("cmd", "powershell", "rm", "curl"):
        with pytest.raises(ProgramaNaoPermitido):
            resolver_programa(programa, ["git", "npm"])
    with pytest.raises(ProgramaNaoPermitido):
        rodar(["powershell", "-c", "dir"], Path.cwd(), ["git"], 5)


@pytest.mark.parametrize("argumento", ["a&b", "x|y", "dev;calc", "%PATH%", "a b", "^", '"', ""])
def test_argumentos_com_caracteres_do_shell_sao_recusados(argumento: str) -> None:
    with pytest.raises(ValueError):
        validar_argumentos([argumento])


def test_argumentos_normais_passam() -> None:
    validar_argumentos(["run", "test:unit", "--porcelain=v1", "-n5", "src/app.py", "-q"])


def test_roda_programa_permitido_e_respeita_o_tempo(tmp_path: Path) -> None:
    ok = rodar(["python"], tmp_path, ["python"], 20, ["-c", "print('olá')"])
    assert ok.ok and "olá" in ok.saida
    lento = rodar(["python"], tmp_path, ["python"], 1, ["-c", "import time; time.sleep(30)"])
    assert lento.estourou_tempo and lento.segundos < 15


def test_limpa_e_resume_a_saida() -> None:
    assert limpar_saida("\x1b[32mok\x1b[0m\n\n50%\r100%\n") == "ok\n100%"
    linhas = ["FAIL tests/a.test.ts > soma"] + [f"linha {i}" for i in range(400)]
    linhas.append("Tests 1 failed | 9 passed")
    resumo = resumir_saida("\n".join(linhas), maximo=600)
    assert len(resumo) < 800
    assert resumo.startswith("FAIL tests/a.test.ts") and resumo.endswith("9 passed")


# ================= tarefas do projeto =================


def _package(pasta: Path, scripts: dict[str, str]) -> None:
    _criar(pasta / "package.json", json.dumps({"scripts": scripts}))


def test_tarefas_do_package_json(tmp_path: Path) -> None:
    _package(
        tmp_path,
        {
            "dev": "vite",
            "build": "tsc && vite build",
            "prebuild": "rimraf dist",
            "test": "vitest run",
            "test:watch": "vitest",
            "deploy": "firebase deploy",
            "db:migrate": "prisma migrate deploy",
            "nome com espaço": "echo",
            "limpar-cache": "node scripts/limpar.js",
        },
    )
    tarefas = {t.nome: t for t in detectar_tarefas(tmp_path)}
    assert set(tarefas) == {
        "dev",
        "build",
        "test",
        "test:watch",
        "deploy",
        "db:migrate",
        "limpar-cache",
    }
    assert tarefas["dev"].servidor and tarefas["test:watch"].servidor
    assert not tarefas["build"].servidor and not tarefas["build"].arriscada
    assert tarefas["deploy"].arriscada and tarefas["db:migrate"].arriscada
    assert tarefas["limpar-cache"].arriscada
    assert tarefas["test"].comando == ("npm", "run", "test")


def test_tarefas_python_usam_uv_quando_tem_lock(tmp_path: Path) -> None:
    _criar(tmp_path / "pyproject.toml", "[tool.ruff]\n[dependency-groups]\ndev=['pytest']\n")
    assert next(t.comando for t in detectar_tarefas(tmp_path)) == ("python", "-m", "pytest", "-q")
    _criar(tmp_path / "uv.lock", "")
    comandos = [t.comando for t in detectar_tarefas(tmp_path)]
    assert comandos == [("uv", "run", "pytest", "-q"), ("uv", "run", "ruff", "check", ".")]


def test_escolhe_tarefa_pelo_jeito_de_falar() -> None:
    tarefas = [Tarefa("dev", ()), Tarefa("build", ()), Tarefa("test", ()), Tarefa("lint", ())]
    assert escolher_tarefa("roda os testes", tarefas).nome == "test"
    assert escolher_tarefa("servidor", tarefas).nome == "dev"
    assert escolher_tarefa("compilar", tarefas).nome == "build"
    assert escolher_tarefa("Build", tarefas).nome == "build"
    assert escolher_tarefa("verificar", tarefas).nome == "lint"
    assert escolher_tarefa("publicar no ar", tarefas) is None


# ================= arquivos =================


@pytest.mark.parametrize(
    "ruim",
    ["../fora.py", "a/../../b.py", "C:/Windows/x.py", "/etc/x.py", ".git/config",
     "node_modules/x.js", ".env", "pasta/.oculto.py", "a/b/c/d/e/f/g.py", "nome<>.py"],
)  # fmt: skip
def test_caminhos_perigosos_sao_recusados(ruim: str) -> None:
    with pytest.raises(ValueError):
        arquivos.validar_relativo(ruim)


def test_cria_arquivo_sem_sobrescrever(tmp_path: Path) -> None:
    extensoes = ProgramacaoCfg().extensoes_codigo
    primeiro = arquivos.caminho_para_criar(tmp_path, "calc.py", extensoes, True)
    arquivos.criar_arquivo(primeiro, "print(1)")
    segundo = arquivos.caminho_para_criar(tmp_path, "calc.py", extensoes, True)
    assert segundo.name == "calc_2.py"
    with pytest.raises(FileExistsError):
        arquivos.caminho_para_criar(tmp_path, "calc.py", extensoes, False)
    for proibido in ("instalar.bat", "x.ps1", "y.vbs", "z.exe", "sem_extensao"):
        with pytest.raises(ValueError):
            arquivos.caminho_para_criar(tmp_path, proibido, extensoes, True)
    assert primeiro.read_text(encoding="utf-8") == "print(1)\n"


def test_le_arquivo_mas_nunca_segredo_nem_binario(tmp_path: Path) -> None:
    _criar(tmp_path / "src" / "app.py", "x = 1\n")
    _criar(tmp_path / ".env", "CHAVE=123")
    (tmp_path / "img.png").write_bytes(b"\x89PNG\x00\x00\x00")
    _, texto, cortado = arquivos.ler_arquivo(tmp_path, "src/app.py")
    assert texto == "x = 1\n" and not cortado
    with pytest.raises(ValueError):
        arquivos.ler_arquivo(tmp_path, ".env")
    with pytest.raises(ValueError):
        arquivos.ler_arquivo(tmp_path, "img.png")
    assert arquivos.procurar_arquivo(tmp_path, "app.py") == ["src/app.py"]


# ================= skills (com git de verdade numa pasta temporária) =================


def _git(pasta: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=pasta, capture_output=True, text=True, check=True
    ).stdout


def _repositorio(pasta: Path) -> Path:
    pasta.mkdir(parents=True)
    _git(pasta, "init", "-q", "-b", "main")
    _git(pasta, "config", "user.email", "teste@example.com")
    _git(pasta, "config", "user.name", "Teste")
    _git(pasta, "config", "commit.gpgsign", "false")
    _criar(pasta / "app.py", "print('v1')\n")
    _package(pasta, {"test": "node -e 0", "dev": "vite", "deploy": "firebase deploy"})
    _git(pasta, "add", ".")
    _git(pasta, "commit", "-q", "-m", "Primeiro commit")
    return pasta


class Confirmacao:
    def __init__(self, resposta: bool) -> None:
        self.resposta = resposta
        self.perguntas: list[str] = []

    async def __call__(self, pergunta: str) -> bool:
        self.perguntas.append(pergunta)
        return self.resposta


@pytest.fixture
def abertos(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Path]]:
    registro: list[tuple[str, Path]] = []
    monkeypatch.setattr(programacao, "abrir_no_editor", lambda c: registro.append(("vscode", c)))
    monkeypatch.setattr(programacao, "abrir_no_explorer", lambda c: registro.append(("pasta", c)))
    monkeypatch.setattr(programacao, "abrir_terminal", lambda c: registro.append(("terminal", c)))
    return registro


@pytest.fixture
def montar(cfg, tmp_path: Path):
    """Contexto com um repositório 'Loja' de verdade e um ServicoDev apontando para ele."""
    raiz = tmp_path / "projetos"
    repo = _repositorio(raiz / "Loja")
    cfg.programacao = ProgramacaoCfg(
        pastas_projetos=[str(raiz)], pasta_rascunhos=str(tmp_path / "rascunhos")
    )

    def fazer(resposta: bool = True, titulos: list[str] | None = None):
        confirmacao = Confirmacao(resposta)
        dev = ServicoDev(cfg.programacao, titulos=lambda: titulos or [])
        ctx = SkillContext(cfg, confirmar=confirmacao, dev=dev)
        return ctx, confirmacao, repo

    return fazer


async def test_abre_projeto_no_lugar_pedido(montar, abertos) -> None:
    ctx, _, repo = montar()
    r = await REGISTRO.executar("abrir_projeto", {"nome": "loja"}, ctx)
    assert r.ok and r.mensagem == "Loja aberto no VS Code"
    r = await REGISTRO.executar("abrir_projeto", {"nome": "loja", "onde": "terminal"}, ctx)
    assert r.ok and abertos == [("vscode", repo), ("terminal", repo)]
    r = await REGISTRO.executar("abrir_projeto", {"nome": "inexistente"}, ctx)
    assert not r.ok and "Não encontrei" in r.mensagem


async def test_projeto_atual_vem_do_ultimo_citado_ou_do_vscode(montar, abertos) -> None:
    ctx, _, _ = montar()
    r = await REGISTRO.executar("status_git", {}, ctx)
    assert not r.ok and "nome do projeto" in r.mensagem
    await REGISTRO.executar("abrir_projeto", {"nome": "loja"}, ctx)
    r = await REGISTRO.executar("status_git", {}, ctx)
    assert r.ok and r.mensagem.startswith("Loja, ramo main: nada mudou")

    ctx, _, _ = montar(titulos=["app.py - Loja - Visual Studio Code"])
    r = await REGISTRO.executar("status_git", {}, ctx)
    assert r.ok and r.mensagem.startswith("Loja")


async def test_status_e_historico_de_verdade(montar) -> None:
    ctx, _, repo = montar()
    _criar(repo / "app.py", "print('v2')\n")
    _criar(repo / "novo.py", "")
    r = await REGISTRO.executar("status_git", {"projeto": "loja"}, ctx)
    assert r.mensagem == "Loja, ramo main: 1 modificado, 1 arquivo novo."
    assert r.dados["modificados"] == ["app.py"]
    r = await REGISTRO.executar("historico_git", {"projeto": "loja"}, ctx)
    assert "Primeiro commit (Teste, agora há pouco)" in r.mensagem
    r = await REGISTRO.executar("mudancas_git", {"projeto": "loja"}, ctx)
    assert "print('v2')" in r.dados["diff"] and "novo.py" in r.dados["diff"]


async def test_commit_cancelado_nao_mexe_em_nada(montar) -> None:
    ctx, confirmacao, repo = montar(resposta=False)
    _criar(repo / "app.py", "print('v2')\n")
    r = await REGISTRO.executar("fazer_commit", {"projeto": "loja", "mensagem": "Muda versao"}, ctx)
    assert not r.ok and "cancelada" in r.mensagem
    assert confirmacao.perguntas == [
        "Fazer commit de 1 arquivo no Loja com a mensagem: Muda versao?"
    ]
    assert _git(repo, "log", "--oneline").count("\n") == 1


async def test_commit_nunca_inclui_segredos(montar) -> None:
    ctx, _, repo = montar()
    _criar(repo / "app.py", "print('v2')\n")
    _criar(repo / "util.py", "x = 1\n")
    _criar(repo / ".env", "SENHA=123\n")
    r = await REGISTRO.executar(
        "fazer_commit",
        {"projeto": "loja", "mensagem": "Adiciona util", "incluir_novos": True},
        ctx,
    )
    assert r.ok and "sem enviar para o GitHub" in r.mensagem
    assert "1 arquivos com cara de senha" in r.mensagem
    rastreados = _git(repo, "ls-files").split()
    assert "util.py" in rastreados and ".env" not in rastreados
    assert _git(repo, "log", "-1", "--pretty=%s").strip() == "Adiciona util"
    assert _git(repo, "status", "--porcelain").strip() == "?? .env"
    # Nunca há push: o repositório nem tem remoto, e nenhuma skill chama push.
    assert _git(repo, "remote").strip() == ""


async def test_commit_sem_mudancas(montar) -> None:
    ctx, confirmacao, _ = montar()
    r = await REGISTRO.executar("fazer_commit", {"projeto": "loja", "mensagem": "Nada"}, ctx)
    assert not r.ok and "Não há mudanças" in r.mensagem and confirmacao.perguntas == []


async def test_pull_pede_confirmacao(montar, monkeypatch) -> None:
    chamadas = []
    monkeypatch.setattr(
        git,
        "pull",
        lambda pasta, perm: chamadas.append(pasta) or Execucao(0, "Already up to date.", 1),
    )
    ctx, confirmacao, _ = montar(resposta=False)
    r = await REGISTRO.executar("atualizar_git", {"projeto": "loja"}, ctx)
    assert not r.ok and chamadas == [] and "git pull" in confirmacao.perguntas[0]
    ctx, _, _ = montar(resposta=True)
    r = await REGISTRO.executar("atualizar_git", {"projeto": "loja"}, ctx)
    assert r.ok and r.mensagem == "Já estava tudo atualizado." and len(chamadas) == 1


async def test_rodar_tarefa(montar, monkeypatch) -> None:
    rodadas, terminais = [], []
    monkeypatch.setattr(
        programacao,
        "rodar",
        lambda cmd, pasta, perm, limite: (
            rodadas.append(cmd) or Execucao(1, "FAIL soma\n1 failed", 2.4)
        ),
    )
    monkeypatch.setattr(
        programacao, "abrir_em_terminal", lambda cmd, pasta, perm, titulo: terminais.append(cmd)
    )
    ctx, confirmacao, _ = montar(resposta=False)

    r = await REGISTRO.executar("rodar_tarefa", {"projeto": "loja", "tarefa": "os testes"}, ctx)
    assert not r.ok and "falhou em 2 segundos. Primeiro erro: FAIL soma" in r.mensagem
    assert "1 failed" in r.dados["saida"] and rodadas == [("npm", "run", "test")]

    r = await REGISTRO.executar("rodar_tarefa", {"projeto": "loja", "tarefa": "servidor"}, ctx)
    assert r.ok and "Abri um terminal rodando dev" in r.mensagem
    assert terminais == [("npm", "run", "dev")]

    r = await REGISTRO.executar("rodar_tarefa", {"projeto": "loja", "tarefa": "deploy"}, ctx)
    assert not r.ok and "cancelada" in r.mensagem and "firebase deploy" in confirmacao.perguntas[0]
    assert len(rodadas) == 1  # o deploy não rodou

    r = await REGISTRO.executar("rodar_tarefa", {"projeto": "loja", "tarefa": "publicar"}, ctx)
    assert not r.ok and "Tem: test, dev, deploy" in r.mensagem


async def test_lista_fechada_do_config_vale_para_as_skills(montar) -> None:
    ctx, _, _ = montar()
    ctx.config.programacao.programas_permitidos = ["npm"]
    r = await REGISTRO.executar("status_git", {"projeto": "loja"}, ctx)
    assert not r.ok and "não está na lista permitida" in r.mensagem


async def test_cria_codigo_sem_rodar(montar, abertos, tmp_path) -> None:
    ctx, _, repo = montar()
    codigo = "def soma(a, b):\n    return a + b\n"
    r = await REGISTRO.executar(
        "criar_arquivo_codigo", {"caminho": "soma.py", "conteudo": codigo}, ctx
    )
    rascunho = tmp_path / "rascunhos" / "soma.py"
    assert r.ok and "na pasta de rascunhos e abri no VS Code. Não rodei nada" in r.mensagem
    assert rascunho.read_text(encoding="utf-8") == codigo
    assert abertos == [("vscode", rascunho)]

    r = await REGISTRO.executar(
        "criar_arquivo_codigo",
        {"caminho": "src/utils/datas.ts", "conteudo": "export {}", "projeto": "loja"},
        ctx,
    )
    assert r.ok and (repo / "src" / "utils" / "datas.ts").exists()

    r = await REGISTRO.executar(
        "criar_arquivo_codigo", {"caminho": "app.py", "conteudo": "x", "projeto": "loja"}, ctx
    )
    assert not r.ok and "não sobrescrevo" in r.mensagem
    assert (repo / "app.py").read_text(encoding="utf-8") == "print('v1')\n"

    for ruim in ("../fora.py", "instalar.bat"):
        r = await REGISTRO.executar("criar_arquivo_codigo", {"caminho": ruim, "conteudo": "x"}, ctx)
        assert not r.ok and "Não criei" in r.mensagem


async def test_le_e_abre_arquivo_do_projeto(montar, abertos) -> None:
    ctx, _, repo = montar()
    _criar(repo / "src" / "servidor.ts", "app.listen(3000)\n")
    _criar(repo / ".env", "SENHA=1")
    r = await REGISTRO.executar(
        "ler_arquivo_projeto", {"caminho": "servidor.ts", "projeto": "loja"}, ctx
    )
    assert r.ok and r.dados["conteudo"] == "app.listen(3000)\n"
    r = await REGISTRO.executar("ler_arquivo_projeto", {"caminho": ".env", "projeto": "loja"}, ctx)
    assert not r.ok and "SENHA" not in r.para_llm()
    r = await REGISTRO.executar("abrir_arquivo_projeto", {"caminho": "servidor.ts"}, ctx)
    assert r.ok and abertos == [("vscode", (repo / "src" / "servidor.ts").resolve())]


async def test_area_de_transferencia_pede_confirmacao(cfg, monkeypatch) -> None:
    monkeypatch.setattr(
        programacao.winapi, "ler_area_transferencia", lambda: "TypeError: x is undefined"
    )
    nao = Confirmacao(False)
    r = await REGISTRO.executar("ler_area_transferencia", {}, SkillContext(cfg, confirmar=nao))
    assert not r.ok and "TypeError" not in r.para_llm() and "API" in nao.perguntas[0]
    r = await REGISTRO.executar(
        "ler_area_transferencia", {}, SkillContext(cfg, confirmar=Confirmacao(True))
    )
    assert r.ok and r.dados["texto"] == "TypeError: x is undefined"


def test_descrever_tela_com_pergunta() -> None:
    assert "três frases" in tela._instrucao_visao(None)
    instrucao = tela._instrucao_visao("qual é o erro?")
    assert "como corrigir" in instrucao and instrucao.endswith("qual é o erro?")
    schema = REGISTRO.obter("descrever_tela").schema()
    assert "pergunta" in schema["properties"] and "pergunta" not in schema.get("required", [])


# ================= atalhos locais, roteador e prompt =================


def _tarefa(tarefa: str, projeto: str) -> IntentLocal:
    return IntentLocal("rodar_tarefa", {"tarefa": tarefa, "projeto": projeto})


def _abrir(nome: str, onde: str = "vscode") -> IntentLocal:
    return IntentLocal("abrir_projeto", {"nome": nome, "onde": onde})


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        ("abre o projeto dangermap", _abrir("dangermap")),
        ("Jarvis, abre o projeto do Rota SC no VS Code.", _abrir("rota sc")),
        ("abre a pasta do projeto jarvis", _abrir("jarvis", "pasta")),
        ("abre o projeto loja no terminal", _abrir("loja", "terminal")),
        ("status do git", IntentLocal("status_git", {})),
        ("qual é o status do git do jarvis?", IntentLocal("status_git", {"projeto": "jarvis"})),
        ("o que eu mudei no dangermap", IntentLocal("status_git", {"projeto": "dangermap"})),
        ("roda os testes do jarvis", _tarefa("testes", "jarvis")),
        ("sobe o servidor do backend", _tarefa("servidor", "backend")),
        ("roda o lint", IntentLocal("rodar_tarefa", {"tarefa": "lint"})),
    ],
)  # fmt: skip
def test_atalhos_locais_de_programacao(cfg, frase: str, esperado: IntentLocal) -> None:
    assert detectar_intent(frase, cfg.web.favoritos) == esperado


def test_favorito_continua_atalho(cfg) -> None:
    assert detectar_intent("abre o youtube", cfg.web.favoritos).skill == "abrir_site"


@pytest.mark.parametrize(
    "frase",
    [
        "faz um commit com as mudanças",
        "roda os testes do dangermap",
        "escreve um código em python que calcula a média",
        "explica esse erro que eu copiei",
        "abre o servidor do backend",
    ],
)
def test_roteador_oferece_programacao(frase: str) -> None:
    skills, _ = roteador.selecionar(frase, REGISTRO.listar())
    assert {"criar_arquivo_codigo", "rodar_tarefa", "fazer_commit"} <= {s.nome for s in skills}


def test_prompt_orienta_programacao_so_quando_precisa(cfg, agora_fixo) -> None:
    dev = [s for s in REGISTRO.listar() if roteador.categoria(s) == "programacao"]
    prompt = montar_prompt_sistema(cfg, dev, agora_fixo)
    assert "nunca roda código nem comandos livres" in prompt
    outras = [REGISTRO.obter("clima")]
    assert "Programação" not in montar_prompt_sistema(cfg, outras, agora_fixo)
