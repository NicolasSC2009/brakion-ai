import {
  Archive,
  Brain,
  Code2,
  FolderInput,
  FolderKanban,
  Mic,
  MicOff,
  MoreHorizontal,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Pin,
  PinOff,
  Search,
  Settings,
  SquarePen,
  Trash2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Conversa, EstadoConexao, Saude } from "../api/tipos";
import type { MudancaConversa } from "../api/cliente";
import { grupoDeTempo } from "../lib/tempo";
import { type ControleVoz, rotuloDaVoz } from "../lib/useVoz";
import { Logo } from "./Logo";
import { MoverParaProjeto } from "./Projetos";
import { StatusCerebro } from "./StatusCerebro";
import { BotaoIcone, Menu, Modal } from "./ui";
import "./sidebar.css";

const LARGURA_MIN = 220;
const LARGURA_MAX = 420;

export type Tela = "chat" | "memoria" | "code" | "projetos" | "ajustes";

interface Props {
  conversas: Conversa[];
  ativa: number | null;
  tela: Tela;
  recolhida: boolean;
  saude: Saude | null;
  estadoConexao: EstadoConexao;
  controleVoz: ControleVoz;
  aoAlternar: () => void;
  aoNova: () => void;
  aoProcurar: () => void;
  aoMemoria: () => void;
  aoCode: () => void;
  aoProjetos: () => void;
  aoAjustes: () => void;
  aoAbrir: (id: number) => void;
  aoMudar: (id: number, mudanca: MudancaConversa) => void;
  aoExcluir: (id: number) => void;
}

