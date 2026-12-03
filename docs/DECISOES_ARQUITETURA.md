# Decisões de arquitetura do Brakion.AI

Cada decisão tem o porquê e o que foi descartado. Atualizar quando uma decisão mudar.

## D1 — Desktop: Electron (não Tauri)

- **Tauri 2** gera apps menores, mas exige Rust + Build Tools do Visual Studio (vários GB),
  que não existem na máquina, e o ganho de tamanho some quando o backend Python + modelos
  (~1 GB) vão junto de qualquer jeito.
- **PySide6 + QtWebEngine** evitaria o Node, mas exige o pacote completo do PySide6 (bem
  maior que o `pyside6-essentials` atual) e a experiência com React/Monaco/xterm é pior.
- **Electron**: o Node 24 já está instalado, Monaco e xterm.js são de primeira classe, o
  `electron-builder` gera instalador NSIS. Escolhido.

## D2 — O cérebro continua em Python, atrás de um servidor local

- Novo pacote `src/jarvis/api/` com **FastAPI + uvicorn** (HTTP + WebSocket), iniciado por
  `python -m jarvis --servidor`. Ele cria o mesmo `Assistente` que o terminal e a voz usam.
- O Electron inicia esse processo, lê a porta e o token numa linha JSON da saída, espera o
  `/api/saude` responder e só então libera a interface. Ao fechar, encerra o processo.
- **Nada do cérebro é reescrito.** Os pontos de encaixe já existem: `Assistente.responder`
  (gerador de streaming), `confirmar` (função injetável), `registro` (injetável, para
  publicar eventos de ferramenta), `Barramento` de eventos da voz.

## D3 — Um cérebro só

Hoje a voz roda no processo da bandeja. Na fase de voz do Brakion.AI, a `SessaoVoz` passa a
rodar dentro do servidor (como o `ExecutorVoz` faz hoje na bandeja), e o app vira a
interface. Até lá o `--app` da bandeja continua funcionando como sempre.

## D4 — Dados

- Conversas, mensagens (e depois projetos/artefatos) em **`data/spike.db`**, um banco novo.
  O `data/jarvis.db` (fatos e lembretes) **não muda de esquema**: o servidor só lê e usa as
  funções que já existem (`Banco`).
- Cada conversa tem sua memória curta reconstruída do banco ao ser reaberta, então fechar o
  app não perde o contexto.

## D5 — Front-end

React 19 + TypeScript + Vite. CSS próprio com **design tokens** em variáveis CSS (as cores
oficiais do Brakion.AI), um arquivo por componente; sem Tailwind (menos dependências e os
tokens ficam explícitos). Ícones **Lucide**. Fonte **Inter** empacotada localmente
(`@fontsource-variable/inter`, nada de CDN). Markdown com `react-markdown` + `remark-gfm` +
`rehype-highlight`. Nas fases do Brakion CODE: Monaco (editor e diff) e xterm.js.

## D6 — Segurança da comunicação

- O servidor escuta **só em 127.0.0.1**, numa porta livre escolhida na hora.
- **Token aleatório por execução**, exigido em todo pedido HTTP (cabeçalho) e no WebSocket;
  sem token, 401. Outros programas da máquina não conseguem falar com o cérebro só por achar
  a porta.
- Electron com `contextIsolation`, `sandbox`, sem `nodeIntegration`; o preload expõe só a
  porta, o token e os controles da janela. CSP restringe a página ao próprio app e ao
  servidor local.
- As ações sensíveis continuam passando pela confirmação do registro de skills; no app ela
  vira um diálogo, e só um clique em "Confirmar" vale (fechar o diálogo ou o tempo acabar
  cancela).

## D7 — Nome

App: **Brakion.AI**. O assistente passa a se apresentar como **Brakion** (`assistente.nome`),
com "Jarvis" como apelido aceito. A frase de ativação continua **"Hey Jarvis"** até existir
um modelo de wake word "Hey Brakion" (exige treino próprio; ver auditoria).

## D8 — Empacotamento (fase 10)

Electron via `electron-builder` (NSIS). O backend vai como o próprio projeto com o `.venv`
recriado pelo `uv` no primeiro uso, ou congelado com PyInstaller; decidir na fase 10 medindo
tamanho e tempo de abertura. Credenciais nunca entram no instalador.
