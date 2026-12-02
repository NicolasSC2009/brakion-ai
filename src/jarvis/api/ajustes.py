"""Configurações do Spike.AI: ajustes do cérebro/voz, preferências do app e sistema.

- Ajustes do cérebro e da voz ficam no `config.yaml` (o mesmo que a bandeja usa). Só uma
  lista FECHADA de chaves pode ser mudada pelo app, cada uma validada, e a gravação troca
  só o valor daquela linha: comentários e o resto do arquivo ficam intactos.
- Preferências da interface (fonte, editor, terminal) ficam em `data/spike_prefs.json`.
- Sistema: iniciar com o Windows (o atalho da bandeja), pastas e diagnóstico.

Cada ajuste diz QUANDO vale: "agora" (o servidor do app aplica na hora) ou "voz" (a voz
roda no Jarvis da bandeja, que lê o config ao abrir: precisa reiniciá-lo).
"""

from __future__ import annotations

import os
import platform
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from jarvis.config import CONFIG_PADRAO, RAIZ_PROJETO

PASTA_DADOS = RAIZ_PROJETO / "data"
ARQUIVO_PREFS = PASTA_DADOS / "spike_prefs.json"
VOZES_KOKORO = ("pm_santa", "pm_alex", "pf_dora")


# ================================================================ YAML sem perder comentários


def _formatar(valor: Any) -> str:
    if valor is None:
        return "null"
    texto = yaml.safe_dump(valor, allow_unicode=True, default_flow_style=True).strip()
    return texto.removesuffix("...").strip()


def definir_no_yaml(texto: str, secao: str, chave: str, valor: Any) -> str:
    """Troca `secao.chave` no texto do YAML, preservando comentários e formatação.

    Só chaves de primeiro nível dentro da seção. Se a chave não existir, entra no fim da seção.
    """
    linhas = texto.split("\n")
    inicio = next(
        (i for i, lin in enumerate(linhas) if re.match(rf"^{re.escape(secao)}:\s*(#.*)?$", lin)),
        None,
    )
    if inicio is None:
        raise KeyError(f"seção {secao} não está no config.yaml")
    fim = inicio + 1
    while fim < len(linhas) and (linhas[fim].startswith((" ", "\t")) or not linhas[fim].strip()):
        fim += 1
    padrao = re.compile(rf"^(  {re.escape(chave)}:)([^#\n]*?)(\s+#.*)?$")
    for i in range(inicio + 1, fim):
        achou = padrao.match(linhas[i])
        if achou:
            comentario = achou.group(3) or ""
            linhas[i] = f"{achou.group(1)} {_formatar(valor)}{comentario}"
            return "\n".join(linhas)
    # Não existe: acrescenta antes das linhas em branco do fim da seção.
    ultimo = fim
    while ultimo > inicio + 1 and not linhas[ultimo - 1].strip():
        ultimo -= 1
    linhas.insert(ultimo, f"  {chave}: {_formatar(valor)}")
    return "\n".join(linhas)


# ================================================================ ajustes editáveis


@dataclass(frozen=True)
class Ajuste:
    secao: str
    chave: str
    grupo: Literal["assistente", "voz"]
    rotulo: str
    tipo: Literal["texto", "inteiro", "decimal", "booleano", "opcao", "dispositivo"]
    aplica: Literal["agora", "conversas_novas", "voz"]
    minimo: float | None = None
    maximo: float | None = None
    opcoes: tuple[str, ...] = ()
    ajuda: str = ""

    @property
    def id(self) -> str:
        return f"{self.secao}.{self.chave}"

    def validar(self, valor: Any) -> Any:
        if self.tipo == "texto":
            if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= 30:
                raise ValueError("texto de 1 a 30 caracteres")
            if not re.fullmatch(r"[\wÀ-ÿ .'-]+", valor.strip()):
                raise ValueError("use só letras, números, espaço, ponto, hífen e apóstrofo")
            return valor.strip()
        if self.tipo == "booleano":
            if not isinstance(valor, bool):
                raise ValueError("use verdadeiro ou falso")
            return valor
        if self.tipo == "opcao":
            if valor not in self.opcoes:
                raise ValueError(f"opção inválida (válidas: {', '.join(self.opcoes)})")
            return valor
        if self.tipo == "dispositivo":
            if valor is None:
                return None
            if not isinstance(valor, str) or not 1 <= len(valor) <= 120:
                raise ValueError("nome de dispositivo inválido")
            return valor
        numero = int(valor) if self.tipo == "inteiro" else float(valor)
        if (
            isinstance(valor, bool)
            or (self.minimo is not None and numero < self.minimo)
            or (self.maximo is not None and numero > self.maximo)
        ):
            raise ValueError(f"valor entre {self.minimo} e {self.maximo}")
        return round(numero, 2) if self.tipo == "decimal" else numero


