"""Servidor local do Brakion.AI: expõe o cérebro existente para o app desktop.

Nada do cérebro é reescrito aqui. Este pacote é um adaptador: cria o mesmo
`Assistente` que o terminal e a voz usam e o oferece por HTTP + WebSocket em
127.0.0.1, protegido por um token gerado a cada execução.
"""
