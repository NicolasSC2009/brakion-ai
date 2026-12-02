# Segurança do Spike.AI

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
