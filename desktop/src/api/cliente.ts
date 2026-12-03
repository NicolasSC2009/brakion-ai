// HTTP com o servidor local. O token vem do Electron (preload); em desenvolvimento,
// o proxy do Vite já acrescenta o cabeçalho.
import type {
  Ajuste,
  ArquivoLido,
  Conversa,
  EstadoGit,
  Fato,
  ItemArvore,
  Mensagem,
  Ocorrencia,
  Preferencias,
  Projeto,
  ProjetoConhecido,
  ProjetoDetalhe,
  Proposta,
  Rascunho,
  ResultadoBusca,
  Saude,
  Shell,
  Sistema,
  Voz,
  Workspace,
} from "./tipos";

declare const __SPIKE_TOKEN_DEV__: string;

interface PonteElectron {
  token: () => string;
  escolherPasta: () => Promise<string | null>;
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

export type MudancaConversa = Partial<Pick<Conversa, "titulo" | "fixada" | "arquivada" | "projeto_id">>;

const corpo = (dados: object, method = "PUT"): RequestInit => ({ method, body: JSON.stringify(dados) });

export const api = {
  saude: () => pedir<Saude>("/api/saude"),
  conversas: (arquivadas = false) => pedir<Conversa[]>(`/api/conversas?arquivadas=${arquivadas}`),
  criarConversa: () => pedir<Conversa>("/api/conversas", { method: "POST", body: "{}" }),
  mudarConversa: (id: number, mudanca: MudancaConversa) =>
    pedir<Conversa>(`/api/conversas/${id}`, { method: "PATCH", body: JSON.stringify(mudanca) }),
  excluirConversa: (id: number) => pedir<void>(`/api/conversas/${id}`, { method: "DELETE" }),
  mensagens: (id: number) => pedir<Mensagem[]>(`/api/conversas/${id}/mensagens`),
  buscar: (termo: string) => pedir<ResultadoBusca>(`/api/busca?q=${encodeURIComponent(termo)}`),
  memoria: () => pedir<Fato[]>("/api/memoria"),
  lembrar: (texto: string) =>
    pedir<Fato>("/api/memoria", { method: "POST", body: JSON.stringify({ texto }) }),
  esquecer: (id: number) => pedir<void>(`/api/memoria/${id}`, { method: "DELETE" }),

  voz: () => pedir<Voz>("/api/voz"),
  ligarVoz: (ligada: boolean) => pedir<Voz>("/api/voz", corpo({ ligada })),
  comandoVoz: (comando: "falar" | "descansar" | "interromper") =>
    pedir<Voz>("/api/voz/comando", corpo({ comando }, "POST")),

  projetos: (arquivados = false) =>
    pedir<{ projetos: Projeto[]; icones: string[]; cores: string[] }>(`/api/projetos?arquivados=${arquivados}`),
  projeto: (id: number) => pedir<ProjetoDetalhe>(`/api/projetos/${id}`),
  criarProjeto: (dados: Partial<Projeto>) => pedir<Projeto>("/api/projetos", corpo(dados, "POST")),
  mudarProjeto: (id: number, dados: Partial<Projeto>) => pedir<Projeto>(`/api/projetos/${id}`, corpo(dados, "PATCH")),
  excluirProjeto: (id: number) => pedir<void>(`/api/projetos/${id}`, { method: "DELETE" }),
  abrirPastaProjeto: (id: number) => pedir<void>(`/api/projetos/${id}/abrir-pasta`, { method: "POST" }),

  ajustes: () =>
    pedir<{ ajustes: Ajuste[]; dispositivos: { microfones: string[]; alto_falantes: string[] } }>("/api/ajustes"),
  mudarAjuste: (id: string, valor: Ajuste["valor"]) =>
    pedir<{ id: string; valor: Ajuste["valor"] }>("/api/ajustes", corpo({ id, valor })),
  preferencias: () => pedir<Preferencias>("/api/preferencias"),
  gravarPreferencias: (prefs: Preferencias) => pedir<Preferencias>("/api/preferencias", corpo(prefs)),
  sistema: () => pedir<Sistema>("/api/sistema"),
  iniciarComWindows: (ativo: boolean) =>
    pedir<{ iniciar_com_windows: boolean }>("/api/sistema/iniciar-com-windows", corpo({ ativo })),
  abrirPasta: (alvo: "dados" | "logs" | "backups") => pedir<void>("/api/sistema/abrir", corpo({ alvo }, "POST")),
};

// ---------------------------------------------------------------- Brakion CODE


const ws = (id: string) => `/api/code/${encodeURIComponent(id)}`;
const q = (caminho: string) => `caminho=${encodeURIComponent(caminho)}`;

export const apiCode = {
  projetos: () => pedir<ProjetoConhecido[]>("/api/code/projetos"),
  shells: () => pedir<Shell[]>("/api/code/shells"),
  abrir: (caminho: string) =>
    pedir<Workspace>("/api/code/workspaces", { method: "POST", body: JSON.stringify({ caminho }) }),
  arvore: (id: string, caminho = "") => pedir<ItemArvore[]>(`${ws(id)}/arvore?${q(caminho)}`),
  ler: (id: string, caminho: string) => pedir<ArquivoLido>(`${ws(id)}/arquivo?${q(caminho)}`),
  salvar: (id: string, caminho: string, conteudo: string, versao: string | null) =>
    pedir<{ versao: string }>(`${ws(id)}/arquivo`, {
      method: "PUT",
      body: JSON.stringify({ caminho, conteudo, versao }),
    }),
  criar: (id: string, caminho: string, tipo: "arquivo" | "pasta") =>
    pedir<ItemArvore>(`${ws(id)}/criar`, { method: "POST", body: JSON.stringify({ caminho, tipo }) }),
  renomear: (id: string, de: string, para: string) =>
    pedir<ItemArvore>(`${ws(id)}/renomear`, { method: "POST", body: JSON.stringify({ de, para }) }),
  excluir: (id: string, caminho: string) => pedir<void>(`${ws(id)}/arquivo?${q(caminho)}`, { method: "DELETE" }),
  buscar: (id: string, termo: string) => pedir<string[]>(`${ws(id)}/buscar?q=${encodeURIComponent(termo)}`),
  buscarTexto: (id: string, termo: string) =>
    pedir<Ocorrencia[]>(`${ws(id)}/buscar?modo=texto&q=${encodeURIComponent(termo)}`),
  novo: (pasta: string, nome: string) => pedir<Workspace>("/api/code/novo", corpo({ pasta, nome }, "POST")),
  rascunho: (id: string) => pedir<Rascunho>(`${ws(id)}/rascunho`),
  limparPlano: (id: string) => pedir<void>(`${ws(id)}/plano`, { method: "DELETE" }),
  aceitarTodas: (id: string) => pedir<Proposta[]>(`${ws(id)}/propostas/aceitar-todas`, { method: "POST" }),
  rejeitarTodas: (id: string) => pedir<Proposta[]>(`${ws(id)}/propostas/rejeitar-todas`, { method: "POST" }),
  desfazer: (id: string) =>
    pedir<{ voltaram: string[]; mantidos: string[] }>(`${ws(id)}/desfazer`, { method: "POST" }),
  git: (id: string) => pedir<EstadoGit>(`${ws(id)}/git`),
  gitOriginal: (id: string, caminho: string) => pedir<{ conteudo: string }>(`${ws(id)}/git/original?${q(caminho)}`),
  commit: (id: string, mensagem: string) => pedir<{ fora: string[] }>(`${ws(id)}/git/commit`, corpo({ mensagem }, "POST")),
  propostas: (id: string) => pedir<Proposta[]>(`${ws(id)}/propostas`),
  conversaDoProjeto: (id: string) => pedir<Conversa[]>(`${ws(id)}/conversas`),
  decidir: (id: string, proposta: number, acao: "aceitar" | "rejeitar") =>
    pedir<Proposta>(`${ws(id)}/propostas/${proposta}/${acao}`, { method: "POST" }),
};
