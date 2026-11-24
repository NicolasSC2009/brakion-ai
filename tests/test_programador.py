"""Modo programador: contexto do projeto, resposta do modelo de código e as três skills.

O modelo de código é um `ProvedorFalso` roteirizado: os testes conferem o que
vai para ele (prompt e contexto) e o que o Jarvis faz com a resposta.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jarvis.brain.llm import LLMComFallback, LLMErroTransitorio, TextoParcial
from jarvis.config import ProgramacaoCfg
from jarvis.dev.contexto import arvore, manifesto, montar_contexto, relevantes
from jarvis.dev.programador import Programador, criar_programador, interpretar
from jarvis.dev.servico import ServicoDev
from jarvis.skills import programacao
from jarvis.skills.base import SkillContext
from jarvis.skills.registry import REGISTRO
from tests.conftest import ProvedorFalso, sem_espera


def _criar(caminho: Path, conteudo: str = "") -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(conteudo, encoding="utf-8", newline="\n")
    return caminho


# ================= interpretar a resposta do modelo =================


def test_interpreta_resumo_e_varios_arquivos() -> None:
    texto = (
        "<think>vou pensar</think>\n"
        "=== resumo ===\nCriei o validador de CPF e os testes.\n"
        "=== arquivo: src/cpf.ts ===\n```ts\nexport const x = 1;\n```\n"
        "=== arquivo: src/cpf.test.ts ===\nimport { x } from './cpf';\n"
    )
    r = interpretar(texto)
    assert r.resumo == "Criei o validador de CPF e os testes."
    assert r.arquivos == [
        ("src/cpf.ts", "export const x = 1;\n"),
        ("src/cpf.test.ts", "import { x } from './cpf';\n"),
    ]


def test_resposta_fora_do_formato_aproveita_o_bloco_de_codigo() -> None:
    r = interpretar("Aqui está:\n```python\nprint('oi')\n```\nEspero ajudar!", "oi.py")
    assert r.arquivos == [("oi.py", "print('oi')\n")]
    assert interpretar("nada de código", None).arquivos == []


def test_no_maximo_quatro_arquivos_e_vazios_ignorados() -> None:
    texto = "".join(f"=== arquivo: a{i}.py ===\nx = {i}\n" for i in range(6))
    texto += "=== arquivo: vazio.py ===\n\n"
    assert [c for c, _ in interpretar(texto).arquivos] == ["a0.py", "a1.py", "a2.py", "a3.py"]


# ================= contexto do projeto =================


@pytest.fixture
def projeto(tmp_path: Path) -> Path:
    raiz = tmp_path / "Loja"
    _criar(
        raiz / "package.json",
        json.dumps(
            {
                "type": "module",
                "dependencies": {"express": "^5", "zod": "^4"},
                "devDependencies": {"vitest": "^3"},
                "scripts": {"test": "vitest run", "dev": "node src/server.js"},
            }
        ),
    )
    _criar(raiz / "src" / "server.js", "import express from 'express';\n")
    _criar(raiz / "src" / "carrinho.js", "export function total(itens) { return 0; }\n")
    _criar(raiz / "src" / "frete.js", "export const FRETE = 10;\n")
    _criar(raiz / ".env", "SENHA=secreta\n")
    _criar(raiz / "chave.pem", "-----BEGIN-----\n")
    _criar(raiz / "node_modules" / "express" / "index.js", "lixo\n")
    _criar(raiz / "package-lock.json", "{}")
    return raiz


def test_arvore_sem_segredos_nem_pastas_pesadas(projeto: Path) -> None:
    arquivos = arvore(projeto)
    assert arquivos == ["package.json", "src/carrinho.js", "src/frete.js", "src/server.js"]


def test_manifesto_traz_dependencias_e_scripts(projeto: Path) -> None:
    texto = manifesto(projeto)
    assert "tipo=module" in texto and "express, zod" in texto and "dev: vitest" in texto
    assert "scripts: test, dev" in texto


def test_relevantes_cita_pedido_alvo_e_vizinhos(projeto: Path) -> None:
    arquivos = arvore(projeto)
    assert relevantes(projeto, arquivos, None, "usa o carrinho.js") == ["src/carrinho.js"]
    escolhidos = relevantes(projeto, arquivos, "src/cupom.js", "cria cupom de desconto")
    assert escolhidos == ["src/carrinho.js", "src/frete.js"]


def test_contexto_respeita_o_teto_e_nunca_tem_segredo(projeto: Path) -> None:
    texto = montar_contexto(projeto, "Loja", "src/carrinho.js", "frete", 12000)
    assert "Projeto: Loja" in texto and "--- src/carrinho.js ---" in texto
    assert "SENHA" not in texto and "BEGIN" not in texto and "lixo" not in texto
    sem_alvo = montar_contexto(projeto, "Loja", "src/carrinho.js", "x", 12000, ler_alvo=False)
    assert "--- src/carrinho.js ---" not in sem_alvo
    assert len(montar_contexto(projeto, "Loja", None, "", 1000)) <= 1000


# ================= cadeia de modelos do config =================


def test_cerebro_padrao_comeca_pelo_qwen_do_groq(cfg) -> None:
    from jarvis.config import ProvedorCfg

    cfg.llm.provedores = {
        "groq": ProvedorCfg(base_url="https://api.groq.com/openai/v1", modelo="x", chave_env="G"),
        "gemini": ProvedorCfg(base_url="https://g.example/v1", modelo="y", chave_env="M"),
    }
    programador = criar_programador(cfg)
    nomes = [p.nome for p in programador.llm.provedores]
    assert nomes == [
        "groq:qwen/qwen3.8-27b",
        "groq:openai/gpt-oss-120b",
        "gemini:gemini-3.8-flash",
    ]


# ================= skills com o modelo falso =================


def _programador(*respostas: str | Exception) -> tuple[Programador, ProvedorFalso]:
    roteiro = [r if isinstance(r, Exception) else [TextoParcial(r)] for r in respostas]
    falso = ProvedorFalso("codigo", roteiro)
    return Programador(LLMComFallback([falso], max_tentativas=1, dormir=sem_espera)), falso


@pytest.fixture
def abertos(monkeypatch: pytest.MonkeyPatch) -> list[tuple[tuple[Path, ...], bool]]:
    registro: list[tuple[tuple[Path, ...], bool]] = []
    monkeypatch.setattr(
        programacao, "abrir_no_editor", lambda *c, diff=False: registro.append((c, diff))
    )
    return registro


@pytest.fixture
def montar(cfg, projeto: Path, tmp_path: Path):
    cfg.programacao = ProgramacaoCfg(
        pastas_projetos=[str(projeto.parent)], pasta_rascunhos=str(tmp_path / "rascunhos")
    )

    def fazer(*respostas: str | Exception):
        dev = ServicoDev(cfg.programacao, titulos=lambda: [])
        dev._programador, falso = _programador(*respostas)
        return SkillContext(cfg, dev=dev), falso

    return fazer


async def test_escreve_codigo_avulso_nos_rascunhos(montar, abertos, tmp_path) -> None:
    ctx, falso = montar(
        "=== resumo ===\nScript que calcula a média das notas.\n"
        "=== arquivo: media.py ===\nprint('média')\n"
    )
    r = await REGISTRO.executar(
        "escrever_codigo", {"pedido": "um script que calcula a média de notas"}, ctx
    )
    arquivo = tmp_path / "rascunhos" / "media.py"
    assert r.ok and r.mensagem.startswith("Criei media.py na pasta de rascunhos e abri no VS Code")
    assert "Não rodei nada" in r.mensagem
    assert r.dados["resumo"] == "Script que calcula a média das notas."
    assert arquivo.read_text(encoding="utf-8") == "print('média')\n"
    assert abertos == [((arquivo,), False)]
    sistema, usuario = falso.chamadas[0]
    assert "engenheiro de software sênior" in sistema["content"]
    assert "Não há projeto" in usuario["content"]


async def test_escreve_no_projeto_com_contexto_e_testes(montar, abertos, projeto) -> None:
    ctx, falso = montar(
        "=== resumo ===\nCupom de desconto com testes.\n"
        "=== arquivo: src/cupom.js ===\nexport function aplicar() {}\n"
        "=== arquivo: src/cupom.test.js ===\nimport { aplicar } from './cupom.js';\n"
        "=== arquivo: src/carrinho.js ===\nSOBRESCREVER\n"
    )
    r = await REGISTRO.executar(
        "escrever_codigo",
        {
            "pedido": "cupom de desconto que usa o carrinho",
            "caminho": "src/cupom.js",
            "projeto": "loja",
            "com_testes": True,
        },
        ctx,
    )
    assert r.ok and r.dados["arquivos"] == ["src/cupom.js", "src/cupom.test.js"]
    assert "Não sobrescrevi src/carrinho.js" in r.mensagem
    assert (projeto / "src" / "carrinho.js").read_text(encoding="utf-8").startswith("export")
    usuario = falso.chamadas[0][1]["content"]
    assert "O arquivo principal deve ser: src/cupom.js" in usuario
    assert "Inclua também um arquivo de testes" in usuario
    assert "express, zod" in usuario and "--- src/carrinho.js ---" in usuario
    assert "SENHA" not in usuario


async def test_arquivos_gerados_perigosos_sao_recusados(montar, abertos) -> None:
    ctx, _ = montar(
        "=== arquivo: ../fora.py ===\nx\n=== arquivo: instala.bat ===\ndel *\n"
        "=== arquivo: .env ===\nA=1\n"
    )
    r = await REGISTRO.executar("escrever_codigo", {"pedido": "qualquer coisa útil"}, ctx)
    assert not r.ok and "Não gravei nada" in r.mensagem and abertos == []


async def test_modelos_fora_do_ar_viram_frase(montar) -> None:
    ctx, _ = montar(LLMErroTransitorio("503"))
    r = await REGISTRO.executar("escrever_codigo", {"pedido": "um script de teste"}, ctx)
    assert not r.ok and "não responderam" in r.mensagem


async def test_revisao_vai_para_arquivo_e_fala_o_resumo(montar, abertos, tmp_path) -> None:
    ctx, falso = montar(
        "=== resumo ===\nO total sempre devolve zero; falta somar os itens.\n"
        "=== arquivo: revisao.md ===\n## Bug\nA função ignora os itens.\n"
    )
    r = await REGISTRO.executar(
        "revisar_codigo", {"caminho": "carrinho.js", "projeto": "loja", "foco": "bugs"}, ctx
    )
    revisao = tmp_path / "rascunhos" / "revisoes" / "revisao-carrinho.md"
    assert r.ok and r.dados["resumo"].startswith("O total sempre devolve zero")
    assert revisao.read_text(encoding="utf-8").startswith("# Revisão de src/carrinho.js (Loja)")
    usuario = falso.chamadas[0][1]["content"]
    assert "Foco pedido: bugs" in usuario and "export function total" in usuario
    assert usuario.count("--- src/carrinho.js ---") == 1  # o arquivo não vai repetido no contexto


async def test_correcao_abre_comparacao_sem_mexer_no_original(
    montar, abertos, projeto, tmp_path
) -> None:
    original = projeto / "src" / "carrinho.js"
    antes = original.read_text(encoding="utf-8")
    ctx, falso = montar(
        "=== resumo ===\nO total não somava os itens; agora soma.\n"
        "=== arquivo: src/carrinho.js ===\n"
        "export function total(itens) { return itens.reduce((a, b) => a + b, 0); }\n"
    )
    r = await REGISTRO.executar(
        "propor_correcao",
        {"caminho": "src/carrinho.js", "projeto": "loja", "problema": "total sempre dá 0"},
        ctx,
    )
    corrigido = tmp_path / "rascunhos" / "correcoes" / "carrinho.corrigido.js"
    assert r.ok and "Não mexi no original" in r.mensagem
    assert original.read_text(encoding="utf-8") == antes
    assert "reduce" in corrigido.read_text(encoding="utf-8")
    assert abertos == [((original.resolve(), corrigido), True)]
    assert "total sempre dá 0" in falso.chamadas[0][1]["content"]


async def test_correcao_nunca_le_segredo(montar) -> None:
    ctx, falso = montar("nunca chamado")
    r = await REGISTRO.executar(
        "propor_correcao", {"caminho": ".env", "projeto": "loja", "problema": "erro"}, ctx
    )
    assert not r.ok and falso.chamadas == []
