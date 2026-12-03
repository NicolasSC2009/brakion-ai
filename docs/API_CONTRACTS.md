# Contratos da API local (Brakion.AI ⇄ cérebro)

Servidor: `python -m jarvis --servidor [--porta N]`, só em `127.0.0.1`. Ao ficar pronto, imprime
**uma linha JSON** na saída padrão, que o Electron lê:

```json
{"spike": "pronto", "porta": 54321, "token": "<aleatório, 43 caracteres>"}
```

Toda rota HTTP exige `Authorization: Bearer <token>` (sem ele: 401). O cabeçalho `Host` precisa ser
`127.0.0.1` ou `localhost` (senão: 403). Tipos TypeScript em `desktop/src/api/tipos.ts`.

## HTTP

| Método e rota | Corpo | Resposta |
|---|---|---|
| `GET /api/saude` | | versão, nome do assistente, provedores do cérebro (disponível/descansando), nº de ferramentas, memória, situação da voz |
| `GET /api/conversas?arquivadas=false` | | `Conversa[]` (fixadas primeiro, depois a mais recente) |
| `POST /api/conversas` | `{titulo?}` | `Conversa` (201) |
| `PATCH /api/conversas/{id}` | `{titulo?, fixada?, arquivada?}` | `Conversa` / 404 |
| `DELETE /api/conversas/{id}` | | 204 / 404 (apaga as mensagens junto) |
| `GET /api/conversas/{id}/mensagens` | | `Mensagem[]` em ordem / 404 |
| `GET /api/busca?q=termo` | | `{conversas: Conversa[], memoria: Fato[]}` (título ou conteúdo; termo ≥ 2 letras) |
| `GET /api/memoria` | | `Fato[]` (os fatos reais do `data/jarvis.db`) |
| `POST /api/memoria` | `{texto}` (1–500) | `Fato` (201) |
| `DELETE /api/memoria/{id}` | | 204 / 404 |

`Conversa = {id, titulo, criada, atualizada, fixada, arquivada}` (tempos em segundos).
`Mensagem = {id, conversa_id, papel: "usuario"|"assistente", conteudo, criada, status: "ok"|"interrompida"|"erro"}`.

## WebSocket `/ws/chat`

Navegadores não mandam cabeçalho no WebSocket, então **a primeira mensagem é a autenticação**
(5 s para chegar; token errado fecha com código 4401):

```json
{"tipo": "autenticar", "token": "<token>"}   →   {"tipo": "pronto"}
```

App → servidor:

| Mensagem | Efeito |
|---|---|
| `{"tipo":"enviar","conversa_id":N\|null,"texto":"..."}` | `null` cria uma conversa (título = começo da 1ª mensagem). Uma resposta por vez. |
| `{"tipo":"cancelar"}` | interrompe a resposta em andamento |
| `{"tipo":"confirmacao","id":N,"resposta":true}` | responde um pedido de confirmação; **só `true` (booleano) confirma** |
| `{"tipo":"ping"}` | `{"tipo":"pong"}` |

Servidor → app, na ordem em que acontecem:

| Evento | Quando |
|---|---|
| `conversa` `{conversa}` | conversa criada ou título definido |
| `usuario` `{mensagem}` | a pergunta foi salva |
| `pensando` `{conversa_id}` | o cérebro começou |
| `ferramenta` `{id, nome, descricao, estado:"inicio"}` | uma skill começou a agir no computador |
| `ferramenta` `{id, nome, estado:"fim", ok, mensagem}` | terminou (com o resultado) |
| `confirmar` `{id, pergunta}` | ação sensível esperando o clique (60 s; sem resposta = não) |
| `confirmacao_expirou` `{id}` | o tempo acabou; nada foi feito |
| `resposta` `{texto}` | texto da resposta (hoje chega inteiro, ver abaixo) |
| `fim` `{mensagem}` | resposta salva |
| `cancelado` `{conversa_id}` | interrompida a pedido |
| `erro` `{detalhe, conversa_id?, mensagem?}` | falha, com o detalhe técnico (sem segredos) |

**Streaming:** o cérebro guarda o texto de cada rodada e entrega a resposta inteira (decisão da F4
para descartar rascunhos que o gpt-oss escreve antes de chamar ferramentas; custa 0,1–0,3 s no
Groq). O app mostra o estado real (pensando, ferramentas) e não simula digitação.

## Brakion CODE

Todas exigem o mesmo token. `{ws}` é o id curto do projeto aberto (devolvido ao abrir).
Caminhos são sempre **relativos ao projeto**; `..`, absolutos e links que saem da pasta dão 400.

