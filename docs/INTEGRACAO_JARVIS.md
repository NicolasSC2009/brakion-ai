# Como o Brakion.AI usa o Jarvis

O Brakion.AI **não tem cérebro próprio**. Ele é uma interface para o `Assistente` que já existia.

## O que foi acrescentado ao cérebro (e por quê)

| Mudança | Onde | Por quê | Efeito na voz |
|---|---|---|---|
| `canal="chat"` no `Assistente` | `core/assistant.py` | no app o texto é lido na tela: markdown, código, respostas completas | nenhum (padrão continua `"voz"`) |
| prompt com formato por canal | `brain/prompt.py` | a regra "sem markdown, 1–2 frases" é da fala | nenhum |
| limpeza de texto por canal | `core/assistant.py` (`limpar_texto_llm`) | na voz as quebras de linha viram espaço; no chat elas SÃO o markdown | nenhum |
| `assistente.nome: Brakion` (+ apelido "jarvis") | `config.yaml` | o assistente agora se chama Brakion | a voz também se apresenta como Brakion; "Hey Jarvis" continua ativando |

Nada mais do cérebro mudou. Skills, memória, fallback de provedores, voz e bandeja seguem iguais.

## O adaptador (`src/jarvis/api/`)

- `servidor.py`: cria o LLM (`criar_llm`), os serviços (`criar_servicos`: banco de fatos, índice de
  apps, agendador de lembretes) e um `Assistente` **por conversa**, exatamente como o modo texto faz.
- `chat.py`: `SessaoChat` reconstrói a memória curta da conversa a partir do `spike.db` (fechar o app
  não perde o contexto); `RegistroComEventos` envolve o registro de skills só para avisar a tela;
  `Confirmacoes` liga a função `confirmar` do cérebro ao diálogo da tela.
- `armazem.py`: conversas e mensagens em `data/spike.db` (banco novo; o `jarvis.db` não muda de esquema).

## Bandeja e app ao mesmo tempo

Podem rodar juntos. Os lembretes não duplicam: os dois agendadores marcam o lembrete no banco com
`UPDATE ... WHERE status = 'pendente'`, e só um consegue. A voz continua na bandeja até a fase de voz
do Brakion.AI (ver `DECISOES_ARQUITETURA.md`, D3).
