# Brakion.AI

Assistente de IA para Windows, em português: conversa por texto ou voz, abre programas e sites, controla o sistema, guarda memória das conversas e tem um modo de programação (Brakion CODE).

| Parte | Tecnologias |
|---|---|
| Cérebro (servidor local) | Python, FastAPI, Uvicorn, Pydantic |
| App desktop | Electron, React, TypeScript, Vite, Monaco Editor |
| IA | LLMs via Groq, Google Gemini, OpenRouter e Ollama (local) |
| Voz | faster-whisper (fala → texto), openWakeWord ("Hey Jarvis"), Piper (texto → fala) |
| Qualidade | pytest e Vitest: mais de 700 testes automatizados |

**Como foi desenvolvido:** boa parte do projeto foi feita com o Claude Code. Eu descrevia cada tarefa por escrito, revisava o código gerado e só considerava pronto depois de passar nos testes.

As chaves das APIs ficam só no `.env` local (veja `.env.example`); nada sensível vai para o repositório.

---

## Jarvis (o cérebro do Brakion.AI)

Assistente pessoal para Windows que conversa em português, abre programas e sites,
controla o sistema e joga de forma básica. "Jarvis" é só o nome do assistente:
o projeto não usa marcas, falas, vozes ou sons de nenhum personagem ou franquia.

> **Estado atual: Fase 7 (todas as fases do plano).** Roda na bandeja do Windows, com um HUD
> sempre no topo, e pode iniciar com o Windows. Conversa por voz com wake word ("Hey Jarvis") ou
> push-to-talk (`Ctrl+Alt+J`), barge-in, modos ativo/descansando/escuta desligada, as skills do
> dia a dia (apps, sites, volume e mídia, clima, lembretes, memória, ditado, tela e sistema),
> mini-jogos por voz e um agente que joga sozinho o Dino do Chrome.

## Brakion.AI: o app desktop (em construção)

O assistente agora se chama **Brakion** e ganhou um app próprio, o **Brakion.AI** (pasta `desktop/`,
Electron + React). O cérebro continua sendo este projeto: o app conversa com ele por um servidor
local (`python -m jarvis --servidor`, só em 127.0.0.1, com token). A frase de ativação da voz
continua "Hey Jarvis" (não existe modelo pronto de "Hey Brakion").

- **Abrir:** Área de Trabalho ou Menu Iniciar → Brakion.AI (o app liga o cérebro sozinho e o desliga ao fechar).
  Recriar os atalhos: `uv run python -m jarvis --atalho-brakion`.
- **Já funciona:** conversas com histórico salvo (`data/spike.db`), respostas com markdown e
  código, ferramentas do computador visíveis na conversa, confirmação de ações sensíveis na tela,
  memória (ver, acrescentar, esquecer), procura (`Ctrl+K`), nova conversa (`Ctrl+N`).
- **Brakion CODE** (`Ctrl+Shift+C`): crie ou abra um projeto e peça sistemas inteiros. O agente planeja, escreve os
  arquivos num rascunho que você revisa (ou aceita tudo, com desfazer), confere a sintaxe e sugere os comandos, que
  você cola e roda no terminal. Tem procurar (`Ctrl+Shift+F`), abrir arquivo (`Ctrl+P`), git e prévia do site. Um
  arquivo `BRAKION.md` na raiz do projeto guarda as convenções dele. O código vai ao Gemini e ao Groq (grátis).
  Também tem explorador, editor (Monaco) com abas,
  terminal de verdade e um chat que conhece o projeto. Quando você pede uma mudança, o Brakion prepara
  uma **proposta**: você vê o diff e aceita ou rejeita; nada é gravado antes (e o arquivo anterior
  fica guardado em `data/backups/`). Modo Consulta: ele só analisa.
- **Voz:** começa sempre desligada. Ligue em "Ligar", no rodapé da barra lateral; desligada, o microfone fica
  fechado. Se o assistente da bandeja (`--app`) estiver aberto, feche-o antes (só um ouve por vez). Com o motor
  `groq`, a frase depois de "Hey Jarvis" vai ao Groq; com `local`, o áudio não sai do PC. Nada abre sozinho com o
  Windows, a menos que você ligue isso em Configurações → Sistema.
