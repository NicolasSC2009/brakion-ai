"""Criar e ler arquivos de código com caminhos validados.

Criar:
- só caminho RELATIVO, sem "..", sem pasta escondida (.git, .vscode) e sem
  node_modules: o arquivo fica dentro do projeto ou da pasta de rascunhos;
- só extensões da lista do config (nada que o Windows rode com dois cliques);
- nunca sobrescreve: dentro de um projeto, se já existe, recusa; nos rascunhos,
  ganha um número no fim (teste_2.py);
- o Jarvis só escreve o arquivo e abre no editor. Quem roda é você.

Ler: mesmas regras de caminho, e arquivos com cara de segredo (.env, chaves)
nunca são lidos, porque o conteúdo iria para o LLM na nuvem.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from jarvis.dev.git import parece_segredo

MAX_CONTEUDO = 60_000
MAX_LEITURA = 8_000
_PARTE = re.compile(r"^[\w][\w .@()-]{0,80}$")
_PASTAS_PROIBIDAS = {"node_modules", ".git", ".venv", "venv", "__pycache__"}


class CaminhoRecusado(ValueError):
    pass


def validar_relativo(caminho: str) -> Path:
    texto = caminho.strip().replace("\\", "/").strip("/")
    if not texto or re.match(r"^[a-zA-Z]:", texto) or caminho.strip().startswith(("/", "\\")):
        raise CaminhoRecusado("use um caminho relativo ao projeto")
    partes = texto.split("/")
    if len(partes) > 6:
        raise CaminhoRecusado("caminho fundo demais")
    for parte in partes:
        if parte in ("", ".", "..") or not _PARTE.match(parte) or parte.endswith((".", " ")):
            raise CaminhoRecusado(f"parte inválida no caminho: {parte!r}")
        if parte.lower() in _PASTAS_PROIBIDAS:
            raise CaminhoRecusado(f"não mexo em {parte}")
    return Path(*partes)


def _dentro(base: Path, relativo: Path) -> Path:
    base = base.resolve()
    alvo = (base / relativo).resolve()
    if not alvo.is_relative_to(base):
        raise CaminhoRecusado("o caminho sai da pasta permitida")
    return alvo


def caminho_para_criar(
    base: Path, relativo: str, extensoes: Sequence[str], sobrescrever_com_numero: bool
) -> Path:
    rel = validar_relativo(relativo)
    if rel.suffix.lower() not in {e.lower() for e in extensoes}:
        raise CaminhoRecusado(f"não crio arquivos {rel.suffix or 'sem extensão'}")
    if parece_segredo(rel.as_posix()):
        raise CaminhoRecusado("não crio arquivos de segredo")
    alvo = _dentro(base, rel)
    if not alvo.exists():
        return alvo
    if not sobrescrever_com_numero:
        raise FileExistsError(rel.as_posix())
    for n in range(2, 100):
        candidato = alvo.with_name(f"{alvo.stem}_{n}{alvo.suffix}")
        if not candidato.exists():
            return candidato
    raise FileExistsError(rel.as_posix())


def criar_arquivo(alvo: Path, conteudo: str) -> None:
    if len(conteudo) > MAX_CONTEUDO:
        raise ValueError("conteúdo grande demais")
    alvo.parent.mkdir(parents=True, exist_ok=True)
    # "x": falha se o arquivo aparecer entre a checagem e a escrita.
    with alvo.open("x", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write(conteudo if conteudo.endswith("\n") else conteudo + "\n")


def ler_arquivo(base: Path, relativo: str, limite: int = MAX_LEITURA) -> tuple[Path, str, bool]:
    """(caminho, texto, cortado?) de um arquivo do projeto."""
    rel = validar_relativo(relativo)
    if parece_segredo(rel.as_posix()):
        raise CaminhoRecusado("esse arquivo parece guardar senhas ou chaves; não leio")
    alvo = _dentro(base, rel)
    if not alvo.is_file():
        raise FileNotFoundError(rel.as_posix())
    bruto = alvo.read_bytes()[: limite * 4]
    if b"\x00" in bruto[:4096]:
        raise CaminhoRecusado("não é um arquivo de texto")
    texto = bruto.decode("utf-8", errors="replace").replace("\r\n", "\n")
    return alvo, texto[:limite], len(texto) > limite


def procurar_arquivo(base: Path, nome: str, limite: int = 2000) -> list[str]:
    """Caminhos relativos de arquivos com esse nome (para "abre o arquivo X")."""
    alvo = nome.strip().lower()
    achados: list[str] = []
    vistos = 0
    for caminho in base.rglob("*"):
        vistos += 1
        if vistos > limite * 20:
            break
        partes = caminho.relative_to(base).parts
        if any(p.lower() in _PASTAS_PROIBIDAS or p.startswith(".") for p in partes[:-1]):
            continue
        if caminho.name.lower() == alvo and caminho.is_file():
            achados.append(caminho.relative_to(base).as_posix())
            if len(achados) >= 5:
                break
    return achados