AJUSTES: tuple[Ajuste, ...] = (
    Ajuste("assistente", "nome", "assistente", "Nome do assistente", "texto", "agora",
           ajuda='Como ele se apresenta. A palavra de ativação continua "Hey Jarvis".'),
    Ajuste("assistente", "tratamento", "assistente", "Como ele te chama", "texto", "agora"),
    Ajuste("memoria", "max_trocas", "assistente", "Trocas lembradas na conversa", "inteiro",
           "conversas_novas", 0, 20, ajuda="Mais trocas = mais contexto, e mais cota."),
    Ajuste("llm", "temperatura", "assistente", "Criatividade das respostas", "decimal", "agora",
           0, 1.2, ajuda="0 = mais previsível; 1 = mais variado."),
    Ajuste("audio", "microfone", "voz", "Microfone", "dispositivo", "voz"),
    Ajuste("audio", "alto_falante", "voz", "Alto-falante", "dispositivo", "voz"),
    Ajuste("audio", "bipe", "voz", "Bipe ao começar a ouvir", "booleano", "voz"),
    Ajuste("tts", "voz_kokoro", "voz", "Voz", "opcao", "voz", opcoes=VOZES_KOKORO),
    Ajuste("tts", "velocidade_kokoro", "voz", "Velocidade da fala", "decimal", "voz", 0.7, 1.4),
    Ajuste("wake_word", "ativo", "voz", 'Ativação por "Hey Jarvis"', "booleano", "voz"),
    Ajuste("wake_word", "limiar", "voz", "Sensibilidade da ativação", "decimal", "voz", 0.15, 0.85,
           ajuda="Menor = ativa mais fácil (e por engano)."),
    Ajuste("stt", "motor", "voz", "Reconhecimento de fala", "opcao", "voz",
           opcoes=("groq", "local"),
           ajuda="groq: rápido (a frase vai ao Groq). local: tudo no PC."),
)  # fmt: skip
POR_ID = {a.id: a for a in AJUSTES}


def valor_atual(cfg: Any, ajuste: Ajuste) -> Any:
    return getattr(getattr(cfg, ajuste.secao), ajuste.chave)


def listar_dispositivos() -> dict[str, list[str]]:
    """Microfones e alto-falantes (só MME, para não repetir cada aparelho em 4 APIs)."""
    try:
        import sounddevice as sd

        apis = list(sd.query_hostapis())
        microfones, saidas = [], []
        for d in sd.query_devices():
            if apis[d["hostapi"]]["name"] != "MME":
                continue
            if d["max_input_channels"] > 0 and d["name"] not in microfones:
                microfones.append(d["name"])
            if d["max_output_channels"] > 0 and d["name"] not in saidas:
                saidas.append(d["name"])
        return {"microfones": microfones, "alto_falantes": saidas}
    except Exception:
        return {"microfones": [], "alto_falantes": []}


# ================================================================ preferências do app


class Preferencias(BaseModel):
    tamanho_fonte: Literal["pequena", "normal", "grande"] = "normal"
    animacoes: bool = True
    largura_chat: Literal["normal", "larga"] = "normal"
    editor_fonte: int = Field(default=14, ge=11, le=22)
    editor_tab: Literal[2, 4] = 4
    editor_quebra_linha: bool = False
    editor_minimapa: bool = False
    code_modo_padrao: Literal["consulta", "assistido"] = "assistido"
    code_shell: Literal["powershell", "pwsh", "cmd"] = "powershell"


def ler_preferencias(arquivo: Path = ARQUIVO_PREFS) -> Preferencias:
    try:
        return Preferencias.model_validate_json(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError):
        return Preferencias()  # arquivo ausente ou estragado: volta ao padrão sem quebrar


def gravar_preferencias(prefs: Preferencias, arquivo: Path = ARQUIVO_PREFS) -> None:
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    temporario = arquivo.with_suffix(".tmp")
    temporario.write_text(prefs.model_dump_json(indent=2), encoding="utf-8")
    temporario.replace(arquivo)


# ================================================================ diagnóstico

_LINHA_LOG = re.compile(
    r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+\s+(WARNING|ERROR|CRITICAL)\s+(\S+):\s?(.*)$"
)


