import { FitAddon } from "@xterm/addon-fit";
import { Terminal as XTerm } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { MessageSquareShare, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { apiCode, token } from "../api/cliente";
import type { Shell } from "../api/tipos";
import { BotaoIcone } from "../components/ui";
import { usePrefs } from "../lib/prefs";
import { lerTerminal, registrarTerminal } from "./terminalAtivo";

/** Terminal de verdade (PowerShell/CMD) na pasta do projeto. Quem digita é você. */
export function Terminal({
  workspaceId,
  aoMandarAoChat,
}: {
  workspaceId: string;
  aoMandarAoChat: (saida: string) => void;
}) {
  const caixa = useRef<HTMLDivElement>(null);
  const [shells, setShells] = useState<Shell[]>([]);
  const [shell, setShell] = useState<string>(usePrefs().code_shell);
  const [sessao, setSessao] = useState(0); // muda para reiniciar
  const [situacao, setSituacao] = useState("Conectando…");

  useEffect(() => {
    apiCode.shells().then(setShells).catch(() => setShells([]));
  }, []);

  useEffect(() => {
    if (!caixa.current) return;
    const termo = new XTerm({
      fontFamily: "Cascadia Code, JetBrains Mono, Consolas, monospace",
      fontSize: 13,
      cursorBlink: true,
      theme: {
        background: "#0B0F17",
        foreground: "#E2E8F0",
        cursor: "#38BDF8",
        selectionBackground: "#6366F155",
        black: "#131926",
        blue: "#6366F1",
        cyan: "#38BDF8",
        green: "#34D399",
        yellow: "#FBBF24",
        red: "#F87171",
      },
    });
    const ajuste = new FitAddon();
    termo.loadAddon(ajuste);
    termo.open(caixa.current);
    ajuste.fit();

    const protocolo = location.protocol === "https:" ? "wss:" : "ws:";
    let soltar: () => void = () => undefined;
    const ws = new WebSocket(`${protocolo}//${location.host}/ws/terminal`);
    ws.onopen = () =>
      ws.send(JSON.stringify({ tipo: "autenticar", token: token(), workspace: workspaceId, shell, cols: termo.cols, rows: termo.rows }));
    ws.onmessage = (m) => {
      const e = JSON.parse(m.data);
      if (e.tipo === "pronto") {
        setSituacao(`${e.shell} em ${e.pasta}`);
        soltar = registrarTerminal({
          escrever: (texto) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify({ tipo: "entrada", dados: texto })),
          focar: () => termo.focus(),
          ler: (linhas) => {
            const b = termo.buffer.active;
            const textos: string[] = [];
            for (let i = 0; i < b.length; i++) textos.push(b.getLine(i)?.translateToString(true) ?? "");
            return textos.join("\n").trimEnd().split("\n").slice(-linhas).join("\n").slice(-8000);
          },
        });
      }
      if (e.tipo === "saida") termo.write(e.dados);
      if (e.tipo === "saiu") {
        termo.write("\r\n\x1b[90m[o terminal fechou; clique em reiniciar]\x1b[0m\r\n");
        setSituacao("Encerrado");
      }
    };
    ws.onclose = () => setSituacao((s) => (s === "Encerrado" ? s : "Desconectado"));
    const entrada = termo.onData((dados) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify({ tipo: "entrada", dados })));
    const observador = new ResizeObserver(() => {
      try {
        ajuste.fit();
        if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ tipo: "tamanho", cols: termo.cols, rows: termo.rows }));
      } catch {
        /* painel escondido: ajusta quando voltar */
      }
    });
    observador.observe(caixa.current);
    return () => {
      soltar();
      observador.disconnect();
      entrada.dispose();
      ws.close();
      termo.dispose();
    };
  }, [workspaceId, shell, sessao]);

  return (
    <div className="terminal">
      <div className="painel-topo">
        <span title={situacao}>Terminal · {situacao}</span>
        <div>
          {shells.length > 1 && (
            <select value={shell} aria-label="Shell" onChange={(e) => setShell(e.target.value)}>
              {shells.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.nome}
                </option>
              ))}
            </select>
          )}
          <BotaoIcone
            dica="Mandar a saída ao chat"
            onClick={() => {
              const saida = lerTerminal();
              if (saida) aoMandarAoChat(saida);
            }}
          >
            <MessageSquareShare size={14} />
          </BotaoIcone>
          <BotaoIcone dica="Reiniciar terminal" onClick={() => setSessao((n) => n + 1)}>
            <RotateCcw size={14} />
          </BotaoIcone>
        </div>
      </div>
      <div className="terminal-caixa" ref={caixa} />
    </div>
  );
}