export function Sidebar(props: Props) {
  const { conversas, ativa, tela, recolhida } = props;
  const [largura, setLargura] = useState(() => Number(localStorage.getItem("spike.sidebar")) || 264);
  const [menu, setMenu] = useState<{ x: number; y: number; conversa: Conversa } | null>(null);
  const [editando, setEditando] = useState<number | null>(null);
  const [excluir, setExcluir] = useState<Conversa | null>(null);
  const [mover, setMover] = useState<Conversa | null>(null);
  const { voz, ocupada, ligar } = props.controleVoz;
  const vozTravada = !voz || voz.situacao === "desligando";

  useEffect(() => localStorage.setItem("spike.sidebar", String(largura)), [largura]);

  const arrastar = (e: React.MouseEvent) => {
    e.preventDefault();
    const inicioX = e.clientX;
    const inicioLargura = largura;
    const mover = (ev: MouseEvent) =>
      setLargura(Math.min(LARGURA_MAX, Math.max(LARGURA_MIN, inicioLargura + ev.clientX - inicioX)));
    const soltar = () => {
      window.removeEventListener("mousemove", mover);
      window.removeEventListener("mouseup", soltar);
    };
    window.addEventListener("mousemove", mover);
    window.addEventListener("mouseup", soltar);
  };

  if (recolhida) {
    return (
      <aside className="sidebar recolhida">
        <BotaoIcone dica="Abrir barra lateral" lado="direita" onClick={props.aoAlternar}>
          <PanelLeftOpen size={18} />
        </BotaoIcone>
        <BotaoIcone dica="Nova conversa (Ctrl+N)" lado="direita" onClick={props.aoNova}>
          <SquarePen size={18} />
        </BotaoIcone>
        <BotaoIcone dica="Procurar (Ctrl+K)" lado="direita" onClick={props.aoProcurar}>
          <Search size={18} />
        </BotaoIcone>
        <BotaoIcone dica="Brakion CODE (Ctrl+Shift+C)" lado="direita" onClick={props.aoCode}>
          <Code2 size={18} />
        </BotaoIcone>
        <BotaoIcone dica="Projetos" lado="direita" onClick={props.aoProjetos}>
          <FolderKanban size={18} />
        </BotaoIcone>
        <BotaoIcone dica="Memória" lado="direita" onClick={props.aoMemoria}>
          <Brain size={18} />
        </BotaoIcone>
        <div className="sidebar-rodape">
          <BotaoIcone
            dica={ocupada ? "Desligar a voz" : "Ligar a voz"}
            lado="direita"
            className={ocupada ? "voz-ligada" : ""}
            desativado={vozTravada}
            onClick={() => void ligar(!ocupada)}
          >
            {ocupada ? <Mic size={18} /> : <MicOff size={18} />}
          </BotaoIcone>
          <BotaoIcone dica="Configurações (Ctrl+,)" lado="direita" onClick={props.aoAjustes}>
            <Settings size={18} />
          </BotaoIcone>
          <StatusCerebro saude={props.saude} conexao={props.estadoConexao} compacto />
        </div>
      </aside>
    );
  }

  // Fixadas primeiro, depois agrupadas por tempo.
  const grupos: { titulo: string; itens: Conversa[] }[] = [];
  for (const conversa of conversas) {
    const titulo = conversa.fixada ? "Fixadas" : grupoDeTempo(conversa.atualizada);
    const grupo = grupos.find((g) => g.titulo === titulo);
    if (grupo) grupo.itens.push(conversa);
    else grupos.push({ titulo, itens: [conversa] });
  }

  return (
    <aside className="sidebar" style={{ width: largura }}>
      <div className="sidebar-topo">
        <div className="marca">
          <Logo tamanho={22} />
          <span>Brakion.AI</span>
        </div>
        <BotaoIcone dica="Recolher barra lateral" onClick={props.aoAlternar}>
          <PanelLeftClose size={18} />
        </BotaoIcone>
      </div>

      <nav className="sidebar-nav">
        <button type="button" className="item-nav" onClick={props.aoNova}>
          <SquarePen size={17} /> Nova conversa <kbd>Ctrl N</kbd>
        </button>
        <button type="button" className="item-nav" onClick={props.aoProcurar}>
          <Search size={17} /> Procurar <kbd>Ctrl K</kbd>
        </button>
        <button
          type="button"
          className={`item-nav ${tela === "code" ? "ativo" : ""}`}
          onClick={props.aoCode}
        >
          <Code2 size={17} /> Brakion CODE <kbd>Ctrl ⇧ C</kbd>
        </button>
        <button
          type="button"
          className={`item-nav ${tela === "projetos" ? "ativo" : ""}`}
          onClick={props.aoProjetos}
        >
          <FolderKanban size={17} /> Projetos
        </button>
        <button
          type="button"
          className={`item-nav ${tela === "memoria" ? "ativo" : ""}`}
          onClick={props.aoMemoria}
        >
          <Brain size={17} /> Memória
        </button>
      </nav>

      <div className="sidebar-recentes">
        {conversas.length === 0 && <p className="vazio">Suas conversas aparecem aqui.</p>}
        {grupos.map((grupo) => (
          <section key={grupo.titulo}>
            <h3>{grupo.titulo}</h3>
            {grupo.itens.map((conversa) =>
              editando === conversa.id ? (
                <CampoRenomear
                  key={conversa.id}
                  inicial={conversa.titulo}
                  aoSalvar={(titulo) => {
                    setEditando(null);
                    if (titulo && titulo !== conversa.titulo) props.aoMudar(conversa.id, { titulo });
                  }}
                />
              ) : (
                <div
                  key={conversa.id}
                  className={`item-conversa ${tela === "chat" && ativa === conversa.id ? "ativo" : ""}`}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    setMenu({ x: e.clientX, y: e.clientY, conversa });
                  }}
                >
                  <button type="button" className="titulo" onClick={() => props.aoAbrir(conversa.id)}>
                    {conversa.fixada && <Pin size={12} className="icone-fixada" />}
                    <span>{conversa.titulo}</span>
                  </button>
                  <button
                    type="button"
                    className="mais"
                    aria-label={`Opções de ${conversa.titulo}`}
                    onClick={(e) => {
                      const r = e.currentTarget.getBoundingClientRect();
                      setMenu({ x: r.left, y: r.bottom + 4, conversa });
                    }}
                  >
                    <MoreHorizontal size={16} />
                  </button>
                </div>
              ),
            )}
          </section>
        ))}
      </div>

      <div className="sidebar-rodape">
        <button
          type="button"
          className={`item-nav ${ocupada ? "voz-ligada" : ""}`}
          role="switch"
          aria-checked={ocupada}
          disabled={vozTravada}
          onClick={() => void ligar(!ocupada)}
        >
          {ocupada ? <Mic size={17} /> : <MicOff size={17} />}
          <span>{rotuloDaVoz(voz)}</span>
          <span className="voz-acao">{ocupada ? "Desligar" : "Ligar"}</span>
        </button>
        <button
          type="button"
          className={`item-nav ${tela === "ajustes" ? "ativo" : ""}`}
          onClick={props.aoAjustes}
        >
          <Settings size={17} /> Configurações <kbd>Ctrl ,</kbd>
        </button>
        <StatusCerebro saude={props.saude} conexao={props.estadoConexao} />
      </div>

      <div className="alca-redimensionar" onMouseDown={arrastar} aria-hidden="true" />

      {menu && (
        <Menu
          x={menu.x}
          y={menu.y}
          aoFechar={() => setMenu(null)}
          itens={[
            { rotulo: "Renomear", icone: <Pencil size={15} />, acao: () => setEditando(menu.conversa.id) },
            menu.conversa.fixada
              ? {
                  rotulo: "Desafixar",
                  icone: <PinOff size={15} />,
                  acao: () => props.aoMudar(menu.conversa.id, { fixada: false }),
                }
              : {
                  rotulo: "Fixar",
                  icone: <Pin size={15} />,
                  acao: () => props.aoMudar(menu.conversa.id, { fixada: true }),
                },
            { rotulo: "Mover para projeto…", icone: <FolderInput size={15} />, acao: () => setMover(menu.conversa) },
            {
              rotulo: "Arquivar",
              icone: <Archive size={15} />,
              acao: () => props.aoMudar(menu.conversa.id, { arquivada: true }),
            },
            { rotulo: "Excluir", icone: <Trash2 size={15} />, perigo: true, acao: () => setExcluir(menu.conversa) },
          ]}
        />
      )}

      {mover && (
        <MoverParaProjeto
          atual={mover.projeto_id ?? null}
          aoFechar={() => setMover(null)}
          aoEscolher={(projeto_id) => {
            props.aoMudar(mover.id, { projeto_id });
            setMover(null);
          }}
        />
      )}

      {excluir && (
        <Modal
          titulo="Excluir conversa?"
          aoFechar={() => setExcluir(null)}
          acoes={
            <>
              <button type="button" className="botao" onClick={() => setExcluir(null)} autoFocus>
                Cancelar
              </button>
              <button
                type="button"
                className="botao perigo"
                onClick={() => {
                  props.aoExcluir(excluir.id);
                  setExcluir(null);
                }}
              >
                Excluir
              </button>
            </>
          }
        >
          <p>
            "{excluir.titulo}" e todas as mensagens dela serão apagadas de vez. A memória de longo prazo
            (o que o Brakion sabe sobre você) não é afetada.
          </p>
        </Modal>
      )}
    </aside>
  );
}

function CampoRenomear({ inicial, aoSalvar }: { inicial: string; aoSalvar: (titulo: string) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.focus();
    ref.current?.select();
  }, []);
  return (
    <input
      ref={ref}
      className="campo-renomear"
      defaultValue={inicial}
      maxLength={120}
      aria-label="Novo nome da conversa"
      onBlur={(e) => aoSalvar(e.currentTarget.value.trim())}
      onKeyDown={(e) => {
        if (e.key === "Enter") aoSalvar(e.currentTarget.value.trim());
        if (e.key === "Escape") aoSalvar(inicial);
      }}
    />
  );
}
