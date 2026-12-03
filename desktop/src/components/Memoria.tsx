import { Brain, Plus, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/cliente";
import type { Fato } from "../api/tipos";
import { Modal } from "./ui";
import "./memoria.css";

/** A memória de longo prazo REAL (fatos em data/jarvis.db), a mesma que a voz usa. */
export function Memoria({ avisar }: { avisar: (tipo: "sucesso" | "erro", texto: string) => void }) {
  const [fatos, setFatos] = useState<Fato[] | null>(null);
  const [filtro, setFiltro] = useState("");
  const [novo, setNovo] = useState("");
  const [esquecer, setEsquecer] = useState<Fato | null>(null);

  const carregar = useCallback(async () => {
    try {
      setFatos(await api.memoria());
    } catch (erro) {
      avisar("erro", `Não consegui ler a memória: ${(erro as Error).message}`);
      setFatos([]);
    }
  }, [avisar]);

  useEffect(() => void carregar(), [carregar]);

  const visiveis = (fatos ?? []).filter((f) => f.texto.toLowerCase().includes(filtro.toLowerCase()));

  return (
    <div className="memoria">
      <div className="memoria-coluna">
        <header>
          <h1>
            <Brain size={22} /> Memória
          </h1>
          <p>
            O que o Brakion sabe sobre você e usa em todas as conversas, por voz ou aqui. É a mesma memória
            de quando você diz "lembra que…". O histórico das conversas fica à parte, na barra lateral.
          </p>
        </header>

        <form
          className="memoria-novo"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!novo.trim()) return;
            try {
              await api.lembrar(novo.trim());
              setNovo("");
              avisar("sucesso", "Guardado na memória.");
              void carregar();
            } catch (erro) {
              avisar("erro", `Não consegui guardar: ${(erro as Error).message}`);
            }
          }}
        >
          <input
            className="selecionavel"
            value={novo}
            maxLength={500}
            placeholder="Acrescentar algo, ex.: meu time é o Criciúma"
            aria-label="Novo fato para a memória"
            onChange={(e) => setNovo(e.target.value)}
          />
          <button type="submit" className="botao primario" disabled={!novo.trim()}>
            <Plus size={16} /> Lembrar
          </button>
        </form>

        <label className="memoria-filtro">
          <Search size={15} />
          <input
            value={filtro}
            placeholder="Filtrar"
            aria-label="Filtrar memória"
            onChange={(e) => setFiltro(e.target.value)}
          />
        </label>

        {fatos === null ? (
          <p className="memoria-vazia">Carregando…</p>
        ) : visiveis.length === 0 ? (
          <p className="memoria-vazia">
            {fatos.length === 0 ? "Nada guardado ainda." : "Nada combina com o filtro."}
          </p>
        ) : (
          <ul className="memoria-lista">
            {visiveis.map((fato) => (
              <li key={fato.id}>
                <span className="selecionavel">{fato.texto}</span>
                <button type="button" aria-label={`Esquecer: ${fato.texto}`} onClick={() => setEsquecer(fato)}>
                  <Trash2 size={15} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {esquecer && (
        <Modal
          titulo="Esquecer isto?"
          aoFechar={() => setEsquecer(null)}
          acoes={
            <>
              <button type="button" className="botao" onClick={() => setEsquecer(null)} autoFocus>
                Cancelar
              </button>
              <button
                type="button"
                className="botao perigo"
                onClick={async () => {
                  const alvo = esquecer;
                  setEsquecer(null);
                  try {
                    await api.esquecer(alvo.id);
                    avisar("sucesso", "Esquecido.");
                    void carregar();
                  } catch (erro) {
                    avisar("erro", `Não consegui esquecer: ${(erro as Error).message}`);
                  }
                }}
              >
                Esquecer
              </button>
            </>
          }
        >
          <p>"{esquecer.texto}" sai da memória do Brakion, também na voz.</p>
        </Modal>
      )}
    </div>
  );
}
