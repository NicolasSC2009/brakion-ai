// HTTP com o servidor local. O token vem do Electron (preload); em desenvolvimento,
// o proxy do Vite já acrescenta o cabeçalho.
import type { Conversa, Fato, Mensagem, ResultadoBusca, Saude } from "./tipos";

declare const __SPIKE_TOKEN_DEV__: string;

interface PonteElectron {
  token: () => string;
  janela: { minimizar: () => void; maximizar: () => void; fechar: () => void };
  abrirLink: (url: string) => void;
}

declare global {
  interface Window {
    spike?: PonteElectron;
  }
}

export const noElectron = typeof window !== "undefined" && window.spike !== undefined;

export function token(): string {
  return window.spike?.token() ?? __SPIKE_TOKEN_DEV__;
}

export class ErroApi extends Error {
  constructor(
    public status: number,
    detalhe: string,
  ) {
    super(detalhe);
  }
}

async function pedir<T>(caminho: string, opcoes: RequestInit = {}): Promise<T> {
  const cabecalhos = new Headers(opcoes.headers);
  const t = token();
  if (t) cabecalhos.set("Authorization", `Bearer ${t}`);
  if (opcoes.body) cabecalhos.set("Content-Type", "application/json");
  const resposta = await fetch(caminho, { ...opcoes, headers: cabecalhos });
  if (!resposta.ok) {
    let detalhe = `${resposta.status} ${resposta.statusText}`;
    try {
      const corpo = await resposta.json();
      if (typeof corpo?.detail === "string") detalhe = corpo.detail;
    } catch {
      /* corpo sem JSON: fica o status */
    }
    throw new ErroApi(resposta.status, detalhe);
  }
  return (resposta.status === 204 ? undefined : await resposta.json()) as T;
}

export const api = {
  saude: () => pedir<Saude>("/api/saude"),
  conversas: (arquivadas = false) => pedir<Conversa[]>(`/api/conversas?arquivadas=${arquivadas}`),
  criarConversa: () => pedir<Conversa>("/api/conversas", { method: "POST", body: "{}" }),
  mudarConversa: (id: number, mudanca: Partial<Pick<Conversa, "titulo" | "fixada" | "arquivada">>) =>
    pedir<Conversa>(`/api/conversas/${id}`, { method: "PATCH", body: JSON.stringify(mudanca) }),
  excluirConversa: (id: number) => pedir<void>(`/api/conversas/${id}`, { method: "DELETE" }),
  mensagens: (id: number) => pedir<Mensagem[]>(`/api/conversas/${id}/mensagens`),
  buscar: (termo: string) => pedir<ResultadoBusca>(`/api/busca?q=${encodeURIComponent(termo)}`),
  memoria: () => pedir<Fato[]>("/api/memoria"),
  lembrar: (texto: string) =>
    pedir<Fato>("/api/memoria", { method: "POST", body: JSON.stringify({ texto }) }),
  esquecer: (id: number) => pedir<void>(`/api/memoria/${id}`, { method: "DELETE" }),
};
