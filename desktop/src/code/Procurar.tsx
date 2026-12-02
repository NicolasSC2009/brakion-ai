import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { apiCode } from "../api/cliente";
import type { Ocorrencia } from "../api/tipos";
import type { Codigo } from "./useCodigo";

/** Procura um texto em todos os arquivos do projeto (Ctrl+Shift+F). */
export function Procurar({ codigo, foco }: { codigo: Codigo; foco: number }) {
  const id = codigo.workspace?.id;
  const [termo, setTermo] = useState("");
  const [achados, setAchados] = useState<Ocorrencia[] | null>(null);
  const campo = useRef<HTMLInputElement>(null);

  useEffect(() => {
    campo.current?.focus();
    campo.current?.select();
  }, [foco]);

  useEffect(() => {
    if (!id || termo.trim().length < 2) {
      setAchados(null);
      return;
    }
    let atual = true;
    const t = setTimeout(() => {
      apiCode
        .buscarTexto(id, termo)
        .then((r) => atual && setAchados(r))
        .catch(() => atual && setAchados([]));
    }, 250);
    return () => {
      atual = false;
      clearTimeout(t);
    };
  }, [id, termo]);

  const porArquivo = new Map<string, Ocorrencia[]>();
  for (const a of achados ?? []) porArquivo.set(a.caminho, [...(porArquivo.get(a.caminho) ?? []), a]);

  return (
    <div className="lateral-painel">
      <label className="lateral-campo">
        <Search size={14} />
        <input
          ref={campo}
          className="selecionavel"
          value={termo}
          placeholder="Procurar no projeto"
          aria-label="Procurar no projeto"
          onChange={(e) => setTermo(e.target.value)}
        />
      </label>
      <div className="lateral-lista">
        {achados !== null && (
          <p className="lateral-nota">
            {achados.length === 0
              ? "Nada encontrado."
              : `${achados.length >= 40 ? "Primeiras 40" : achados.length} em ${porArquivo.size} ${porArquivo.size === 1 ? "arquivo" : "arquivos"}`}
          </p>
        )}
        {[...porArquivo].map(([caminho, linhas]) => (
          <section key={caminho}>
            <h4 title={caminho}>{caminho}</h4>
            {linhas.map((o) => (
              <button
                key={o.linha}
                type="button"
                title={o.texto}
                onClick={() => void codigo.abrirArquivo(caminho, o.linha)}
              >
                <small>{o.linha}</small>
                <span>{o.texto}</span>
              </button>
            ))}
          </section>
        ))}
      </div>
    </div>
  );
}
