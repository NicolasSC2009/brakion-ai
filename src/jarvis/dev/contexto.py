"""Contexto do projeto para o programador: estrutura, dependências e arquivos parecidos.

Com isso o código sai no jeito do projeto (mesma linguagem, bibliotecas e
estilo), em vez de um código genérico de tutorial.

Limites: o texto tem um teto de caracteres (o plano grátis conta tokens por
minuto), pastas pesadas ficam de fora e arquivos com cara de segredo
(.env, chaves) nunca entram, porque tudo isto vai para o LLM na nuvem.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from jarvis.dev.git import parece_segredo

_IGNORAR = {
    "node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", "out", "target",
    "coverage", ".next", ".turbo", ".cache", "android", "ios", "bin", "obj", "vendor",
    "data", "logs", "models",
}  # fmt: skip
_EXTENSOES_TEXTO = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".html", ".css",
    ".scss", ".json", ".md", ".sql", ".prisma", ".yaml", ".yml", ".toml", ".java", ".kt",
    ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".php", ".rb", ".swift", ".dart", ".lua",
}  # fmt: skip
MAX_ARVORE = 120
MAX_POR_ARQUIVO = 3000


def arvore(pasta: Path, profundidade: int = 4) -> list[str]:
    """Arquivos do projeto (caminhos relativos), sem pastas pesadas nem segredos."""
    itens: list[str] = []

    def visitar(atual: Path, nivel: int) -> None:
        if nivel > profundidade or len(itens) >= MAX_ARVORE:
            return
        try:
            entradas = sorted(os.scandir(atual), key=lambda e: (e.is_dir(), e.name.lower()))
        except OSError:
            return
        for entrada in entradas:
            if len(itens) >= MAX_ARVORE:
                return
            if entrada.name.startswith(".") and entrada.name not in (".env.example",):
                continue
            if entrada.is_dir(follow_symlinks=False):
                if entrada.name.lower() not in _IGNORAR:
                    visitar(Path(entrada.path), nivel + 1)
                continue
            relativo = Path(entrada.path).relative_to(pasta).as_posix()
            if not parece_segredo(relativo) and not relativo.endswith((".lock", "-lock.json")):
                itens.append(relativo)

    visitar(pasta, 1)
    return itens


def manifesto(pasta: Path) -> str:
    """Linguagem, dependências e scripts, lidos dos arquivos de configuração do projeto."""
    partes: list[str] = []
    package = pasta / "package.json"
    if package.exists():
        try:
            dados = json.loads(package.read_text(encoding="utf-8"))
            deps = sorted(dados.get("dependencies") or {})
            dev = sorted(dados.get("devDependencies") or {})
            partes.append(
                f"package.json: tipo={dados.get('type', 'commonjs')}; "
                f"dependências: {', '.join(deps) or 'nenhuma'}; "
                f"dev: {', '.join(dev) or 'nenhuma'}; "
                f"scripts: {', '.join(dados.get('scripts') or {}) or 'nenhum'}"
            )
        except (OSError, ValueError, AttributeError):
            pass
    for nome, linhas in (("pyproject.toml", 40), ("requirements.txt", 30), ("tsconfig.json", 25)):
        arquivo = pasta / nome
        if arquivo.exists():
            try:
                texto = arquivo.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            partes.append(f"{nome}:\n" + "\n".join(texto[:linhas]))
    return "\n\n".join(partes)


def _ler(pasta: Path, relativo: str, limite: int) -> str | None:
    if parece_segredo(relativo):
        return None
    caminho = pasta / relativo
    if caminho.suffix.lower() not in _EXTENSOES_TEXTO or not caminho.is_file():
        return None
    try:
        texto = caminho.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return None
    if len(texto) > limite:
        texto = texto[:limite] + "\n[... arquivo cortado ...]"
    return texto


def relevantes(pasta: Path, arquivos: list[str], alvo: str | None, pedido: str) -> list[str]:
    """Arquivos citados no pedido, o próprio alvo e vizinhos dele (para copiar o estilo)."""
    escolhidos: list[str] = []
    texto = pedido.lower()
    for relativo in arquivos:
        nome = relativo.rsplit("/", 1)[-1].lower()
        base = nome.rsplit(".", 1)[0]
        if nome in texto or (len(base) >= 4 and re.search(rf"\b{re.escape(base)}\b", texto)):
            escolhidos.append(relativo)
    if alvo:
        alvo = alvo.replace("\\", "/").strip("/")
        if alvo in arquivos:
            escolhidos.insert(0, alvo)
        pasta_alvo = alvo.rsplit("/", 1)[0] if "/" in alvo else ""
        sufixo = Path(alvo).suffix
        vizinhos = [
            a
            for a in arquivos
            if a != alvo
            and (a.rsplit("/", 1)[0] if "/" in a else "") == pasta_alvo
            and Path(a).suffix == sufixo
        ]
        escolhidos.extend(vizinhos[:2])
    vistos: set[str] = set()
    return [a for a in escolhidos if not (a in vistos or vistos.add(a))]


def montar_contexto(
    pasta: Path,
    nome_projeto: str,
    alvo: str | None,
    pedido: str,
    maximo: int,
    ler_alvo: bool = True,
) -> str:
    """`ler_alvo=False` quando o alvo já vai inteiro na mensagem (revisão, correção)."""
    arquivos = arvore(pasta)
    partes = [f"Projeto: {nome_projeto}", "Arquivos:\n" + "\n".join(arquivos)]
    if info := manifesto(pasta):
        partes.append(info)
    texto = "\n\n".join(partes)[: maximo // 2]
    for relativo in relevantes(pasta, arquivos, alvo, pedido):
        if not ler_alvo and alvo and relativo == alvo.replace("\\", "/").strip("/"):
            continue
        restante = maximo - len(texto)
        if restante < 400:
            break
        conteudo = _ler(pasta, relativo, min(MAX_POR_ARQUIVO, restante - 100))
        if conteudo is not None:
            texto += f"\n\n--- {relativo} ---\n{conteudo}"
    return texto
