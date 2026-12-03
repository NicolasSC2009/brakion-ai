import {
  Archive,
  ArchiveRestore,
  ArrowLeft,
  BookOpen,
  Briefcase,
  Code2,
  Database,
  Folder,
  FolderOpen,
  Gamepad2,
  Globe,
  GraduationCap,
  Heart,
  type LucideIcon,
  Map as Mapa,
  MessageSquare,
  Music,
  Palette,
  Pencil,
  Plus,
  Rocket,
  Shield,
  Sparkles,
  SquarePen,
  SquareTerminal,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/cliente";
import type { Projeto, ProjetoDetalhe } from "../api/tipos";
import { horaCurta } from "../lib/tempo";
import { Modal } from "./ui";
import "./projetos.css";

const ICONES: Record<string, LucideIcon> = {
  folder: Folder,
  code: Code2,
  rocket: Rocket,
  book: BookOpen,
  briefcase: Briefcase,
  gamepad: Gamepad2,
  "graduation-cap": GraduationCap,
  heart: Heart,
  map: Mapa,
  music: Music,
  palette: Palette,
  shield: Shield,
  sparkles: Sparkles,
  terminal: SquareTerminal,
  globe: Globe,
  database: Database,
};

export function IconeProjeto({ projeto, tamanho = 18 }: { projeto: Pick<Projeto, "icone" | "cor">; tamanho?: number }) {
  const Icone = ICONES[projeto.icone] ?? Folder;
  return (
    <span className={`icone-projeto cor-${projeto.cor}`}>
      <Icone size={tamanho} />
    </span>
  );
}

type Avisar = (tipo: "sucesso" | "info" | "aviso" | "erro", texto: string) => void;

interface Props {
  aberto: number | null;
  aoAbrir: (id: number | null) => void;
  aoConversa: (id: number) => void;
  aoNovaConversa: (projeto: Projeto) => void;
  aoCode: (caminho: string) => void;
  aoMudou: () => void;
  avisar: Avisar;
}

export function Projetos(props: Props) {
  return props.aberto === null ? <Lista {...props} /> : <Detalhe key={props.aberto} id={props.aberto} {...props} />;
}

function Lista({ aoAbrir, aoMudou, avisar }: Props) {
  const [arquivados, setArquivados] = useState(false);
  const [projetos, setProjetos] = useState<Projeto[] | null>(null);
  const [criando, setCriando] = useState(false);

  useEffect(() => {
    let atual = true;
    setProjetos(null);
    api
      .projetos(arquivados)
      .then((r) => atual && setProjetos(r.projetos))
      .catch((erro: Error) => {
        if (!atual) return;
        avisar("erro", `Não consegui ler os projetos: ${erro.message}`);
        setProjetos([]);
      });
    return () => {
      atual = false;
    };
  }, [arquivados, avisar]);

  return (
    <div className="projetos">
      <div className="projetos-coluna">
        <header className="projetos-topo">
          <h1>Projetos</h1>
          <div className="abas-simples" role="tablist">
            <button type="button" role="tab" aria-selected={!arquivados} onClick={() => setArquivados(false)}>
              Ativos
            </button>
            <button type="button" role="tab" aria-selected={arquivados} onClick={() => setArquivados(true)}>
              Arquivados
            </button>
          </div>
          <button type="button" className="botao primario" onClick={() => setCriando(true)}>
            <Plus size={16} /> Novo projeto
          </button>
        </header>
        {projetos === null ? (
          <p className="vazio-tela">Carregando…</p>
        ) : projetos.length === 0 ? (
          <p className="vazio-tela">
            {arquivados
              ? "Nenhum projeto arquivado."
              : "Nenhum projeto ainda. Um projeto junta conversas e notas, e o Brakion usa esse contexto nelas."}
          </p>
        ) : (
          <div className="projetos-grade">
            {projetos.map((p) => (
              <button key={p.id} type="button" className="cartao-projeto" onClick={() => aoAbrir(p.id)}>
                <IconeProjeto projeto={p} />
                <strong>{p.nome}</strong>
                <p>{p.descricao || "Sem descrição"}</p>
                <small>
                  {p.conversas} {p.conversas === 1 ? "conversa" : "conversas"} · {horaCurta(p.acessado)}
                </small>
              </button>
            ))}
          </div>
        )}
      </div>
      {criando && (
        <FormProjeto
          aoFechar={() => setCriando(false)}
          aoSalvar={async (dados) => {
            const novo = await api.criarProjeto(dados);
            aoMudou();
            aoAbrir(novo.id);
          }}
        />
      )}
    </div>
  );
}

function Detalhe({ id, aoAbrir, aoConversa, aoNovaConversa, aoCode, aoMudou, avisar }: Props & { id: number }) {
  const [projeto, setProjeto] = useState<ProjetoDetalhe | null>(null);
  const [notas, setNotas] = useState("");
  const [editando, setEditando] = useState(false);
  const [excluindo, setExcluindo] = useState(false);

  const carregar = useCallback(async () => {
    try {
      const p = await api.projeto(id);
      setProjeto(p);
      setNotas(p.notas);
    } catch (erro) {
      avisar("erro", `Não consegui abrir o projeto: ${(erro as Error).message}`);
      aoAbrir(null);
    }
  }, [id, avisar, aoAbrir]);

  useEffect(() => void carregar(), [carregar]);

  const tentar = async (acao: () => Promise<void>) => {
    try {
      await acao();
    } catch (erro) {
      avisar("erro", (erro as Error).message);
    }
  };

  if (!projeto) return <p className="vazio-tela">Abrindo…</p>;
  const caminho = projeto.caminho;

  const salvarNotas = () =>
    tentar(async () => {
      const salvo = await api.mudarProjeto(id, { notas });
      setProjeto((p) => p && { ...p, notas: salvo.notas });
      avisar("sucesso", "Notas salvas.");
    });

  return (
    <div className="projetos">
      <div className="projetos-coluna">
        <button type="button" className="voltar" onClick={() => aoAbrir(null)}>
          <ArrowLeft size={15} /> Projetos
        </button>
        <header className="projeto-topo">
          <IconeProjeto projeto={projeto} tamanho={22} />
          <div>
            <h1>{projeto.nome}</h1>
            {projeto.descricao && <p>{projeto.descricao}</p>}
            {caminho && <small className="selecionavel">{caminho}</small>}
          </div>
        </header>
        <div className="projeto-acoes">
          <button type="button" className="botao primario" onClick={() => aoNovaConversa(projeto)}>
            <SquarePen size={15} /> Nova conversa
          </button>
          {caminho && (
            <>
              <button type="button" className="botao" onClick={() => aoCode(caminho)}>
                <Code2 size={15} /> Abrir no Brakion CODE
              </button>
              <button type="button" className="botao" onClick={() => void tentar(() => api.abrirPastaProjeto(id))}>
                <FolderOpen size={15} /> Abrir pasta
              </button>
            </>
          )}
          <button type="button" className="botao" onClick={() => setEditando(true)}>
            <Pencil size={15} /> Editar
          </button>
          <button
            type="button"
            className="botao"
            onClick={() =>
              void tentar(async () => {
                await api.mudarProjeto(id, { arquivado: !projeto.arquivado });
                avisar("sucesso", projeto.arquivado ? "Projeto restaurado." : "Projeto arquivado.");
                aoMudou();
                aoAbrir(null);
              })
            }
          >
            {projeto.arquivado ? <ArchiveRestore size={15} /> : <Archive size={15} />}
            {projeto.arquivado ? "Restaurar" : "Arquivar"}
          </button>
          <button type="button" className="botao" onClick={() => setExcluindo(true)}>
            <Trash2 size={15} /> Excluir
          </button>
        </div>

        <section>
          <h2>Notas</h2>
          <p className="secao-nota">O Brakion lê estas notas nas conversas deste projeto. São separadas da memória.</p>
          <textarea
            className="campo selecionavel"
            rows={7}
            maxLength={8000}
            value={notas}
            aria-label="Notas do projeto"
            placeholder="Decisões, combinados, o que o Brakion precisa saber…"
            onChange={(e) => setNotas(e.target.value)}
            onKeyDown={(e) => {
              if (e.ctrlKey && e.key.toLowerCase() === "s") {
                e.preventDefault();
                void salvarNotas();
              }
            }}
          />
          {notas !== projeto.notas && (
            <div className="linha-acoes">
              <button type="button" className="botao" onClick={() => setNotas(projeto.notas)}>
                Descartar
              </button>
              <button type="button" className="botao primario" onClick={() => void salvarNotas()}>
                Salvar notas
              </button>
            </div>
          )}
        </section>

        <section>
          <h2>Conversas</h2>
          {projeto.lista_conversas.length === 0 ? (
            <p className="secao-nota">Nenhuma conversa neste projeto ainda.</p>
          ) : (
            <ul className="lista-simples">
              {projeto.lista_conversas.map((c) => (
                <li key={c.id}>
                  <button type="button" onClick={() => aoConversa(c.id)}>
                    <MessageSquare size={15} />
                    <span>{c.titulo}</span>
                    <small>{horaCurta(c.atualizada)}</small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {editando && (
        <FormProjeto
          projeto={projeto}
          aoFechar={() => setEditando(false)}
          aoSalvar={async (dados) => {
            const salvo = await api.mudarProjeto(id, dados);
            setProjeto((p) => p && { ...p, ...salvo, notas: p.notas });
            aoMudou();
          }}
        />
      )}
      {excluindo && (
        <Modal
          titulo="Excluir projeto?"
          aoFechar={() => setExcluindo(false)}
          acoes={
            <>
              <button type="button" className="botao" onClick={() => setExcluindo(false)} autoFocus>
                Cancelar
              </button>
              <button
                type="button"
                className="botao perigo"
                onClick={() =>
                  void tentar(async () => {
                    setExcluindo(false);
                    await api.excluirProjeto(id);
                    avisar("sucesso", "Projeto excluído. As conversas continuam na barra lateral.");
                    aoMudou();
                    aoAbrir(null);
                  })
                }
              >
                Excluir
              </button>
            </>
          }
        >
          <p>
            "{projeto.nome}" e as notas dele serão apagados de vez. As conversas continuam, fora do projeto, e nenhum
            arquivo da pasta é tocado.
          </p>
        </Modal>
      )}
    </div>
  );
}

type DadosProjeto = Pick<Projeto, "nome" | "descricao" | "icone" | "cor" | "caminho">;

function FormProjeto({
  projeto,
  aoFechar,
  aoSalvar,
}: {
  projeto?: Projeto;
  aoFechar: () => void;
  aoSalvar: (dados: DadosProjeto) => Promise<void>;
}) {
  const [dados, setDados] = useState<DadosProjeto>({
    nome: projeto?.nome ?? "",
    descricao: projeto?.descricao ?? "",
    icone: projeto?.icone ?? "folder",
    cor: projeto?.cor ?? "indigo",
    caminho: projeto?.caminho ?? null,
  });
  const [opcoes, setOpcoes] = useState<{ icones: string[]; cores: string[] }>({ icones: [], cores: [] });
  const [erro, setErro] = useState("");
  const mudar = (m: Partial<DadosProjeto>) => setDados((d) => ({ ...d, ...m }));

  useEffect(() => {
    api.projetos().then(setOpcoes).catch(() => undefined);
  }, []);

  return (
    <Modal titulo={projeto ? "Editar projeto" : "Novo projeto"} aoFechar={aoFechar}>
      <form
        className="form-projeto"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await aoSalvar({ ...dados, nome: dados.nome.trim() });
            aoFechar();
          } catch (falha) {
            setErro((falha as Error).message);
          }
        }}
      >
        <label>
          Nome
          <input
            className="campo"
            autoFocus
            maxLength={80}
            value={dados.nome}
            onChange={(e) => mudar({ nome: e.target.value })}
          />
        </label>
        <label>
          Descrição
          <textarea
            className="campo"
            rows={2}
            maxLength={500}
            value={dados.descricao}
            onChange={(e) => mudar({ descricao: e.target.value })}
          />
        </label>
        <div className="grupo-opcoes" role="radiogroup" aria-label="Ícone">
          {opcoes.icones.map((icone) => (
            <button
              key={icone}
              type="button"
              role="radio"
              aria-checked={dados.icone === icone}
              aria-label={icone}
              className={dados.icone === icone ? "escolhida" : ""}
              onClick={() => mudar({ icone })}
            >
              <IconeProjeto projeto={{ icone, cor: dados.cor }} tamanho={15} />
            </button>
          ))}
        </div>
        <div className="grupo-opcoes" role="radiogroup" aria-label="Cor">
          {opcoes.cores.map((cor) => (
            <button
              key={cor}
              type="button"
              role="radio"
              aria-checked={dados.cor === cor}
              aria-label={cor}
              className={dados.cor === cor ? "escolhida" : ""}
              onClick={() => mudar({ cor })}
            >
              <span className={`bolinha cor-${cor}`} />
            </button>
          ))}
        </div>
        <label>
          Pasta (opcional)
          <span className="campo-com-botao">
            <input
              className="campo"
              value={dados.caminho ?? ""}
              placeholder="Nenhuma"
              onChange={(e) => mudar({ caminho: e.target.value || null })}
            />
            {window.spike && (
              <button
                type="button"
                className="botao"
                onClick={async () => {
                  const pasta = await window.spike?.escolherPasta();
                  if (pasta) mudar({ caminho: pasta });
                }}
              >
                Escolher…
              </button>
            )}
          </span>
        </label>
        {erro && <p className="erro-form">{erro}</p>}
        <div className="modal-acoes">
          <button type="button" className="botao" onClick={aoFechar}>
            Cancelar
          </button>
          <button type="submit" className="botao primario" disabled={!dados.nome.trim()}>
            {projeto ? "Salvar" : "Criar projeto"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Escolhe o projeto de uma conversa (ou nenhum). */
export function MoverParaProjeto({
  atual,
  aoFechar,
  aoEscolher,
}: {
  atual: number | null;
  aoFechar: () => void;
  aoEscolher: (id: number | null) => void;
}) {
  const [projetos, setProjetos] = useState<Projeto[] | null>(null);
  useEffect(() => {
    api.projetos().then((r) => setProjetos(r.projetos)).catch(() => setProjetos([]));
  }, []);
  return (
    <Modal titulo="Mover para projeto" aoFechar={aoFechar}>
      {projetos?.length === 0 && <p>Nenhum projeto ainda. Crie um na tela Projetos.</p>}
      <ul className="lista-simples">
        {projetos?.map((p) => (
          <li key={p.id}>
            <button type="button" disabled={p.id === atual} onClick={() => aoEscolher(p.id)}>
              <IconeProjeto projeto={p} tamanho={15} />
              <span>{p.nome}</span>
              {p.id === atual && <small>atual</small>}
            </button>
          </li>
        ))}
        {atual !== null && (
          <li>
            <button type="button" onClick={() => aoEscolher(null)}>
              <span>Tirar do projeto</span>
            </button>
          </li>
        )}
      </ul>
    </Modal>
  );
}