- **Projetos** (conversas + notas), **Configurações** (`Ctrl+,`) e **paleta de comandos** (`Ctrl+Shift+P`).
- **Ainda não:** artefatos, instalador e resposta em streaming.
- Documentação: `docs/` (auditoria, arquitetura, decisões, contratos da API, segurança, progresso).

## O que ele sabe fazer

| Área | Exemplos | Observações |
|---|---|---|
| Apps | "abre o Spotify", "abre a calculadora", "fecha o Chrome" | Procura no Menu Iniciar (inclui apps da Store) com busca aproximada. Fechar pede confirmação e nunca força: o app pode perguntar se você quer salvar |
| Web | "abre o YouTube", "pesquisa receita de bolo no YouTube" | Só abre `http/https` |
| Volume e mídia | "aumenta o volume", "volume em 30", "muta", "pausa a música", "próxima" | As teclas de mídia funcionam com Spotify, YouTube etc. |
| Hora, data e clima | "que horas são", "como está o tempo", "vai chover amanhã em Floripa?" | Clima pelo Open-Meteo (grátis, sem chave); cidade padrão Içara |
| Lembretes e timers | "me lembra de ligar pra mãe daqui a 10 minutos", "me lembra amanhã às 9 da reunião", "timer de 5 minutos", "quais lembretes eu tenho?", "cancela o lembrete 3" | Ficam no SQLite (`data/jarvis.db`) e sobrevivem a reinícios; avisa por voz e por notificação do Windows |
| Memória | "lembre que meu time é o Criciúma", "o que você sabe sobre mim?", "esquece o que eu disse sobre o time" | Os fatos vão para o contexto de toda conversa. Apagar pede confirmação |
| Ditado | "modo ditado" → fale → "nova linha" → "fim do ditado"; "digita meu e-mail fulano@exemplo.com" | Digita na janela em foco (clique onde quer escrever antes). Só no modo voz |
| Tela | "tira um print", "o que tem na minha tela?" | Prints em `Imagens\Jarvis`. Descrever a tela **envia a imagem** ao Gemini, e só depois de você confirmar |
| Sistema | "bloqueia a tela", "suspende o computador", "reinicia", "desliga", "cancela o desligamento" | **Tudo pede confirmação.** Reiniciar e desligar esperam 1 minuto |
| Utilitárias | "repete", "pare"/"cancela", "o que você sabe fazer?", "liga o não perturbe" | Não perturbe: sem wake word e sem falas por conta própria (lembretes viram só notificação); o atalho continua funcionando |

### Mini-jogos por voz

| Jogo | Como chamar | Como jogar |
|---|---|---|
| Adivinhação | "vamos jogar adivinhação" | ele pensa de 1 a 100; você chuta e ele diz maior ou menor |
| Adivinhação ao contrário | "adivinha o número que eu pensei" | você pensa; ele chuta (no máximo 7 palpites) e você diz maior, menor ou acertou. Ele percebe se as respostas se contradizem |
| Quiz | "vamos jogar quiz" | 5 perguntas com alternativas A, B e C; responda pela letra ou pelo nome |
| Forca | "quero jogar forca" | diga "letra A", "bê", "agá"...; ou "a palavra é ..." para chutar (errar a palavra custa 2 vidas) |
| Jogo da velha | "vamos jogar jogo da velha" | casas de 1 a 9 como num teclado de telefone, ou "centro", "canto superior esquerdo"... Diga "como está o tabuleiro?" para ouvir as casas |
| Pedra, papel e tesoura | "jogar pedra papel e tesoura melhor de 5" | diga sua jogada; melhor de 3 por padrão |

- Durante o jogo ele **volta a ouvir sozinho** depois de cada fala, sem precisar de "Hey Jarvis".
  Se você ficar em silêncio duas vezes, ele para de ouvir e espera você chamar; o jogo continua.
- "Sair do jogo" encerra a qualquer momento e diz o placar.
- As jogadas não passam pelo LLM: são instantâneas e não gastam a cota gratuita.
- Durante o jogo, as palavras esperadas ("pedra, papel, tesoura", "letra A, letra B"...) vão
  como dica para o Whisper, que costuma errar palavras soltas.
- No modo texto, o tabuleiro do jogo da velha aparece desenhado no terminal.

### Programação

O Jarvis escreve código e abre no VS Code, mas **quem roda é você**. Ele nunca executa o
código que escreveu nem um comando livre. Só chama programas de uma lista fechada
(`programacao.programas_permitidos`: git, npm, uv, python), com comandos montados por ele.

