import { ExternalLink, RotateCw, X } from "lucide-react";
import { useState } from "react";
import { BotaoIcone } from "../components/ui";
import { enderecoLocal } from "./endereco";

/** O site que está rodando no seu PC (npm run dev etc.), dentro do Brakion CODE. */
export function Previa({ aoFechar }: { aoFechar: () => void }) {
  const [texto, setTexto] = useState(() => localStorage.getItem("spike.code.previa") || "http://localhost:5173");
  const [url, setUrl] = useState<string | null>(() => enderecoLocal(texto));
  const [vez, setVez] = useState(0);
  const [erro, setErro] = useState("");

  const ir = () => {
    const local = enderecoLocal(texto);
    if (!local) return setErro("A prévia só abre endereços deste PC (localhost).");
    setErro("");
    localStorage.setItem("spike.code.previa", local);
    setTexto(local);
    setUrl(local);
    setVez((v) => v + 1);
  };

  return (
    <div className="previa">
      <form
        className="previa-topo"
        onSubmit={(e) => {
          e.preventDefault();
          ir();
        }}
      >
        <input
          className="campo selecionavel"
          value={texto}
          aria-label="Endereço da prévia"
          spellCheck={false}
          onChange={(e) => setTexto(e.target.value)}
        />
        <BotaoIcone dica="Recarregar" onClick={ir}>
          <RotateCw size={15} />
        </BotaoIcone>
        <BotaoIcone dica="Abrir no navegador" onClick={() => url && window.spike?.abrirLink(url)}>
          <ExternalLink size={15} />
        </BotaoIcone>
        <BotaoIcone dica="Fechar prévia" onClick={aoFechar}>
          <X size={15} />
        </BotaoIcone>
      </form>
      {erro && <p className="previa-erro">{erro}</p>}
      {url && (
        <iframe
          key={`${url}-${vez}`}
          src={url}
          title="Prévia do site"
          sandbox="allow-scripts allow-same-origin allow-forms allow-modals"
        />
      )}
      <p className="revisao-nota">Se aparecer em branco, o servidor do projeto não está rodando neste endereço.</p>
    </div>
  );
}
