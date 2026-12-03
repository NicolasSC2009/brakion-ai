import { Eye, FileCode2, MessageSquarePlus, Paperclip, PenLine, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ModoCode } from "../api/tipos";
import { Composer, type ComposerRef } from "../components/Composer";
import { Acoes, Pensando } from "../components/Conversa";
import { ConfirmarAcao } from "../components/Dialogos";
import { Logo } from "../components/Logo";
import { BotaoCopiar, Markdown } from "../components/Markdown";
import { BotaoIcone } from "../components/ui";
import { BarraRascunho, Comandos, Plano } from "./Rascunho";
import type { Codigo } from "./useCodigo";
import { useChatCode } from "./useChatCode";

type Avisar = (tipo: "sucesso" | "info" | "aviso" | "erro", texto: string) => void;

/** Chat do Brakion CODE: mesma inteligência, com o contexto do projeto aberto. */
export function ChatCode({
  codigo,
  avisar,
  paraChat,
  aoRevisar,
}: {
  codigo: Codigo;
  avisar: Avisar;
  paraChat: { texto: string } | null;
  aoRevisar: () => void;
}) {
  const [incluirAberto, setIncluirAberto] = useState(true);
  const chat = useChatCode(codigo.workspace?.id ?? null, () => void codigo.atualizarPropostas(), avisar);
  const composer = useRef<ComposerRef>(null);
  const fim = useRef<HTMLDivElement>(null);
  const aberto = codigo.abaAtiva?.caminho ?? null;

  useEffect(() => {
    fim.current?.scrollIntoView({ behavior: "smooth" });
  }, [chat.mensagens.length, chat.geracao?.ferramentas.length]);

  useEffect(() => {
    if (paraChat) composer.current?.preencher(paraChat.texto);
  }, [paraChat]);

  const contexto = [...new Set([...(incluirAberto && aberto ? [aberto] : []), ...codigo.anexos])];

  return (
    <aside className="chat-code">
      <div className="painel-topo">
        <span>Chat do projeto</span>
        <div>
          <SeletorModo modo={codigo.modo} aoMudar={codigo.setModo} />
          <BotaoIcone dica="Nova conversa" onClick={chat.novaConversa}>
            <MessageSquarePlus size={15} />
          </BotaoIcone>
        </div>
      </div>

      <Plano
        codigo={codigo}
        gerando={chat.geracao !== null}
        aoContinuar={() => chat.enviar("Continue o plano de onde parou.", { modo: codigo.modo, contexto: [], arquivoAberto: null })}
      />
      <div className="chat-code-rolagem">
        {chat.mensagens.length === 0 && !chat.geracao && (
          <div className="chat-code-vazio">
            <p>Pergunte sobre o projeto {codigo.workspace?.nome}. Exemplos:</p>
            {["Crie do zero um sistema de ", "Analise a estrutura deste projeto", "Encontre possíveis bugs no arquivo aberto"].map(
              (s) => (
                <button key={s} type="button" onClick={() => composer.current?.preencher(s)}>
                  {s}
                </button>
              ),
            )}
          </div>
        )}
        {chat.mensagens.map((m) =>
          m.papel === "usuario" ? (
            <div key={m.id} className="msg-usuario">
              <div className="balao selecionavel">{m.conteudo}</div>
            </div>
          ) : (
            <div key={m.id} className="msg-ia">
              <div className="msg-ia-avatar">
                <Logo tamanho={16} />
              </div>
              <div className="msg-ia-corpo">
                <Acoes ferramentas={m.ferramentas} />
                <Markdown texto={m.conteudo} />
                <div className="msg-acoes">
                  <BotaoCopiar texto={m.conteudo} />
                </div>
              </div>
            </div>
          ),
        )}
        {chat.geracao ? <Pensando geracao={chat.geracao} /> : <Comandos codigo={codigo} />}
        <div ref={fim} />
      </div>

      <div className="chat-code-entrada">
        <BarraRascunho codigo={codigo} aoRevisar={aoRevisar} />
        {(contexto.length > 0 || aberto) && (
          <div className="contexto-chips" aria-label="Arquivos que vão junto com a pergunta">
            {aberto && (
              <button
                type="button"
                className={`chip ${incluirAberto ? "" : "desligado"}`}
                title={incluirAberto ? "O arquivo aberto vai junto. Clique para não mandar." : "Clique para mandar o arquivo aberto junto"}
                onClick={() => setIncluirAberto((v) => !v)}
              >
                <FileCode2 size={12} /> {aberto.split("/").pop()}
              </button>
            )}
            {codigo.anexos
              .filter((c) => c !== aberto)
              .map((c) => (
                <span key={c} className="chip" title={c}>
                  <Paperclip size={12} /> {c.split("/").pop()}
                  <button type="button" aria-label={`Tirar ${c} do contexto`} onClick={() => codigo.alternarAnexo(c)}>
                    <X size={11} />
                  </button>
                </span>
              ))}
          </div>
        )}
        <Composer
          ref={composer}
          gerando={chat.geracao !== null}
          desativado={chat.estado !== "conectado" || !codigo.workspace}
          placeholder={codigo.modo === "consulta" ? "Pergunte sobre o código (modo Consulta)…" : "Peça uma análise ou alteração…"}
          aoEnviar={(texto) => chat.enviar(texto, { modo: codigo.modo, contexto, arquivoAberto: aberto })}
          aoParar={chat.cancelar}
        />
      </div>

      {chat.confirmacao && <ConfirmarAcao pedido={chat.confirmacao} aoResponder={chat.responder} />}
    </aside>
  );
}

function SeletorModo({ modo, aoMudar }: { modo: ModoCode; aoMudar: (m: ModoCode) => void }) {
  return (
    <div className="seletor-modo" role="radiogroup" aria-label="Modo do agente">
      <button
        type="button"
        role="radio"
        aria-checked={modo === "consulta"}
        className={modo === "consulta" ? "ativo" : ""}
        data-dica="Só analisa e responde; não propõe alterações"
        onClick={() => aoMudar("consulta")}
      >
        <Eye size={13} /> Consulta
      </button>
      <button
        type="button"
        role="radio"
        aria-checked={modo === "assistido"}
        className={modo === "assistido" ? "ativo" : ""}
        data-dica="Propõe alterações; você revisa o diff e aceita"
        onClick={() => aoMudar("assistido")}
      >
        <PenLine size={13} /> Assistido
      </button>
    </div>
  );
}
