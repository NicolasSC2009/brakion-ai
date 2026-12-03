"""Workspace do Brakion CODE: a pasta de projeto aberta, e tudo que acontece nela.

Garantias:
- todo caminho é RELATIVO à raiz e confinado nela (nada de "..", absolutos ou links
  que saiam da pasta);
- a raiz não pode ser a raiz de um disco nem pastas do sistema;
- cada leitura devolve uma "versão" (hash do conteúdo). Salvar com uma versão que não
  é mais a do disco dá conflito: nada é sobrescrito em silêncio;
- excluir vai para a Lixeira;
- alterações propostas pela IA só são aplicadas quando você aceita, e antes de
  aplicar o arquivo anterior é copiado para `data/backups/`. As pendentes formam um
  RASCUNHO que o agente enxerga (`ler_virtual`), e ficam salvas para sobreviver a um
  reinício. Cada aceite é um lote que dá para desfazer.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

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
    excluir: bool = False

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
        arquivo_estado: Path | None = None,
    ) -> None:
        self.raiz = validar_raiz(raiz)
        self.nome = self.raiz.name
        self.pasta_backups = pasta_backups
        self._lixeira = lixeira
        self._propostas: dict[int, Proposta] = {}
        self._proximo = 1
        self._trava = threading.Lock()
        self.plano: list[dict] = []  # [{texto, feita}]
        self.comandos: list[dict] = []  # sugeridos ao usuário: [{comando, motivo}]
        self._lotes: list[list[dict]] = []
        self._arquivo_estado = arquivo_estado
        self._carregar_estado()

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

    def propor(self, relativo: str, novo: str, resumo: str, excluir: bool = False) -> Proposta:
        """Cria a proposta do arquivo, ou atualiza a pendente que já existe para ele."""
        alvo = self.resolver(relativo, deve_existir=False)
        if alvo == self.raiz or alvo.is_dir():
            raise CaminhoInvalido(f"{relativo} é uma pasta")
        original = None
        versao = None
        if alvo.exists():
            lido = self.ler(relativo)
            if lido["conteudo"] is None:
                raise CaminhoInvalido(f"não proponho alterações em {relativo}: {lido['motivo']}")
            original, versao = lido["conteudo"], lido["versao"]
        elif excluir and self._pendente(self.relativo(alvo)) is None:
            raise FileNotFoundError(relativo)
        with self._trava:
            pendente = self._pendente(self.relativo(alvo))
            if pendente is not None and pendente.versao_base == versao:
                pendente.novo, pendente.excluir = novo, excluir
                pendente.resumo = resumo or pendente.resumo
                # Voltou ao que está no disco (ou desistiu de um arquivo novo): nada a propor.
                if (excluir and original is None) or (not excluir and novo == original):
                    pendente.estado = "rejeitada"
                proposta = pendente
            else:
                if pendente is not None:  # o arquivo mudou por fora: aquela não vale mais
                    pendente.estado = "conflito"
                proposta = Proposta(
                    id=self._proximo,
                    caminho=self.relativo(alvo),
                    novo=novo,
                    resumo=resumo,
                    original=original,
                    versao_base=versao,
                    excluir=excluir,
                )
                self._propostas[proposta.id] = proposta
                self._proximo += 1
        self._salvar_estado()
        return proposta

    def propostas(self, so_pendentes: bool = False) -> list[Proposta]:
        lista = sorted(self._propostas.values(), key=lambda p: p.id)
        return [p for p in lista if p.estado == "pendente"] if so_pendentes else lista

    def _pendente(self, relativo: str) -> Proposta | None:
        # Windows não diferencia maiúsculas nos caminhos.
        alvo = relativo.lower()
        return next(
            (
                p
                for p in self._propostas.values()
                if p.estado == "pendente" and p.caminho.lower() == alvo
            ),
            None,
        )

    def obter_proposta(self, id_: int) -> Proposta:
        proposta = self._propostas.get(id_)
        if proposta is None:
            raise KeyError(id_)
        return proposta

    def rejeitar(self, id_: int) -> Proposta:
        proposta = self.obter_proposta(id_)
        if proposta.estado == "pendente":
            proposta.estado = "rejeitada"
            self._salvar_estado()
        return proposta

    def rejeitar_todas(self) -> list[Proposta]:
        pendentes = self.propostas(so_pendentes=True)
        for proposta in pendentes:
            proposta.estado = "rejeitada"
        self._salvar_estado()
        return pendentes

    def aceitar(self, id_: int) -> Proposta:
        """Aplica a proposta se o arquivo não mudou desde que ela foi feita (senão: conflito)."""
        proposta = self.obter_proposta(id_)
        if proposta.estado == "pendente":
            self._aceitar_lote([proposta])
        return proposta

    def aceitar_todas(self) -> list[Proposta]:
        """Aceita todas as pendentes como UM lote (dá para desfazer de uma vez)."""
        pendentes = self.propostas(so_pendentes=True)
        self._aceitar_lote(pendentes)
        return pendentes

    def _aceitar_lote(self, propostas: list[Proposta]) -> None:
        lote: list[dict] = []
        try:
            for proposta in propostas:
                if (item := self._aplicar(proposta)) is not None:
                    lote.append(item)
        finally:
            if lote:
                self._lotes = [*self._lotes, lote][-20:]
            self._salvar_estado()

    def _aplicar(self, proposta: Proposta) -> dict | None:
        alvo = self.resolver(proposta.caminho, deve_existir=False)
        with self._trava:
            atual = self.versao_atual(alvo)
            pronto = None if proposta.excluir else versao_de(proposta.novo.encode("utf-8"))
            if atual == pronto and atual != proposta.versao_base:
                # Já está no disco (ex.: o app fechou no meio de um aceite): nada a fazer.
                proposta.estado = "aceita"
                return None
            if atual != proposta.versao_base:
                proposta.estado = "conflito"
                return None
            if alvo.exists():
                proposta.backup = str(self._guardar_backup(alvo, proposta.id))
        versao = None
        try:
            if proposta.excluir:
                self.excluir(proposta.caminho)
            else:
                versao = self.salvar(proposta.caminho, proposta.novo, proposta.versao_base)
        except Conflito:
            proposta.estado = "conflito"
            return None
        proposta.estado = "aceita"
        return {"caminho": proposta.caminho, "backup": proposta.backup, "versao": versao}

    def pode_desfazer(self) -> int:
        """Quantos arquivos o último lote aceito mudou (0 = nada a desfazer)."""
        return len(self._lotes[-1]) if self._lotes else 0

    def desfazer_lote(self) -> dict:
        """Volta os arquivos do último lote aceito. Quem mudou depois fica como está."""
        if not self._lotes:
            raise KeyError("nada a desfazer")
        lote = self._lotes.pop()
        voltaram: list[str] = []
        mantidos: list[str] = []
        for item in reversed(lote):
            alvo = self.resolver(item["caminho"], deve_existir=False)
            if self.versao_atual(alvo) != item["versao"]:
                mantidos.append(item["caminho"])
                continue
            if item["backup"] is None:
                self.excluir(item["caminho"])  # era arquivo novo: vai para a Lixeira
            else:
                conteudo = Path(item["backup"]).read_bytes().decode("utf-8")
                self.salvar(item["caminho"], conteudo, item["versao"])
            voltaram.append(item["caminho"])
        self._salvar_estado()
        return {"voltaram": voltaram, "mantidos": mantidos}

    # ------------------------------------------------------------ rascunho (disco + pendentes)

    def ler_virtual(self, relativo: str) -> dict:
        """Como `ler`, mas enxergando as propostas pendentes (é o que o agente vê)."""
        alvo = self.resolver(relativo, deve_existir=False)
        pendente = self._pendente(self.relativo(alvo)) if alvo != self.raiz else None
        if pendente is None:
            return {**self.ler(relativo), "pendente": False}
        if pendente.excluir:
            raise FileNotFoundError(f"{relativo} (exclusão proposta)")
        return {
            "caminho": pendente.caminho,
            "tamanho": len(pendente.novo.encode("utf-8")),
            "linguagem": linguagem_de(pendente.caminho),
            "conteudo": pendente.novo,
            "versao": None,
            "pendente": True,
        }

    def arquivos_virtuais(self, padrao: str = "", limite: int = 400) -> list[str]:
        """Arquivos do projeto (com os propostos, sem os de exclusão proposta)."""
        pendentes = self.propostas(so_pendentes=True)
        nomes = {self.relativo(c) for c in self._percorrer()}
        nomes |= {p.caminho for p in pendentes if not p.excluir}
        nomes -= {p.caminho for p in pendentes if p.excluir}
        if padrao:
            alvo = padrao.lower().replace("\\", "/")
            if any(c in alvo for c in "*?["):
                nomes = {
                    n
                    for n in nomes
                    if fnmatch.fnmatch(n.lower(), alvo)
                    or fnmatch.fnmatch(n.rsplit("/", 1)[-1].lower(), alvo)
                }
            else:
                nomes = {n for n in nomes if alvo in n.lower()}
        return sorted(nomes)[:limite]

    def buscar_texto_virtual(self, termo: str, limite: int = 60) -> list[dict]:
        """Linhas com o termo no rascunho: as propostas valem no lugar do disco."""
        pendentes = {p.caminho: p for p in self.propostas(so_pendentes=True)}
        achados: list[dict] = []
        alvo = termo.lower()
        for proposta in pendentes.values():
            if proposta.excluir:
                continue
            for numero, linha in enumerate(proposta.novo.splitlines(), 1):
                if alvo in linha.lower():
                    achados.append(
                        {
                            "caminho": proposta.caminho,
                            "linha": numero,
                            "texto": linha.strip()[:200],
                        }
                    )
        for achado in self.buscar_texto(termo, limite):
            if achado["caminho"] not in pendentes:
                achados.append(achado)
        return achados[:limite]

    # ------------------------------------------------------------ plano e estado salvo

    def definir_plano(self, etapas: list[str]) -> None:
        self.plano = [{"texto": e, "feita": False} for e in etapas]
        self._salvar_estado()

    def marcar_etapa(self, numero: int, feita: bool = True) -> None:
        self.plano[numero - 1]["feita"] = feita
        self._salvar_estado()

    def sugerir_comandos(self, comandos: list[dict]) -> None:
        self.comandos = comandos[-12:]
        self._salvar_estado()

    def _salvar_estado(self) -> None:
        if self._arquivo_estado is None:
            return
        dados = {
            "raiz": str(self.raiz),
            "plano": self.plano,
            "comandos": self.comandos,
            "lotes": self._lotes,
            "proximo": self._proximo,
            "propostas": [asdict(p) for p in self.propostas(so_pendentes=True)],
        }
        try:
            self._arquivo_estado.parent.mkdir(parents=True, exist_ok=True)
            temporario = self._arquivo_estado.with_suffix(".tmp")
            temporario.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
            temporario.replace(self._arquivo_estado)
        except OSError:
            log.warning("Não consegui salvar o rascunho do projeto", exc_info=True)

    def _carregar_estado(self) -> None:
        if self._arquivo_estado is None or not self._arquivo_estado.exists():
            return
        try:
            dados = json.loads(self._arquivo_estado.read_text(encoding="utf-8"))
            if dados["raiz"] != str(self.raiz):
                return
            propostas = {p["id"]: Proposta(**p) for p in dados["propostas"]}
            self.plano, self.comandos = dados["plano"], dados["comandos"]
            self._lotes, self._proximo = dados["lotes"], dados["proximo"]
            self._propostas = propostas
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("Rascunho salvo ilegível; começando vazio")

    def _guardar_backup(self, alvo: Path, id_: int) -> Path:
        carimbo = f"{time.strftime('%Y%m%d-%H%M%S')}-{id_}"
        nome_ws = hashlib.sha256(str(self.raiz).encode()).hexdigest()[:8]
        destino = self.pasta_backups / f"{self.nome}-{nome_ws}" / carimbo / self.relativo(alvo)
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(alvo, destino)
        return destino
