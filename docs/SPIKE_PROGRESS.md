# Progresso do Spike.AI

Atualizado a cada etapa realmente concluída (testada), não quando o código é escrito.
Última atualização: 02/12/2026.

| Fase | Status | Observação |
|---|---|---|
| 1. Auditoria | Concluída | `AUDITORIA_SPIKE.md`, `INVENTARIO_FUNCIONALIDADES.md` |
| 2. Arquitetura | Concluída | `DECISOES_ARQUITETURA.md`, `MAPA_ARQUITETURA.md`, `API_CONTRACTS.md` |
| 3. Fundação do app | Concluída | Electron + React; design system; sidebar; home; barra de título própria |
| 4. Integração (chat, memória, estado) | Concluída | chat com o cérebro real; ferramentas e confirmação na tela; memória real |
| 4b. Voz no app | Pendente | a voz continua no Jarvis da bandeja (`--app`) |
| 5. Spike CODE | Concluída | explorador, Monaco com abas, chat com contexto, propostas com diff (aceitar/rejeitar, backup, conflito), terminal real, modos Consulta/Assistido |
| 6. Projetos, artefatos, configurações, paleta | Pendente | procura (Ctrl+K) já existe |
| 7. Inicialização e encerramento | Parcial | o app sobe e encerra o cérebro (sem órfãos); falta religar sozinho se cair |
| 8. Refinamento | Pendente | |
| 9. Testes completos | Parcial | 652 testes Python + 7 do front; teste ao vivo de chat, ferramentas, confirmação, memória e busca |
| 10. Build / instalador | Pendente | hoje abre pelo atalho do Menu Iniciar (Electron da pasta do projeto) |

## Critérios de aceitação

| ID | Requisito | Estado | Evidência |
|---|---|---|---|
| A01 | Aplicativo desktop | CONCLUÍDO | janela própria sem moldura; abre pelo Menu Iniciar (testado pelo `.lnk`) |
| A02 | Identidade visual | CONCLUÍDO | tokens oficiais em `desktop/src/styles/tokens.css` |
| A03 | Sidebar | CONCLUÍDO | recolhível, redimensionável, estado persistente, recentes com menu |
| A04 | Conversas | CONCLUÍDO | `data/spike.db`; memória curta reconstruída ao reabrir (teste) |
| A05 | Chat | CONCLUÍDO | cérebro real, testado ao vivo (Groq) |
| A06 | Streaming | PARCIAL | o cérebro entrega a resposta inteira por rodada (ver API_CONTRACTS) |
| A07 | Voz | PENDENTE | continua na bandeja |
| A08 | Memória | CONCLUÍDO | fatos reais do `jarvis.db`: ver, acrescentar, esquecer |
| A09 | Projetos | PENDENTE | |
| A10 | Spike CODE | CONCLUÍDO | testado no app com um projeto de demonstração |
| A11 | Editor | CONCLUÍDO | Monaco local (sem CDN), abas, Ctrl+S, "não salvo", conflito com o disco |
| A12 | Arquivos | CONCLUÍDO | criar, renomear, excluir (Lixeira), confinados ao projeto |
| A13 | Diff | CONCLUÍDO | proposta real do programador → diff → Aceitar gravou com backup (testado) |
| A14 | Terminal | CONCLUÍDO | PowerShell/CMD reais via pywinpty; comando digitado no app executou |
| A15 | Artefatos | PENDENTE | |
| A16 | Configurações | PARCIAL | sidebar e janela persistem; falta a tela de configurações |
| A17 | Inicialização | PARCIAL | sobe/encerra o cérebro; erro com "Tentar de novo"; falta religar sozinho |
| A18 | Segurança | CONCLUÍDO (chat e CODE) | token, Host, sandbox, CSP, confirmação na tela, workspace confinado, propostas com backup (`SEGURANCA.md`) |
| A19 | Testes | PARCIAL | `uv run pytest` (652), `npm test` em desktop (7), autoteste visual do Electron |
| A20 | Instalação | PENDENTE | |

## Como continuar

1. Abrir: Menu Iniciar → **Spike.AI** (ou `npx electron .` em `desktop/`). Para recriar o atalho:
   `uv run python -m jarvis --atalho-spike`.
2. Desenvolver a interface: `uv run python -m jarvis --servidor --porta 8765`, depois em `desktop/`
   `SPIKE_PORTA=8765 SPIKE_TOKEN=<token da linha do servidor> npm run dev` → `http://127.0.0.1:5173`.
3. Depois de mudar a interface: `npm run build` em `desktop/` (o app usa `desktop/dist`).
4. Próxima fase sugerida: **voz no app** (a SessaoVoz dentro do servidor, modo de voz na interface) e
   depois Projetos/Artefatos/Configurações. Autoteste visual do app: `SPIKE_AUTOTESTE=roteiro.json npx electron .`
   em `desktop/` (cada passo: `js`, `espera`, `captura`).

## Problemas identificados e corrigidos nesta etapa

- A limpeza de texto da voz juntava tudo numa linha e quebrava o markdown no chat → limpeza por canal.
- Teste do WebSocket abria duas conexões (erro do teste, não do servidor) → corrigido.

## Pendências conhecidas

- Spike CODE: modo "Autorizado" (aplicar sem revisão) ainda não existe, de propósito; pesquisa global
  dentro dos arquivos do projeto só pela ferramenta do agente (falta na interface); IntelliSense só
  para JS/TS/JSON/CSS/HTML (o que o Monaco traz embutido); arquivos modificados no git não são marcados
  na árvore.

- Atividade das ferramentas aparece durante a resposta, mas não fica salva no histórico.
- Ícone próprio do app (`electron/icone.ico`) ainda não existe; usa o do Electron.
- Se o cérebro cair com o app aberto, aparece a tela de erro com "Tentar de novo" (não religa sozinho).
