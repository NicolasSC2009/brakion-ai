// Contratos com o servidor local (src/jarvis/api/servidor.py). Ver docs/API_CONTRACTS.md.

export interface Conversa {
  id: number;
  titulo: string;
  criada: number; // segundos (epoch)
  atualizada: number;
  fixada: boolean;
  arquivada: boolean;
}

export interface Mensagem {
  id: number;
  conversa_id: number;
  papel: "usuario" | "assistente";
  conteudo: string;
  criada: number;
  status: "ok" | "interrompida" | "erro";
}

export interface Fato {
  id: number;
  texto: string;
}

export interface Saude {
  versao: string;
  assistente: string;
  tratamento: string;
  cerebro: {
    pronto: boolean;
    ultimo: string | null;
    provedores: { nome: string; disponivel: boolean; descansando: boolean }[];
  };
  ferramentas: number;
  memoria: { disponivel: boolean; fatos: number | null };
  voz: { no_app: boolean; observacao: string };
}

export interface ResultadoBusca {
  conversas: Conversa[];
  memoria: Fato[];
}

/** Atividade de uma ferramenta durante a resposta (o computador agindo). */
export interface Ferramenta {
  id: number;
  nome: string;
  descricao?: string;
  estado: "inicio" | "fim";
  ok?: boolean;
  mensagem?: string;
}

export type EventoChat =
  | { tipo: "pronto" }
  | { tipo: "pong" }
  | { tipo: "conversa"; conversa: Conversa }
  | { tipo: "usuario"; mensagem: Mensagem }
  | { tipo: "pensando"; conversa_id: number }
  | ({ tipo: "ferramenta" } & Ferramenta)
  | { tipo: "confirmar"; id: number; pergunta: string }
  | { tipo: "confirmacao_expirou"; id: number }
  | { tipo: "resposta"; texto: string }
  | { tipo: "fim"; mensagem: Mensagem }
  | { tipo: "cancelado"; conversa_id: number }
  | { tipo: "erro"; detalhe: string; conversa_id?: number; mensagem?: Mensagem };

export type EstadoConexao = "conectando" | "conectado" | "reconectando" | "desconectado";
