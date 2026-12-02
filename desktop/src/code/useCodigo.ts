// Estado do Zeus CODE: projeto aberto, árvore, abas, propostas e anexos do chat.
import { useCallback, useEffect, useState } from "react";
import { apiCode, ErroApi } from "../api/cliente";
import type { EstadoConexao, ItemArvore, ModoCode, Proposta, Workspace } from "../api/tipos";

export interface Aba {
  caminho: string;
  linguagem: string;
  conteudo: string; // o que está no editor
  salvo: string; // o que está no disco (para saber se mudou)
  versao: string | null;
  somenteLeitura?: string; // motivo (binário, grande demais...)
}

export interface ConflitoSalvar {
  caminho: string;
}

type Avisar = (tipo: "sucesso" | "info" | "aviso" | "erro", texto: string) => void;

export const CHAVE_ULTIMO = "spike.code.ultimo";

/** Arquivos com edições não salvas que uma ação está prestes a descartar. */
export interface PedidoDescarte {
  caminhos: string[];
  continuar: () => void;
}

export function useCodigo(avisar: Avisar, conexao: EstadoConexao, modoPadrao: ModoCode) {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [abrindo, setAbrindo] = useState(false);
  const [arvore, setArvore] = useState<Record<string, ItemArvore[]>>({});
  const [abertas, setAbertas] = useState<Set<string>>(new Set());
  const [abas, setAbas] = useState<Aba[]>([]);
  const [ativa, setAtiva] = useState<string | null>(null);
  const [propostas, setPropostas] = useState<Proposta[]>([]);
  const [anexos, setAnexos] = useState<string[]>([]);
  const [modo, setModo] = useState<ModoCode>(modoPadrao);
  const [conflito, setConflito] = useState<ConflitoSalvar | null>(null);

  useEffect(() => setModo(modoPadrao), [modoPadrao]);
  const [descarte, setDescarte] = useState<PedidoDescarte | null>(null);

  // Fechar o app com arquivo não salvo pergunta antes (o Electron mostra o diálogo).
  const temSuja = abas.some((a) => a.conteudo !== a.salvo);
  useEffect(() => {
    if (!temSuja) return;
    const segurar = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", segurar);
    return () => window.removeEventListener("beforeunload", segurar);
  }, [temSuja]);

  /** Roda `acao` na hora se nada se perde; senão pergunta antes. */
  const semPerder = useCallback((lista: Aba[], acao: () => void) => {
    const caminhos = lista.filter((a) => a.conteudo !== a.salvo).map((a) => a.caminho);
    if (caminhos.length === 0) acao();
    else setDescarte({ caminhos, continuar: acao });
  }, []);

  // O cérebro reiniciou sozinho: reabre a pasta no servidor sem mexer nas abas.
  const raiz = workspace?.raiz;
  useEffect(() => {
    if (conexao === "conectado" && raiz) apiCode.abrir(raiz).catch(() => undefined);
  }, [conexao, raiz]);

  const falhou = useCallback(
    (acao: string, erro: unknown) => avisar("erro", `${acao}: ${(erro as Error).message}`),
    [avisar],
  );

  const carregarPasta = useCallback(
    async (id: string, caminho: string) => {
      try {
        const itens = await apiCode.arvore(id, caminho);
        setArvore((a) => ({ ...a, [caminho]: itens }));
      } catch (erro) {
        falhou(`Não consegui listar ${caminho || "o projeto"}`, erro);
      }
    },
    [falhou],
  );

  const abrirProjeto = useCallback(
    async (caminho: string) => {
      setAbrindo(true);
      try {
        const ws = await apiCode.abrir(caminho);
        setWorkspace(ws);
        setArvore({});
        setAbertas(new Set());
        setAbas([]);
        setAtiva(null);
        setAnexos([]);
        localStorage.setItem(CHAVE_ULTIMO, ws.raiz);
        await carregarPasta(ws.id, "");
        setPropostas(await apiCode.propostas(ws.id));
      } catch (erro) {
        falhou("Não consegui abrir o projeto", erro);
      } finally {
        setAbrindo(false);
      }
    },
    [carregarPasta, falhou],
  );

  // Reabre o último projeto ao entrar no Zeus CODE.
  useEffect(() => {
    const ultimo = localStorage.getItem(CHAVE_ULTIMO);
    if (ultimo && !workspace) void abrirProjeto(ultimo);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const alternarPasta = useCallback(
    (caminho: string) => {
      if (!workspace) return;
      setAbertas((atual) => {
        const nova = new Set(atual);
        if (nova.has(caminho)) nova.delete(caminho);
        else {
          nova.add(caminho);
          void carregarPasta(workspace.id, caminho);
        }
        return nova;
      });
    },
    [workspace, carregarPasta],
  );

  const recarregarPai = useCallback(
    (caminho: string) => {
      if (!workspace) return;
      const pai = caminho.includes("/") ? caminho.slice(0, caminho.lastIndexOf("/")) : "";
      void carregarPasta(workspace.id, pai);
    },
    [workspace, carregarPasta],
  );

  const abrirArquivo = useCallback(
    async (caminho: string) => {
      if (!workspace) return;
      setAtiva(caminho);
      if (abas.some((a) => a.caminho === caminho)) return;
      try {
        const lido = await apiCode.ler(workspace.id, caminho);
        const aba: Aba = {
          caminho,
          linguagem: lido.linguagem,
          conteudo: lido.conteudo ?? "",
          salvo: lido.conteudo ?? "",
          versao: lido.versao,
          somenteLeitura: lido.conteudo === null ? lido.motivo : undefined,
        };
        setAbas((lista) => (lista.some((a) => a.caminho === caminho) ? lista : [...lista, aba]));
      } catch (erro) {
        falhou(`Não consegui abrir ${caminho}`, erro);
        setAtiva(null);
      }
    },
    [workspace, abas, falhou],
  );

  const editar = useCallback((caminho: string, conteudo: string) => {
    setAbas((lista) => lista.map((a) => (a.caminho === caminho ? { ...a, conteudo } : a)));
  }, []);

  const fecharAba = useCallback((caminho: string) => {
    setAbas((lista) => {
      const resto = lista.filter((a) => a.caminho !== caminho);
      setAtiva((atual) => (atual === caminho ? (resto.at(-1)?.caminho ?? null) : atual));
      return resto;
    });
  }, []);

  const salvar = useCallback(
    async (caminho: string, forcar = false) => {
      if (!workspace) return;
      const aba = abas.find((a) => a.caminho === caminho);
      if (!aba || aba.somenteLeitura) return;
      try {
        let versao = aba.versao;
        if (forcar) versao = (await apiCode.ler(workspace.id, caminho)).versao;
        const r = await apiCode.salvar(workspace.id, caminho, aba.conteudo, versao);
        setAbas((lista) =>
          lista.map((a) => (a.caminho === caminho ? { ...a, salvo: a.conteudo, versao: r.versao } : a)),
        );
        setConflito(null);
        avisar("sucesso", `${caminho.split("/").pop()} salvo.`);
      } catch (erro) {
        if (erro instanceof ErroApi && erro.status === 409) setConflito({ caminho });
        else falhou(`Não consegui salvar ${caminho}`, erro);
      }
    },
    [workspace, abas, avisar, falhou],
  );

  /** Descarta o que está no editor e recarrega do disco. */
  const recarregarDoDisco = useCallback(
    async (caminho: string) => {
      if (!workspace) return;
      try {
        const lido = await apiCode.ler(workspace.id, caminho);
        setAbas((lista) =>
          lista.map((a) =>
            a.caminho === caminho
              ? { ...a, conteudo: lido.conteudo ?? "", salvo: lido.conteudo ?? "", versao: lido.versao }
              : a,
          ),
        );
        setConflito(null);
      } catch (erro) {
        falhou(`Não consegui recarregar ${caminho}`, erro);
      }
    },
    [workspace, falhou],
  );

  const atualizarPropostas = useCallback(async () => {
    if (!workspace) return;
    try {
      setPropostas(await apiCode.propostas(workspace.id));
    } catch (erro) {
      falhou("Não consegui ler as propostas", erro);
    }
  }, [workspace, falhou]);

  const decidirProposta = useCallback(
    async (id: number, acao: "aceitar" | "rejeitar") => {
      if (!workspace) return;
      const alvo = propostas.find((p) => p.id === id);
      const aba = abas.find((a) => a.caminho === alvo?.caminho);
      if (acao === "aceitar" && aba && aba.conteudo !== aba.salvo) {
        avisar("aviso", `${aba.caminho} tem edições suas não salvas. Salve ou descarte antes de aceitar.`);
        return;
      }
      try {
        const p = await apiCode.decidir(workspace.id, id, acao);
        await atualizarPropostas();
        if (p.estado === "aceita") {
          avisar("sucesso", `Alteração aplicada em ${p.caminho}. O arquivo anterior foi guardado.`);
          recarregarPai(p.caminho);
          if (abas.some((a) => a.caminho === p.caminho)) await recarregarDoDisco(p.caminho);
        } else if (p.estado === "conflito") {
          avisar("aviso", `${p.caminho} mudou depois da proposta. Nada foi aplicado; peça de novo.`);
        } else if (p.estado === "rejeitada") {
          avisar("info", "Proposta rejeitada. Nada foi alterado.");
        }
      } catch (erro) {
        falhou("Não consegui decidir a proposta", erro);
      }
    },
    [workspace, abas, propostas, atualizarPropostas, recarregarDoDisco, recarregarPai, avisar, falhou],
  );

  const alternarAnexo = useCallback((caminho: string) => {
    setAnexos((lista) => (lista.includes(caminho) ? lista.filter((c) => c !== caminho) : [...lista, caminho].slice(-10)));
  }, []);

  return {
    workspace,
    abrindo,
    arvore,
    abertas,
    abas,
    ativa,
    abaAtiva: abas.find((a) => a.caminho === ativa) ?? null,
    propostas,
    pendentes: propostas.filter((p) => p.estado === "pendente"),
    anexos,
    modo,
    conflito,
    setModo,
    setAtiva,
    descarte,
    fecharDescarte: () => setDescarte(null),
    abrirProjeto: (caminho: string) => semPerder(abas, () => void abrirProjeto(caminho)),
    fecharProjeto: () =>
      semPerder(abas, () => {
        localStorage.removeItem(CHAVE_ULTIMO);
        setAbas([]);
        setWorkspace(null);
      }),
    alternarPasta,
    carregarPasta,
    recarregarPai,
    abrirArquivo,
    editar,
    fecharAba,
    pedirFecharAba: (caminho: string) =>
      semPerder(
        abas.filter((a) => a.caminho === caminho),
        () => fecharAba(caminho),
      ),
    salvar,
    recarregarDoDisco,
    fecharConflito: () => setConflito(null),
    atualizarPropostas,
    decidirProposta,
    alternarAnexo,
  };
}

export type Codigo = ReturnType<typeof useCodigo>;
