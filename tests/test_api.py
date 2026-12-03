"""Servidor local do Brakion.AI: segurança, conversas, memória e chat por WebSocket.

O cérebro é o `Assistente` de verdade, com um LLM roteirizado (ProvedorFalso).
"""

from __future__ import annotations

import contextlib

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from jarvis.api.armazem import Armazem, titulo_da_mensagem
from jarvis.api.servidor import Estado, criar_app
from jarvis.brain.llm import ChamadasFerramenta, LLMComFallback, TextoParcial, ToolCall
from jarvis.core.assistant import Assistente
from jarvis.core.db import Banco
from jarvis.skills.base import Risco, SkillResult, skill
from jarvis.skills.registry import SkillRegistry
from tests.conftest import ProvedorFalso, sem_espera

TOKEN = "token-de-teste"
REGISTRO_TESTE = SkillRegistry()
EXECUTADAS: list[str] = []


@skill(
    "apagar_tudo_de_teste",
    risco=Risco.ALTO,
    requer_confirmacao=True,
    pergunta_confirmacao="Apagar tudo mesmo?",
    registro=REGISTRO_TESTE,
)
def apagar_tudo_de_teste() -> SkillResult:
    """Ação sensível de mentira."""
    EXECUTADAS.append("apagar")
    return SkillResult(True, "Apagado")


def _chamar(nome: str) -> list:
    return [ChamadasFerramenta([ToolCall(id="c1", nome=nome, argumentos="{}")])]


@pytest.fixture
def montar(cfg, tmp_path):
    def fazer(roteiro: list, banco_arquivo=None):
        provedor = ProvedorFalso("falso", roteiro)
        llm = LLMComFallback([provedor], dormir=sem_espera)
        banco = Banco()
        banco.adicionar_fato("O time do usuário é o Criciúma")

        def criar_assistente(registro, confirmar, canal="chat", contexto_extra=None):
            return Assistente(
                cfg,
                llm,
                registro=registro,
                confirmar=confirmar,
                servicos={"banco": banco},
                canal=canal,
                contexto_extra=contexto_extra,
            )

        armazem = Armazem(banco_arquivo or tmp_path / "spike.db")
        estado = Estado(cfg, TOKEN, armazem, criar_assistente, REGISTRO_TESTE, llm, banco)
        cliente = TestClient(criar_app(estado, pasta_interface=None))
        cliente.headers["Authorization"] = f"Bearer {TOKEN}"
        return cliente, provedor, estado

    return fazer


@contextlib.contextmanager
def _ws(cliente: TestClient):
    with cliente.websocket_connect("/ws/chat") as conexao:
        conexao.send_json({"tipo": "autenticar", "token": TOKEN})
        assert conexao.receive_json() == {"tipo": "pronto"}
        yield conexao


def _ate(conexao, *tipos: str) -> list[dict]:
    eventos = []
    while True:
        evento = conexao.receive_json()
        eventos.append(evento)
        if evento["tipo"] in tipos:
            return eventos


# ================= segurança =================


def test_sem_token_ou_com_token_errado_e_recusado(montar) -> None:
    cliente, _, _ = montar([])
    assert cliente.get("/api/saude").status_code == 200
    assert cliente.get("/api/saude", headers={"Authorization": "Bearer errado"}).status_code == 401
    del cliente.headers["Authorization"]
    assert cliente.get("/api/conversas").status_code == 401


def test_host_estranho_e_recusado(montar) -> None:
    cliente, _, _ = montar([])
    assert cliente.get("/api/saude", headers={"Host": "site-malicioso.com"}).status_code == 403