| Você diz | O que acontece |
|---|---|
| "Abre o projeto DangerMap" / "abre a pasta do projeto jarvis" / "...no terminal" | abre no VS Code, no Explorador ou num terminal (atalho local, sem LLM) |
| "Quais projetos eu tenho?" | lista o que achou em Desktop, Documentos, Documentos/GitHub... |
| "Status do git" / "o que eu mudei no rota sc?" | git status resumido |
| "Qual foi o último commit do DangerMap?" | git log |
| "Faz um commit" | olha o diff, escreve a mensagem e **pergunta antes**; nunca faz push |
| "Atualiza o projeto" | git pull só sem merge, com confirmação |
| "Roda os testes do backend" / "roda o lint" / "faz o build" | roda a tarefa do próprio projeto e diz se passou ou o primeiro erro |
| "Sobe o servidor do frontend" | abre um terminal visível rodando `npm run dev`; você fecha com Ctrl+C |
| "Escreve um script em Python que..." | o modo programador escreve nos rascunhos (`Documentos/Jarvis/rascunhos`) e abre no VS Code |
| "Cria no projeto loja um módulo de cupom, com testes" | escreve dentro do projeto, no estilo dele, **sem sobrescrever** nada |
| "Revisa o arquivo carrinho.py" | revisão completa em `rascunhos/revisoes`; ele fala os pontos principais |
| "O carrinho.py quebra quando..., corrige" | versão corrigida em `rascunhos/correcoes` e o VS Code abre a comparação com o original; **o original não muda** |
| "Explica o arquivo server.ts do backend" | lê o arquivo e explica |
| "Explica o erro que eu copiei" | lê a área de transferência (com confirmação) e explica |
| "Qual é o erro na minha tela?" | manda um print para a visão (com confirmação) e explica |

- **Projeto atual**: sem nome, vale o último que você citou ou a pasta aberta no VS Code.

#### Modo programador

Quem escreve, revisa e corrige código não é o modelo da conversa: é um "programador" com
modelos fortes em código (`programacao.cerebro`: Qwen 3.8 27B no Groq, depois gpt-oss-120b
e Gemini Flash de reserva). Medido em nov/2026, o Qwen escreveu um módulo TypeScript com 17
testes, correto, em 3,7 s. No Groq o limite por minuto é **por modelo**, então programar não
gasta a cota da conversa.

O conhecimento está nesses modelos; o que o Jarvis acrescenta é **como** eles trabalham:

- **Regras de engenheiro sênior** no prompt: seguir o estilo e as bibliotecas do projeto;
  arquivos completos (sem TODO); casos de borda e erros tratados; nada de segredo no código;
  SQL com parâmetros; tipos; testes no framework que o projeto já usa. Para correções:
  atacar a causa sem esconder o sintoma e não criar bug novo.
- **Contexto do projeto**: lista de arquivos, dependências e scripts (`package.json`,
  `pyproject.toml`, `tsconfig.json`) e os arquivos relacionados ao pedido (os citados e os
  vizinhos, para copiar o estilo). O teto é `programacao.max_contexto_chars` (12 mil). Pastas pesadas
  e arquivos de segredo nunca vão.
- **Formato fixo** de resposta (resumo falado + arquivos), lido de volta pelo Jarvis, que grava
  com as mesmas regras de caminho e extensão e **nunca executa** o que foi escrito.

Limite honesto: são modelos grátis. Para tarefas grandes (um sistema inteiro, muitos arquivos)
eles erram mais. Peça em partes e revise sempre a comparação antes de aplicar.
- **Tarefas** são só as que o projeto declara: scripts do `package.json`, `pytest` e `ruff`
  (pelo `uv run` quando há `uv.lock`). Servidores (`dev`, `start`, `watch`, `studio`) abrem num
  terminal próprio. Scripts com cara de perigo (deploy, publish, migrate, seed, `db:*`, limpar,
  apagar, produção...) pedem confirmação.
- **Arquivos**: só caminhos relativos, sem `..`, sem `.git`/`node_modules`, com extensões da lista
  `programacao.extensoes_codigo` (nada de `.bat`, `.ps1`, `.vbs`). Nunca sobrescreve.
- **Segredos**: `.env`, chaves `.pem`/`.key`, `id_rsa`, `credentials*.json` nunca são lidos
  nem entram em commit, mesmo pedindo "inclui os arquivos novos".
