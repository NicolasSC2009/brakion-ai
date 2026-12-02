// Preferências da interface (data/spike_prefs.json no servidor), aplicadas na hora.
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../api/cliente";
import type { EstadoConexao, Preferencias } from "../api/tipos";

export const PADRAO: Preferencias = {
  tamanho_fonte: "normal",
  animacoes: true,
  largura_chat: "normal",
  editor_fonte: 14,
  editor_tab: 4,
  editor_quebra_linha: false,
  editor_minimapa: false,
  code_modo_padrao: "assistido",
  code_shell: "powershell",
};

const Contexto = createContext<Preferencias>(PADRAO);
export const usePrefs = () => useContext(Contexto);

export function ProvedorPrefs({ valor, children }: { valor: Preferencias; children: ReactNode }) {
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}

/** Lê do servidor, aplica na página e grava cada mudança (desfaz se a gravação falhar). */
export function usePreferencias(conexao: EstadoConexao, aoFalhar: (texto: string) => void) {
  const [prefs, setPrefs] = useState<Preferencias>(PADRAO);

  useEffect(() => {
    if (conexao === "conectado") api.preferencias().then(setPrefs).catch(() => undefined);
  }, [conexao]);

  useEffect(() => {
    const raiz = document.documentElement.dataset;
    raiz.fonte = prefs.tamanho_fonte;
    raiz.animacoes = prefs.animacoes ? "sim" : "nao";
    raiz.largura = prefs.largura_chat;
  }, [prefs]);

  const mudar = useCallback(
    (mudanca: Partial<Preferencias>) => {
      const anterior = prefs;
      const nova = { ...prefs, ...mudanca };
      setPrefs(nova);
      api.gravarPreferencias(nova).catch((erro: Error) => {
        setPrefs(anterior);
        aoFalhar(`Não consegui gravar a preferência: ${erro.message}`);
      });
    },
    [prefs, aoFalhar],
  );

  return { prefs, mudar };
}
