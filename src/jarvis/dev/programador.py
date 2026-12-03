"""O "programador": um modelo forte em código, com prompt de engenheiro sênior.

O modelo da conversa (rápido, barato) não escreve código: ele passa o pedido
para cá. Aqui vai um prompt com as regras de um bom código de produção, o
contexto do projeto e um formato fixo de resposta, que é lido de volta em
arquivos. O Jarvis grava os arquivos e abre no VS Code; nunca os executa.
"""

# ruff: noqa: E501  (os textos do prompt são prosa longa de propósito)

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from jarvis.brain.llm import LLMComFallback, TextoParcial
from jarvis.brain.openai_compat import ProvedorOpenAICompat
from jarvis.config import Config

log = logging.getLogger(__name__)

MAX_ARQUIVOS = 4

PRINCIPIOS = """Você é um engenheiro de software sênior e escreve código de produção.

Como trabalhar:
- Siga o projeto: mesma linguagem, versão, bibliotecas, estrutura de pastas, nomes e estilo dos arquivos mostrados. Não traga dependência nova se o projeto já tem algo que resolve; se precisar de uma, diga no resumo.
- Entregue arquivos COMPLETOS e funcionais: nada de "...", TODO, pseudocódigo ou partes para completar.
- Correção em primeiro lugar: trate entradas inválidas e casos de borda (vazio, nulo, zero, limites, acentos), e falhas de rede, arquivo e banco com mensagens claras. Nunca engula exceções em silêncio.
- Segurança: nunca escreva senhas, chaves ou tokens no código (use variáveis de ambiente); valide toda entrada externa; SQL sempre com parâmetros; escape o que vai para HTML; nada de eval/exec com dados de fora.
- Legibilidade: funções pequenas com uma responsabilidade, nomes descritivos, sem código morto nem duplicado. Comentários em português só onde o porquê não é óbvio.
- Tipos: type hints em Python; tipos explícitos em TypeScript, sem any.
- Desempenho razoável: evite trabalho repetido e laços aninhados sem necessidade, mas prefira clareza a micro-otimização.
- Testes, quando pedidos: use o framework que o projeto já usa (vitest, jest, pytest...); cubra o caso normal, as bordas e os erros; testes independentes e determinísticos.
- Python: PEP 8, pathlib, f-strings e `if __name__ == "__main__":` em scripts. JavaScript/TypeScript: const/let, async/await e módulos ES quando o projeto usa. Web: HTML semântico e acessível.
- Textos que o programa mostra ao usuário: português do Brasil."""

FORMATO_ESCRITA = """Formato da resposta (obrigatório, nada fora disto):
=== resumo ===
Uma ou duas frases curtas em português, para serem lidas em voz alta, dizendo o que foi feito. Sem código e sem markdown.
=== arquivo: caminho/relativo.ext ===
o conteúdo completo do arquivo, sem cercas de markdown
(repita o bloco de arquivo para cada arquivo, no máximo 4)"""

FORMATO_REVISAO = """Formato da resposta (obrigatório, nada fora disto):
=== resumo ===
Duas ou três frases curtas em português, para serem lidas em voz alta, com os problemas mais importantes (ou dizendo que o código está bom). Sem código e sem markdown.
=== arquivo: revisao.md ===
Revisão em markdown, do mais grave ao menos grave (bug, segurança, desempenho, legibilidade). Para cada ponto: a linha aproximada, por que é um problema e como corrigir, com o trecho de código corrigido. Termine com o que está bom no código."""

REGRAS_CORRECAO = """Ao corrigir:
- Ataque a causa, não esconda o sintoma. Não descarte dados inválidos em silêncio nem troque um erro por um valor padrão: valide e lance um erro com mensagem clara, a menos que o pedido diga para ignorar.
- Mude só o necessário e preserve todo o resto do comportamento. Confira os casos de borda da sua mudança (lista vazia, zero, nulo) para não criar um bug novo.
- Mantenha o estilo, os nomes e a assinatura das funções, para não quebrar quem as usa."""

FORMATO_CORRECAO = """Formato da resposta (obrigatório, nada fora disto):
=== resumo ===
Uma ou duas frases curtas em português, para serem lidas em voz alta: a causa do problema e o que você mudou. Sem código e sem markdown.
=== arquivo: {caminho} ===
o arquivo INTEIRO já corrigido, mudando só o necessário e mantendo o resto igual"""


@dataclass
class Resposta:
    resumo: str = ""
    arquivos: list[tuple[str, str]] = field(default_factory=list)


_PENSAMENTO = re.compile(r"<think>.*?</think>", re.S)
_MARCA = re.compile(r"^[ \t]*===\s*(?:(resumo)|arquivo:\s*(.+?))\s*===[ \t]*$", re.M | re.I)
_CERCA = re.compile(r"^```[\w+.-]*\n(.*?)\n?```\s*$", re.S)


def _sem_cerca(texto: str) -> str:
    texto = texto.strip("\n")
    if m := _CERCA.match(texto.strip()):
        return m.group(1)
    return texto


