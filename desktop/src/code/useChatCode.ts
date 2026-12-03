// Chat do Brakion CODE: mesma inteligência, conversa ligada ao projeto aberto.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ConexaoChat } from "../api/chat";
import { api, apiCode } from "../api/cliente";
import type { EstadoConexao, EventoChat, Mensagem, ModoCode } from "../api/tipos";
import type { Geracao, PedidoConfirmacao } from "../lib/useSpike";

const MEXEM_NO_RASCUNHO = new Set([
  "escrever_arquivo",
  "editar_arquivo",
  "excluir_arquivo",
  "definir_plano",
  "concluir_etapa",
  "sugerir_comandos",
]);

export function useChatCode(
  workspaceId: string | null,
  aoProposta: () => void,
  avisar: (tipo: "info" | "aviso" | "erro", texto: string) => void,
) {
  const conexao = useMemo(() => new ConexaoChat(), []);
  const [estado, setEstado] = useState<EstadoConexao>("conectando");
  const [conversaId, setConversaId] = useState<number | null>(null);
  const [mensagens, setMensagens] = useState<Mensagem[]>([]);
  const [geracao, setGeracao] = useState<Geracao | null>(null);
  const [confirmacao, setConfirmacao] = useState<PedidoConfirmacao | null>(null);
  const conversaRef = useRef<number | null>(null);
  const espera = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const aoPropostaRef = useRef(aoProposta);
  conversaRef.current = conversaId;
  aoPropostaRef.current = aoProposta;

  // Ao abrir um projeto, retoma a conversa mais recente dele.
  useEffect(() => {
    setConversaId(null);
    setMensagens([]);
    if (!workspaceId) return;
    let atual = true;
    void (async () => {
      try {
        const conversas = await apiCode.conversaDoProjeto(workspaceId);
        if (!atual || conversas.length === 0) return;
        setConversaId(conversas[0].id);
        setMensagens(await api.mensagens(conversas[0].id));
      } catch {
        /* sem conversa anterior: começa vazia */
      }
    })();
    return () => {
      atual = false;
    };
  }, [workspaceId]);

  const tratar = useCallback(
    (e: EventoChat) => {
      const daqui = (id?: number) => id !== undefined && (id === conversaRef.current || conversaRef.current === null);
      switch (e.tipo) {
        case "conversa":
          if (e.conversa.tipo === "code") {
            conversaRef.current = e.conversa.id;
            setConversaId(e.conversa.id);
          }
          break;
        case "usuario":
          if (daqui(e.mensagem.conversa_id)) setMensagens((m) => [...m, e.mensagem]);
          break;
        case "pensando":
          setGeracao((g) => ({ conversaId: e.conversa_id, ferramentas: [], inicio: g?.inicio ?? Date.now() }));
          break;
        case "ferramenta":
          setGeracao((g) => {
            if (!g) return g;
            const { tipo: _t, ...dados } = e;
            const outras = g.ferramentas.filter((f) => f.id !== dados.id);
            const antes = g.ferramentas.find((f) => f.id === dados.id);
            return { ...g, status: undefined, ferramentas: [...outras, { ...antes, ...dados }].sort((a, b) => a.id - b.id) };
          });
          if (e.estado === "fim" && MEXEM_NO_RASCUNHO.has(e.nome)) {
            // Várias ferramentas seguidas: atualiza uma vez só.
            clearTimeout(espera.current);
            espera.current = setTimeout(() => aoPropostaRef.current(), 400);
          }
          break;
        case "status":
          setGeracao((g) => g && { ...g, status: e.texto });
          break;
        case "confirmar":
          setConfirmacao({ id: e.id, pergunta: e.pergunta });
          break;
        case "confirmacao_expirou":
          setConfirmacao(null);
          avisar("aviso", "O tempo para confirmar acabou. Nada foi feito.");
          break;
        case "fim":
          aoPropostaRef.current();
          if (daqui(e.mensagem.conversa_id)) setMensagens((m) => [...m, e.mensagem]);
          setGeracao(null);
          break;
        case "cancelado":
          aoPropostaRef.current();
          setGeracao(null);
          setConfirmacao(null);
          break;
        case "erro":
          if (e.mensagem && daqui(e.mensagem.conversa_id)) {
            const mensagem = e.mensagem;
            setMensagens((m) => [...m, mensagem]);
          }
          setGeracao(null);
          avisar("erro", e.detalhe);
          break;
        default:
          break;
      }
    },
    [avisar],
  );

  useEffect(() => {
    const parar = conexao.ouvir(tratar);
    const pararEstado = conexao.ouvirEstado((novo) => {
      setEstado(novo);
      if (novo === "reconectando") setGeracao(null);
    });
    conexao.conectar();
    return () => {
      parar();
      pararEstado();
      conexao.fechar();
    };
  }, [conexao, tratar]);

  const enviar = useCallback(
    (texto: string, opcoes: { modo: ModoCode; contexto: string[]; arquivoAberto: string | null }) => {
      if (!workspaceId || geracao || !texto.trim()) return false;
      const ok = conexao.enviar({
        tipo: "enviar",
        canal: "code",
        workspace: workspaceId,
        conversa_id: conversaRef.current,
        texto: texto.trim(),
        modo: opcoes.modo,
        contexto: opcoes.contexto,
        arquivo_aberto: opcoes.arquivoAberto,
      });
      if (!ok) {
        avisar("erro", "Sem conexão com o cérebro agora.");
        return false;
      }
      setGeracao({ conversaId: conversaRef.current, ferramentas: [], inicio: Date.now() });
      return true;
    },
    [conexao, workspaceId, geracao, avisar],
  );

  return {
    estado,
    mensagens,
    geracao,
    confirmacao,
    enviar,
    cancelar: () => conexao.enviar({ tipo: "cancelar" }),
    responder: (sim: boolean) => {
      if (confirmacao) conexao.enviar({ tipo: "confirmacao", id: confirmacao.id, resposta: sim });
      setConfirmacao(null);
    },
    novaConversa: () => {
      conversaRef.current = null;
      setConversaId(null);
      setMensagens([]);
    },
  };
}
