"""Confere a sintaxe de um arquivo SEM executá-lo (só leitura do texto).

- Python: `ast.parse`; JSON: `json.loads`; TOML: `tomllib`; YAML: `yaml.safe_load_all`;
- JavaScript/TypeScript (e JSX): o analisador do próprio TypeScript que já vem em
  `desktop/node_modules`, chamado por um script fixo nosso (`sintaxe.cjs`). O conteúdo vai
  pela entrada padrão e só é analisado.

Sem Node ou sem o TypeScript instalado, JS/TS simplesmente não é conferido.
"""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import yaml

from jarvis.config import RAIZ_PROJETO
from jarvis.winapi import _SEM_JANELA

SCRIPT = Path(__file__).with_name("sintaxe.cjs")
VERIFICADOR = Path(__file__).with_name("verificar.cjs")
TYPESCRIPT = RAIZ_PROJETO / "desktop" / "node_modules" / "typescript"
JS_TS = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx"}
# JSON que aceita comentários (o TypeScript lê; json.loads não).
JSON_COM_COMENTARIOS = ("tsconfig", "jsconfig", ".eslintrc")


def erros_de_sintaxe(nome: str, conteudo: str) -> list[str]:
    """Lista curta de erros ("linha N: ..."); vazia = sem erro (ou tipo não conferido)."""
    sufixo = Path(nome).suffix.lower()
    base = Path(nome).name.lower()
    try:
        if sufixo == ".py":
            ast.parse(conteudo)
        elif sufixo == ".json" and not base.startswith(JSON_COM_COMENTARIOS):
            json.loads(conteudo)
        elif sufixo == ".toml":
            tomllib.loads(conteudo)
        elif sufixo in (".yaml", ".yml"):
            list(yaml.safe_load_all(conteudo))
        elif sufixo in JS_TS:
            return _erros_js(nome, conteudo)
    except SyntaxError as erro:
        return [f"linha {erro.lineno}: {erro.msg}"]
    except json.JSONDecodeError as erro:
        return [f"linha {erro.lineno}: {erro.msg}"]
    except (tomllib.TOMLDecodeError, yaml.YAMLError, ValueError, RecursionError) as erro:
        return [" ".join(str(erro).split())[:200]]
    return []


def _erros_js(nome: str, conteudo: str) -> list[str]:
    node = shutil.which("node")
    if node is None or not TYPESCRIPT.is_dir():
        return []
    try:
        saida = subprocess.run(
            [node, str(SCRIPT), str(TYPESCRIPT), Path(nome).suffix.lower()],
            input=conteudo.encode("utf-8"),
            capture_output=True,
            timeout=15,
            creationflags=_SEM_JANELA,
            check=False,
        )
        erros = json.loads(saida.stdout or b"[]")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []
    return [f"linha {e['linha']}: {e['texto']}"[:200] for e in erros[:8]]


def verificar_projeto(raiz: Path, propostos: dict[str, str], excluidos: list[str]) -> list[str]:
    """Tipos, imports e dependências do projeto com as propostas aplicadas (só análise)."""
    node = shutil.which("node")
    if node is None or not TYPESCRIPT.is_dir():
        return []
    entrada = {"raiz": str(raiz), "arquivos": propostos, "excluidos": excluidos}
    try:
        saida = subprocess.run(
            [node, str(VERIFICADOR), str(TYPESCRIPT)],
            input=json.dumps(entrada).encode("utf-8"),
            capture_output=True,
            timeout=90,
            creationflags=_SEM_JANELA,
            check=False,
        )
        return [str(e) for e in json.loads(saida.stdout)]
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []
