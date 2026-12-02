import { FileSearch } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { apiCode } from "../api/cliente";
import "../components/busca.css";

/** Ctrl+P: abre um arquivo do projeto pelo nome. */
export function AbrirRapido({
  workspaceId,
  aoAbrir,
  aoFechar,
}: {
  workspaceId: string;
  aoAbrir: (caminho: string) => void;
  aoFechar: () => void;
}) {
  const [termo, setTermo] = useState("");
  const [nomes, setNomes] = useState<string[]>([]);
  const [selecionado, setSelecionado] = useState(0);
  const campo = useRef<HTMLInputElement>(null);
  useEffect(() => campo.current?.focus(), []);

  useEffect(() => {
    let atual = true;
    const t = setTimeout(() => {
      if (!termo.trim()) return setNomes([]);
      apiCode
        .buscar(workspaceId, termo)
        .then((r) => {
          if (!atual) return;
          setNomes(r);
          setSelecionado(0);
        })
        .catch(() => undefined);
    }, 120);
    return () => {
      atual = false;
      clearTimeout(t);
    };
  }, [workspaceId, termo]);

  const abrir = (caminho: string | undefined) => {
    if (!caminho) return;
    aoFechar();
    aoAbrir(caminho);
  };

  return (
    <div className="modal-fundo" onMouseDown={(e) => e.target === e.currentTarget && aoFechar()}>
      <div className="busca" role="dialog" aria-label="Abrir arquivo">
        <label className="busca-campo">
          <FileSearch size={18} />
          <input
            ref={campo}
            className="selecionavel"
            value={termo}
            placeholder="Nome do arquivo"
            onChange={(e) => setTermo(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") aoFechar();
              if (e.key === "ArrowDown") setSelecionado((s) => Math.min(s + 1, nomes.length - 1));
              if (e.key === "ArrowUp") setSelecionado((s) => Math.max(s - 1, 0));
              if (e.key === "Enter") {
                e.preventDefault();
                abrir(nomes[selecionado]);
              }
            }}
          />
          <kbd>Esc</kbd>
        </label>
        <div className="busca-resultados">
          {nomes.map((n, i) => (
            <button
              key={n}
              type="button"
              className={`busca-item ${i === selecionado ? "selecionado" : ""}`}
              onMouseEnter={() => setSelecionado(i)}
              onClick={() => abrir(n)}
            >
              <span>{n.split("/").pop()}</span>
              <small>{n}</small>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
