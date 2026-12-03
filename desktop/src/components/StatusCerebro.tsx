import { useEffect, useRef, useState } from "react";
import type { EstadoConexao, Saude } from "../api/tipos";
import "./statusCerebro.css";

const NOMES: Record<string, string> = {
  groq: "Groq (gpt-oss)",
  groq_qwen: "Groq (Qwen)",
  gemini: "Gemini",
  ollama: "Ollama (local)",
};

/** Estado real: conexão com o servidor e se há algum cérebro disponível. */
export function situacao(conexao: EstadoConexao, saude: Saude | null) {
  if (conexao !== "conectado") {
    return { cor: "aviso", texto: conexao === "reconectando" ? "Reconectando…" : "Conectando…" };
  }
  if (!saude) return { cor: "aviso", texto: "Verificando…" };
  if (!saude.cerebro.pronto) return { cor: "perigo", texto: "Sem cérebro disponível" };
  return { cor: "sucesso", texto: `${saude.assistente} pronto` };
}

export function StatusCerebro({
  saude,
  conexao,
  compacto,
}: {
  saude: Saude | null;
  conexao: EstadoConexao;
  compacto?: boolean;
}) {
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { cor, texto } = situacao(conexao, saude);

  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setAberto(false);
    window.addEventListener("mousedown", fora);
    return () => window.removeEventListener("mousedown", fora);
  }, [aberto]);

  return (
    <div className="status" ref={ref}>
      <button
        type="button"
        className={`status-botao ${compacto ? "compacto" : ""}`}
        onClick={() => setAberto((a) => !a)}
        aria-label={`Estado: ${texto}`}
        aria-expanded={aberto}
      >
        <span className={`ponto ${cor}`} />
        {!compacto && <span>{texto}</span>}
      </button>
      {aberto && (
        <div className="status-painel" role="dialog" aria-label="Estado do Brakion.AI">
          <h4>Estado do sistema</h4>
          <Linha rotulo="Servidor local" ok={conexao === "conectado"} valor={conexao === "conectado" ? "conectado" : conexao} />
          {saude ? (
            <>
              <h5>Cérebro (em ordem de tentativa)</h5>
              {saude.cerebro.provedores.map((p) => (
                <Linha
                  key={p.nome}
                  rotulo={NOMES[p.nome] ?? p.nome}
                  ok={p.disponivel && !p.descansando}
                  aviso={p.descansando}
                  valor={!p.disponivel ? "sem chave" : p.descansando ? "descansando" : "disponível"}
                />
              ))}
              {saude.cerebro.ultimo && <p className="nota">Última resposta: {NOMES[saude.cerebro.ultimo] ?? saude.cerebro.ultimo}</p>}
              <h5>Recursos</h5>
              <Linha rotulo="Ferramentas" ok valor={`${saude.ferramentas} habilidades`} />
              <Linha
                rotulo="Memória"
                ok={saude.memoria.disponivel}
                valor={saude.memoria.disponivel ? `${saude.memoria.fatos} fatos` : "indisponível"}
              />
              <Linha
                rotulo="Voz"
                ok={saude.voz.situacao === "ligada"}
                aviso={saude.voz.situacao !== "erro"}
                valor={saude.voz.situacao}
              />
              <p className="nota">Versão {saude.versao}</p>
            </>
          ) : (
            <p className="nota">Sem informações do servidor ainda.</p>
          )}
        </div>
      )}
    </div>
  );
}

function Linha({ rotulo, valor, ok, aviso }: { rotulo: string; valor: string; ok: boolean; aviso?: boolean }) {
  return (
    <div className="status-linha">
      <span className={`ponto ${ok ? "sucesso" : aviso ? "aviso" : "perigo"}`} />
      <span>{rotulo}</span>
      <span className="valor">{valor}</span>
    </div>
  );
}
