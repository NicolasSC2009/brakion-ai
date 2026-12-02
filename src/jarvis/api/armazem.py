"""Conversas e mensagens do Spike.AI, em `data/spike.db`.

Banco separado de propósito: o `data/jarvis.db` (fatos e lembretes) não muda de
esquema. As versões do esquema ficam em `PRAGMA user_version`, para migrações futuras.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

VERSAO_ESQUEMA = 2
_ESQUEMA = """
CREATE TABLE IF NOT EXISTS conversas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo TEXT NOT NULL,
    criada REAL NOT NULL,
    atualizada REAL NOT NULL,
    fixada INTEGER NOT NULL DEFAULT 0,
    arquivada INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS mensagens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversa_id INTEGER NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
    papel TEXT NOT NULL CHECK (papel IN ('usuario', 'assistente')),
    conteudo TEXT NOT NULL,
    criada REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'interrompida', 'erro'))
);
CREATE INDEX IF NOT EXISTS idx_mensagens_conversa ON mensagens (conversa_id, id);
"""
TITULO_PADRAO = "Nova conversa"


@dataclass(frozen=True)
class Conversa:
    id: int
    titulo: str
    criada: float
    atualizada: float
    fixada: bool
    arquivada: bool
    tipo: str = "chat"
    workspace: str | None = None

    def para_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Mensagem:
    id: int
    conversa_id: int
    papel: str
    conteudo: str
    criada: float
    status: str

    def para_json(self) -> dict:
        return asdict(self)


def titulo_da_mensagem(texto: str, maximo: int = 60) -> str:
    """Primeira linha da primeira mensagem, cortada numa palavra inteira."""
    linha = " ".join(texto.strip().splitlines()[0].split()) if texto.strip() else ""
    if not linha:
        return TITULO_PADRAO
    if len(linha) <= maximo:
        return linha
    corte = linha[:maximo].rsplit(" ", 1)[0]
    return (corte or linha[:maximo]) + "…"


class Armazem:
    def __init__(self, caminho: Path | str = ":memory:", relogio=time.time) -> None:
        if caminho != ":memory:":
            Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(caminho), check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._trava = threading.Lock()
        self._relogio = relogio
        with self._trava, self._con:
            self._con.execute("PRAGMA foreign_keys = ON")
            if caminho != ":memory:":
                # WAL: gravar sem travar leituras; resiste melhor a fechamentos bruscos.
                self._con.execute("PRAGMA journal_mode = WAL")
            self._con.executescript(_ESQUEMA)
            self._migrar()
            self._con.execute(f"PRAGMA user_version = {VERSAO_ESQUEMA}")

    def _migrar(self) -> None:
        """Migrações só acrescentam: nenhuma apaga ou reescreve dados."""
        colunas = {linha["name"] for linha in self._con.execute("PRAGMA table_info(conversas)")}
        # v2: conversas do Spike CODE (tipo "code") ligadas a um projeto (workspace).
        if "tipo" not in colunas:
            self._con.execute("ALTER TABLE conversas ADD COLUMN tipo TEXT NOT NULL DEFAULT 'chat'")
        if "workspace" not in colunas:
            self._con.execute("ALTER TABLE conversas ADD COLUMN workspace TEXT")

    def fechar(self) -> None:
        with self._trava:
            self._con.close()

    # ---------- conversas ----------

    def criar_conversa(
        self, titulo: str = TITULO_PADRAO, tipo: str = "chat", workspace: str | None = None
    ) -> Conversa:
        agora = self._relogio()
        with self._trava, self._con:
            cursor = self._con.execute(
                "INSERT INTO conversas (titulo, criada, atualizada, tipo, workspace) "
                "VALUES (?, ?, ?, ?, ?)",
                (titulo, agora, agora, tipo, workspace),
            )
        return self.obter_conversa(cursor.lastrowid)  # type: ignore[return-value]

    def obter_conversa(self, id_: int) -> Conversa | None:
        with self._trava:
            linha = self._con.execute("SELECT * FROM conversas WHERE id = ?", (id_,)).fetchone()
        return _conversa(linha) if linha else None

    def listar_conversas(
        self,
        arquivadas: bool = False,
        limite: int = 200,
        tipo: str = "chat",
        workspace: str | None = None,
    ) -> list[Conversa]:
        sql = "SELECT * FROM conversas WHERE arquivada = ? AND tipo = ?"
        valores: list = [int(arquivadas), tipo]
        if workspace is not None:
            sql += " AND workspace = ?"
            valores.append(workspace)
        with self._trava:
            linhas = self._con.execute(
                sql + " ORDER BY fixada DESC, atualizada DESC LIMIT ?", (*valores, limite)
            ).fetchall()
        return [_conversa(linha) for linha in linhas]

    def atualizar_conversa(
        self,
        id_: int,
        titulo: str | None = None,
        fixada: bool | None = None,
        arquivada: bool | None = None,
    ) -> Conversa | None:
        campos, valores = [], []
        if titulo is not None:
            campos.append("titulo = ?")
            valores.append(titulo.strip()[:120] or TITULO_PADRAO)
        if fixada is not None:
            campos.append("fixada = ?")
            valores.append(int(fixada))
        if arquivada is not None:
            campos.append("arquivada = ?")
            valores.append(int(arquivada))
        if campos:
            with self._trava, self._con:
                self._con.execute(
                    f"UPDATE conversas SET {', '.join(campos)} WHERE id = ?", (*valores, id_)
                )
        return self.obter_conversa(id_)

    def excluir_conversa(self, id_: int) -> bool:
        with self._trava, self._con:
            cursor = self._con.execute("DELETE FROM conversas WHERE id = ?", (id_,))
        return cursor.rowcount > 0

    def buscar(self, termo: str, limite: int = 30) -> list[Conversa]:
        """Conversas cujo título ou alguma mensagem contém o termo."""
        padrao = f"%{termo.strip()}%"
        with self._trava:
            linhas = self._con.execute(
                "SELECT DISTINCT c.* FROM conversas c "
                "LEFT JOIN mensagens m ON m.conversa_id = c.id "
                "WHERE c.titulo LIKE ? OR m.conteudo LIKE ? ORDER BY c.atualizada DESC LIMIT ?",
                (padrao, padrao, limite),
            ).fetchall()
        return [_conversa(linha) for linha in linhas]

    # ---------- mensagens ----------

    def adicionar_mensagem(
        self, conversa_id: int, papel: str, conteudo: str, status: str = "ok"
    ) -> Mensagem:
        agora = self._relogio()
        with self._trava, self._con:
            cursor = self._con.execute(
                "INSERT INTO mensagens (conversa_id, papel, conteudo, criada, status) "
                "VALUES (?, ?, ?, ?, ?)",
                (conversa_id, papel, conteudo, agora, status),
            )
            self._con.execute(
                "UPDATE conversas SET atualizada = ? WHERE id = ?", (agora, conversa_id)
            )
            linha = self._con.execute(
                "SELECT * FROM mensagens WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return _mensagem(linha)

    def listar_mensagens(self, conversa_id: int, limite: int | None = None) -> list[Mensagem]:
        """Em ordem cronológica; com `limite`, só as últimas."""
        with self._trava:
            if limite is None:
                linhas = self._con.execute(
                    "SELECT * FROM mensagens WHERE conversa_id = ? ORDER BY id", (conversa_id,)
                ).fetchall()
            else:
                linhas = self._con.execute(
                    "SELECT * FROM (SELECT * FROM mensagens WHERE conversa_id = ? "
                    "ORDER BY id DESC LIMIT ?) ORDER BY id",
                    (conversa_id, limite),
                ).fetchall()
        return [_mensagem(linha) for linha in linhas]


def _conversa(linha: sqlite3.Row) -> Conversa:
    return Conversa(
        id=linha["id"],
        titulo=linha["titulo"],
        criada=linha["criada"],
        atualizada=linha["atualizada"],
        fixada=bool(linha["fixada"]),
        arquivada=bool(linha["arquivada"]),
        tipo=linha["tipo"],
        workspace=linha["workspace"],
    )


def _mensagem(linha: sqlite3.Row) -> Mensagem:
    return Mensagem(
        id=linha["id"],
        conversa_id=linha["conversa_id"],
        papel=linha["papel"],
        conteudo=linha["conteudo"],
        criada=linha["criada"],
        status=linha["status"],
    )
