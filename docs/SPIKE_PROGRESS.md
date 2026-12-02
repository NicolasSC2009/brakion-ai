# Progresso do Zeus.AI

Atualizado a cada etapa realmente concluída (testada), não quando o código é escrito.
Última atualização: 02/12/2026.

| Fase | Status | Observação |
|---|---|---|
| 1. Auditoria | Concluída | `AUDITORIA_SPIKE.md`, `INVENTARIO_FUNCIONALIDADES.md` |
| 2. Arquitetura | Concluída | `DECISOES_ARQUITETURA.md`, `MAPA_ARQUITETURA.md`, `API_CONTRACTS.md` |
| 3. Fundação do app | Concluída | Electron + React; design system; sidebar; home; barra de título própria |
| 4. Integração (chat, memória, estado) | Concluída | chat com o cérebro real; ferramentas e confirmação na tela; memória real |
| 4b. Voz no app | Parcial | ligar/desligar, descansar, falar e interromper pelo app; nasce desligada. Testada com executor falso e o aviso "bandeja aberta" ao vivo; falta ligar o microfone de verdade pelo app |
| 5. Zeus CODE | Concluída | explorador, Monaco com abas, chat com contexto, propostas com diff (aceitar/rejeitar, backup, conflito), terminal real, modos Consulta/Assistido |
| 6. Projetos, artefatos, configurações, paleta | Parcial | projetos, configurações e paleta prontos; artefatos pendentes |
| 7. Inicialização e encerramento | Concluída | porta fixa 47615, religa o cérebro sozinho sem recarregar a tela (até 2 vezes por minuto; religar testado ao vivo, com edição aberta ainda não) |
| 8. Refinamento | Pendente | |
| 9. Testes completos | Parcial | 675 testes Python + 9 do front; teste ao vivo de projetos, configurações, paleta, edição não salva e reinício do cérebro |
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
| A07 | Voz | PARCIAL | código e testes prontos; falta o teste com o microfone real pelo app |
| A08 | Memória | CONCLUÍDO | fatos reais do `jarvis.db`: ver, acrescentar, esquecer |
| A09 | Projetos | CONCLUÍDO | criar, editar, notas, conversas do projeto, abrir no CODE/pasta, arquivar, excluir (criar e excluir testados ao vivo) |
| A10 | Zeus CODE | CONCLUÍDO | testado no app com um projeto de demonstração |
| A11 | Editor | CONCLUÍDO | Monaco local (sem CDN), abas, Ctrl+S, "não salvo", conflito com o disco |
| A12 | Arquivos | CONCLUÍDO | criar, renomear, excluir (Lixeira), confinados ao projeto |
| A13 | Diff | CONCLUÍDO | proposta real do programador → diff → Aceitar gravou com backup (testado) |
| A14 | Terminal | CONCLUÍDO | PowerShell/CMD reais via pywinpty; comando digitado no app executou |
| A15 | Artefatos | PENDENTE | |
| A16 | Configurações | CONCLUÍDO | Aparência, Assistente, Voz, CODE, Sistema, Arquivadas |
| A17 | Inicialização | CONCLUÍDO | sobe/encerra/religa o cérebro; erro com "Tentar de novo" |
| A18 | Segurança | CONCLUÍDO (chat e CODE) | token, Host, sandbox, CSP, confirmação na tela, workspace confinado, propostas com backup (`SEGURANCA.md`) |
| A19 | Testes | PARCIAL | `uv run pytest` (675), `npm test` em desktop (9), autoteste visual do Electron |
| A20 | Instalação | PENDENTE | |

## Como continuar

1. Abrir: Menu Iniciar → **Zeus.AI** (ou `npx electron .` em `desktop/`). Para recriar o atalho:
   `uv run python -m jarvis --atalho-zeus`.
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

- Zeus CODE: modo "Autorizado" (aplicar sem revisão) ainda não existe, de propósito; pesquisa global
  dentro dos arquivos do projeto só pela ferramenta do agente (falta na interface); IntelliSense só
  para JS/TS/JSON/CSS/HTML (o que o Monaco traz embutido); arquivos modificados no git não são marcados
  na árvore.

- "Spike" continua em nomes internos (`spike.db`, `window.spike`, `%APPDATA%\Spike.AI`) para não perder dados na troca de nome.
- O ícone sai de `electron/logo.svg` por `electron/gerar_icone.py`.
- Com o app fechado e a bandeja desligada, lembretes só avisam quando um dos dois abrir.