def test_websocket_sem_token_e_fechado(montar) -> None:
    cliente, _, _ = montar([])
    with cliente.websocket_connect("/ws/chat") as ws:
        ws.send_json({"tipo": "autenticar", "token": "errado"})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_saude_diz_a_verdade_sobre_a_voz(montar) -> None:
    cliente, _, _ = montar([])
    saude = cliente.get("/api/saude").json()
    assert saude["voz"]["situacao"] == "desligada"  # nasce sempre desligada
    assert saude["memoria"] == {"disponivel": True, "fatos": 1}
    assert saude["cerebro"]["provedores"] == [
        {"nome": "falso", "disponivel": True, "descansando": False}
    ]


# ================= conversas =================


def test_crud_de_conversas(montar) -> None:
    cliente, _, _ = montar([])
    a = cliente.post("/api/conversas", json={}).json()
    b = cliente.post("/api/conversas", json={"titulo": "Ideias"}).json()
    assert cliente.patch(f"/api/conversas/{a['id']}", json={"fixada": True}).json()["fixada"]
    assert [c["id"] for c in cliente.get("/api/conversas").json()] == [a["id"], b["id"]]
    cliente.patch(f"/api/conversas/{b['id']}", json={"titulo": "Ideias de jogo", "arquivada": True})
    assert [c["id"] for c in cliente.get("/api/conversas").json()] == [a["id"]]
    assert cliente.get("/api/conversas?arquivadas=true").json()[0]["titulo"] == "Ideias de jogo"
    assert cliente.delete(f"/api/conversas/{a['id']}").status_code == 204
    assert cliente.delete(f"/api/conversas/{a['id']}").status_code == 404


def test_titulo_vem_da_primeira_mensagem() -> None:
    assert titulo_da_mensagem("  Como faço um bolo?\nsegunda linha") == "Como faço um bolo?"
    longo = titulo_da_mensagem("palavra " * 30)
    assert longo.endswith("…") and len(longo) <= 61


# ================= chat =================


def test_chat_cria_conversa_responde_e_salva(montar) -> None:
    cliente, provedor, _ = montar([[TextoParcial("Canberra, senhor.")]])
    with _ws(cliente) as conexao:
        conexao.send_json({"tipo": "enviar", "conversa_id": None, "texto": "Capital da Austrália?"})
        eventos = _ate(conexao, "fim")
    tipos = [e["tipo"] for e in eventos]
    assert tipos == ["conversa", "usuario", "pensando", "resposta", "fim"]
    conversa = eventos[0]["conversa"]
    assert conversa["titulo"] == "Capital da Austrália?"
    salvas = cliente.get(f"/api/conversas/{conversa['id']}/mensagens").json()
    assert [(m["papel"], m["conteudo"]) for m in salvas] == [
        ("usuario", "Capital da Austrália?"),
        ("assistente", "Canberra, senhor."),
    ]
    sistema = provedor.chamadas[0][0]["content"]
    assert "aplicativo Brakion.AI" in sistema and "Criciúma" in sistema  # canal chat + memória


def test_memoria_da_conversa_sobrevive_ao_reinicio(montar, tmp_path) -> None:
    arquivo = tmp_path / "persistente.db"
    cliente, _, _ = montar([[TextoParcial("Prazer, Nicolas.")]], arquivo)
    with _ws(cliente) as conexao:
        conexao.send_json({"tipo": "enviar", "texto": "Meu nome é Nicolas"})
        conversa_id = _ate(conexao, "fim")[0]["conversa"]["id"]

    # "Fecha e abre o app": servidor novo, mesmo arquivo de banco.
    cliente2, provedor2, _ = montar([[TextoParcial("Nicolas, senhor.")]], arquivo)
    with _ws(cliente2) as conexao:
        conexao.send_json({"tipo": "enviar", "conversa_id": conversa_id, "texto": "Qual meu nome?"})
        _ate(conexao, "fim")
    historico = [m["content"] for m in provedor2.chamadas[0][1:]]
    assert historico == ["Meu nome é Nicolas", "Prazer, Nicolas.", "Qual meu nome?"]