def erros_recentes(arquivo_log: Path, quantidade: int = 30) -> list[dict[str, str]]:
    """Os últimos avisos e erros do log (o log nunca tem chaves nem transcrições)."""
    if not arquivo_log.exists():
        return []
    with arquivo_log.open("rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - 400_000))
        linhas = f.read().decode("utf-8", errors="replace").splitlines()
    achados = []
    for linha in linhas:
        if m := _LINHA_LOG.match(linha):
            achados.append({"quando": m[1], "nivel": m[2], "origem": m[3], "texto": m[4][:300]})
    return achados[-quantidade:]


# ================================================================ rotas


class MudancaAjuste(BaseModel):
    id: str
    valor: Any = None


class Ativo(BaseModel):
    ativo: bool


class AbrirPasta(BaseModel):
    alvo: Literal["dados", "logs", "backups"]


def criar_rotas_ajustes(
    estado: Any,
    dependencias: list,
    caminho_config: Path = CONFIG_PADRAO,
    arquivo_prefs: Path = ARQUIVO_PREFS,
    abrir: Callable[[Path], None] | None = None,
    autostart: Any = None,
) -> APIRouter:
    rotas = APIRouter(prefix="/api", dependencies=dependencias)
    iniciado = time.time()
    if autostart is None:
        from jarvis.core import autostart as autostart
    abrir = abrir or (lambda p: os.startfile(p))  # type: ignore[attr-defined]

    @rotas.get("/ajustes")
    def ajustes() -> dict:
        return {
            "ajustes": [
                {
                    "id": a.id,
                    "grupo": a.grupo,
                    "rotulo": a.rotulo,
                    "tipo": a.tipo,
                    "aplica": a.aplica,
                    "minimo": a.minimo,
                    "maximo": a.maximo,
                    "opcoes": list(a.opcoes),
                    "ajuda": a.ajuda,
                    "valor": valor_atual(estado.cfg, a),
                }
                for a in AJUSTES
            ],
            "dispositivos": listar_dispositivos(),
        }

    @rotas.put("/ajustes")
    def mudar(corpo: MudancaAjuste) -> dict:
        ajuste = POR_ID.get(corpo.id)
        if ajuste is None:
            raise HTTPException(400, "esse ajuste não pode ser mudado pelo app")
        try:
            valor = ajuste.validar(corpo.valor)
        except (ValueError, TypeError) as erro:
            raise HTTPException(400, f"{ajuste.rotulo}: {erro}") from erro
        texto = caminho_config.read_text(encoding="utf-8")
        novo = definir_no_yaml(texto, ajuste.secao, ajuste.chave, valor)
        # Confere que o YAML continua válido e com o valor certo antes de gravar.
        conferido = yaml.safe_load(novo)[ajuste.secao][ajuste.chave]
        if conferido != valor:
            raise HTTPException(500, "não consegui gravar esse valor com segurança")
        temporario = caminho_config.with_suffix(".yaml.tmp")
        temporario.write_text(novo, encoding="utf-8")
        temporario.replace(caminho_config)
        setattr(getattr(estado.cfg, ajuste.secao), ajuste.chave, valor)
        if ajuste.id == "llm.temperatura":
            for provedor in getattr(estado.llm, "provedores", []):
                if hasattr(provedor, "temperatura"):
                    provedor.temperatura = valor
        return {"id": ajuste.id, "valor": valor, "aplica": ajuste.aplica}

    @rotas.get("/preferencias")
    def preferencias() -> dict:
        return ler_preferencias(arquivo_prefs).model_dump()

    @rotas.put("/preferencias")
    def gravar(corpo: Preferencias) -> dict:
        gravar_preferencias(corpo, arquivo_prefs)
        return corpo.model_dump()

    @rotas.get("/sistema")
    def sistema() -> dict:
        from jarvis.api.servidor import VERSAO

        pasta_logs = RAIZ_PROJETO / estado.cfg.log.pasta
        menu = (
            Path(os.environ.get("APPDATA", ""))
            / "Microsoft/Windows/Start Menu/Programs/Spike.AI.lnk"
        )
        return {
            "versao": VERSAO,
            "python": platform.python_version(),
            "windows": platform.version(),
            "pastas": {
                "dados": str(PASTA_DADOS),
                "logs": str(pasta_logs),
                "backups": str(PASTA_DADOS / "backups"),
            },
            "iniciar_com_windows": autostart.esta_ativo(),
            "atalho_menu_iniciar": menu.exists(),
            "servidor_ligado_ha_s": round(time.time() - iniciado),
            "erros_recentes": erros_recentes(pasta_logs / "jarvis.log"),
        }

    @rotas.put("/sistema/iniciar-com-windows")
    def iniciar_com_windows(corpo: Ativo) -> dict:
        if corpo.ativo:
            autostart.ativar()
        else:
            autostart.desativar()
        return {"iniciar_com_windows": autostart.esta_ativo()}

    @rotas.post("/sistema/abrir", status_code=204)
    def abrir_pasta(corpo: AbrirPasta) -> None:
        pastas = {
            "dados": PASTA_DADOS,
            "logs": RAIZ_PROJETO / estado.cfg.log.pasta,
            "backups": PASTA_DADOS / "backups",
        }
        alvo = pastas[corpo.alvo]
        alvo.mkdir(parents=True, exist_ok=True)
        abrir(alvo)

    return rotas