def interpretar(texto: str, caminho_padrao: str | None = None) -> Resposta:
    """Lê o formato "=== resumo === / === arquivo: x ===" (aguenta cercas e texto solto)."""
    texto = _PENSAMENTO.sub("", texto)
    marcas = list(_MARCA.finditer(texto))
    resposta = Resposta()
    if not marcas:
        # Sem o formato: aproveita o primeiro bloco de código como o arquivo pedido.
        bloco = re.search(r"```[\w+.-]*\n(.*?)```", texto, re.S)
        if caminho_padrao and (bloco or texto.strip()):
            resposta.arquivos.append((caminho_padrao, bloco.group(1) if bloco else texto.strip()))
        return resposta
    for i, marca in enumerate(marcas):
        fim = marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)
        conteudo = texto[marca.end() : fim]
        if marca.group(1):
            resposta.resumo = " ".join(_sem_cerca(conteudo).split())[:400]
        elif len(resposta.arquivos) < MAX_ARQUIVOS:
            caminho = marca.group(2).strip().strip("`'\"")
            corpo = _sem_cerca(conteudo)
            if corpo.strip():
                resposta.arquivos.append((caminho, corpo.rstrip() + "\n"))
    return resposta


class ProgramadorIndisponivel(Exception):
    pass


class Programador:
    def __init__(self, llm: LLMComFallback) -> None:
        self.llm = llm

    async def _pedir(self, sistema: str, usuario: str) -> str:
        mensagens = [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]
        partes: list[str] = []
        async for evento in self.llm.stream(mensagens, []):
            if isinstance(evento, TextoParcial):
                partes.append(evento.texto)
        log.info(
            "Programador respondeu (%s, %d caracteres)",
            self.llm.ultimo_provedor,
            sum(map(len, partes)),
        )
        return "".join(partes)

    async def escrever(
        self, pedido: str, contexto: str, caminho: str | None, com_testes: bool
    ) -> Resposta:
        linhas = [f"Pedido: {pedido}"]
        if caminho:
            linhas.append(f"O arquivo principal deve ser: {caminho}")
        else:
            linhas.append("Escolha um nome de arquivo curto e descritivo, em minúsculas.")
        if com_testes:
            linhas.append("Inclua também um arquivo de testes para o código.")
        linhas.append(
            f"\nContexto:\n{contexto}" if contexto else "\nNão há projeto: é um arquivo avulso."
        )
        texto = await self._pedir(f"{PRINCIPIOS}\n\n{FORMATO_ESCRITA}", "\n".join(linhas))
        return interpretar(texto, caminho)

    async def revisar(self, caminho: str, codigo: str, foco: str | None, contexto: str) -> Resposta:
        usuario = (
            f"Revise o arquivo {caminho}."
            + (f" Foco pedido: {foco}." if foco else "")
            + f"\n\n--- {caminho} ---\n{codigo}\n\nContexto do projeto:\n{contexto}"
        )
        texto = await self._pedir(f"{PRINCIPIOS}\n\n{FORMATO_REVISAO}", usuario)
        return interpretar(texto, "revisao.md")

    async def corrigir(self, caminho: str, codigo: str, problema: str, contexto: str) -> Resposta:
        usuario = (
            f"Corrija o arquivo {caminho}. Problema relatado: {problema}"
            f"\n\n--- {caminho} ---\n{codigo}\n\nContexto do projeto:\n{contexto}"
        )
        formato = FORMATO_CORRECAO.format(caminho=caminho)
        texto = await self._pedir(f"{PRINCIPIOS}\n\n{REGRAS_CORRECAO}\n\n{formato}", usuario)
        return interpretar(texto, caminho)

    async def alterar(self, caminho: str, codigo: str, pedido: str, contexto: str) -> Resposta:
        """Altera um arquivo existente conforme o pedido (Brakion CODE). Devolve o arquivo inteiro."""
        usuario = (
            f"Altere o arquivo {caminho} assim: {pedido}"
            f"\n\n--- {caminho} ---\n{codigo}\n\nContexto do projeto:\n{contexto}"
        )
        formato = FORMATO_CORRECAO.format(caminho=caminho).replace(
            "a causa do problema e o que você mudou", "o que você mudou"
        )
        texto = await self._pedir(f"{PRINCIPIOS}\n\n{REGRAS_CORRECAO}\n\n{formato}", usuario)
        return interpretar(texto, caminho)


def criar_llm_de_codigo(cfg: Config, modelos: list, max_tentativas: int = 2) -> LLMComFallback:
    provedores = []
    for item in modelos:
        base = cfg.llm.provedores.get(item.provedor)
        if base is None:
            log.warning("Programador: provedor '%s' não configurado", item.provedor)
            continue
        provedores.append(
            ProvedorOpenAICompat(
                nome=f"{item.provedor}:{item.modelo}",
                base_url=base.base_url,
                modelo=item.modelo,
                api_key=cfg.segredos.chave(base.chave_env),
                precisa_chave=base.chave_env is not None,
                temperatura=0.2,
                timeout_s=cfg.programacao.timeout_codigo_s,
                esforco_raciocinio=item.esforco_raciocinio,
            )
        )
    return LLMComFallback(provedores, max_tentativas=max_tentativas)


def criar_programador(cfg: Config) -> Programador:
    return Programador(criar_llm_de_codigo(cfg, cfg.programacao.cerebro))