def test_acao_sensivel_so_com_confirmacao_explicita(montar) -> None:
    EXECUTADAS.clear()
    cliente, _, _ = montar(
        [_chamar("apagar_tudo_de_teste"), [TextoParcial("Não fiz nada, senhor.")]]
    )
    with _ws(cliente) as conexao:
        conexao.send_json({"tipo": "enviar", "texto": "apaga tudo"})
        eventos = _ate(conexao, "confirmar")
        pedido = eventos[-1]
        assert pedido["pergunta"] == "Apagar tudo mesmo?"
        assert next(e for e in eventos if e["tipo"] == "ferramenta")["estado"] == "inicio"
        conexao.send_json(
            {"tipo": "confirmacao", "id": pedido["id"], "resposta": "sim"}
        )  # só True vale
        eventos = _ate(conexao, "fim")
    fim_ferramenta = next(e for e in eventos if e["tipo"] == "ferramenta")
    assert fim_ferramenta["ok"] is False and EXECUTADAS == []


def test_acao_sensivel_confirmada_executa(montar) -> None:
    EXECUTADAS.clear()
    cliente, _, _ = montar([_chamar("apagar_tudo_de_teste"), [TextoParcial("Feito, senhor.")]])
    with _ws(cliente) as conexao:
        conexao.send_json({"tipo": "enviar", "texto": "apaga tudo"})
        pedido = _ate(conexao, "confirmar")[-1]
        conexao.send_json({"tipo": "confirmacao", "id": pedido["id"], "resposta": True})
        eventos = _ate(conexao, "fim")
    assert EXECUTADAS == ["apagar"]
    salva = eventos[-1]["mensagem"]  # o que foi feito no PC fica no histórico
    assert [(f["nome"], f["ok"]) for f in salva["ferramentas"]] == [("apagar_tudo_de_teste", True)]
    assert next(e for e in eventos if e["tipo"] == "ferramenta")["ok"] is True


def test_erro_inesperado_vira_mensagem_util_e_fica_salvo(montar) -> None:
    cliente, _, _ = montar([RuntimeError("quebrou")])
    with _ws(cliente) as conexao:
        conexao.send_json({"tipo": "enviar", "texto": "oi"})
        erro = _ate(conexao, "fim", "erro")[-1]
    # Nada de "algo deu errado" genérico: o detalhe técnico vai junto.
    assert erro["tipo"] == "erro" and erro["detalhe"] == "RuntimeError: quebrou"
    salvas = cliente.get(f"/api/conversas/{erro['conversa_id']}/mensagens").json()
    assert salvas[-1]["status"] == "erro"


def test_texto_vazio_e_recusado(montar) -> None:
    cliente, _, _ = montar([])
    with _ws(cliente) as conexao:
        conexao.send_json({"tipo": "enviar", "texto": "   "})
        assert conexao.receive_json()["tipo"] == "erro"


# ================= memória e busca =================


def test_memoria_lista_adiciona_e_esquece(montar) -> None:
    cliente, _, _ = montar([])
    assert [f["texto"] for f in cliente.get("/api/memoria").json()] == [
        "O time do usuário é o Criciúma"
    ]
    novo = cliente.post("/api/memoria", json={"texto": "Prefere modo escuro"}).json()
    assert cliente.delete(f"/api/memoria/{novo['id']}").status_code == 204
    assert cliente.delete(f"/api/memoria/{novo['id']}").status_code == 404


def test_busca_em_conversas_e_memoria(montar) -> None:
    cliente, _, _ = montar([[TextoParcial("Anotado.")]])
    with _ws(cliente) as conexao:
        conexao.send_json({"tipo": "enviar", "texto": "planos para o DangerMap"})
        _ate(conexao, "fim")
    resultado = cliente.get("/api/busca?q=dangermap").json()
    assert resultado["conversas"][0]["titulo"] == "planos para o DangerMap"
    assert cliente.get("/api/busca?q=criciúma").json()["memoria"][0]["texto"].endswith("Criciúma")
