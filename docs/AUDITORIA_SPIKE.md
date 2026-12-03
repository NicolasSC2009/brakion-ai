# Auditoria do Jarvis (base do Brakion.AI)

Data: 01/12/2026. Feita lendo o código, rodando a suíte de testes e com testes ao vivo
feitos ao longo do desenvolvimento (fases F1–F10). Nenhum arquivo original foi alterado
durante a auditoria.

## Onde está e como roda

| Item | Valor |
|---|---|
| Diretório | `C:\Users\Pichau\Desktop\jarvis` (repositório git próprio, ramo `main`) |
| Linguagem | Python 3.11.9 em `.venv` gerenciado pelo `uv` |
| Ponto de entrada | `python -m jarvis` → `src/jarvis/__main__.py` |
| Modos | `--texto` (terminal), `--voz` (terminal + microfone), `--app` (bandeja + HUD, uso diário via `pythonw`) |
| Inicia com o Windows | atalho `.lnk` na pasta Inicializar (`core/autostart.py`), ativado pelo usuário |
| Configuração | `config.yaml` (tudo que não é segredo) + `.env` (chaves Groq/Gemini/OpenRouter) |
| Dados | `data/jarvis.db` (SQLite: `fatos`, `lembretes`), `data/apps_cache.json` |
| Modelos locais | `models/` (~870 MB: Whisper small, Kokoro, Piper, openWakeWord) |
| Logs | `logs/jarvis.log` (sem transcrições por padrão; sem chaves) |
| Testes | `uv run pytest`: 617 testes passando em 01/12/2026 |

## Como uma mensagem é processada

`core/assistant.py` → `Assistente.responder(texto)` é **o cérebro** e é um gerador
assíncrono de pedaços de texto (streaming). Ordem dentro dele:

1. comandos especiais ("pare", "repete");
2. jogo em andamento (as falas vão para o jogo, sem LLM);
3. atalhos locais (`core/intents.py` e `core/intents_pc.py`), inclusive sequências
   ("minimiza tudo e abre os downloads") — sem LLM;
4. LLM com ferramentas: `brain/roteador.py` escolhe as categorias de skills, `brain/prompt.py`
   monta o prompt, `brain/llm.py` (`LLMComFallback`) tenta Groq gpt-oss → Groq Qwen → Gemini →
   Ollama, com descanso de quem falha; as ferramentas passam por `skills/registry.py`
   (validação de argumentos por schema, confirmação das sensíveis, erros viram frase).

A memória curta (`brain/memory.py`) guarda só as trocas finais (pergunta + resposta). Os
fatos de longo prazo vêm do banco a cada pergunta.

Confirmações: o `Assistente` recebe uma função `confirmar(pergunta) -> bool`. Na voz ela
fala e ouve "sim" (com dica de vocabulário); no terminal pergunta s/n. **É o ponto de
encaixe natural para o app**: um diálogo na tela.

## Voz

`core/voice_loop.py` (`SessaoVoz`): microfone contínuo com fan-out, VAD Silero, wake word
openWakeWord "hey_jarvis", STT (Groq Whisper com o Whisper local de reserva), TTS Kokoro
`pm_santa` (edge-tts de reserva), barge-in com portão de eco, modos ativo/descansando/escuta
desligada, modo economia ao descansar, atalhos globais (`RegisterHotKey`). Publica eventos
num `Barramento` (`core/events.py`): `estado`, `usuario`, `resposta_*`, `status`,
`nao_perturbe`, `jogo`, `hud_alternar`, `encerrar`, `erro`. **Esses eventos já são a
interface que o app precisa para mostrar o estado real da voz.**

## Interação com o computador

`winapi.py` concentra as chamadas Win32 (teclado, mídia, janelas, área de transferência,
Lixeira, notificações). Skills por cima: apps, janelas, arquivos, computador, sistema, mídia,
ditado, tela, agente de jogos. Programação em `dev/` (projetos, git, tarefas, executor de
lista fechada, contexto de projeto, "programador" com modelo de código).

## Limitações encontradas

- **Wake word**: o modelo pronto do openWakeWord só tem "hey jarvis". Trocar para "Hey Brakion"
  exigiria treinar um modelo próprio (horas de áudio sintético + treino). Até lá, a frase de
  ativação continua "Hey Jarvis" mesmo com o assistente se chamando Brakion.
- **Sem servidor local**: a interface atual (bandeja/HUD em PySide6) roda no mesmo processo
  que a voz. Um app separado precisa de uma API local (ainda não existe).
- **Sem histórico de conversas persistente**: a memória curta vive só na RAM; ao fechar,
  some. Só os fatos e os lembretes são salvos.
- **Gemini**: deu 503/timeout em vários dias de teste; a cadeia de fallback cobre.
- **Ferramentas reais não testadas ao vivo**: ditado (SendInput) e desligar/reiniciar (só com
  falsos nos testes, por segurança).
- **Tauri**: exigiria instalar Rust + Build Tools do Visual Studio (não há na máquina).

## O que precisa ser preservado

`src/jarvis/**` (o cérebro), `config.yaml`, `.env`, `data/jarvis.db`, `models/`, o atalho
de inicialização, e o modo `--app` atual (continua funcionando enquanto o Brakion.AI amadurece).

## Estratégia de integração

Não mexer no cérebro. Acrescentar **um adaptador**: um servidor local (`jarvis.api`) que cria
o `Assistente` e expõe conversas, streaming, confirmações, memória e estado por HTTP +
WebSocket em `127.0.0.1`, com token. O app desktop (Electron + React) fala só com esse
servidor. Detalhes em `MAPA_ARQUITETURA.md` e `DECISOES_ARQUITETURA.md`.
