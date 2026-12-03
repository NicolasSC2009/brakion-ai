# Mapa da arquitetura

```
┌──────────────────────── Brakion.AI (Electron) ────────────────────────┐
│  main (Node)                         renderer (React, sem Node)       │
│  - inicia o backend Python           - Sidebar, Home, Chat, Memória   │
│  - lê porta + token                  - fala SÓ com o servidor local   │
│  - janela sem moldura, preload       - via HTTP + WebSocket + token   │
└───────────────┬──────────────────────────────────┬──────────────────┘
                │ processo filho                    │ 127.0.0.1:<porta>
                ▼                                   ▼
┌────────────────── python -m jarvis --servidor (jarvis.api) ──────────┐
│  FastAPI                                                              │
│  /api/saude  /api/conversas  /api/memoria   /ws/chat                  │
│        │             │              │            │                    │
│        │      data/spike.db         │     SessaoChat (por conversa)   │
│        │   (conversas, mensagens)   │       └─ Assistente  ◄── cérebro│
│        ▼                            ▼            │   existente, sem   │
│   LLMComFallback  ◄─────────────  Banco (data/jarvis.db: fatos)      │
│   (Groq → Qwen → Gemini → Ollama)   │            │                    │
│                                      └── RegistroComEventos ──► skills│
│                                          (publica ferramenta:início/  │
│                                           fim; confirmação vai para   │
│                                           a tela via WebSocket)       │
└───────────────────────────────────────────────────────────────────────┘

Inalterado e ainda disponível: python -m jarvis --app (bandeja + HUD + voz).
```

## Fluxo de uma mensagem no chat

1. O app manda `{"tipo":"enviar","conversa_id":..,"texto":..}` pelo WebSocket.
2. O servidor grava a mensagem do usuário em `spike.db` e chama `Assistente.responder`.
3. Cada pedaço de texto vira `{"tipo":"parcial"}`; cada ferramenta, `ferramenta` com estado.
4. Se uma ferramenta for sensível, o servidor manda `confirmar` e **espera** a resposta do
   clique (60 s; sem resposta = não).
5. No fim grava a resposta completa e manda `fim`. Erros viram `erro` com a explicação.
6. `{"tipo":"cancelar"}` interrompe a geração; o que já saiu fica salvo como interrompido.

Contratos completos em `API_CONTRACTS.md`.