- Tarefas têm tempo máximo (`programacao.timeout_tarefa_s`, 180 s). Se estourar, a árvore
  de processos inteira é encerrada.

### Vários comandos numa frase

"Minimiza tudo e abre a pasta downloads", "que horas são e como está o tempo", "abre o projeto
rota sc e roda os testes": se **todas** as partes forem comandos que o Jarvis resolve sozinho, ele
faz uma por uma, em ordem, sem chamar o LLM, e responde numa frase só. Se alguma parte precisar
do LLM ("abre o Spotify e toca algo do Queen"), a frase inteira vai para ele. No máximo três
passos por frase.

Também viraram comandos diretos: "liga/desliga o não perturbe" e "quais são meus lembretes?".

### Gerenciar o PC

| Você diz | O que acontece |
|---|---|
| "Muda para o Chrome" / "volta pro VS Code" | traz a janela para a frente |
| "Minimiza isso" / "maximiza o Spotify" / "joga o Chrome pra esquerda" | ajusta a janela (encaixa na metade da tela) |
| "Coloca o Chrome e o VS Code lado a lado" | uma em cada metade |
| "Mostra a área de trabalho" / "minimiza tudo" | Win+D |
| "Fecha a janela do YouTube" / "fecha as outras janelas" | como clicar no X, **com confirmação**; o programa ainda pergunta se quer salvar. O Jarvis e o Explorador nunca entram no "fechar as outras" |
| "Abre a pasta de downloads" / "abre meus documentos" | abre no Explorador |
| "Acha o meu currículo" → "abre o segundo" | procura nas suas pastas (mais recentes primeiro) e abre pelo número |
| "Apaga o boleto" | manda para a **Lixeira** (dá para restaurar), com confirmação |
| "Quais os maiores arquivos dos downloads?" | para liberar espaço |
| "Organiza os downloads" → "desfaz a organização" | separa os arquivos soltos em pastas por tipo; mostra o plano antes, nunca sobrescreve, não mexe em download em andamento e dá para desfazer |
| "Como está o PC?" / "por que o PC está lento?" | CPU, memória, disco e os programas que mais pesam |
| "Abre as configurações de bluetooth" (wifi, som, tela, Windows Update...) | abre a página das Configurações |
| "Traduz o que eu copiei e cola" | lê o texto copiado (com confirmação), traduz e cola na janela da frente |

- Programas e instaladores achados numa busca (.exe, .msi, .bat, .py, .lnk...) **nunca são
  abertos** pelo Jarvis: ele mostra o arquivo na pasta e você decide.
- Ele busca e apaga só nas suas pastas pessoais (Área de Trabalho, Documentos, Downloads,
  Imagens, Vídeos, Músicas).
- Colar é recusado se a janela da frente for um terminal: lá o texto colado poderia virar comando.
- As páginas de configuração vêm de uma lista fixa; o LLM só escolhe o nome.
- O Bloco de Notas do Windows 11 guarda as abas não salvas quando é fechado, mas outros programas
  podem não guardar: o "fechar" sempre pede confirmação.

### Agente que joga sozinho (Dino do Chrome)

> **Regra obrigatória:** o agente **nunca** deve ser usado em jogos online, multiplayer,
> competitivos ou com anti-cheat. Isso viola os termos de uso e pode gerar banimento. Ele só
> joga jogos da allowlist (`agentes/allowlist.py`), hoje só o Dino do Chrome, que é offline, e
> sempre pede confirmação antes de começar.

- Por voz: "Hey Jarvis, joga o dino". Ele pergunta se pode assumir o teclado, abre o Chrome em
  **modo visitante** (não mexe nos seus perfis), vai para `chrome://dino` e joga.
- Pelo terminal: `uv run python -m jarvis --jogar-dino` (com `--debug-agente` abre uma janela
  com a visão do agente: as faixas de detecção em vermelho e laranja).
- **Para parar na hora:** **F12**, mouse no **canto superior esquerdo** da tela, ou
  "Hey Jarvis, para". As teclas são soltas imediatamente (medido: 5 ms do F12 até parar).
- Como funciona: ele acha a linha do chão e o dinossauro, e a cada quadro (60 por segundo) olha
  duas faixas à frente: rente ao chão (cactos e pássaros baixos → pula) e na altura da cabeça
  (pássaros médios → abaixa). O momento do pulo acompanha a velocidade do jogo, que aumenta com
  o tempo. Funciona no tema claro, no escuro e no modo noite.