| Método e rota | Corpo | Resposta |
|---|---|---|
| `GET /api/code/projetos` | | projetos achados no PC (`{nome, caminho}`) |
| `GET /api/code/shells` | | shells disponíveis (`powershell`, `pwsh`, `cmd`) |
| `POST /api/code/workspaces` | `{caminho}` absoluto | `{id, nome, raiz}`; recusa raiz de disco, pastas do sistema e a pasta do usuário inteira (400) |
| `GET /api/code/{ws}/arvore?caminho=` | | itens de UMA pasta (`{nome, caminho, tipo, pesada}`); `.git` escondida; `node_modules` etc. marcadas como pesadas |
| `GET /api/code/{ws}/arquivo?caminho=` | | `{caminho, conteudo, versao, linguagem, tamanho}`; `conteudo: null` + `motivo` para binário, não UTF-8 ou > 2 MB |
| `PUT /api/code/{ws}/arquivo` | `{caminho, conteudo, versao}` | `{versao}` nova; **409** se o arquivo mudou no disco desde a `versao` lida (nada é gravado) |
| `POST /api/code/{ws}/criar` | `{caminho, tipo: arquivo\|pasta}` | item (201) / 409 se existe |
| `POST /api/code/{ws}/renomear` | `{de, para}` | item / 409 se o destino existe |
| `DELETE /api/code/{ws}/arquivo?caminho=` | | 204; vai para a **Lixeira** |
| `GET /api/code/{ws}/buscar?q=&modo=nome\|texto` | | caminhos, ou `{caminho, linha, texto}` |
| `GET /api/code/{ws}/propostas` | | propostas da IA (`{id, caminho, original, novo, resumo, estado}`) |
| `POST /api/code/{ws}/propostas/{id}/aceitar` | | aplica com backup em `data/backups/`; estado `conflito` se o arquivo mudou depois da proposta |
| `POST /api/code/{ws}/propostas/{id}/rejeitar` | | descarta |
| `GET /api/code/{ws}/conversas` | | conversas do CODE deste projeto (não aparecem na sidebar do chat) |

**Chat do CODE:** o mesmo `/ws/chat`, com campos a mais no `enviar`:
`{"canal": "code", "workspace": "<ws>", "modo": "consulta"|"assistido", "contexto": ["arquivos anexados"], "arquivo_aberto": "src/x.py"}`.
Arquivos de segredo anexados são ignorados.

**Terminal `/ws/terminal`:** 1ª mensagem `{"tipo":"autenticar","token":..,"workspace":..,"shell":"powershell"|"pwsh"|"cmd","cols":..,"rows":..}`
→ `{"tipo":"pronto","shell","pasta"}`. Depois: app manda `{"tipo":"entrada","dados"}` e `{"tipo":"tamanho","cols","rows"}`;
o servidor manda `{"tipo":"saida","dados"}` e, ao fechar, `{"tipo":"saiu","codigo"}`.

## Voz (`/api/voz`)

| Rota | Corpo | Resposta |
|---|---|---|
| `GET /api/voz` | | `{situacao, atividade, ativacao, voce, resposta, aviso, erro, frase}`; situacao: desligada, inicializando, ligada, desligando, erro |
| `PUT /api/voz` | `{ligada}` | o mesmo estado; nasce sempre desligada |
| `POST /api/voz/comando` | `{comando: falar\|descansar\|interromper}` | o mesmo estado; 409 com a voz desligada |

`mensagem.ferramentas` (esquema v4) guarda as ferramentas usadas em cada resposta.

## Brakion CODE: rascunho, lote, git (dez/2026)

| Rota (`/api/code/...`) | O que faz |
|---|---|
| `POST /novo` `{pasta, nome}` | cria uma pasta vazia e abre |
| `GET /{ws}/rascunho` | `{plano:[{texto, feita}], comandos:[{comando, motivo}], pode_desfazer}` |
| `DELETE /{ws}/plano` | limpa plano e comandos |
| `POST /{ws}/propostas/aceitar-todas`, `/rejeitar-todas` | decide todas as pendentes (o aceite é um lote) |
| `POST /{ws}/desfazer` | volta o último lote: `{voltaram, mantidos}` |
| `GET /{ws}/git`, `GET /{ws}/git/original?caminho=` | estado e versão do último commit |
| `POST /{ws}/git/commit` `{mensagem}` | commit de tudo, menos arquivos com cara de segredo: `{fora}` |

Uma proposta por arquivo: edições seguidas juntam na pendente. `excluir: true` = exclusão (Lixeira).
O evento `{"tipo": "status", "texto"}` no chat avisa, por exemplo, espera por limite dos modelos.
Rascunho, plano e lotes ficam em `data/code/<id>.json`.
