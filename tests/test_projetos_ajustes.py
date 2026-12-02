"""Projetos (com contexto no chat) e configurações (config.yaml, preferências, sistema)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from jarvis.api.ajustes import Preferencias, definir_no_yaml, erros_recentes, ler_preferencias
from jarvis.api.armazem import Armazem
from jarvis.api.servidor import Estado, criar_app
from jarvis.brain.llm import LLMComFallback, TextoParcial
from jarvis.config import CONFIG_PADRAO
from jarvis.core.assistant import Assistente
from jarvis.dev.servico import ServicoDev
from tests.conftest import ProvedorFalso, sem_espera

TOKEN = "t"

YAML_EXEMPLO = """# Configurações
assistente:
  # nome falado
  nome: Spike   # comentário no fim
  tratamento: senhor

llm:
  temperatura: 0.6
  provedores:
    groq:
      modelo: x

audio:
  microfone: null
"""


# ================= YAML sem perder comentários =================


def test_troca_valor_e_preserva_comentarios() -> None:
    novo = definir_no_yaml(YAML_EXEMPLO, "assistente", "nome", "Jarvis")
    assert "  nome: Jarvis   # comentário no fim" in novo
    assert "  # nome falado" in novo and novo.startswith("# Configurações")
    assert yaml.safe_load(novo)["llm"] == yaml.safe_load(YAML_EXEMPLO)["llm"]


def test_tipos_e_chave_nova() -> None:
    texto = definir_no_yaml(YAML_EXEMPLO, "llm", "temperatura", 0.3)
    texto = definir_no_yaml(texto, "audio", "microfone", "Microfone (Realtek)")
    texto = definir_no_yaml(texto, "audio", "bipe", False)  # não existia: entra na seção
    dados = yaml.safe_load(texto)
    assert dados["llm"]["temperatura"] == 0.3 and dados["llm"]["provedores"] == {
        "groq": {"modelo": "x"}
    }
    assert dados["audio"] == {"microfone": "Microfone (Realtek)", "bipe": False}
    with pytest.raises(KeyError):
        definir_no_yaml(YAML_EXEMPLO, "inexistente", "x", 1)


def test_config_real_aguenta_as_trocas_sem_gravar() -> None:
    original = CONFIG_PADRAO.read_text(encoding="utf-8")
    dados = yaml.safe_load(original)
    novo = definir_no_yaml(original, "tts", "voz_kokoro", "pm_alex")
    novo = definir_no_yaml(novo, "wake_word", "limiar", 0.42)
    depois = yaml.safe_load(novo)
    assert depois["tts"]["voz_kokoro"] == "pm_alex" and depois["wake_word"]["limiar"] == 0.42
    dados["tts"]["voz_kokoro"], dados["wake_word"]["limiar"] = "pm_alex", 0.42
    assert depois == dados  # nada mais mudou
    assert len(novo.splitlines()) == len(original.splitlines())  # nem um comentário a menos


def test_preferencias_estragadas_voltam_ao_padrao(tmp_path: Path) -> None:
    arquivo = tmp_path / "prefs.json"
    assert ler_preferencias(arquivo) == Preferencias()
    arquivo.write_text("{ isso não é json", encoding="utf-8")
    assert ler_preferencias(arquivo) == Preferencias()


def test_erros_recentes_do_log(tmp_path: Path) -> None:
    log = tmp_path / "jarvis.log"
    log.write_text(
        "2026-12-02 10:00:00,1 INFO    jarvis.x: tudo bem\n"
        "2026-12-02 10:00:01,2 WARNING jarvis.brain.llm: LLM gemini falhou (tentativa 1): 503\n"
        "2026-12-02 10:00:02,3 ERROR   jarvis.api: quebrou\n",
        encoding="utf-8",
    )
    erros = erros_recentes(log)
    assert [(e["nivel"], e["origem"]) for e in erros] == [
        ("WARNING", "jarvis.brain.llm"),
        ("ERROR", "jarvis.api"),
    ]


# ================= servidor =================


class AutostartFalso:
    def __init__(self) -> None:
        self.ativo = False

    def esta_ativo(self) -> bool:
        return self.ativo

    def ativar(self) -> None:
        self.ativo = True

    def desativar(self) -> None:
        self.ativo = False


@pytest.fixture
def servidor(cfg, tmp_path: Path):
    config = tmp_path / "config.yaml"
    config.write_text(YAML_EXEMPLO, encoding="utf-8")
    abertas: list[Path] = []

    def fazer(roteiro: list | None = None):
        provedor = ProvedorFalso("falso", roteiro or [])
        llm = LLMComFallback([provedor], dormir=sem_espera)
        dev = ServicoDev(cfg.programacao, titulos=lambda: [])

        def criar_assistente(registro, confirmar, canal="chat", contexto_extra=None):
            return Assistente(
                cfg, llm, registro=registro, confirmar=confirmar,
                servicos={"dev": dev}, canal=canal, contexto_extra=contexto_extra,
            )  # fmt: skip

        from jarvis.skills.registry import REGISTRO

        estado = Estado(
            cfg, TOKEN, Armazem(tmp_path / "s.db"), criar_assistente, REGISTRO, llm, dev=dev
        )
        estado.opcoes_ajustes = {
            "caminho_config": config,
            "arquivo_prefs": tmp_path / "prefs.json",
            "abrir": abertas.append,
            "autostart": AutostartFalso(),
        }
        cliente = TestClient(criar_app(estado, pasta_interface=None))
        cliente.headers["Authorization"] = f"Bearer {TOKEN}"
        return cliente, estado, provedor, dev

    fazer.config = config  # type: ignore[attr-defined]
    fazer.abertas = abertas  # type: ignore[attr-defined]
    return fazer


def test_ajuste_grava_no_yaml_e_vale_na_hora(servidor) -> None:
    cliente, estado, _, _ = servidor()
    lista = cliente.get("/api/ajustes").json()
    nome = next(a for a in lista["ajustes"] if a["id"] == "assistente.nome")
    assert nome["aplica"] == "agora" and "dispositivos" in lista
    r = cliente.put("/api/ajustes", json={"id": "assistente.nome", "valor": "Spikinho"})
    assert r.status_code == 200 and estado.cfg.assistente.nome == "Spikinho"
    texto = servidor.config.read_text(encoding="utf-8")
    assert "  nome: Spikinho   # comentário no fim" in texto
    r = cliente.put("/api/ajustes", json={"id": "llm.temperatura", "valor": 0.2})
    assert r.json()["valor"] == 0.2 and estado.llm.provedores[0] is not None


@pytest.mark.parametrize(
    ("id_", "valor"),
    [
        ("llm.temperatura", 5),
        ("assistente.nome", "<script>"),
        ("assistente.nome", ""),
        ("tts.voz_kokoro", "voz_de_famoso"),
        ("wake_word.ativo", "sim"),
        ("llm.provedores", {"groq": {}}),  # fora da lista fechada
        ("log.pasta", "C:/Windows"),
    ],
)
def test_ajustes_invalidos_sao_recusados(servidor, id_, valor) -> None:
    cliente, _, _, _ = servidor()
    antes = servidor.config.read_text(encoding="utf-8")
    assert cliente.put("/api/ajustes", json={"id": id_, "valor": valor}).status_code == 400
    assert servidor.config.read_text(encoding="utf-8") == antes


def test_preferencias_e_sistema(servidor) -> None:
    cliente, _, _, _ = servidor()
    prefs = cliente.get("/api/preferencias").json()
    assert prefs["tamanho_fonte"] == "normal"
    novo = {**prefs, "tamanho_fonte": "grande", "editor_fonte": 16}
    assert cliente.put("/api/preferencias", json=novo).json()["editor_fonte"] == 16
    assert cliente.get("/api/preferencias").json()["tamanho_fonte"] == "grande"
    assert cliente.put("/api/preferencias", json={**novo, "editor_fonte": 99}).status_code == 422
    sistema = cliente.get("/api/sistema").json()
    assert sistema["iniciar_com_windows"] is False and "dados" in sistema["pastas"]
    assert cliente.put("/api/sistema/iniciar-com-windows", json={"ativo": True}).json() == {
        "iniciar_com_windows": True
    }
    assert cliente.post("/api/sistema/abrir", json={"alvo": "logs"}).status_code == 204
    assert cliente.post("/api/sistema/abrir", json={"alvo": "C:/Windows"}).status_code == 422
    assert len(servidor.abertas) == 1


# ================= projetos =================


def test_crud_de_projetos(servidor, tmp_path: Path) -> None:
    cliente, _, _, _ = servidor()
    pasta = tmp_path / "loja"
    pasta.mkdir()
    criado = cliente.post(
        "/api/projetos",
        json={"nome": "Loja", "icone": "rocket", "cor": "ciano", "caminho": str(pasta)},
    ).json()
    assert criado["caminho"] == str(pasta.resolve()) and criado["conversas"] == 0
    assert cliente.post("/api/projetos", json={"nome": "X", "icone": "caveira"}).status_code == 400
    assert cliente.post("/api/projetos", json={"nome": "X", "caminho": "C:\\"}).status_code == 400
    mudado = cliente.patch(
        f"/api/projetos/{criado['id']}", json={"notas": "Usamos FastAPI.", "arquivado": True}
    )
    assert mudado.json()["notas"] == "Usamos FastAPI." and mudado.json()["arquivado"] is True
    assert cliente.get("/api/projetos").json()["projetos"] == []
    assert cliente.get("/api/projetos?arquivados=true").json()["projetos"][0]["nome"] == "Loja"


def _conversar(cliente, mensagem: dict) -> list[dict]:
    eventos = []
    with cliente.websocket_connect("/ws/chat") as ws:
        ws.send_json({"tipo": "autenticar", "token": TOKEN})
        ws.receive_json()
        ws.send_json(mensagem)
        while True:
            eventos.append(ws.receive_json())
            if eventos[-1]["tipo"] in ("fim", "erro"):
                return eventos


def test_conversa_do_projeto_recebe_o_contexto(servidor, tmp_path: Path) -> None:
    cliente, _, provedor, dev = servidor([[TextoParcial("Certo.")], [TextoParcial("Ok.")]])
    pasta = tmp_path / "app"
    (pasta / "src").mkdir(parents=True)
    (pasta / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")
    projeto = cliente.post(
        "/api/projetos", json={"nome": "App", "descricao": "Um app de teste", "caminho": str(pasta)}
    ).json()
    cliente.patch(f"/api/projetos/{projeto['id']}", json={"notas": "Decidimos usar SQLite."})
    eventos = _conversar(
        cliente, {"tipo": "enviar", "texto": "qual banco usamos?", "projeto_id": projeto["id"]}
    )
    conversa = eventos[0]["conversa"]
    assert conversa["projeto_id"] == projeto["id"]
    sistema = provedor.chamadas[0][0]["content"]
    assert (
        'projeto "App"' in sistema
        and "Decidimos usar SQLite." in sistema
        and "src/main.py" in sistema
    )
    assert dev.atual is not None and dev.atual.caminho == pasta.resolve()  # git/tarefas agem nele
    detalhe = cliente.get(f"/api/projetos/{projeto['id']}").json()
    assert detalhe["conversas"] == 1 and detalhe["lista_conversas"][0]["id"] == conversa["id"]

    # Excluir o projeto não apaga a conversa: ela só sai do projeto.
    assert cliente.delete(f"/api/projetos/{projeto['id']}").status_code == 204
    restantes = cliente.get("/api/conversas").json()
    assert restantes[0]["id"] == conversa["id"] and restantes[0]["projeto_id"] is None


def test_mover_conversa_para_projeto_e_tirar(servidor) -> None:
    cliente, _, _, _ = servidor([[TextoParcial("Oi.")]])
    conversa = _conversar(cliente, {"tipo": "enviar", "texto": "oi"})[0]["conversa"]
    projeto = cliente.post("/api/projetos", json={"nome": "P"}).json()
    r = cliente.patch(f"/api/conversas/{conversa['id']}", json={"projeto_id": projeto["id"]})
    assert r.json()["projeto_id"] == projeto["id"]
    r = cliente.patch(f"/api/conversas/{conversa['id']}", json={"fixada": True})
    assert r.json()["projeto_id"] == projeto["id"]  # mudar outra coisa não tira do projeto
    r = cliente.patch(f"/api/conversas/{conversa['id']}", json={"projeto_id": None})
    assert r.json()["projeto_id"] is None
    assert (
        cliente.patch(f"/api/conversas/{conversa['id']}", json={"projeto_id": 999}).status_code
        == 404
    )