- Resultado medido nesta máquina: **730 pontos** numa partida. Ainda perde às vezes perto da troca
  dia/noite e em pássaros na altura da cabeça.
- Não use o mouse nem o teclado enquanto ele joga: o Chrome precisa ficar em foco.

Comandos simples ("que horas são", "aumenta o volume", "como está o tempo", "pausa a música")
são resolvidos localmente, sem chamar o LLM: respondem na hora e não gastam a cota gratuita.

### Confirmações

Ações sensíveis perguntam antes ("Desligar o computador em um minuto?"). Só um "sim" claro
("sim", "confirmo", "pode") confirma; qualquer outra resposta, ou silêncio, cancela.

### Limites dos planos gratuitos (importante)

- **Groq:** 8.000 tokens por minuto e 1.000 pedidos por dia. Para caber nisso, o Jarvis manda
  ao LLM só as ferramentas relevantes para cada pedido (`brain/roteador.py`) e guarda na memória
  só a pergunta e a resposta final. Mesmo assim, várias perguntas seguidas em poucos segundos
  podem bater o limite; aí ele espera o tempo que o Groq pede ou passa para o próximo provedor.
- **Gemini:** a cota diária gratuita do `gemini-3.5-flash` é pequena e acabou durante os testes.
  Quando acaba, a descrição de tela para de funcionar até o dia seguinte e o fallback pula
  direto para o Ollama.
