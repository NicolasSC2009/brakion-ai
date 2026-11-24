"""Banco SQLite local: fatos lembrados e lembretes/timers.

Um único arquivo (`data/jarvis.db`, fora do git). As skills rodam em threads
(`asyncio.to_thread`), então a conexão é compartilhada com uma trava.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jarvis.skills.web import normalizar_nome

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS fatos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    texto TEXT NOT NULL,
    criado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lembretes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    texto TEXT NOT NULL,
    quando TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'lembrete',
    status TEXT NOT NULL DEFAULT 'pendente',
    criado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lembretes_pendentes ON lembretes(status, quando);
"""


@dataclass(frozen=True)
class Fato:
    id: int
    texto: str


@dataclass(frozen=True)
class Lembrete:
    id: int
    texto: str
    quando: datetime
    tipo: str  # "lembrete" ou "timer"
    status: str  # "pendente", "disparado" ou "cancelado"


class Banco:
    def __init__(self, caminho: Path | str = ":memory:") -> None:
        if caminho != ":memory:":
            Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(caminho), check_same_thread=False)
        self._trava = threading.Lock()
        with self._trava:
            self._con.executescript(_ESQUEMA)

    def fechar(self) -> None:
        with self._trava:
            self._con.close()

    # ---------- fatos ----------

    def adicionar_fato(self, texto: str) -> int:
        with self._trava, self._con:
            cursor = self._con.execute(
                "INSERT INTO fatos (texto, criado) VALUES (?, ?)",
                (texto.strip(), datetime.now().isoformat(timespec="seconds")),
            )
            return int(cursor.lastrowid or 0)

    def listar_fatos(self, limite: int = 50) -> list[Fato]:
        with self._trava:
            linhas = self._con.execute(
                "SELECT id, texto FROM fatos ORDER BY id DESC LIMIT ?", (limite,)
            ).fetchall()
        return [Fato(i, t) for i, t in reversed(linhas)]

    def buscar_fatos(self, trecho: str) -> list[Fato]:
        """Fatos que contêm o trecho (sem diferenciar acentos e maiúsculas)."""
        alvo = normalizar_nome(trecho)
        return [f for f in self.listar_fatos(limite=10_000) if alvo in normalizar_nome(f.texto)]

    def remover_fatos(self, ids: list[int]) -> int:
        if not ids:
            return 0
        with self._trava, self._con:
            marcadores = ",".join("?" * len(ids))
            cursor = self._con.execute(f"DELETE FROM fatos WHERE id IN ({marcadores})", ids)
            return cursor.rowcount

    # ---------- lembretes ----------

    def criar_lembrete(self, texto: str, quando: datetime, tipo: str = "lembrete") -> int:
        with self._trava, self._con:
            cursor = self._con.execute(
                "INSERT INTO lembretes (texto, quando, tipo, criado) VALUES (?, ?, ?, ?)",
                (
                    texto.strip(),
                    quando.isoformat(timespec="seconds"),
                    tipo,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            return int(cursor.lastrowid or 0)

    def pendentes(self) -> list[Lembrete]:
        with self._trava:
            linhas = self._con.execute(
                "SELECT id, texto, quando, tipo, status FROM lembretes "
                "WHERE status = 'pendente' ORDER BY quando"
            ).fetchall()
        return [Lembrete(i, t, datetime.fromisoformat(q), tp, s) for i, t, q, tp, s in linhas]

    def obter_lembrete(self, id_: int) -> Lembrete | None:
        with self._trava:
            linha = self._con.execute(
                "SELECT id, texto, quando, tipo, status FROM lembretes WHERE id = ?", (id_,)
            ).fetchone()
        if linha is None:
            return None
        i, t, q, tp, s = linha
        return Lembrete(i, t, datetime.fromisoformat(q), tp, s)

    def marcar_lembrete(self, id_: int, status: str) -> bool:
        with self._trava, self._con:
            cursor = self._con.execute(
                "UPDATE lembretes SET status = ? WHERE id = ? AND status = 'pendente'",
                (status, id_),
            )
            return cursor.rowcount > 0
