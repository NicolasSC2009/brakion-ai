import { Brain, MessageSquare, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/cliente";
import type { ResultadoBusca } from "../api/tipos";
import { horaCurta } from "../lib/tempo";
import "./busca.css";

/** Pesquisa global (Ctrl+K): conversas (títulos e mensagens) e memória. */
export function Busca({
  aoFechar,
  aoAbrirConversa,
  aoAbrirMemoria,
}: {
  aoFechar: () => void;
  aoAbrirConversa: (id: number) => void;
  aoAbrirMemoria: () => void;
}) {
  const [termo, setTermo] = useState("");
  const [resultado, setResultado] = useState<ResultadoBusca | null>(null);
  const [selecionado, setSelecionado] = useState(0);
  const campo = useRef<HTMLInputElement>(null);

  useEffect(() => campo.current?.focus(), []);

  useEffect(() => {
    if (termo.trim().length < 2) {
      setResultado(null);
      return;
    }
    let atual = true;
    const t = setTimeout(async () => {
      try {
        const r = await api.buscar(termo);
        if (atual) {
          setResultado(r);
          setSelecionado(0);
        }
      } catch {
        if (atual) setResultado({ conversas: [], memoria: [] });
      }
    }, 180);
    return () => {
      atual = false;
      clearTimeout(t);
    };
  }, [termo]);

  const itens = [
    ...(resultado?.conversas ?? []).map((c) => ({ chave: `c${c.id}`, abrir: () => aoAbrirConversa(c.id) })),
    ...(resultado?.memoria ?? []).map((f) => ({ chave: `m${f.id}`, abrir: aoAbrirMemoria })),
  ];

  return (
    <div className="modal-fundo" onMouseDown={(e) => e.target === e.currentTarget && aoFechar()}>
      <div className="busca" role="dialog" aria-label="Procurar">
        <label className="busca-campo">
          <Search size={18} />
          <input
            ref={campo}
            className="selecionavel"
            value={termo}
            placeholder="Procurar conversas e memória…"
            onChange={(e) => setTermo(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") aoFechar();
              if (e.key === "ArrowDown") setSelecionado((s) => Math.min(s + 1, itens.length - 1));
              if (e.key === "ArrowUp") setSelecionado((s) => Math.max(s - 1, 0));
              if (e.key === "Enter" && itens[selecionado]) {
                itens[selecionado].abrir();
                aoFechar();
              }
            }}
          />
          <kbd>Esc</kbd>
        </label>
        <div className="busca-resultados">
          {termo.trim().length < 2 && <p className="busca-dica">Digite pelo menos 2 letras.</p>}
          {resultado && itens.length === 0 && <p className="busca-dica">Nada encontrado para "{termo}".</p>}
          {resultado && resultado.conversas.length > 0 && <h4>Conversas</h4>}
          {resultado?.conversas.map((c, i) => (
            <button
              key={c.id}
              type="button"
              className={`busca-item ${selecionado === i ? "selecionado" : ""}`}
              onMouseEnter={() => setSelecionado(i)}
              onClick={() => {
                aoAbrirConversa(c.id);
                aoFechar();
              }}
            >
              <MessageSquare size={15} />
              <span>{c.titulo}</span>
              <small>{horaCurta(c.atualizada)}</small>
            </button>
          ))}
          {resultado && resultado.memoria.length > 0 && <h4>Memória</h4>}
          {resultado?.memoria.map((f, j) => {
            const i = (resultado?.conversas.length ?? 0) + j;
            return (
              <button
                key={f.id}
                type="button"
                className={`busca-item ${selecionado === i ? "selecionado" : ""}`}
                onMouseEnter={() => setSelecionado(i)}
                onClick={() => {
                  aoAbrirMemoria();
                  aoFechar();
                }}
              >
                <Brain size={15} />
                <span>{f.texto}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
