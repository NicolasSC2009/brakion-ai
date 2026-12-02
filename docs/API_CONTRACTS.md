# Contratos da API local (Spike.AI ⇄ cérebro)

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
