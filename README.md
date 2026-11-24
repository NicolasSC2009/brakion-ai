# Jarvis

Assistente pessoal para Windows que conversa em português, abre programas e sites,
controla o sistema e joga de forma básica. "Jarvis" é só o nome do assistente:
o projeto não usa marcas, falas, vozes ou sons de nenhum personagem ou franquia.

> **Estado atual: Fase 2.** Conversa por voz com push-to-talk (`Ctrl+Alt+J`) ou por texto,
> com LLM em streaming, ferramentas (hora, data, abrir site, pesquisar) e fallback automático
> entre provedores de LLM e de voz. Wake word, skills de sistema, jogos e interface chegam nas
> próximas fases.

## Requisitos

- Windows 10/11
- Python 3.11 (o projeto não usa o 3.12+ porque parte das bibliotecas de áudio das
  próximas fases ainda não tem pacotes prontos para versões novas)
- [uv](https://docs.astral.sh/uv/) para gerenciar o ambiente
- Pelo menos um "cérebro":
  - **Groq** (grátis, recomendado): crie uma chave em https://console.groq.com/keys
  - **Gemini** (grátis): crie uma chave em https://aistudio.google.com/apikey
  - **Ollama** (local, funciona sem internet): https://ollama.com

## Instalação

```powershell
winget install Python.Python.3.11
winget install astral-sh.uv
winget install Ollama.Ollama        # opcional, para funcionar sem internet
```

Na pasta do projeto:

```powershell
uv sync
copy .env.example .env               # depois edite o .env e cole suas chaves
ollama pull qwen2.5:7b               # opcional: modelo local (~4,7 GB)
uv run python -m jarvis --baixar-modelos   # Whisper small (~480 MB) e voz offline (~60 MB)
```

O `--baixar-modelos` é opcional: o modo voz baixa o que faltar na primeira vez que abre.

## Como usar

```powershell
uv run python -m jarvis --voz        # por voz
uv run python -m jarvis --texto      # pelo terminal
```

### Modo voz

1. Aperte **`Ctrl+Alt+J`** (funciona com qualquer janela em foco). Um bipe curto avisa
   que ele está ouvindo.
2. Fale normalmente. Ele para de ouvir sozinho quando você fica ~0,8 s em silêncio
   (ou aperte o atalho de novo para encerrar na hora).
3. Ele responde falando, frase por frase, enquanto ainda está pensando no resto.
4. Apertar o atalho **enquanto ele fala** interrompe a fala e já começa a ouvir.

Sem microfone (ou com o microfone ocupado), o Jarvis avisa e abre o modo texto.

Tempos medidos nesta máquina (i5-12400, sem GPU NVIDIA):

| Etapa | Tempo |
|---|---|
| Reconhecimento (Whisper `small`, CPU) | ~1,4 s para 3–4 s de fala |
| Texto → primeiro som (Groq + edge-tts) | ~1,9 s em respostas curtas, ~2–3 s em longas |
| Fim da sua fala → primeiro som | ~3,5–4,5 s (inclui 0,8 s de silêncio para saber que você terminou) |

### A voz

A voz é a `pt-BR-AntonioNeural` (edge-tts) um pouco mais grave e lenta, com um efeito
próprio em `audio/effects.py`: realce de agudos, um chorus leve (o que dá o caráter
"sintético") e uma reverberação curta. Tudo ajustável em `tts.efeito` no config.yaml;
zere os valores para ouvir a voz pura. Sem internet, a voz passa para o Piper
(`pt_BR-faber-medium`), que roda local.

### Opções de linha de comando

| Opção | O que faz |
|---|---|
| `--voz` | conversa por voz (push-to-talk) |
| `--texto` | conversa pelo terminal (padrão) |
| `--listar-dispositivos` | lista microfones e alto-falantes |
| `--baixar-modelos` | baixa o Whisper e a voz offline |
| `--benchmark` | mostra o tempo de cada etapa após cada resposta |
| `--debug` | mostra os logs também no terminal |
| `--config caminho.yaml` | usa outro arquivo de configuração |
| `--listar-modelos` | lista os modelos que sua conta tem em cada provedor |

### Modelos e o que esperar de cada um (medido em nov/2026)

| Provedor | Modelo | Primeira palavra | Observação |
|---|---|---|---|
| Groq | `openai/gpt-oss-120b` | ~0,5–1 s | o mais rápido; bom com ferramentas, mas às vezes inventa curiosidades |
| Gemini | `gemini-3.5-flash` | ~2,5 s | mais preciso em fatos; a primeira chamada às vezes demora |
| Ollama | `qwen2.5:7b` | ~0,1–2 s (modelo carregado) | offline; mais limitado |

Os provedores aposentam modelos com frequência. Se o log mostrar `NotFoundError (HTTP 404)`,
rode `--listar-modelos` e troque o `modelo` no `config.yaml`. `esforco_raciocinio: low` deixa
modelos que "pensam" antes de responder (gpt-oss, Gemini 3.x) bem mais rápidos.

Exemplos para testar:

- "que horas são?" (atalho local, nem chama o LLM)
- "que dia é hoje?"
- "abre o YouTube"
- "abre o site da Wikipédia em português"
- "pesquisa receita de pão de queijo no YouTube"
- "me conta uma curiosidade rápida"

## Configuração

- **`.env`**: só as chaves (`GROQ_API_KEY`, `GEMINI_API_KEY`). Nunca vai para o git.
- **`config.yaml`**: todo o resto. Nome e tratamento, ordem dos provedores, modelos, sites
  favoritos, buscadores, tamanho da memória e nível de log.

### Como o "cérebro" escolhe o provedor

Groq, Gemini e Ollama têm uma API compatível com a da OpenAI, então o Jarvis usa um único
cliente e só troca o endereço. Os provedores são tentados na ordem de `llm.ordem`:

1. provedor sem chave no `.env` é pulado (o Ollama não precisa de chave);
2. erro temporário (limite de uso, timeout, sem internet) → tenta de novo com espera
   crescente (1 s, 2 s, ...) até `max_tentativas`, depois passa para o próximo;
3. erro definitivo (chave inválida, modelo inexistente) → passa direto para o próximo;
4. se todos falharem, o Jarvis pede desculpas em vez de travar.

Se a resposta já começou a aparecer e a conexão cair, ele **não** troca de provedor no meio,
para não misturar duas respostas.

## Criando uma skill nova

Crie um arquivo em `src/jarvis/skills/` com uma função decorada. Ela é descoberta
automaticamente; o schema da ferramenta para o LLM sai das type hints.

```python
# src/jarvis/skills/moeda.py
from typing import Annotated

from pydantic import Field

from jarvis.skills.base import SkillContext, SkillResult, skill


@skill("cara_ou_coroa")
def cara_ou_coroa(
    ctx: SkillContext,
    vezes: Annotated[int, Field(description="Quantas vezes jogar.", ge=1, le=10)] = 1,
) -> SkillResult:
    """Joga uma moeda e diz se deu cara ou coroa."""
    import random

    resultados = [random.choice(["cara", "coroa"]) for _ in range(vezes)]
    return SkillResult(True, "Deu " + ", ".join(resultados))
```

Regras:

- a docstring vira a descrição que o LLM lê, então seja claro;
- o parâmetro `ctx` (opcional) dá acesso à config e à confirmação, e não aparece para o LLM;
- todo argumento é validado antes da execução, e argumento desconhecido é recusado;
- ações sensíveis usam `@skill(..., requer_confirmacao=True, risco=Risco.ALTO)`.

## Segurança

- O LLM **nunca** executa comandos livres: ele só chama skills registradas, com argumentos
  validados pelo schema.
- A skill de abrir site só aceita `http`/`https` com um domínio de verdade (nada de
  `file://`, `javascript:` ou caminhos locais).
- Exceções de skills viram uma frase amigável; o stack trace vai só para `logs/jarvis.log`.
- Chaves ficam só no `.env` e nunca aparecem nos logs.

## Privacidade: o que sai do seu PC

| Dado | Para onde vai |
|---|---|
| O texto que você digita/fala e as respostas | o provedor de LLM em uso (Groq ou Google). Com o Ollama, fica tudo local. |
| O texto das respostas faladas | o serviço de voz da Microsoft (edge-tts). Sem internet, o Piper fala localmente. |
| O áudio do microfone | **fica no PC**: o reconhecimento (Whisper) e a detecção de voz rodam localmente. Nada é gravado em disco. |
| Transcrições em log | só se `log.gravar_transcricoes: true` (padrão: desligado) |

Atenção: no plano gratuito do Gemini, o Google pode usar o conteúdo enviado para melhorar
os modelos. Se isso importar, deixe o Gemini fora de `llm.ordem`.

## Testes e qualidade

```powershell
uv run pytest
uv run ruff check .
uv run ruff format .
```

## Solução de problemas

| Problema | O que fazer |
|---|---|
| "Cérebro: nenhum" | coloque uma chave no `.env` ou instale e abra o Ollama |
| "Estou sem acesso ao meu raciocínio" | veja `logs/jarvis.log`; geralmente é chave errada, limite gratuito ou Ollama fechado |
| Ollama lento | confira com `ollama ps` se o modelo está na GPU; se estiver em "CPU", atualize o driver da AMD |
| O atalho não faz nada | se a janela em foco estiver rodando como administrador, o Windows não repassa as teclas; clique em outra janela. Antivírus às vezes bloqueia o hook de teclado |
| Ele não me ouve / ouve o microfone errado | rode `--listar-dispositivos` e coloque parte do nome certo em `audio.microfone`. Confira também Configurações → Privacidade → Microfone → "Permitir que aplicativos da área de trabalho acessem o microfone" |
| Ele corta minha frase no meio | aumente `vad.silencio_fim_ms` (ex.: 1000) |
| Demora para perceber que parei de falar | diminua `vad.silencio_fim_ms` (ex.: 600) |
| Entende errado | troque `stt.modelo` para `medium` (mais preciso, ~2–3× mais lento) |
| Primeira resposta do Ollama demora ~40 s | é o modelo (~5 GB) sendo carregado na VRAM. Sem chaves no `.env`, o Jarvis já começa a carregar ao abrir; depois disso as respostas saem em menos de 2 s |
| Acentos estranhos no terminal | use o Windows Terminal; o Jarvis já força UTF-8 na saída |
