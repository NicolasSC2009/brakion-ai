# Inventário de funcionalidades (estado real)

Estados: **FUNCIONAL** (existe e foi verificado ao vivo), **INCOMPLETO**, **COM ERROS**,
**NÃO IMPLEMENTADO**, **SERVIÇO EXTERNO** (depende de algo fora do PC).
"Verificado" quer dizer: rodou de verdade nesta máquina, não só nos testes.

## Cérebro

| Funcionalidade | Estado | Observação |
|---|---|---|
| Conversa com LLM (streaming) | FUNCIONAL / SERVIÇO EXTERNO | Groq gpt-oss-120b; respostas de 0,4–0,7 s medidas |
| Fallback de provedores com descanso | FUNCIONAL | provedor fora do ar: 1ª pergunta 7,7 s, seguintes 0,4 s |
| Groq Qwen como 2ª opção | FUNCIONAL / SERVIÇO EXTERNO | cota por minuto separada |
| Gemini | SERVIÇO EXTERNO, instável | 503/timeout em vários dias |
| Ollama local (qwen2.5:7b) | FUNCIONAL | lento a frio (41 s) e fraco com ferramentas |
| Roteador de ferramentas | FUNCIONAL | cabe no limite de 8k tokens/min do Groq |
| Atalhos locais sem LLM (+ sequências) | FUNCIONAL | |
| Memória de fatos (lembrar/esquecer/listar) | FUNCIONAL | `data/jarvis.db`, tabela `fatos` |
| Memória curta da conversa | INCOMPLETO | só na RAM; some ao fechar |
| Histórico de conversas | NÃO IMPLEMENTADO | será do Brakion.AI |
| Confirmação de ações sensíveis | FUNCIONAL | voz (com dica de "sim") e terminal |

## Voz

| Funcionalidade | Estado | Observação |
|---|---|---|
| Wake word "Hey Jarvis" | FUNCIONAL | notas 0,7–0,99 com a voz do usuário; limiar calibrado 0,39 |
| Calibração da wake word | FUNCIONAL | rodada pelo usuário |
| STT Groq Whisper + local de reserva | FUNCIONAL / SERVIÇO EXTERNO | 0,6–0,8 s; reserva local 1,4 s |
| TTS Kokoro (local) + edge-tts reserva | FUNCIONAL | 1º som em 0,4–0,7 s |
| Barge-in (falar por cima) | FUNCIONAL | |
| Descansar / escuta desligada / fechar por voz | FUNCIONAL | fechar por voz no modo app só testado nos testes |
| Modo economia ao descansar | FUNCIONAL | 850 → 208 MB; Ollama sai da VRAM (4,4 GB) |
| Ditado (digitar o que fala) | INCOMPLETO | só testado com falsos |

## Computador

| Funcionalidade | Estado | Observação |
|---|---|---|
| Abrir/fechar apps | FUNCIONAL | fechar pede confirmação |
| Janelas (focar, encaixar, lado a lado, fechar) | FUNCIONAL | lado a lado só nos testes |
| Arquivos (procurar, abrir, Lixeira, organizar Downloads + desfazer) | FUNCIONAL | executáveis nunca abertos |
| Estado do PC, configurações do Windows, copiar/colar | FUNCIONAL | não cola em terminal |
| Volume, mídia, clima, notícias, lembretes | FUNCIONAL | clima/notícias: SERVIÇO EXTERNO |
| Bloquear/suspender/desligar/reiniciar | INCOMPLETO | só com falsos nos testes (por segurança) |
| Descrever a tela (visão) | SERVIÇO EXTERNO | Gemini; cota pequena e instável |
| Agente que joga o Dino | FUNCIONAL | 730 pontos; F12 para |
| Mini-jogos por voz | FUNCIONAL | |

## Programação

| Funcionalidade | Estado | Observação |
|---|---|---|
| Achar/abrir projetos | FUNCIONAL | 15 projetos achados em 0,02 s |
| Git (status, histórico, diff, pull, commit) | FUNCIONAL | nunca push; segredos nunca commitados |
| Tarefas do projeto (testes, lint, servidor) | FUNCIONAL | lista fechada; servidores em terminal visível |
| Escrever/revisar/corrigir código (modelo de código) | FUNCIONAL / SERVIÇO EXTERNO | Qwen 3.8 no Groq; nunca executa |
| Editor, terminal integrado, diff com aceitar/rejeitar | NÃO IMPLEMENTADO | será o Brakion CODE |

## Interface

| Funcionalidade | Estado | Observação |
|---|---|---|
| Bandeja + HUD (PySide6) | FUNCIONAL | modo `--app` |
| Modo texto no terminal | FUNCIONAL | |
| API local para outro app | NÃO IMPLEMENTADO | primeiro passo do Brakion.AI |
| App desktop Brakion.AI | NÃO IMPLEMENTADO | |
