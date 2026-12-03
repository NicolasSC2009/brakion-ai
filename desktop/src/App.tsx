import { useCallback, useEffect, useRef, useState } from "react";
import { BarraTitulo } from "./components/BarraTitulo";
import { BarraVoz } from "./components/BarraVoz";
import { CodeView } from "./code/CodeView";
import { Busca } from "./components/Busca";
import type { ComposerRef } from "./components/Composer";
import { Configuracoes, SECOES, type Secao } from "./components/Configuracoes";
import { Conversa } from "./components/Conversa";
import { Avisos, ConfirmarAcao } from "./components/Dialogos";
import { Home } from "./components/Home";
import { Memoria } from "./components/Memoria";
import { type Comando, Paleta } from "./components/Paleta";
import { Projetos } from "./components/Projetos";
import { Sidebar, type Tela } from "./components/Sidebar";
import { CHAVE_ULTIMO } from "./code/useCodigo";
import { ProvedorPrefs, usePreferencias } from "./lib/prefs";
import { useSpike } from "./lib/useSpike";
import { useVoz } from "./lib/useVoz";
import "./app.css";

export function App() {
  const spike = useSpike();
  const [tela, setTela] = useState<Tela>("chat");
  const { avisar } = spike;
  const falhou = useCallback((texto: string) => avisar("erro", texto), [avisar]);
  const { prefs, mudar: mudarPrefs } = usePreferencias(spike.estadoConexao, falhou);
  const controleVoz = useVoz(spike.estadoConexao, falhou);
  const [buscando, setBuscando] = useState(false);
  const [paleta, setPaleta] = useState(false);
  const [projeto, setProjeto] = useState<number | null>(null);
  const [secao, setSecao] = useState<Secao>("Aparência");
  const [recolhida, setRecolhida] = useState(() => localStorage.getItem("spike.recolhida") === "1");
  const composer = useRef<ComposerRef>(null);

  useEffect(() => localStorage.setItem("spike.recolhida", recolhida ? "1" : "0"), [recolhida]);

  const [codeVisitado, setCodeVisitado] = useState(false);
  // No CODE a barra lateral se recolhe sozinha (o editor precisa do espaço); dá para reabrir.
  const [lateralNoCode, setLateralNoCode] = useState(false);
  const [pedidoCode, setPedidoCode] = useState<{ caminho: string } | null>(null);
  const abrirCode = (caminho?: string) => {
    if (caminho && codeVisitado) setPedidoCode({ caminho });
    else if (caminho) localStorage.setItem(CHAVE_ULTIMO, caminho); // a 1ª visita já reabre o último
    setCodeVisitado(true);
    setTela("code");
  };
  const abrirConversa = (id: number) => {
    setTela("chat");
    void spike.abrir(id);
  };
  const abrirAjustes = (s: Secao = secao) => {
    setSecao(s);
    setTela("ajustes");
  };
  const abrirProjetos = (id: number | null = null) => {
    setProjeto(id);
    setTela("projetos");
  };
  const alternarLateral = () => (tela === "code" ? setLateralNoCode((v) => !v) : setRecolhida((r) => !r));

  const novaConversa = (doProjeto: Parameters<typeof spike.novaConversa>[0] = null) => {
    spike.novaConversa(doProjeto);
    setTela("chat");
    requestAnimationFrame(() => composer.current?.focar());
  };

  const comandos: Comando[] = [
    { nome: "Nova conversa", atalho: "Ctrl+N", acao: () => novaConversa() },
    { nome: "Procurar conversas e memória", atalho: "Ctrl+K", acao: () => setBuscando(true) },
    { nome: "Abrir Brakion CODE", atalho: "Ctrl+Shift+C", acao: () => abrirCode() },
    { nome: "Abrir projetos", acao: () => abrirProjetos() },
    { nome: "Abrir memória", acao: () => setTela("memoria") },
    controleVoz.ocupada
      ? { nome: "Desligar a voz", acao: () => void controleVoz.ligar(false) }
      : { nome: "Ligar a voz", acao: () => void controleVoz.ligar(true) },
    ...(controleVoz.voz?.situacao === "ligada"
      ? [{ nome: "Falar agora", acao: () => void controleVoz.comando("falar") }]
      : []),
    { nome: "Mostrar ou recolher a barra lateral", acao: alternarLateral },
    ...SECOES.map((s) => ({
      nome: `Configurações: ${s}`,
      atalho: s === "Aparência" ? "Ctrl+," : undefined,
      acao: () => abrirAjustes(s),
    })),
  ];

  // Atalhos documentados em docs/SPIKE_PROGRESS.md
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        novaConversa();
      } else if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "c") {
        e.preventDefault();
        abrirCode();
      } else if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "p") {
        e.preventDefault();
        setPaleta(true);
      } else if (e.ctrlKey && e.key === ",") {
        e.preventDefault();
        abrirAjustes();
      } else if (e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setBuscando(true);
      }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  });

  const desconectado = spike.estadoConexao !== "conectado";
  const nomeDaTela = { chat: "", code: "Brakion CODE", memoria: "Memória", projetos: "Projetos", ajustes: "Configurações" }[tela];
  const tituloBarra =
    nomeDaTela || (spike.conversaAtiva?.titulo ?? (spike.projetoNovo ? `Nova conversa em ${spike.projetoNovo.nome}` : ""));
  const titulo = tituloBarra ? `${tituloBarra} · Brakion.AI` : "Brakion.AI";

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
    <ProvedorPrefs valor={prefs}>
    <div className="app">
      <Sidebar
        conversas={spike.conversas}
        ativa={spike.ativa}
        tela={tela}
        recolhida={tela === "code" ? !lateralNoCode : recolhida}
        saude={spike.saude}
        estadoConexao={spike.estadoConexao}
        controleVoz={controleVoz}
        aoAlternar={alternarLateral}
        aoNova={() => novaConversa()}
        aoProcurar={() => setBuscando(true)}
        aoMemoria={() => setTela("memoria")}
        aoCode={() => abrirCode()}
        aoProjetos={() => abrirProjetos()}
        aoAjustes={() => abrirAjustes()}
        aoAbrir={abrirConversa}
        aoMudar={(id, mudanca) => void spike.mudarConversa(id, mudanca)}
        aoExcluir={(id) => void spike.excluirConversa(id)}
      />
      <main className="principal">
        <BarraTitulo titulo={tituloBarra} />
        <BarraVoz controle={controleVoz} />
        {/* O CODE fica montado depois da 1ª visita: abas, edições e terminal não se perdem. */}
        {codeVisitado && (
          <div className="tela-code" style={{ display: tela === "code" ? "flex" : "none" }}>
            <CodeView avisar={spike.avisar} visivel={tela === "code"} pedido={pedidoCode} conexao={spike.estadoConexao} />
          </div>
        )}
        {tela === "code" ? null : tela === "memoria" ? (
          <Memoria avisar={spike.avisar} />
        ) : tela === "projetos" ? (
          <Projetos
            aberto={projeto}
            aoAbrir={setProjeto}
            aoConversa={abrirConversa}
            aoNovaConversa={novaConversa}
            aoCode={abrirCode}
            aoMudou={() => void spike.recarregarConversas()}
            avisar={spike.avisar}
          />
        ) : tela === "ajustes" ? (
          <Configuracoes
            secao={secao}
            aoSecao={setSecao}
            prefs={prefs}
            mudarPrefs={mudarPrefs}
            controleVoz={controleVoz}
            saude={spike.saude}
            avisar={spike.avisar}
            aoRestaurar={(c) => {
              spike.upsertConversa(c);
              spike.avisar("sucesso", "Conversa restaurada.");
            }}
          />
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
          aoAbrirConversa={abrirConversa}
          aoAbrirMemoria={() => setTela("memoria")}
        />
      )}
      {paleta && <Paleta comandos={comandos} aoFechar={() => setPaleta(false)} />}
      {spike.confirmacao && (
        <ConfirmarAcao pedido={spike.confirmacao} aoResponder={spike.responderConfirmacao} />
      )}
      <Avisos avisos={spike.avisos} aoFechar={spike.fecharAviso} />
    </div>
    </ProvedorPrefs>
  );
}
