// Contratos com o servidor local (src/jarvis/api/servidor.py). Ver docs/API_CONTRACTS.md.

export interface Conversa {
  id: number;
  titulo: string;
  criada: number; // segundos (epoch)
  atualizada: number;
  fixada: boolean;
  arquivada: boolean;
  tipo?: "chat" | "code";
  workspace?: string | null;
  projeto_id?: number | null;
}

export interface Mensagem {
  id: number;
  conversa_id: number;
  papel: "usuario" | "assistente";
  conteudo: string;
  criada: number;
  status: "ok" | "interrompida" | "erro";
  ferramentas?: Ferramenta[] | null;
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
  voz: Voz;
}

export interface Voz {
  situacao: "desligada" | "inicializando" | "ligada" | "desligando" | "erro";
  atividade: string;
  ativacao: string;
  voce: string;
  resposta: string;
  aviso: string;
  erro: string;
  frase: string;
}

export interface Projeto {
  id: number;
  nome: string;
  descricao: string;
  icone: string;
  cor: string;
  caminho: string | null;
  notas: string;
  criado: number;
  acessado: number;
  arquivado: boolean;
  conversas: number;
}

export interface ProjetoDetalhe extends Projeto {
  lista_conversas: Conversa[];
}

export interface Ajuste {
  id: string;
  grupo: "assistente" | "voz";
  rotulo: string;
  tipo: "texto" | "inteiro" | "decimal" | "booleano" | "opcao" | "dispositivo";
  aplica: "agora" | "conversas_novas" | "voz";
  minimo: number | null;
  maximo: number | null;
  opcoes: string[];
  ajuda: string;
  valor: string | number | boolean | null;
}

export interface Preferencias {
  tamanho_fonte: "pequena" | "normal" | "grande";
  animacoes: boolean;
  largura_chat: "normal" | "larga";
  editor_fonte: number;
  editor_tab: 2 | 4;
  editor_quebra_linha: boolean;
  editor_minimapa: boolean;
  code_modo_padrao: ModoCode;
  code_shell: "powershell" | "pwsh" | "cmd";
}

export interface Sistema {
  versao: string;
  python: string;
  windows: string;
  pastas: Record<"dados" | "logs" | "backups", string>;
  iniciar_com_windows: boolean;
  erros_recentes: { quando: string; nivel: string; origem: string; texto: string }[];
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
  | { tipo: "status"; texto: string }
  | ({ tipo: "ferramenta" } & Ferramenta)
  | { tipo: "confirmar"; id: number; pergunta: string }
  | { tipo: "confirmacao_expirou"; id: number }
  | { tipo: "resposta"; texto: string }
  | { tipo: "fim"; mensagem: Mensagem }
  | { tipo: "cancelado"; conversa_id: number }
  | { tipo: "erro"; detalhe: string; conversa_id?: number; mensagem?: Mensagem };

export type EstadoConexao = "conectando" | "conectado" | "reconectando" | "desconectado";

// ---------------------------------------------------------------- Brakion CODE

export interface Workspace {
  id: string;
  nome: string;
  raiz: string;
}

export interface ItemArvore {
  nome: string;
  caminho: string; // relativo, com "/"
  tipo: "pasta" | "arquivo";
  pesada: boolean;
}

export interface ArquivoLido {
  caminho: string;
  tamanho: number;
  linguagem: string;
  conteudo: string | null;
  versao: string | null;
  motivo?: string;
}

export interface Proposta {
  id: number;
  caminho: string;
  novo: string;
  original: string | null;
  resumo: string;
  versao_base: string | null;
  estado: "pendente" | "aceita" | "rejeitada" | "conflito";
  novo_arquivo: boolean;
  excluir: boolean;
  backup: string | null;
}

export interface Rascunho {
  plano: { texto: string; feita: boolean }[];
  comandos: { comando: string; motivo: string }[];
  pode_desfazer: number;
}

export interface Ocorrencia {
  caminho: string;
  linha: number;
  texto: string;
}

export type TipoMudanca = "modificado" | "novo" | "apagado" | "conflito";

export type EstadoGit =
  | { git: false }
  | { git: true; ramo: string; a_frente: number; arquivos: { caminho: string; tipo: TipoMudanca }[] };

export interface ProjetoConhecido {
  nome: string;
  caminho: string;
}

export interface Shell {
  id: string;
  nome: string;
}

export type ModoCode = "consulta" | "assistido";
