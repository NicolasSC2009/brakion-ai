"""Conversas e mensagens do Brakion.AI, em `data/spike.db`.

Banco separado de propósito: o `data/jarvis.db` (fatos e lembretes) não muda de
esquema. As versões do esquema ficam em `PRAGMA user_version`, para migrações futuras.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

VERSAO_ESQUEMA = 4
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
CREATE TABLE IF NOT EXISTS projetos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT '',
    icone TEXT NOT NULL DEFAULT 'folder',
    cor TEXT NOT NULL DEFAULT 'indigo',
    caminho TEXT,
    notas TEXT NOT NULL DEFAULT '',
    criado REAL NOT NULL,
    acessado REAL NOT NULL,
    arquivado INTEGER NOT NULL DEFAULT 0
);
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
    projeto_id: int | None = None

    def para_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Projeto:
    id: int
    nome: str
    descricao: str
    icone: str
    cor: str
    caminho: str | None
    notas: str
    criado: float
    acessado: float
    arquivado: bool
    conversas: int = 0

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
    ferramentas: list[dict] | None = None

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
        # v2: conversas do Brakion CODE (tipo "code") ligadas a um projeto (workspace).
        if "tipo" not in colunas:
            self._con.execute("ALTER TABLE conversas ADD COLUMN tipo TEXT NOT NULL DEFAULT 'chat'")
        if "workspace" not in colunas:
            self._con.execute("ALTER TABLE conversas ADD COLUMN workspace TEXT")
        # v3: conversas do chat ligadas a um projeto do Brakion.AI.
        if "projeto_id" not in colunas:
            self._con.execute("ALTER TABLE conversas ADD COLUMN projeto_id INTEGER")

        # v4: ferramentas usadas em cada resposta (transparência no histórico).
        colunas = {linha["name"] for linha in self._con.execute("PRAGMA table_info(mensagens)")}
        if "ferramentas" not in colunas:
            self._con.execute("ALTER TABLE mensagens ADD COLUMN ferramentas TEXT")

    def fechar(self) -> None:
        with self._trava:
            self._con.close()

    # ---------- conversas ----------

    def criar_conversa(
        self,
        titulo: str = TITULO_PADRAO,
        tipo: str = "chat",
        workspace: str | None = None,
        projeto_id: int | None = None,
    ) -> Conversa:
        agora = self._relogio()
        with self._trava, self._con:
            cursor = self._con.execute(
                "INSERT INTO conversas (titulo, criada, atualizada, tipo, workspace, projeto_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (titulo, agora, agora, tipo, workspace, projeto_id),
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
        projeto_id: int | None = None,
    ) -> list[Conversa]:
        sql = "SELECT * FROM conversas WHERE arquivada = ? AND tipo = ?"
        valores: list = [int(arquivadas), tipo]
        if workspace is not None:
            sql += " AND workspace = ?"
            valores.append(workspace)
        if projeto_id is not None:
            sql += " AND projeto_id = ?"
            valores.append(projeto_id)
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
        projeto_id: object = ...,
    ) -> Conversa | None:
        """`projeto_id`: omitido = não muda; None = tira do projeto; número = move."""
        campos, valores = [], []
        if projeto_id is not ...:
            campos.append("projeto_id = ?")
            valores.append(projeto_id)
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

    # ---------- projetos ----------

    def criar_projeto(
        self,
        nome: str,
        descricao: str = "",
        icone: str = "folder",
        cor: str = "indigo",
        caminho: str | None = None,
    ) -> Projeto:
        agora = self._relogio()
        with self._trava, self._con:
            cursor = self._con.execute(
                "INSERT INTO projetos (nome, descricao, icone, cor, caminho, criado, acessado) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (nome.strip(), descricao.strip(), icone, cor, caminho, agora, agora),
            )
        return self.obter_projeto(cursor.lastrowid)  # type: ignore[return-value]

    def _projeto(self, linha: sqlite3.Row) -> Projeto:
        conversas = self._con.execute(
            "SELECT COUNT(*) FROM conversas WHERE projeto_id = ?", (linha["id"],)
        ).fetchone()[0]
        return Projeto(
            id=linha["id"],
            nome=linha["nome"],
            descricao=linha["descricao"],
            icone=linha["icone"],
            cor=linha["cor"],
            caminho=linha["caminho"],
            notas=linha["notas"],
            criado=linha["criado"],
            acessado=linha["acessado"],
            arquivado=bool(linha["arquivado"]),
            conversas=conversas,
        )

    def obter_projeto(self, id_: int) -> Projeto | None:
        with self._trava:
            linha = self._con.execute("SELECT * FROM projetos WHERE id = ?", (id_,)).fetchone()
            return self._projeto(linha) if linha else None

    def listar_projetos(self, arquivados: bool = False) -> list[Projeto]:
        with self._trava:
            linhas = self._con.execute(
                "SELECT * FROM projetos WHERE arquivado = ? ORDER BY acessado DESC",
                (int(arquivados),),
            ).fetchall()
            return [self._projeto(linha) for linha in linhas]

    def atualizar_projeto(self, id_: int, **campos) -> Projeto | None:
        permitidos = {"nome", "descricao", "icone", "cor", "caminho", "notas", "arquivado"}
        mudancas = {k: v for k, v in campos.items() if k in permitidos}
        if "arquivado" in mudancas:
            mudancas["arquivado"] = int(bool(mudancas["arquivado"]))
        if mudancas:
            sql = ", ".join(f"{k} = ?" for k in mudancas)
            with self._trava, self._con:
                self._con.execute(
                    f"UPDATE projetos SET {sql} WHERE id = ?", (*mudancas.values(), id_)
                )
        return self.obter_projeto(id_)

    def tocar_projeto(self, id_: int) -> None:
        """Marca o último acesso (a lista mostra os usados há menos tempo primeiro)."""
        with self._trava, self._con:
            self._con.execute(
                "UPDATE projetos SET acessado = ? WHERE id = ?", (self._relogio(), id_)
            )

    def excluir_projeto(self, id_: int) -> bool:
        """Apaga o projeto. As conversas dele NÃO são apagadas: só deixam de estar nele."""
        with self._trava, self._con:
            self._con.execute("UPDATE conversas SET projeto_id = NULL WHERE projeto_id = ?", (id_,))
            cursor = self._con.execute("DELETE FROM projetos WHERE id = ?", (id_,))
        return cursor.rowcount > 0

    # ---------- mensagens ----------

    def adicionar_mensagem(
        self,
        conversa_id: int,
        papel: str,
        conteudo: str,
        status: str = "ok",
        ferramentas: list[dict] | None = None,
    ) -> Mensagem:
        agora = self._relogio()
        with self._trava, self._con:
            cursor = self._con.execute(
                "INSERT INTO mensagens "
                "(conversa_id, papel, conteudo, criada, status, ferramentas) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    conversa_id,
                    papel,
                    conteudo,
                    agora,
                    status,
                    json.dumps(ferramentas, ensure_ascii=False) if ferramentas else None,
                ),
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
        projeto_id=linha["projeto_id"],
    )


def _mensagem(linha: sqlite3.Row) -> Mensagem:
    return Mensagem(
        id=linha["id"],
        conversa_id=linha["conversa_id"],
        papel=linha["papel"],
        conteudo=linha["conteudo"],
        criada=linha["criada"],
        status=linha["status"],
        ferramentas=json.loads(linha["ferramentas"]) if linha["ferramentas"] else None,
    )