- **Ollama (7B):** funciona offline, mas é bem menos confiável com ferramentas. Nos testes ele
  chegou a dizer que tinha criado um lembrete sem criar. Use como reserva, não como principal.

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
uv run python -m jarvis --baixar-modelos   # Whisper (~480 MB), voz Kokoro (~350 MB) e Piper (~60 MB)
```

O `--baixar-modelos` é opcional: o modo voz baixa o que faltar na primeira vez que abre.

## Como usar

### No dia a dia (sem terminal)

```powershell
uv run python -m jarvis --iniciar-com-windows   # uma vez: abre junto com o Windows
uv run python -m jarvis --app                    # ou abra agora, sem esperar reiniciar
```

O Jarvis fica no **ícone da bandeja** (perto do relógio; clique na setinha se estiver escondido)
e mostra um **HUD** no canto superior direito:

- o anel muda de cor com o estado: azul pronto, verde ouvindo, amarelo pensando, ciano falando,
  roxo descansando, vermelho escuta desligada ou erro;
- mostra o que você disse e a resposta (e o tabuleiro no jogo da velha);
- dá para arrastar; `Ctrl+Alt+H` (ou um clique no ícone da bandeja) mostra e esconde.

Menu da bandeja (botão direito no ícone): pausar/reativar a escuta, não perturbe, mostrar HUD,
abrir logs, abrir a configuração, iniciar com o Windows (desmarque para desfazer) e sair.

O atalho de inicialização fica em `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Brakion (voz).lnk`
e abre `pythonw -m jarvis --app` (sem janela de console). Para desfazer:
`uv run python -m jarvis --nao-iniciar-com-windows`, ou desmarque no menu. Só pode haver um
Jarvis aberto por vez; abrir de novo só mostra um aviso.

### Pelo terminal (para testar e depurar)

```powershell
uv run python -m jarvis --voz        # por voz, mostrando tudo no terminal
uv run python -m jarvis --texto      # por texto
```

### Modo voz

1. Diga **"Hey Jarvis"** ou aperte **`Ctrl+Alt+J`** (funciona com qualquer janela em foco).
   Um bipe curto avisa que ele está ouvindo. Dá para emendar: "Hey Jarvis... que horas são?"
   (uma pausa curta depois do "Jarvis" ajuda).
2. Fale normalmente. Ele para de ouvir sozinho quando você fica ~0,8 s em silêncio
   (ou aperte o atalho de novo para encerrar na hora).
3. Ele responde falando, frase por frase, enquanto ainda está pensando no resto.
4. Para interromper enquanto ele fala: **fale por cima**, diga **"Hey Jarvis"** ou aperte
   **`Ctrl+Alt+J`**. Ele cala e já começa a ouvir o que você está dizendo.

Sem microfone (ou com o microfone ocupado), o Jarvis avisa e abre o modo texto.

### Ativo, descansando e escuta desligada

| Modo | O que ele ouve | Como entrar | Como sair |
|---|---|---|---|
| **Ativo** | "Hey Jarvis" e o atalho | — | — |
| **Descansando** | só a wake word (nada é gravado nem vai para a nuvem) | "Jarvis, pode descansar" ou `Ctrl+Alt+K` | **"Hey Jarvis"** (sozinho já basta) ou `Ctrl+Alt+K` |
| **Escuta desligada** | nada: o microfone fica **fechado** | "Jarvis, desligar escuta" | só `Ctrl+Alt+K` (o microfone está fechado, então voz não tem como funcionar) |
| **Fechado** | nada: o programa fecha de vez | "Jarvis, pode se desligar" / "fecha o Jarvis" / "Jarvis, encerra" (ele pergunta antes; só um "sim" fecha) ou **Sair** no ícone da bandeja | abrir de novo (atalho do Jarvis, ou ele abre sozinho com o Windows se você ativou) |

**Descansar devolve o PC para os jogos.** Descansando (e com a escuta desligada) o Jarvis:

- solta da memória o Whisper e a voz: de 850 MB para 208 MB de RAM (medido);
- tira o modelo do Ollama da placa de vídeo, se ele estiver lá: 4,4 GB de VRAM liberados (medido);
- fica com prioridade "abaixo do normal" no Windows, então o jogo sempre ganha a disputa pela CPU;
- continua só com a wake word, cerca de 10% de um núcleo do processador.

Ao acordar ele toca o bipe na hora, recarrega tudo em ~1,7 s e diz "De volta, senhor".

"Desliga o computador" continua sendo o comando de desligar o PC, nunca o de fechar o Jarvis.

Nas confirmações por voz, o Whisper recebe a dica "sim, não, pode, confirmo": sem ela, um "Sim."
curto virava "Sengue." nos testes (3 de 3 vozes); com ela, acertou 15 de 15.

### Wake word: calibrando com a sua voz

O modelo "hey jarvis" do openWakeWord é gratuito e roda local, mas foi treinado em inglês.
Com vozes sintéticas em português a nota variou de 0,01 a 1,00 conforme a voz, então vale
calibrar com a sua. O jeito fácil (uns 40 segundos):

```powershell
uv run python -m jarvis --calibrar-wake-word
```

1. Ele pede 10 segundos de você falando normalmente **sem** dizer a frase: mede o "ruído".
2. Depois você diz "Hey Jarvis" cinco vezes: ele mede a nota de cada vez.
3. Ele sugere um limiar entre os dois (mais perto do ruído do que da sua voz, para ter folga
   dos dois lados), diz quantas das suas tentativas teriam ativado e pergunta se salva no
   `config.yaml`. Só o número do `wake_word.limiar` muda; comentários e o resto ficam iguais.

Se a sua voz e o ruído derem notas parecidas, ele avisa: aí o melhor é falar mais perto do
microfone ou usar o atalho. Nada é gravado em disco. Se o Jarvis da bandeja estiver aberto,
aperte `Ctrl+Alt+K` antes, para ele não responder durante a calibração, e reinicie ele depois.

Para só ver as notas ao vivo, sem mudar nada: `--testar-wake-word`. Pronunciar "rêi djárvis",
à inglesa, costuma dar notas mais altas.

### Reconhecimento de voz: Groq ou só no PC

Por padrão (`stt.motor: groq`) a frase que você fala depois do "Hey Jarvis" é transcrita pelo
Whisper grande do Groq (grátis, mesma chave). Medido em nov/2026 com as mesmas frases:

| | Tempo | Exemplo |
|---|---|---|
| Groq (whisper-large-v3-turbo) | 0,3–0,9 s | "Abre o projeto DangerMap", "tempo em Içara" (com o vocabulário) |
| Whisper do PC (small) | 1,6–1,8 s | "Abre o projeto **de Anger Map**", "boleto da **Celeste**" |

- Se o Groq falhar (sem internet, limite, chave inválida), o Whisper do PC assume sozinho e o
  Groq descansa um minuto. Medido: a 1ª frase sem o Groq levou 3,3 s (carrega o Whisper do PC),
  as seguintes 1,4 s.
- Com o Groq funcionando, o Whisper do PC nem fica na memória (~330 MB a menos).
- `stt.vocabulario` no config.yaml: palavras que você fala muito (nomes de projetos, cidades).
  Elas viram dica para o Whisper; sem "Içara" na lista, o Groq escrevia "Isara".
- Para nenhum áudio sair do PC: `stt.motor: local`.

### Interromper falando por cima (barge-in) e o eco

Com alto-falantes, o microfone também capta a voz do próprio Jarvis, e o detector de voz não
sabe diferenciar a voz dele da sua. Para ele não se interromper sozinho, existe um "portão de
eco": no começo da sessão ele aprende quanto do próprio som volta pelo microfone, e depois só
aceita interrupção quando há voz bem acima desse eco (`barge_in.margem_db`). Com fone de ouvido
o eco é praticamente zero, e qualquer fala sua interrompe.

Se mesmo assim ele se interromper sozinho (caixas muito altas, microfone colado nelas),
desligue `barge_in.vad` e use a wake word ou o atalho para interromper.

Tempos medidos nesta máquina (i5-12400, sem GPU NVIDIA):

| Etapa | Tempo |
|---|---|
| Reconhecimento (Whisper `small`, CPU) | ~1,4 s para 3–4 s de fala |
| Texto → primeiro som (Groq + edge-tts) | ~1,9 s em respostas curtas, ~2–3 s em longas |
| Fim da sua fala → primeiro som | ~3,5–4,5 s (inclui 0,8 s de silêncio para saber que você terminou) |

### A voz

A voz padrão é a **Santa** do [Kokoro](https://github.com/thewh1teagle/kokoro-onnx), um modelo de
voz neural que roda **no seu PC**: grátis, sem internet e sem limite de uso. Nesta máquina o
primeiro som sai em ~0,4–0,7 s (o edge-tts levava ~1,2–1,8 s). Se o Kokoro falhar, a voz
`pt-BR-AntonioNeural` (edge-tts, online) assume como reserva.

Para trocar, em `tts` no `config.yaml`:

- `voz_kokoro`: `pm_santa` ou `pm_alex` (as masculinas brasileiras), ou uma mistura, como
  `pm_alex*0.55+bm_george*0.45` (português com timbre britânico). Há amostras de várias vozes em
  `data/amostras_voz/`.
- `velocidade_kokoro`: 1.0 é o normal; 1.1 fica mais animado.
- `motor: edge` volta para as vozes da Microsoft (com o Piper de reserva sem internet).
- `efeito.ativo: true` religa o efeito de "IA" (chorus e reverb), que vem desligado.

O projeto não usa nem imita vozes de pessoas reais, personagens ou assistentes de outras
empresas.

### Opções de linha de comando

| Opção | O que faz |
|---|---|
| `--app` | bandeja + HUD, sem terminal (uso do dia a dia) |
| `--iniciar-com-windows` / `--nao-iniciar-com-windows` | cria ou remove o atalho de inicialização |
| `--voz` | conversa por voz (wake word e push-to-talk) |
| `--testar-wake-word` | mostra ao vivo a nota do "Hey Jarvis", para calibrar |
| `--jogar-dino` | o agente joga o Dino do Chrome (F12 para) |
| `--debug-agente` | com `--jogar-dino`: mostra a visão do agente |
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
4. se todos falharem, o Jarvis pede desculpas em vez de travar;
5. o provedor que esgotou as tentativas **descansa** e vai para o fim da fila: 2 minutos se caiu
   ou deu timeout, o tempo que o provedor pediu se foi limite por minuto, 30 minutos se a chave
   ou o modelo são inválidos. Medido: com um provedor fora do ar na frente, a 1ª pergunta levou
   7,7 s e as seguintes 0,4 s (antes, todas levavam os 7,7 s).

A ordem padrão é `groq` (gpt-oss-120b), `groq_qwen` (Qwen 3.8, mesma chave mas cota por minuto
separada, chama ferramentas em ~0,6 s), `gemini` e `ollama`. Um bloco comentado no config.yaml
mostra como acrescentar o OpenRouter (modelos `:free`, ~50 pedidos por dia sem comprar
créditos, verificado em nov/2026). O Cerebras não entrou: hoje ele só tem crédito de teste com
cartão, não um plano grátis.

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
- Programação: só programas da lista fechada do config, sem shell, com argumentos validados
  (nada de `& | ; % ^`). O Jarvis não roda o código que escreve, não faz push e não lê nem
  commita arquivos de segredo. Pull, commit e tarefas arriscadas pedem confirmação.

## Privacidade: o que sai do seu PC

| Dado | Para onde vai |
|---|---|
| O texto que você digita/fala e as respostas | o provedor de LLM em uso (Groq ou Google). Com o Ollama, fica tudo local. |
| O texto das respostas faladas | **fica no PC** com a voz Kokoro. Só se ela falhar, a reserva edge-tts manda o texto para a Microsoft. |
| Uma imagem da sua tela | o provedor de visão (Gemini), **só** quando você pede "o que tem na minha tela?" e confirma. Prints comuns ficam só no PC. |
| Nome da cidade do clima | o Open-Meteo. |
| Código e saídas de programação | o provedor de LLM, **só** o que você pede: o arquivo que ele lê, o diff para o commit, o resumo da saída de um teste, o texto copiado (com confirmação). Arquivos de segredo nunca. |
| Fatos lembrados e lembretes | ficam no PC (`data/jarvis.db`); os fatos vão junto com cada pergunta para o LLM. |
| O áudio do microfone | A wake word e a escuta contínua **ficam no PC**, e nada é gravado em disco. Com `stt.motor: groq` (o padrão agora), o áudio **só da frase que você fala depois do "Hey Jarvis" ou do atalho** vai para o Groq ser transcrito (Whisper large-v3-turbo). Descansando, nada é enviado. Com `stt.motor: local`, o reconhecimento também roda no PC e nenhum áudio sai do computador. |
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
| Não vejo o ícone na bandeja | clique na setinha "^" perto do relógio; dá para arrastar o ícone para fora dela |
| Abri pelo atalho e nada aconteceu | veja `logs/jarvis.log`; sem microfone o HUD mostra o erro em vermelho |
| O HUD sumiu | `Ctrl+Alt+H`, ou clique no ícone da bandeja |
| O atalho não faz nada | veja no log se apareceu "Não consegui registrar": outro programa já usa a combinação; troque em `atalhos`. Se a janela em foco roda como administrador, o Windows não repassa o atalho |
| "Hey Jarvis" não ativa | rode `--testar-wake-word` e ajuste `wake_word.limiar` |
| Ele se interrompe sozinho enquanto fala | aumente `barge_in.margem_db` (ex.: 10) ou desligue `barge_in.vad` |
| Não consigo interromper falando por cima | diminua `barge_in.margem_db` (ex.: 3) ou fale mais perto do microfone |
| Ele não me ouve / ouve o microfone errado | rode `--listar-dispositivos` e coloque parte do nome certo em `audio.microfone`. Confira também Configurações → Privacidade → Microfone → "Permitir que aplicativos da área de trabalho acessem o microfone" |
| Ele corta minha frase no meio | aumente `vad.silencio_fim_ms` (ex.: 1000) |
| Demora para perceber que parei de falar | diminua `vad.silencio_fim_ms` (ex.: 600) |
| Entende errado | troque `stt.modelo` para `medium` (mais preciso, ~2–3× mais lento) |
| "Não encontrei nenhum aplicativo chamado X" | apague `data/apps_cache.json` (a lista do Menu Iniciar é refeita) ou adicione o app em `apps.atalhos` |
| "X não parece estar aberto" ao fechar | adicione o nome do processo em `apps.processos` (veja no Gerenciador de Tarefas → Detalhes) |
| O ditado não digita | clique na janela onde quer escrever; janelas rodando como administrador não aceitam teclas de outros programas |
| O agente do Dino não acha o jogo | deixe a janela do Chrome com o Dino visível e sem nada por cima; não mude o zoom da página |
| O agente pula na hora errada | ajuste `DECOLAGEM_A`/`DECOLAGEM_B` em `agentes/dino.py` (maior = pula mais cedo) |
| Muitos "RateLimitError (HTTP 429)" no log | é o limite gratuito do Groq (8 mil tokens/min); espere um minuto ou diminua `memoria.max_trocas` |
| Primeira resposta do Ollama demora ~40 s | é o modelo (~5 GB) sendo carregado na VRAM. Sem chaves no `.env`, o Jarvis já começa a carregar ao abrir; depois disso as respostas saem em menos de 2 s |
| Acentos estranhos no terminal | use o Windows Terminal; o Jarvis já força UTF-8 na saída |
