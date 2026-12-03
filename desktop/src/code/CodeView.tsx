import { DiffEditor } from "@monaco-editor/react";
import { FileDiff, Files, FolderClosed, GitBranch, Globe, MessageSquare, PanelBottom, PanelLeft, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { EstadoConexao } from "../api/tipos";
import { BotaoIcone, Modal } from "../components/ui";
import { usePrefs } from "../lib/prefs";
import { AbrirProjeto } from "./AbrirProjeto";
import { AbrirRapido } from "./AbrirRapido";
import { ChatCode } from "./ChatCode";
import { EditorCodigo } from "./EditorCodigo";
import { Explorador } from "./Explorador";
import { Git } from "./Git";
import { Previa } from "./Previa";
import { Procurar } from "./Procurar";
import { Revisao } from "./Revisao";
import { Terminal } from "./Terminal";
import { colarNoTerminal } from "./terminalAtivo";
import { type Codigo, useCodigo } from "./useCodigo";
import "./monaco";
import "./code.css";

type Avisar = (tipo: "sucesso" | "info" | "aviso" | "erro", texto: string) => void;

function usePersistido(chave: string, inicial: number) {
  const [valor, setValor] = useState(() => Number(localStorage.getItem(chave)) || inicial);
  useEffect(() => localStorage.setItem(chave, String(valor)), [chave, valor]);
  return [valor, setValor] as const;
}

/** Alça para arrastar e redimensionar um painel. */
function Divisor({
  direcao,
  aoMover,
}: {
  direcao: "vertical" | "horizontal";
  aoMover: (delta: number) => void;
}) {
  return (
    <div
      className={`divisor ${direcao}`}
      role="separator"
      aria-orientation={direcao}
      onMouseDown={(e) => {
        e.preventDefault();
        let anterior = direcao === "vertical" ? e.clientX : e.clientY;
        const mover = (ev: MouseEvent) => {
          const atual = direcao === "vertical" ? ev.clientX : ev.clientY;
          aoMover(atual - anterior);
          anterior = atual;
        };
        const soltar = () => {
          window.removeEventListener("mousemove", mover);
          window.removeEventListener("mouseup", soltar);
          document.body.style.cursor = "";
        };
        document.body.style.cursor = direcao === "vertical" ? "col-resize" : "row-resize";
        window.addEventListener("mousemove", mover);
        window.addEventListener("mouseup", soltar);
      }}
    />
  );
}

export function CodeView({
  avisar,
  visivel,
  pedido,
  conexao,
}: {
  avisar: Avisar;
  visivel: boolean;
  pedido: { caminho: string } | null;
  conexao: EstadoConexao;
}) {
  const [mostrar, setMostrar] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("spike.code.paineis") ?? "") as { explorador: boolean; chat: boolean; terminal: boolean };
    } catch {
      return { explorador: true, chat: true, terminal: false };
    }
  });
  const base = useCodigo(avisar, conexao, usePrefs().code_modo_padrao);
  const codigo: Codigo = {
    ...base,
    colarComando: (comando) => {
      setMostrar((m) => ({ ...m, terminal: true }));
      colarNoTerminal(comando);
    },
  };
  const [lateral, setLateral] = useState<"arquivos" | "procurar" | "git">("arquivos");
  const [focoBusca, setFocoBusca] = useState(0);
  const [previa, setPrevia] = useState(false);
  const [abrindoRapido, setAbrindoRapido] = useState(false);
  const [paraChat, setParaChat] = useState<{ texto: string } | null>(null);
  // "Abrir no Brakion CODE" vindo de um projeto.
  useEffect(() => {
    if (pedido && pedido.caminho !== codigo.workspace?.raiz) codigo.abrirProjeto(pedido.caminho);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pedido]);
  const [larguraExplorador, setLarguraExplorador] = usePersistido("spike.code.explorador", 220);
  const [larguraChat, setLarguraChat] = usePersistido("spike.code.chat", 340);
  const [alturaTerminal, setAlturaTerminal] = usePersistido("spike.code.terminal", 220);
  const [revisando, setRevisando] = useState(false);

  useEffect(() => localStorage.setItem("spike.code.paineis", JSON.stringify(mostrar)), [mostrar]);
  // Chegaram propostas: abre a revisão. Acabaram: volta ao editor. No meio, não troca a sua tela.
  const temPendentes = codigo.pendentes.length > 0;
  useEffect(() => setRevisando(temPendentes), [temPendentes]);

  // Ctrl+` mostra/esconde o terminal (como no VS Code).
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (visivel && e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "p") {
        e.preventDefault();
        setAbrindoRapido(true);
      }
      if (visivel && e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "f") {
        e.preventDefault();
        setMostrar((m) => ({ ...m, explorador: true }));
        setLateral("procurar");
        setFocoBusca((n) => n + 1);
      }
      if (visivel && e.ctrlKey && e.key === "`") {
        e.preventDefault();
        setMostrar((m) => ({ ...m, terminal: !m.terminal }));
      }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [visivel]);

  if (!codigo.workspace) {
    return <AbrirProjeto abrindo={codigo.abrindo} aoAbrir={codigo.abrirProjeto} aoCriar={(pasta, nome) => void codigo.criarProjeto(pasta, nome)} />;
  }

  const aba = codigo.abaAtiva;
  const sujas = codigo.abas.filter((a) => a.conteudo !== a.salvo).length;
  const alternar = (painel: "explorador" | "chat" | "terminal") => setMostrar((m) => ({ ...m, [painel]: !m[painel] }));

  return (
    <div className="code">
      <div className="code-barra">
        <div className="code-local" title={codigo.workspace.raiz}>
          <FolderClosed size={14} />
          <strong>{codigo.workspace.nome}</strong>
          {aba && <span className="code-arquivo">/ {aba.caminho}</span>}
          {aba && !aba.somenteLeitura && (
            <span className={`estado-salvo ${aba.conteudo !== aba.salvo ? "nao" : ""}`}>
              {aba.conteudo !== aba.salvo ? "não salvo" : "salvo"}
            </span>
          )}
          {sujas > 1 && <span className="estado-salvo nao">{sujas} abas não salvas</span>}
        </div>
        <div className="code-acoes">
          <button
            type="button"
            className={`botao-revisao ${codigo.pendentes.length ? "tem" : ""}`}
            onClick={() => setRevisando((r) => !r)}
            disabled={!revisando && codigo.pendentes.length === 0}
          >
            <FileDiff size={15} /> Revisar alterações
            {codigo.pendentes.length > 0 && <span className="contador">{codigo.pendentes.length}</span>}
          </button>
          <BotaoIcone dica="Prévia do site" onClick={() => setPrevia((p) => !p)} className={previa ? "ligado" : ""}>
            <Globe size={16} />
          </BotaoIcone>
          <BotaoIcone dica="Painel lateral" onClick={() => alternar("explorador")} className={mostrar.explorador ? "ligado" : ""}>
            <PanelLeft size={16} />
          </BotaoIcone>
          <BotaoIcone dica="Terminal (Ctrl+`)" onClick={() => alternar("terminal")} className={mostrar.terminal ? "ligado" : ""}>
            <PanelBottom size={16} />
          </BotaoIcone>
          <BotaoIcone dica="Chat do projeto" onClick={() => alternar("chat")} className={mostrar.chat ? "ligado" : ""}>
            <MessageSquare size={16} />
          </BotaoIcone>
          <BotaoIcone dica="Fechar projeto" onClick={codigo.fecharProjeto}>
            <X size={16} />
          </BotaoIcone>
        </div>
      </div>

      <div className="code-corpo">
        {mostrar.explorador && (
          <>
            <div style={{ width: larguraExplorador }} className="code-painel lateral">
              <div className="lateral-abas" role="tablist" aria-label="Painel lateral">
                {(
                  [
                    ["arquivos", "Arquivos", <Files key="a" size={15} />],
                    ["procurar", "Procurar (Ctrl+Shift+F)", <Search key="p" size={15} />],
                    ["git", "Git", <GitBranch key="g" size={15} />],
                  ] as const
                ).map(([id, nome, icone]) => (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={lateral === id}
                    aria-label={nome}
                    title={nome}
                    onClick={() => {
                      setLateral(id);
                      if (id === "procurar") setFocoBusca((n) => n + 1);
                    }}
                  >
                    {icone}
                    {id === "git" && codigo.git?.git && codigo.git.arquivos.length > 0 && (
                      <small>{codigo.git.arquivos.length}</small>
                    )}
                  </button>
                ))}
              </div>
              {lateral === "arquivos" && <Explorador codigo={codigo} avisar={avisar} />}
              {lateral === "procurar" && <Procurar codigo={codigo} foco={focoBusca} />}
              {lateral === "git" && <Git codigo={codigo} avisar={avisar} />}
            </div>
            <Divisor direcao="vertical" aoMover={(d) => setLarguraExplorador((l) => Math.min(480, Math.max(180, l + d)))} />
          </>
        )}

        <div className="code-centro">
          <div className="code-editor">
            {previa ? (
              <Previa aoFechar={() => setPrevia(false)} />
            ) : codigo.comparacao ? (
              <div className="revisao">
                <div className="revisao-topo">
                  <strong className="comparar-nome">{codigo.comparacao.caminho}</strong>
                  <div className="revisao-acoes">
                    <button type="button" className="botao" onClick={() => void codigo.abrirArquivo(codigo.comparacao!.caminho)}>
                      Abrir arquivo
                    </button>
                    <BotaoIcone dica="Fechar comparação" onClick={codigo.fecharComparacao}>
                      <X size={15} />
                    </BotaoIcone>
                  </div>
                </div>
                <div className="revisao-diff">
                  <DiffEditor
                    key={codigo.comparacao.caminho}
                    original={codigo.comparacao.original}
                    modified={codigo.comparacao.atual}
                    theme="spike"
                    options={{ readOnly: true, minimap: { enabled: false }, fontSize: 13, automaticLayout: true, renderSideBySide: false }}
                  />
                </div>
              </div>
            ) : revisando ? (
              <Revisao codigo={codigo} aoFechar={() => setRevisando(false)} />
            ) : (
              <EditorCodigo codigo={codigo} visivel={visivel} />
            )}
          </div>
          {mostrar.terminal && (
            <>
              <Divisor direcao="horizontal" aoMover={(d) => setAlturaTerminal((a) => Math.min(600, Math.max(120, a - d)))} />
              <div style={{ height: alturaTerminal }} className="code-painel">
                <Terminal
                  workspaceId={codigo.workspace.id}
                  aoMandarAoChat={(saida) => {
                    setMostrar((m) => ({ ...m, chat: true }));
                    setParaChat({ texto: `Saída do terminal:\n\`\`\`\n${saida}\n\`\`\`\nExplique e prepare a correção.` });
                  }}
                />
              </div>
            </>
          )}
        </div>

        {mostrar.chat && (
          <>
            <Divisor direcao="vertical" aoMover={(d) => setLarguraChat((l) => Math.min(640, Math.max(300, l - d)))} />
            <div style={{ width: larguraChat }} className="code-painel">
              <ChatCode codigo={codigo} avisar={avisar} paraChat={paraChat} aoRevisar={() => (setPrevia(false), codigo.fecharComparacao(), setRevisando(true))} />
            </div>
          </>
        )}
      </div>

      {abrindoRapido && (
        <AbrirRapido
          workspaceId={codigo.workspace.id}
          aoAbrir={(c) => {
            setRevisando(false);
            setPrevia(false);
            void codigo.abrirArquivo(c);
          }}
          aoFechar={() => setAbrindoRapido(false)}
        />
      )}
      {codigo.descarte && (
        <Modal
          titulo="Descartar alterações?"
          aoFechar={codigo.fecharDescarte}
          acoes={
            <>
              <button type="button" className="botao" onClick={codigo.fecharDescarte} autoFocus>
                Cancelar
              </button>
              <button
                type="button"
                className="botao perigo"
                onClick={() => {
                  codigo.fecharDescarte();
                  codigo.descarte?.continuar();
                }}
              >
                Descartar
              </button>
            </>
          }
        >
          <p>Há edições não salvas em {codigo.descarte.caminhos.join(", ")}. Se continuar, elas se perdem.</p>
        </Modal>
      )}
    </div>
  );
}
