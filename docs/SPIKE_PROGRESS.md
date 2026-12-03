# Progresso do Brakion.AI

Atualizado a cada etapa realmente concluída (testada), não quando o código é escrito.
Última atualização: 02/12/2026.

| Fase | Status | Observação |
|---|---|---|
| 1. Auditoria | Concluída | `AUDITORIA_SPIKE.md`, `INVENTARIO_FUNCIONALIDADES.md` |
| 2. Arquitetura | Concluída | `DECISOES_ARQUITETURA.md`, `MAPA_ARQUITETURA.md`, `API_CONTRACTS.md` |
| 3. Fundação do app | Concluída | Electron + React; design system; sidebar; home; barra de título própria |
| 4. Integração (chat, memória, estado) | Concluída | chat com o cérebro real; ferramentas e confirmação na tela; memória real |
| 4b. Voz no app | Concluída | ligar, descansar, acordar e desligar testados ao vivo com o microfone real; nasce desligada. Falta o usuário falar com ela pelo app |
| 5. Brakion CODE | Concluída | explorador, Monaco, terminal, procurar no projeto, git (diff e commit), prévia de sites locais; agente de tarefas longas com plano, rascunho do projeto inteiro, aceite em lote e desfazer |
| 6. Projetos, artefatos, configurações, paleta | Parcial | projetos, configurações e paleta prontos; artefatos pendentes |
| 7. Inicialização e encerramento | Concluída | porta fixa 47615, religa o cérebro sozinho sem recarregar a tela (até 2 vezes por minuto; religar testado ao vivo, com edição aberta ainda não) |
| 8. Refinamento | Pendente | |
| 9. Testes completos | Parcial | 709 testes Python + 11 do front; teste ao vivo de projetos, configurações, paleta, edição não salva e reinício do cérebro |
| 10. Build / instalador | Pendente | hoje abre pelos atalhos da Área de Trabalho e do Menu Iniciar (Electron da pasta do projeto) |

## Critérios de aceitação

| ID | Requisito | Estado | Evidência |
|---|---|---|---|
| A01 | Aplicativo desktop | CONCLUÍDO | janela própria sem moldura; atalhos com ícone próprio na Área de Trabalho e no Menu Iniciar |
| A02 | Identidade visual | CONCLUÍDO | tokens oficiais em `desktop/src/styles/tokens.css` |
| A03 | Sidebar | CONCLUÍDO | recolhível, redimensionável, estado persistente, recentes com menu |
| A04 | Conversas | CONCLUÍDO | `data/spike.db`; memória curta reconstruída ao reabrir (teste) |
| A05 | Chat | CONCLUÍDO | cérebro real, testado ao vivo (Groq) |
| A06 | Streaming | PARCIAL | o cérebro entrega a resposta inteira por rodada (ver API_CONTRACTS) |
| A07 | Voz | CONCLUÍDO | controles testados ao vivo; só diz "desligada" quando a sessão terminou mesmo |
| A08 | Memória | CONCLUÍDO | fatos reais do `jarvis.db`: ver, acrescentar, esquecer |
| A09 | Projetos | CONCLUÍDO | criar, editar, notas, conversas do projeto, abrir no CODE/pasta, arquivar, excluir (criar e excluir testados ao vivo) |
| A10 | Brakion CODE | CONCLUÍDO | testado no app com um projeto de demonstração |
| A11 | Editor | CONCLUÍDO | Monaco local (sem CDN), abas, Ctrl+S, "não salvo", conflito com o disco |
| A12 | Arquivos | CONCLUÍDO | criar, renomear, excluir (Lixeira), confinados ao projeto |
| A13 | Diff | CONCLUÍDO | proposta real do programador → diff → Aceitar gravou com backup (testado) |
| A14 | Terminal | CONCLUÍDO | PowerShell/CMD reais via pywinpty; comando digitado no app executou |
| A15 | Artefatos | PENDENTE | |
| A16 | Configurações | CONCLUÍDO | Aparência, Assistente, Voz, CODE, Sistema, Arquivadas |
| A17 | Inicialização | CONCLUÍDO | sobe/encerra/religa o cérebro; erro com "Tentar de novo" |
| A18 | Segurança | CONCLUÍDO (chat e CODE) | token, Host, sandbox, CSP, confirmação na tela, workspace confinado, propostas com backup (`SEGURANCA.md`) |
| A19 | Testes | PARCIAL | `uv run pytest` (709), `npm test` em desktop (11), autoteste visual do Electron |
| A20 | Instalação | PENDENTE | |

## Como continuar

1. Abrir: Menu Iniciar → **Brakion.AI** (ou `npx electron .` em `desktop/`). Para recriar o atalho:
   `uv run python -m jarvis --atalho-brakion`.
2. Desenvolver a interface: `uv run python -m jarvis --servidor --porta 8765`, depois em `desktop/`
   `SPIKE_PORTA=8765 SPIKE_TOKEN=<token da linha do servidor> npm run dev` → `http://127.0.0.1:5173`.
3. Depois de mudar a interface: `npm run build` em `desktop/` (o app usa `desktop/dist`).
4. Próximas fases: **artefatos**, **instalador** e streaming. Autoteste visual do app: `SPIKE_AUTOTESTE=roteiro.json npx electron .`
   em `desktop/` (cada passo: `js`, `espera`, `captura`).

## Problemas identificados e corrigidos nesta etapa

- A limpeza de texto da voz juntava tudo numa linha e quebrava o markdown no chat → limpeza por canal.
- Teste do WebSocket abria duas conexões (erro do teste, não do servidor) → corrigido.

- "Último projeto" e tamanhos dos painéis não eram lembrados entre aberturas, porque a porta mudava a cada
  vez (o localStorage é por endereço) → porta fixa 47615, com alternativa livre se estiver ocupada.
- Fechar aba/projeto/app descartava edições sem avisar; aceitar proposta passava por cima delas → confirma ou bloqueia.

## Pendências conhecidas

- Brakion CODE: modo "Autorizado" (aplicar sem revisão) não existe, de propósito; IntelliSense só
  para JS/TS/JSON/CSS/HTML (o que o Monaco traz embutido).

- "Spike" continua em nomes internos (`spike.db`, `window.spike`, `%APPDATA%\Spike.AI`) para não perder dados na troca de nome.
- O ícone sai de `electron/logo.svg` por `electron/gerar_icone.py`.
- Com o app fechado e a bandeja desligada, lembretes só avisam quando um dos dois abrir.

## Prova do agente do CODE (02/12/2026)

Pedido único: mapa colaborativo (Express + SQLite + JWT + React + Leaflet + painel admin + testes). O agente planejou 7
etapas e preparou 45 arquivos (4.374 linhas); backend sem erro de tipos e 12 testes passando de primeira. O build do
front falhou por 12 detalhes; com a saída do terminal no chat, o agente corrigiu e o build passou. Daí nasceu a
verificação automática do rascunho. Conferido rodando: cadastro, login, criar ocorrência, filtro por raio, admin
bloqueado (403) e a tela na prévia. Não conferido: painel admin com um administrador e cliques pela tela. Limite real:
os modelos grátis caem (503/429) com frequência; uma rodada leva de 10 a 100 s.
