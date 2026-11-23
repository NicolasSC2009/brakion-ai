"""Memória curta da conversa (a persistente, em SQLite, entra na F4).

Guardamos a conversa por TROCA (a pergunta do usuário mais tudo o que veio
depois dela: chamadas de ferramenta, resultados e a resposta final). Cortar
por troca, e não por mensagem, evita mandar ao LLM um resultado de
ferramenta sem a chamada correspondente, o que os provedores rejeitam.
"""

from __future__ import annotations

from collections import deque
from typing import Any

Mensagem = dict[str, Any]


class MemoriaCurta:
    def __init__(self, max_trocas: int) -> None:
        self._trocas: deque[list[Mensagem]] = deque(maxlen=max_trocas or None)
        self._desligada = max_trocas == 0

    def adicionar_troca(self, mensagens: list[Mensagem]) -> None:
        if self._desligada or not mensagens:
            return
        self._trocas.append(list(mensagens))

    def mensagens(self) -> list[Mensagem]:
        return [m for troca in self._trocas for m in troca]

    def limpar(self) -> None:
        self._trocas.clear()

    def __len__(self) -> int:
        return len(self._trocas)
