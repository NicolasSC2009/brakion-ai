"""Workspace do Spike CODE: a pasta de projeto aberta, e tudo que acontece nela.

Garantias:
- todo caminho é RELATIVO à raiz e confinado nela (nada de "..", absolutos ou links
  que saiam da pasta);
- a raiz não pode ser a raiz de um disco nem pastas do sistema;
- cada leitura devolve uma "versão" (hash do conteúdo). Salvar com uma versão que não
  é mais a do disco dá conflito: nada é sobrescrito em silêncio;
- excluir vai para a Lixeira;
- alterações propostas pela IA só são aplicadas quando você aceita, e antes de
  aplicar o arquivo anterior é copiado para `data/backups/`.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

PESADAS = {
    "node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", "out", "target",
    ".next", ".turbo", ".cache", "coverage", ".pytest_cache", ".ruff_cache", ".mypy_cache",
    ".gradle", ".idea", "bin", "obj",
}  # fmt: skip
OCULTAS_SEMPRE = {".git"}
MAX_LEITURA = 2 * 1024 * 1024  # 2 MB: arquivo maior não abre no editor
LINGUAGENS = {
    ".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".jsx": "javascript", ".ts": "typescript", ".tsx": "typescript", ".json": "json",
    ".html": "html", ".css": "css", ".scss": "scss", ".md": "markdown", ".yaml": "yaml",
    ".yml": "yaml", ".toml": "ini", ".ini": "ini", ".sql": "sql", ".java": "java",
    ".kt": "kotlin", ".c": "c", ".h": "c", ".cpp": "cpp", ".cs": "csharp", ".go": "go",
    ".rs": "rust", ".php": "php", ".rb": "ruby", ".sh": "shell", ".ps1": "powershell",
    ".bat": "bat", ".xml": "xml", ".svg": "xml", ".vue": "html", ".prisma": "graphql",
    ".dart": "dart", ".lua": "lua", ".swift": "swift", ".txt": "plaintext",
}  # fmt: skip


class CaminhoInvalido(ValueError):
    pass


class Conflito(Exception):
    """O arquivo mudou no disco depois de lido."""


def _pastas_proibidas() -> list[Path]:
    sistema = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
    proibidas = [sistema]
    for variavel in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        if os.environ.get(variavel):
            proibidas.append(Path(os.environ[variavel]))
    return [p.resolve() for p in proibidas]


def validar_raiz(caminho: str | Path) -> Path:
    raiz = Path(caminho).expanduser()
    if not raiz.is_absolute():
        raise CaminhoInvalido("use o caminho completo da pasta")
    raiz = raiz.resolve()
    if not raiz.is_dir():
        raise CaminhoInvalido("pasta não encontrada")
    if raiz.parent == raiz:
        raise CaminhoInvalido("não abro a raiz de um disco como projeto")
    for proibida in _pastas_proibidas():
        if raiz == proibida or raiz.is_relative_to(proibida):
            raise CaminhoInvalido("não abro pastas do sistema como projeto")
    if raiz == Path.home().resolve():
        raise CaminhoInvalido("escolha a pasta do projeto, não a pasta do usuário inteira")
    return raiz


def versao_de(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()[:16]


def linguagem_de(nome: str) -> str:
    return LINGUAGENS.get(Path(nome).suffix.lower(), "plaintext")


@dataclass(frozen=True)
class Item:
    nome: str
    caminho: str  # relativo, com "/"
    tipo: str  # "pasta" ou "arquivo"
    pesada: bool = False


@dataclass
class Proposta:
    id: int
    caminho: str
    novo: str
    resumo: str
    original: str | None  # None = arquivo novo
    versao_base: str | None
    estado: str = "pendente"  # pendente / aceita / rejeitada / conflito
    criada: float = field(default_factory=time.time)
    backup: str | None = None

    def para_json(self) -> dict:
        dados = asdict(self)
        dados["novo_arquivo"] = self.original is None
        return dados


class Workspace:
    def __init__(
        self,
        raiz: str | Path,
        pasta_backups: Path,
        lixeira: Callable[[str], None] | None = None,
    ) -> None:
        self.raiz = validar_raiz(raiz)
        self.nome = self.raiz.name
        self.pasta_backups = pasta_backups
        self._lixeira = lixeira
        self._propostas: dict[int, Proposta] = {}
        self._proximo = 1
        self._trava = threading.Lock()

    # ------------------------------------------------------------ caminhos

    def resolver(self, relativo: str, deve_existir: bool = True) -> Path:
        texto = (relativo or "").replace("\\", "/").strip()
        if texto.startswith("/") or re.match(r"^[a-zA-Z]:", texto):
            raise CaminhoInvalido("use um caminho relativo ao projeto")
        partes = [p for p in texto.split("/") if p not in ("", ".")]
        if any(p == ".." for p in partes):
            raise CaminhoInvalido("o caminho sai da pasta do projeto")
        alvo = (self.raiz.joinpath(*partes)).resolve() if partes else self.raiz
        if not alvo.is_relative_to(self.raiz):
            raise CaminhoInvalido("o caminho sai da pasta do projeto")
        if deve_existir and not alvo.exists():
            raise FileNotFoundError(texto)
        return alvo

    def relativo(self, caminho: Path) -> str:
        return caminho.relative_to(self.raiz).as_posix()

    # ------------------------------------------------------------ árvore e busca

    def listar(self, relativo: str = "") -> list[Item]:
        pasta = self.resolver(relativo)
        if not pasta.is_dir():
            raise CaminhoInvalido("não é uma pasta")
        itens: list[Item] = []
        with os.scandir(pasta) as entradas:
            for entrada in entradas:
                if entrada.name in OCULTAS_SEMPRE:
                    continue
                eh_pasta = entrada.is_dir(follow_symlinks=False)
                itens.append(
                    Item(
                        nome=entrada.name,
                        caminho=self.relativo(Path(entrada.path)),
                        tipo="pasta" if eh_pasta else "arquivo",
                        pesada=eh_pasta and entrada.name.lower() in PESADAS,
                    )
                )
        itens.sort(key=lambda i: (i.tipo != "pasta", i.nome.lower()))
        return itens

    def _percorrer(self, limite_s: float = 3.0, maximo: int = 20000):
        fim = time.monotonic() + limite_s
        vistos = 0
        for raiz, pastas, arquivos in os.walk(self.raiz):
            pastas[:] = [p for p in pastas if p.lower() not in PESADAS and not p.startswith(".")]
            for nome in arquivos:
                vistos += 1
                if vistos > maximo or time.monotonic() > fim:
                    return
                yield Path(raiz) / nome

    def buscar_nomes(self, termo: str, limite: int = 50) -> list[str]:
        alvo = termo.lower().strip()
        if not alvo:
            return []
        achados = []
        for caminho in self._percorrer():
            if alvo in caminho.name.lower():
                achados.append(self.relativo(caminho))
                if len(achados) >= limite:
                    break
        return achados

    def buscar_texto(self, termo: str, limite: int = 40) -> list[dict]:
        """Linhas que contêm o termo (sem diferenciar maiúsculas), em arquivos de texto."""
        alvo = termo.lower()
        if len(alvo) < 2:
            return []
        achados: list[dict] = []
        for caminho in self._percorrer():
            if caminho.suffix.lower() not in LINGUAGENS or caminho.stat().st_size > 512_000:
                continue
            try:
                linhas = caminho.read_text(encoding="utf-8").splitlines()
            except (UnicodeDecodeError, OSError):
                continue
            for numero, linha in enumerate(linhas, 1):
                if alvo in linha.lower():
                    achados.append(
                        {
                            "caminho": self.relativo(caminho),
                            "linha": numero,
                            "texto": linha.strip()[:200],
                        }
                    )
                    if len(achados) >= limite:
                        return achados
        return achados

    # ------------------------------------------------------------ arquivos

    def ler(self, relativo: str) -> dict:
        alvo = self.resolver(relativo)
        if not alvo.is_file():
            raise CaminhoInvalido("não é um arquivo")
        tamanho = alvo.stat().st_size
        base = {
            "caminho": self.relativo(alvo),
            "tamanho": tamanho,
            "linguagem": linguagem_de(alvo.name),
        }
        if tamanho > MAX_LEITURA:
            return {
                **base,
                "conteudo": None,
                "versao": None,
                "motivo": "grande demais (mais de 2 MB)",
            }
        dados = alvo.read_bytes()
        if b"\x00" in dados[:8192]:
            return {
                **base,
                "conteudo": None,
                "versao": versao_de(dados),
                "motivo": "arquivo binário",
            }
        try:
            conteudo = dados.decode("utf-8")
        except UnicodeDecodeError:
            return {**base, "conteudo": None, "versao": versao_de(dados), "motivo": "não é UTF-8"}
        return {**base, "conteudo": conteudo, "versao": versao_de(dados)}

    def versao_atual(self, alvo: Path) -> str | None:
        return versao_de(alvo.read_bytes()) if alvo.is_file() else None

    def salvar(self, relativo: str, conteudo: str, versao_base: str | None) -> str:
        """Grava o arquivo. `versao_base` diferente da do disco = Conflito (nada é gravado)."""
        alvo = self.resolver(relativo, deve_existir=False)
        with self._trava:
            atual = self.versao_atual(alvo)
            if versao_base is not None and atual != versao_base:
                raise Conflito(relativo)
            if versao_base is None and atual is not None:
                raise Conflito(relativo)  # quem não leu não sobrescreve
            dados = conteudo.encode("utf-8")
            alvo.parent.mkdir(parents=True, exist_ok=True)
            temporario = alvo.with_name(alvo.name + ".spike-tmp")
            temporario.write_bytes(dados)
            temporario.replace(alvo)  # troca atômica: nunca fica meio escrito
            return versao_de(dados)

    def criar(self, relativo: str, tipo: str) -> Item:
        alvo = self.resolver(relativo, deve_existir=False)
        if alvo.exists():
            raise FileExistsError(relativo)
        if tipo == "pasta":
            alvo.mkdir(parents=True)
        else:
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.touch(exist_ok=False)
        return Item(alvo.name, self.relativo(alvo), "pasta" if tipo == "pasta" else "arquivo")

    def renomear(self, relativo: str, novo_relativo: str) -> Item:
        origem = self.resolver(relativo)
        destino = self.resolver(novo_relativo, deve_existir=False)
        if origem == self.raiz:
            raise CaminhoInvalido("não renomeio a pasta do projeto")
        if destino.exists():
            raise FileExistsError(novo_relativo)
        destino.parent.mkdir(parents=True, exist_ok=True)
        origem.rename(destino)
        return Item(
            destino.name, self.relativo(destino), "pasta" if destino.is_dir() else "arquivo"
        )

    def excluir(self, relativo: str) -> None:
        alvo = self.resolver(relativo)
        if alvo == self.raiz:
            raise CaminhoInvalido("não excluo a pasta do projeto")
        if self._lixeira is None:
            raise RuntimeError("Lixeira indisponível")
        self._lixeira(str(alvo))

    # ------------------------------------------------------------ propostas da IA

    def propor(self, relativo: str, novo: str, resumo: str) -> Proposta:
        alvo = self.resolver(relativo, deve_existir=False)
        original = None
        versao = None
        if alvo.exists():
            lido = self.ler(relativo)
            if lido["conteudo"] is None:
                raise CaminhoInvalido(f"não proponho alterações em {relativo}: {lido['motivo']}")
            original, versao = lido["conteudo"], lido["versao"]
        with self._trava:
            proposta = Proposta(
                id=self._proximo,
                caminho=self.relativo(alvo),
                novo=novo,
                resumo=resumo,
                original=original,
                versao_base=versao,
            )
            self._propostas[proposta.id] = proposta
            self._proximo += 1
        return proposta

    def propostas(self, so_pendentes: bool = False) -> list[Proposta]:
        lista = sorted(self._propostas.values(), key=lambda p: p.id)
        return [p for p in lista if p.estado == "pendente"] if so_pendentes else lista

    def obter_proposta(self, id_: int) -> Proposta:
        proposta = self._propostas.get(id_)
        if proposta is None:
            raise KeyError(id_)
        return proposta

    def rejeitar(self, id_: int) -> Proposta:
        proposta = self.obter_proposta(id_)
        if proposta.estado == "pendente":
            proposta.estado = "rejeitada"
        return proposta

    def aceitar(self, id_: int) -> Proposta:
        """Aplica a proposta se o arquivo não mudou desde que ela foi feita (senão: conflito)."""
        proposta = self.obter_proposta(id_)
        if proposta.estado != "pendente":
            return proposta
        alvo = self.resolver(proposta.caminho, deve_existir=False)
        with self._trava:
            atual = self.versao_atual(alvo)
            if atual != proposta.versao_base:
                proposta.estado = "conflito"
                return proposta
            if alvo.exists():
                proposta.backup = str(self._guardar_backup(alvo))
        try:
            self.salvar(proposta.caminho, proposta.novo, proposta.versao_base)
        except Conflito:
            proposta.estado = "conflito"
            return proposta
        proposta.estado = "aceita"
        return proposta

    def _guardar_backup(self, alvo: Path) -> Path:
        carimbo = time.strftime("%Y%m%d-%H%M%S")
        nome_ws = hashlib.sha256(str(self.raiz).encode()).hexdigest()[:8]
        destino = self.pasta_backups / f"{self.nome}-{nome_ws}" / carimbo / self.relativo(alvo)
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(alvo, destino)
        return destino
