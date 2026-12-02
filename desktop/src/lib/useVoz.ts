// Voz do app: o estado vem da sessão de voz real do servidor. Começa sempre desligada.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/cliente";
import type { EstadoConexao, Voz } from "../api/tipos";

export function rotuloDaVoz(voz: Voz | null): string {
  if (!voz || voz.situacao === "desligada") return "Voz desligada";
  if (voz.situacao === "inicializando") return "Ligando a voz…";
  if (voz.situacao === "desligando") return "Desligando a voz…";
  if (voz.situacao === "erro") return "A voz não ligou";
  if (voz.ativacao !== "ativo") return voz.ativacao === "dormindo" ? "Descansando" : "Microfone fechado";
  return (
    { ouvindo: "Ouvindo você…", pensando: "Pensando…", falando: "Falando…" }[voz.atividade] ??
    `Esperando "${voz.frase}"`
  );
}

export function useVoz(conexao: EstadoConexao, aoFalhar: (texto: string) => void) {
  const [voz, setVoz] = useState<Voz | null>(null);
  const ocupada = voz !== null && voz.situacao !== "desligada" && voz.situacao !== "erro";

  useEffect(() => {
    if (conexao !== "conectado") {
      setVoz(null);
      return;
    }
    let vivo = true;
    const ler = () =>
      api
        .voz()
        .then((v) => vivo && setVoz(v))
        .catch(() => undefined);
    void ler();
    const t = setInterval(ler, ocupada ? 400 : 5000);
    return () => {
      vivo = false;
      clearInterval(t);
    };
  }, [conexao, ocupada]);

  const ligar = useCallback(
    async (ligada: boolean) => {
      setVoz((v) => v && { ...v, situacao: ligada ? "inicializando" : "desligando" });
      try {
        setVoz(await api.ligarVoz(ligada));
      } catch (erro) {
        aoFalhar(`Não consegui ${ligada ? "ligar" : "desligar"} a voz: ${(erro as Error).message}`);
        api.voz().then(setVoz).catch(() => undefined);
      }
    },
    [aoFalhar],
  );

  const comando = useCallback(
    async (nome: "falar" | "descansar" | "interromper") => {
      try {
        setVoz(await api.comandoVoz(nome));
      } catch (erro) {
        aoFalhar((erro as Error).message);
      }
    },
    [aoFalhar],
  );

  return { voz, ocupada, ligar, comando };
}

export type ControleVoz = ReturnType<typeof useVoz>;
