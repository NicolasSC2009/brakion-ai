import { Command } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { filtrarComandos } from "../lib/comandos";
import "./busca.css";

export interface Comando {
  nome: string;
  atalho?: string;
  acao: () => void;
}

/** Paleta de comandos (Ctrl+Shift+P): tudo o que o app faz, pelo teclado. */
export function Paleta({ comandos, aoFechar }: { comandos: Comando[]; aoFechar: () => void }) {
  const [termo, setTermo] = useState("");
  const [selecionado, setSelecionado] = useState(0);
  const campo = useRef<HTMLInputElement>(null);
  useEffect(() => campo.current?.focus(), []);

  const visiveis = filtrarComandos(comandos, termo);
  const executar = (c: Comando | undefined) => {
    if (!c) return;
    aoFechar();
    c.acao();
  };

  return (
    <div className="modal-fundo" onMouseDown={(e) => e.target === e.currentTarget && aoFechar()}>
      <div className="busca" role="dialog" aria-label="Paleta de comandos">
        <label className="busca-campo">
          <Command size={18} />
          <input
            ref={campo}
            className="selecionavel"
            value={termo}
            placeholder="O que você quer fazer?"
            onChange={(e) => {
              setTermo(e.target.value);
              setSelecionado(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") aoFechar();
              if (e.key === "ArrowDown") setSelecionado((s) => Math.min(s + 1, visiveis.length - 1));
              if (e.key === "ArrowUp") setSelecionado((s) => Math.max(s - 1, 0));
              if (e.key === "Enter") {
                e.preventDefault();
                executar(visiveis[selecionado]);
              }
            }}
          />
          <kbd>Esc</kbd>
        </label>
        <div className="busca-resultados">
          {visiveis.length === 0 && <p className="busca-dica">Nenhum comando com "{termo}".</p>}
          {visiveis.map((c, i) => (
            <button
              key={c.nome}
              type="button"
              ref={(el) => {
                if (i === selecionado) el?.scrollIntoView({ block: "nearest" });
              }}
              className={`busca-item ${i === selecionado ? "selecionado" : ""}`}
              onMouseEnter={() => setSelecionado(i)}
              onClick={() => executar(c)}
            >
              <span>{c.nome}</span>
              {c.atalho && <small>{c.atalho}</small>}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
