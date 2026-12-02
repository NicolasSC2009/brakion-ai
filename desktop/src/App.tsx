import { useEffect, useRef, useState } from "react";
import { BarraTitulo } from "./components/BarraTitulo";
import { CodeView } from "./code/CodeView";
import { Busca } from "./components/Busca";
import type { ComposerRef } from "./components/Composer";
import { Conversa } from "./components/Conversa";
import { Avisos, ConfirmarAcao } from "./components/Dialogos";
import { Home } from "./components/Home";
import { Memoria } from "./components/Memoria";
import { Sidebar, type Tela } from "./components/Sidebar";
import { useSpike } from "./lib/useSpike";
import "./app.css";

export function App() {
  const spike = useSpike();
  const [tela, setTela] = useState<Tela>("chat");
  const [buscando, setBuscando] = useState(false);
  const [recolhida, setRecolhida] = useState(() => localStorage.getItem("spike.recolhida") === "1");
  const composer = useRef<ComposerRef>(null);

  useEffect(() => localStorage.setItem("spike.recolhida", recolhida ? "1" : "0"), [recolhida]);

  const [codeVisitado, setCodeVisitado] = useState(false);
  // No CODE a barra lateral se recolhe sozinha (o editor precisa do espaço); dá para reabrir.
  const [lateralNoCode, setLateralNoCode] = useState(false);
  const abrirCode = () => {
    setCodeVisitado(true);
    setTela("code");
  };

  const novaConversa = () => {
    spike.novaConversa();
    setTela("chat");
    requestAnimationFrame(() => composer.current?.focar());
  };

  // Atalhos documentados em docs/SPIKE_PROGRESS.md
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        novaConversa();
      } else if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "c") {
        e.preventDefault();
        abrirCode();
      } else if (e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setBuscando(true);
      }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  });

  const desconectado = spike.estadoConexao !== "conectado";
  const titulo =
    tela === "code"
      ? "Spike CODE · Spike.AI"
      : tela === "memoria"
        ? "Memória · Spike.AI"
        : spike.conversaAtiva ? `${spike.conversaAtiva.titulo} · Spike.AI` : "Spike.AI";

  useEffect(() => {
    document.title = titulo;
  }, [titulo]);

  const propsComposer = {
    composer,
    desativado: desconectado,
    aoEnviar: spike.enviar,
    aoParar: spike.cancelar,
  };

  return (
    <div className="app">
      <Sidebar
        conversas={spike.conversas}
        ativa={spike.ativa}
        tela={tela}
        recolhida={tela === "code" ? !lateralNoCode : recolhida}
        saude={spike.saude}
        estadoConexao={spike.estadoConexao}
        aoAlternar={() => (tela === "code" ? setLateralNoCode((v) => !v) : setRecolhida((r) => !r))}
        aoNova={novaConversa}
        aoProcurar={() => setBuscando(true)}
        aoMemoria={() => setTela("memoria")}
        aoCode={abrirCode}
        aoAbrir={(id) => {
          setTela("chat");
          void spike.abrir(id);
        }}
        aoMudar={(id, mudanca) => void spike.mudarConversa(id, mudanca)}
        aoExcluir={(id) => void spike.excluirConversa(id)}
      />
      <main className="principal">
        <BarraTitulo
          titulo={tela === "chat" ? (spike.conversaAtiva?.titulo ?? "") : tela === "code" ? "Spike CODE" : "Memória"}
        />
        {/* O CODE fica montado depois da 1ª visita: abas, edições e terminal não se perdem. */}
        {codeVisitado && (
          <div className="tela-code" style={{ display: tela === "code" ? "flex" : "none" }}>
            <CodeView avisar={spike.avisar} />
          </div>
        )}
        {tela === "code" ? null : tela === "memoria" ? (
          <Memoria avisar={spike.avisar} />
        ) : spike.ativa === null && spike.mensagens.length === 0 && spike.geracao === null ? (
          <Home gerando={false} {...propsComposer} />
        ) : (
          <Conversa
            mensagens={spike.mensagens}
            carregando={spike.carregando}
            geracao={spike.geracao}
            conversaId={spike.ativa}
            {...propsComposer}
          />
        )}
      </main>

      {buscando && (
        <Busca
          aoFechar={() => setBuscando(false)}
          aoAbrirConversa={(id) => {
            setTela("chat");
            void spike.abrir(id);
          }}
          aoAbrirMemoria={() => setTela("memoria")}
        />
      )}
      {spike.confirmacao && (
        <ConfirmarAcao pedido={spike.confirmacao} aoResponder={spike.responderConfirmacao} />
      )}
      <Avisos avisos={spike.avisos} aoFechar={spike.fecharAviso} />
    </div>
  );
}
