import { AlertTriangle, ArrowDown, CircleCheck, CircleX, Loader2, Wrench } from "lucide-react";
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Ferramenta, Mensagem } from "../api/tipos";
import type { Geracao } from "../lib/useSpike";
import { Composer, type ComposerRef } from "./Composer";
import { Logo } from "./Logo";
import { BotaoCopiar, Markdown } from "./Markdown";
import "./conversa.css";

interface Props {
  mensagens: Mensagem[];
  carregando: boolean;
  geracao: Geracao | null;
  conversaId: number | null;
  composer: RefObject<ComposerRef | null>;
  desativado: boolean;
  aoEnviar: (texto: string) => boolean;
  aoParar: () => void;
}

const PERTO_DO_FIM = 120;

export function Conversa({ mensagens, carregando, geracao, conversaId, composer, ...props }: Props) {
  const rolagem = useRef<HTMLDivElement>(null);
  const [noFim, setNoFim] = useState(true);
  const gerandoAqui = geracao !== null && (geracao.conversaId === conversaId || geracao.conversaId === null);

  // Ao abrir outra conversa, começa do fim.
  useLayoutEffect(() => {
    const el = rolagem.current;
    if (el) el.scrollTop = el.scrollHeight;
    setNoFim(true);
  }, [conversaId, carregando]);

  // Acompanha o que chega SÓ se você já estava no fim (não puxa quem está lendo acima).
  useEffect(() => {
    const el = rolagem.current;
    if (el && noFim) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [mensagens.length, geracao?.ferramentas.length, gerandoAqui, noFim]);

  return (
    <div className="conversa">
      <div
        ref={rolagem}
        className="conversa-rolagem"
        onScroll={(e) => {
          const el = e.currentTarget;
          setNoFim(el.scrollHeight - el.scrollTop - el.clientHeight < PERTO_DO_FIM);
        }}
      >
        <div className="conversa-coluna">
          {carregando && <p className="carregando-conversa">Abrindo a conversa…</p>}
          {mensagens.map((m) =>
            m.papel === "usuario" ? (
              <div key={m.id} className="msg-usuario">
                <div className="balao selecionavel">{m.conteudo}</div>
              </div>
            ) : (
              <div key={m.id} className={`msg-ia ${m.status !== "ok" ? "com-erro" : ""}`}>
                <div className="msg-ia-avatar">
                  <Logo tamanho={18} />
                </div>
                <div className="msg-ia-corpo">
                  <Acoes ferramentas={m.ferramentas} />
                  {m.status === "erro" ? (
                    <p className="erro-msg">
                      <AlertTriangle size={15} /> Não consegui responder: {m.conteudo.replace(/^Erro: /, "")}
                    </p>
                  ) : (
                    <Markdown texto={m.conteudo} />
                  )}
                  <div className="msg-acoes">
                    <BotaoCopiar texto={m.conteudo} />
                  </div>
                </div>
              </div>
            ),
          )}
          {gerandoAqui && geracao && <Pensando geracao={geracao} />}
        </div>
      </div>

      {!noFim && (
        <button
          type="button"
          className="voltar-ao-fim"
          aria-label="Ir para o fim da conversa"
          onClick={() => rolagem.current?.scrollTo({ top: rolagem.current.scrollHeight, behavior: "smooth" })}
        >
          <ArrowDown size={16} />
        </button>
      )}

      <div className="conversa-entrada">
        <Composer ref={composer} gerando={geracao !== null} {...props} placeholder="Responder ao Brakion..." />
      </div>
    </div>
  );
}

export function Pensando({ geracao }: { geracao: Geracao }) {
  const [segundos, setSegundos] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setSegundos(Math.floor((Date.now() - geracao.inicio) / 1000)), 500);
    return () => clearInterval(t);
  }, [geracao.inicio]);
  const usando = geracao.ferramentas.some((f) => f.estado === "inicio");
  return (
    <div className="msg-ia pensando">
      <div className="msg-ia-avatar ativo">
        <Logo tamanho={18} />
      </div>
      <div className="msg-ia-corpo">
        {geracao.ferramentas.length > 6 && <p className="mais-acoes">+{geracao.ferramentas.length - 6} ações antes</p>}
        {geracao.ferramentas.slice(-6).map((f) => (
          <AtividadeFerramenta key={f.id} ferramenta={f} />
        ))}
        <p className="pensando-texto">
          <span className="pontos-ia" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          {geracao.status ?? (usando ? "Usando ferramenta" : "Pensando")}
          {segundos >= 2 && <span className="segundos">{segundos} s</span>}
        </p>
      </div>
    </div>
  );
}

/** O que foi feito numa resposta já pronta; muitas ações ficam recolhidas. */
export function Acoes({ ferramentas }: { ferramentas?: Ferramenta[] | null }) {
  if (!ferramentas?.length) return null;
  const lista = ferramentas.map((f) => <AtividadeFerramenta key={f.id} ferramenta={f} />);
  if (ferramentas.length <= 4) return <>{lista}</>;
  const falhas = ferramentas.filter((f) => f.ok === false).length;
  return (
    <details className="acoes">
      <summary>
        {ferramentas.length} ações{falhas > 0 && ` (${falhas} com problema)`}
      </summary>
      {lista}
    </details>
  );
}

const NOMES_FERRAMENTA: Record<string, string> = {
  ler_arquivo: "Lendo arquivo",
  encontrar_arquivos: "Procurando arquivos",
  buscar_no_codigo: "Procurando no código",
  ver_rascunho: "Conferindo o rascunho",
  versao_pacote: "Conferindo versões",
  escrever_arquivo: "Escrevendo arquivo",
  editar_arquivo: "Editando arquivo",
  excluir_arquivo: "Propondo exclusão",
  definir_plano: "Planejando",
  concluir_etapa: "Etapa pronta",
  sugerir_comandos: "Sugerindo comandos",
  abrir_app: "Abrindo aplicativo",
  fechar_app: "Fechando aplicativo",
  abrir_site: "Abrindo site",
  pesquisar_web: "Pesquisando na web",
  clima: "Consultando o clima",
  noticias: "Buscando notícias",
  criar_lembrete: "Criando lembrete",
  lembrar_fato: "Guardando na memória",
  estado_do_pc: "Lendo o estado do PC",
  status_git: "Lendo o git",
  escrever_codigo: "Escrevendo código",
  rodar_tarefa: "Rodando tarefa do projeto",
};

/** O que o Brakion está fazendo no computador: sempre visível, nunca escondido. */
export function AtividadeFerramenta({ ferramenta: f }: { ferramenta: Ferramenta }) {
  const rotulo = NOMES_FERRAMENTA[f.nome] ?? f.nome.replaceAll("_", " ");
  const icone =
    f.estado === "inicio" ? (
      <Loader2 size={14} className="girando" />
    ) : f.ok ? (
      <CircleCheck size={14} />
    ) : (
      <CircleX size={14} />
    );
  return (
    <div
      className={`ferramenta ${f.estado === "inicio" ? "rodando" : f.ok ? "ok" : "falhou"}`}
      title={f.descricao}
    >
      <Wrench size={13} className="ferramenta-chave" />
      {icone}
      <span className="ferramenta-nome">{rotulo}</span>
      {f.estado === "fim" && f.mensagem && <span className="ferramenta-resultado">{f.mensagem}</span>}
    </div>
  );
}
