"""Portão de eco para o barge-in (interromper o Jarvis falando por cima).

Problema: com alto-falantes, o microfone capta a própria voz do Jarvis, e o
VAD não sabe diferenciar a voz dele da sua. Um barge-in "puro" por VAD faria
o Jarvis se interromper sozinho.

Solução simples (sem cancelamento de eco de verdade): o Jarvis sabe a
energia do que está tocando. O portão aprende continuamente o GANHO do eco
(quanto do som tocado volta pelo microfone) e só aceita interrupção quando:

1. o VAD vê fala com confiança (`limiar_vad`);
2. a energia do microfone está `margem_db` acima do eco previsto
   (= ganho × maior energia tocada nos últimos ~300 ms, cobrindo a latência
   e a reverberação da sala);
3. isso dura pelo menos `fala_minima_ms`.

Com fone de ouvido o eco é ~zero, então a condição 2 vira só o `piso_rms`.
Limitação: se você falar mais baixo que o eco da caixa, ele não te ouve
por cima; aí valem a wake word e o atalho.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PortaoEco:
    margem_db: float = 6.0
    fala_minima_ms: float = 250.0
    limiar_vad: float = 0.7
    piso_rms: float = 0.003
    ms_por_bloco: float = 32.0
    # Abaixo disso o alto-falante é considerado "em silêncio" (não dá para aprender o ganho).
    ref_minima: float = 0.01
    # Áudio tocado necessário para aprender o eco antes de aceitar interrupções.
    # Só acontece uma vez por sessão (na saudação), porque o ganho é mantido.
    ms_aprendizado: float = 500.0

    ganho_eco: float = field(default=0.0, init=False)
    _ms_fala: float = field(default=0.0, init=False)
    _ms_aprendidos: float = field(default=0.0, init=False)

    @property
    def calibrado(self) -> bool:
        return self._ms_aprendidos >= self.ms_aprendizado

    def reiniciar(self) -> None:
        """Chamado a cada nova resposta; o ganho aprendido é mantido."""
        self._ms_fala = 0.0

    def processar(self, prob_vad: float, rms_mic: float, rms_tocado: float) -> bool:
        """Devolve True quando o usuário está claramente falando por cima."""
        tocando = rms_tocado > self.ref_minima
        if not self.calibrado:
            # Sem saber o eco ainda, qualquer "fala" pode ser a própria voz do
            # Jarvis: só aprende, nunca dispara.
            if tocando:
                self._ms_aprendidos += self.ms_por_bloco
                self._aprender(rms_mic / rms_tocado)
            return False

        fator = 10 ** (self.margem_db / 20)
        previsto = self.ganho_eco * rms_tocado
        acima_do_eco = rms_mic > fator * previsto + self.piso_rms
        if prob_vad >= self.limiar_vad and acima_do_eco:
            self._ms_fala += self.ms_por_bloco
            return self._ms_fala >= self.fala_minima_ms
        self._ms_fala = 0.0
        if tocando:
            self._aprender(rms_mic / rms_tocado)
        return False

    def _aprender(self, razao: float) -> None:
        # Sobe rápido (um pico de eco é informação importante) e desce devagar,
        # para o portão errar para o lado de NÃO se interromper sozinho.
        if razao > self.ganho_eco:
            self.ganho_eco = 0.7 * self.ganho_eco + 0.3 * razao
        else:
            self.ganho_eco = 0.995 * self.ganho_eco + 0.005 * razao
