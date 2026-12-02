// Estado do app: conversas, mensagens, resposta em andamento, confirmações e conexão.
// Tudo que aparece na tela vem de eventos reais do servidor; nada é simulado.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ConexaoChat } from "../api/chat";
import { api, ErroApi, type MudancaConversa } from "../api/cliente";
import type { Conversa, EstadoConexao, EventoChat, Ferramenta, Mensagem, Projeto, Saude } from "../api/tipos";

export interface Geracao {
  conversaId: number | null;
  ferramentas: Ferramenta[];
  inicio: number;
  status?: string; // ex.: esperando o limite dos modelos
}

export interface Aviso {
  id: number;
  tipo: "sucesso" | "info" | "aviso" | "erro";
  texto: string;
}

export interface PedidoConfirmacao {
  id: number;
  pergunta: string;
}

let proximoAviso = 1;

export function ordenarConversas(lista: Conversa[]): Conversa[] {
  return [...lista].sort(
    (a, b) => Number(b.fixada) - Number(a.fixada) || b.atualizada - a.atualizada,
  );
}

export function useSpike() {
  const conexao = useMemo(() => new ConexaoChat(), []);
  const [estadoConexao, setEstadoConexao] = useState<EstadoConexao>("conectando");
  const [saude, setSaude] = useState<Saude | null>(null);
  const [conversas, setConversas] = useState<Conversa[]>([]);
  const [ativa, setAtiva] = useState<number | null>(null);
  const [mensagens, setMensagens] = useState<Mensagem[]>([]);
  const [carregando, setCarregando] = useState(false);
  const [geracao, setGeracao] = useState<Geracao | null>(null);
  const [confirmacao, setConfirmacao] = useState<PedidoConfirmacao | null>(null);
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const ativaRef = useRef<number | null>(null);
  // Projeto em que a próxima conversa nova vai nascer (null = nenhum).
  const [projetoNovo, setProjetoNovo] = useState<Projeto | null>(null);
  const geracaoRef = useRef<Geracao | null>(null);
  ativaRef.current = ativa;
  geracaoRef.current = geracao;

  const avisar = useCallback((tipo: Aviso["tipo"], texto: string) => {
    const id = proximoAviso++;
    setAvisos((lista) => [...lista.slice(-3), { id, tipo, texto }]);
    setTimeout(() => setAvisos((lista) => lista.filter((a) => a.id !== id)), 5000);
  }, []);

  const falhou = useCallback(
    (acao: string, erro: unknown) => {
      const detalhe = erro instanceof ErroApi || erro instanceof Error ? erro.message : String(erro);
      avisar("erro", `${acao}: ${detalhe}`);
    },
    [avisar],
  );

  const recarregarConversas = useCallback(async () => {
    try {
      setConversas(ordenarConversas(await api.conversas()));
    } catch (erro) {
      falhou("Não consegui carregar as conversas", erro);
    }
  }, [falhou]);

  const atualizarSaude = useCallback(async () => {
    try {
      setSaude(await api.saude());
    } catch {
      setSaude(null);
    }
  }, []);

  const upsertConversa = useCallback((conversa: Conversa) => {
    setConversas((lista) =>
      ordenarConversas([conversa, ...lista.filter((c) => c.id !== conversa.id)]),
    );
  }, []);

  const tratarEvento = useCallback(
    (evento: EventoChat) => {
      const daTela = (conversaId: number | undefined) =>
        conversaId !== undefined && conversaId === ativaRef.current;
      switch (evento.tipo) {
        case "conversa":
          upsertConversa(evento.conversa);
          // Primeira mensagem de uma conversa nova: ela passa a ser a ativa.
          if (ativaRef.current === null && geracaoRef.current?.conversaId === null) {
            ativaRef.current = evento.conversa.id;
            setAtiva(evento.conversa.id);
          }
          setGeracao((g) => (g && g.conversaId === null ? { ...g, conversaId: evento.conversa.id } : g));
          break;
        case "usuario":
          if (daTela(evento.mensagem.conversa_id)) setMensagens((m) => [...m, evento.mensagem]);
          break;
        case "pensando":
          setGeracao((g) => ({ conversaId: evento.conversa_id, ferramentas: [], inicio: g?.inicio ?? Date.now() }));
          break;
        case "ferramenta":
          setGeracao((g) => {
            if (!g) return g;
            const { tipo: _tipo, ...dados } = evento;
            const outras = g.ferramentas.filter((f) => f.id !== dados.id);
            const anterior = g.ferramentas.find((f) => f.id === dados.id);
            return { ...g, ferramentas: [...outras, { ...anterior, ...dados }].sort((a, b) => a.id - b.id) };
          });
          break;
        case "confirmar":
          setConfirmacao({ id: evento.id, pergunta: evento.pergunta });
          break;
        case "confirmacao_expirou":
          setConfirmacao((c) => (c?.id === evento.id ? null : c));
          avisar("aviso", "O tempo para confirmar acabou. Nada foi feito.");
          break;
        case "fim":
          if (daTela(evento.mensagem.conversa_id)) setMensagens((m) => [...m, evento.mensagem]);
          setGeracao(null);
          setConversas((lista) =>
            ordenarConversas(
              lista.map((c) =>
                c.id === evento.mensagem.conversa_id ? { ...c, atualizada: evento.mensagem.criada } : c,
              ),
            ),
          );
          break;
        case "cancelado":
          setGeracao(null);
          setConfirmacao(null);
          avisar("info", "Resposta interrompida.");
          break;
        case "erro":
          if (evento.mensagem && daTela(evento.mensagem.conversa_id)) {
            const mensagem = evento.mensagem;
            setMensagens((m) => [...m, mensagem]);
          }
          if (evento.conversa_id !== undefined || evento.mensagem) setGeracao(null);
          avisar("erro", evento.detalhe);
          break;
        default:
          break;
      }
    },
    [avisar, upsertConversa],
  );

  useEffect(() => {
    const pararEventos = conexao.ouvir(tratarEvento);
    const pararEstado = conexao.ouvirEstado((estado) => {
      setEstadoConexao(estado);
      if (estado === "reconectando" && geracaoRef.current) {
        setGeracao(null);
        setConfirmacao(null);
        avisar("aviso", "A conexão com o cérebro caiu. Reconectando…");
      }
      if (estado === "conectado") {
        void atualizarSaude();
        void recarregarConversas();
        const id = ativaRef.current;
        if (id !== null) void api.mensagens(id).then(setMensagens).catch(() => undefined);
      }
    });
    conexao.conectar();
    const intervalo = setInterval(() => void atualizarSaude(), 15_000);
    return () => {
      pararEventos();
      pararEstado();
      clearInterval(intervalo);
      conexao.fechar();
    };
  }, [conexao, tratarEvento, atualizarSaude, recarregarConversas, avisar]);

  const abrir = useCallback(
    async (id: number) => {
      setAtiva(id);
      ativaRef.current = id;
      setProjetoNovo(null);
      setCarregando(true);
      try {
        setMensagens(await api.mensagens(id));
      } catch (erro) {
        falhou("Não consegui abrir a conversa", erro);
        setMensagens([]);
      } finally {
        setCarregando(false);
      }
    },
    [falhou],
  );

  const novaConversa = useCallback((projeto: Projeto | null = null) => {
    setProjetoNovo(projeto);
    setAtiva(null);
    ativaRef.current = null;
    setMensagens([]);
  }, []);

  const enviar = useCallback(
    (texto: string): boolean => {
      const limpo = texto.trim();
      if (!limpo || geracaoRef.current) return false;
      const ok = conexao.enviar({
        tipo: "enviar",
        conversa_id: ativaRef.current,
        texto: limpo,
        ...(ativaRef.current === null && projetoNovo ? { projeto_id: projetoNovo.id } : {}),
      });
      if (!ok) {
        avisar("erro", "Sem conexão com o cérebro agora. Tente de novo em alguns segundos.");
        return false;
      }
      const g = { conversaId: ativaRef.current, ferramentas: [], inicio: Date.now() };
      geracaoRef.current = g;
      setGeracao(g);
      return true;
    },
    [conexao, avisar, projetoNovo],
  );

  const cancelar = useCallback(() => conexao.enviar({ tipo: "cancelar" }), [conexao]);

  const responderConfirmacao = useCallback(
    (resposta: boolean) => {
      setConfirmacao((c) => {
        if (c) conexao.enviar({ tipo: "confirmacao", id: c.id, resposta });
        return null;
      });
    },
    [conexao],
  );

  const mudarConversa = useCallback(
    async (id: number, mudanca: MudancaConversa) => {
      try {
        const conversa = await api.mudarConversa(id, mudanca);
        if (conversa.arquivada) {
          setConversas((lista) => lista.filter((c) => c.id !== id));
          if (ativaRef.current === id) novaConversa();
          avisar("sucesso", "Conversa arquivada.");
        } else {
          upsertConversa(conversa);
        }
      } catch (erro) {
        falhou("Não consegui alterar a conversa", erro);
      }
    },
    [avisar, falhou, novaConversa, upsertConversa],
  );

  const excluirConversa = useCallback(
    async (id: number) => {
      try {
        await api.excluirConversa(id);
        setConversas((lista) => lista.filter((c) => c.id !== id));
        if (ativaRef.current === id) novaConversa();
        avisar("sucesso", "Conversa excluída.");
      } catch (erro) {
        falhou("Não consegui excluir a conversa", erro);
      }
    },
    [avisar, falhou, novaConversa],
  );

  return {
    estadoConexao,
    saude,
    conversas,
    ativa,
    conversaAtiva: conversas.find((c) => c.id === ativa) ?? null,
    mensagens,
    carregando,
    geracao,
    confirmacao,
    avisos,
    projetoNovo,
    upsertConversa,
    recarregarConversas,
    abrir,
    novaConversa,
    enviar,
    cancelar,
    responderConfirmacao,
    mudarConversa,
    excluirConversa,
    avisar,
    fecharAviso: (id: number) => setAvisos((lista) => lista.filter((a) => a.id !== id)),
  };
}

export type Spike = ReturnType<typeof useSpike>;
