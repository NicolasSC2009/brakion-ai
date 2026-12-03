# Segurança do Brakion.AI

## Comunicação app ⇄ cérebro

| Proteção | Como |
|---|---|
| Só a própria máquina | o servidor escuta em `127.0.0.1` (nunca na rede) |
| Outros programas não usam o cérebro | token aleatório de 256 bits por execução; comparação em tempo constante (`hmac.compare_digest`) |
| Sites não falam com o cérebro (DNS rebinding) | o `Host` precisa ser `127.0.0.1`/`localhost`, senão 403 |
| O token não vaza para páginas de fora | o Electron só entrega o token a páginas servidas pelo próprio servidor (`ipcMain` confere a origem); a janela não navega para outros endereços e não abre janelas novas |
| Página sem poder de sistema | Electron com `contextIsolation`, `sandbox`, sem `nodeIntegration`; o preload expõe só token, botões da janela e "abrir link no navegador" (só `http`/`https`) |
| Página sem código de fora | CSP: scripts e fontes só do próprio app; conexões só com o servidor local |
| Ferramentas de desenvolvedor | desligadas, a não ser com `SPIKE_DEV=1` |

## Ações no computador

- Tudo passa pelo **mesmo registro de skills** da voz: argumentos validados por schema, skills
  desconhecidas recusadas, erros viram frase.
- Ações sensíveis (fechar apps/janelas, apagar, desligar, commit, enviar a tela à API, ler a área de
  transferência...) pedem **confirmação na tela**. O botão em foco é "Cancelar"; Esc, clicar fora ou
  esperar 60 s cancelam. Só o valor booleano `true` confirma (testado: `"sim"` não confirma).
- Cada ferramenta aparece na conversa enquanto roda, com o resultado: nada acontece escondido.
- O texto que vem de páginas, arquivos ou mensagens é dado, nunca instrução: o cérebro só age por
  ferramentas registradas, e as regras de cada uma (lista fechada de programas, caminhos validados,
  executáveis nunca abertos, Lixeira em vez de apagar) continuam valendo.

## Dados

- Conversas em `data/spike.db` (local; fora do git). Excluir uma conversa apaga as mensagens dela;
  a memória de longo prazo (`data/jarvis.db`) só muda pela tela Memória, com confirmação para esquecer.
- Logs sem o texto das conversas e sem chaves. O token não vai para o log.
- Chaves continuam só no `.env`; nunca vão para o app nem para o instalador.

## O que vai para a nuvem

O mesmo de antes (README, seção Privacidade): o texto das conversas vai para o provedor de LLM em
uso (Groq/Gemini; com o Ollama, nada sai). O app não acrescenta nenhum serviço externo.

## Brakion CODE

| Proteção | Como |
|---|---|
| A IA não sai do projeto | todo caminho é relativo e confinado à pasta aberta; raiz de disco, Windows, Program Files e a pasta do usuário inteira não abrem como projeto |
| A IA não grava nada sozinha | `propor_alteracao` e `criar_arquivo` só criam **propostas**; o arquivo muda quando você clica em Aceitar no diff |
| Nada é perdido | antes de aplicar, o arquivo anterior vai para `data/backups/`; se ele mudou depois da proposta, ela vira "conflito" e não é aplicada |
| Salvar não atropela mudanças de fora | cada arquivo aberto tem uma versão (hash); salvar com versão velha dá 409 e o app pergunta (recarregar ou sobrescrever) |
| Excluir é reversível | vai para a Lixeira, com confirmação |
| Segredos fora da IA | `.env`, chaves e credenciais nunca são lidos pelo agente, nem se você anexar |
| Modo Consulta | o agente só lê e responde; as ferramentas de proposta recusam |
| Comandos | o agente só roda as tarefas do projeto (lista fechada: testes, build, lint; arriscadas com confirmação) e o git das skills (sem push). Ele **não** digita no terminal |
| Terminal | é seu: um PowerShell/CMD real na pasta do projeto, aberto só pela interface (mesmo token); fechar o painel encerra o processo |

## Voz no app e token

- A voz nasce desligada e só abre o microfone quando o usuário liga; usa o mesmo mutex da bandeja (nunca dois ouvindo).
- O token é gerado pelo Electron a cada abertura e entregue por variável de ambiente, que o servidor apaga ao ler: o
  terminal do CODE e os programas abertos não a herdam.
- A porta é fixa (47615), só em 127.0.0.1; sem o token, nenhuma rota responde dados.

## Agente do Brakion CODE

- Só propõe: nada vai ao projeto sem "Aceitar". Cada aceite guarda backup e dá para desfazer.
- Recusa arquivos de segredo, `.git`, `node_modules`, caminhos fora do projeto e scripts que o Windows executa
  (.bat, .ps1, .exe...).
- A checagem de sintaxe só analisa o texto; nada é executado.
- Comandos sugeridos: o botão **cola** no terminal uma linha sem caracteres de controle. Quem aperta Enter é você.
- `rodar_tarefa` executa código do projeto, então no CODE pede confirmação sempre.
- `versao_pacote` consulta só registry.npmjs.org e pypi.org, mandando apenas o nome do pacote.
- O código do projeto aberto vai para os provedores de `programacao.agente` (hoje Gemini, depois Groq). Planos grátis
  podem usar o conteúdo para melhorar os modelos: não abra código confidencial no CODE com eles.
- A prévia só abre localhost, isolada e sem permissões (câmera, localização).
- `verificar_rascunho` confere tipos, imports e dependências do rascunho com o TypeScript do app, só analisando o texto.
