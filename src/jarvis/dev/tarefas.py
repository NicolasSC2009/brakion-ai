"""Tarefas que o próprio projeto declara: scripts do package.json, pytest e ruff.

O Jarvis não inventa comandos: só roda o que o projeto já tem. O LLM escolhe
o NOME da tarefa ("test", "build", "dev"); o comando sai daqui.

- Servidores (dev, start, serve, watch...) não terminam sozinhos: abrem num
  terminal visível, que é seu para acompanhar e fechar.
- Tarefas com cara de perigo (deploy, publish, migrate, seed, reset...)
  pedem confirmação antes de rodar.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from jarvis.skills.web import normalizar_nome

NOME_SCRIPT = re.compile(r"^[\w:.-]{1,60}$")
_SERVIDOR_NOME = re.compile(
    r"(?:^|[:._-])(?:dev|start|serve|server|watch|preview|studio)(?:$|[:._-])"
)
_SERVIDOR_COMANDO = re.compile(
    r"nodemon|--watch|\bwatch\b|tsx watch|vite(?!\s+build)\s*$|next dev|prisma studio"
)
_PERIGO = re.compile(
    r"deploy|publish|release|push|prod|migrat|seed|reset|drop|purge|wipe|destroy|"
    r"uninstall|--force|\brm\s+-|rimraf\s+(?!dist|build|out|\.next|coverage)|"
    # Banco de dados: qualquer script db:* e o prisma (menos generate e studio).
    r"^db[:._-]|database|prisma\s+(?!generate|studio)|\bpull\b|"
    # Em português, como nos seus projetos: limpar, apagar, anonimizar...
    r"limpa|apag|exclu|remov|anonimiz|producao",
    re.IGNORECASE,
)

# Como o usuário costuma falar → nomes de tarefa que isso pode ser (em ordem).
SINONIMOS: dict[str, tuple[str, ...]] = {
    "teste": ("test", "testes", "tests", "test:unit"),
    "testes": ("test", "testes", "tests", "test:unit"),
    "test": ("test", "testes"),
    "servidor": ("dev", "start", "serve"),
    "rodar": ("dev", "start"),
    "iniciar": ("dev", "start"),
    "start": ("start", "dev"),
    "compilar": ("build",),
    "build": ("build",),
    "buildar": ("build",),
    "lint": ("lint", "check"),
    "verificar": ("lint", "typecheck", "check"),
    "checar": ("lint", "typecheck", "check"),
    "tipos": ("typecheck", "type-check", "tsc"),
    "formatar": ("format", "fmt", "prettier"),
}


@dataclass(frozen=True)
class Tarefa:
    nome: str
    comando: tuple[str, ...]
    servidor: bool = False
    arriscada: bool = False
    detalhe: str = ""  # o que o script faz (do package.json), para o LLM entender


def _tarefas_npm(pasta: Path) -> list[Tarefa]:
    arquivo = pasta / "package.json"
    if not arquivo.exists():
        return []
    try:
        scripts = json.loads(arquivo.read_text(encoding="utf-8")).get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        return []
    tarefas = []
    for nome, comando in scripts.items():
        if not isinstance(comando, str) or not NOME_SCRIPT.match(nome):
            continue
        # pre/post rodam sozinhos junto do script principal.
        if re.match(r"^(pre|post)", nome) and re.sub(r"^(pre|post)", "", nome) in scripts:
            continue
        tarefas.append(
            Tarefa(
                nome=nome,
                comando=("npm", "run", nome),
                servidor=bool(_SERVIDOR_NOME.search(nome) or _SERVIDOR_COMANDO.search(comando)),
                arriscada=bool(_PERIGO.search(nome) or _PERIGO.search(comando)),
                detalhe=comando[:120],
            )
        )
    return tarefas


def _tarefas_python(pasta: Path) -> list[Tarefa]:
    pyproject = pasta / "pyproject.toml"
    if not pyproject.exists():
        return []
    try:
        texto = pyproject.read_text(encoding="utf-8")
    except OSError:
        return []
    executor = ("uv", "run") if (pasta / "uv.lock").exists() else ("python", "-m")
    tarefas = []
    if "pytest" in texto or (pasta / "tests").is_dir():
        tarefas.append(Tarefa("testes", (*executor, "pytest", "-q"), detalhe="pytest -q"))
    if "ruff" in texto:
        tarefas.append(Tarefa("lint", (*executor, "ruff", "check", "."), detalhe="ruff check ."))
    return tarefas


def detectar_tarefas(pasta: Path) -> list[Tarefa]:
    return _tarefas_npm(pasta) + _tarefas_python(pasta)


def escolher_tarefa(pedido: str, tarefas: list[Tarefa]) -> Tarefa | None:
    """Nome exato, depois sinônimos ("os testes" → test), depois aproximado."""
    from rapidfuzz import fuzz, process

    if not tarefas:
        return None
    por_nome = {t.nome.lower(): t for t in tarefas}
    alvo = normalizar_nome(pedido)
    if alvo in por_nome:
        return por_nome[alvo]
    palavras = re.findall(r"[\w:.-]+", alvo)
    for palavra in palavras:
        if palavra in por_nome:
            return por_nome[palavra]
        for candidato in SINONIMOS.get(palavra, ()):
            if candidato in por_nome:
                return por_nome[candidato]
    melhor = process.extractOne(alvo, list(por_nome), scorer=fuzz.WRatio, score_cutoff=85)
    return por_nome[melhor[0]] if melhor else None


def descrever_tarefas(tarefas: list[Tarefa]) -> str:
    return ", ".join(t.nome for t in tarefas)
