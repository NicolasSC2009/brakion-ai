import { Code2, FolderOpen, FolderSearch } from "lucide-react";
import { useEffect, useState } from "react";
import { apiCode } from "../api/cliente";
import type { ProjetoConhecido } from "../api/tipos";
import { Logo } from "../components/Logo";

/** Tela inicial do Spike CODE: escolher a pasta do projeto. */
export function AbrirProjeto({ abrindo, aoAbrir }: { abrindo: boolean; aoAbrir: (caminho: string) => void }) {
  const [projetos, setProjetos] = useState<ProjetoConhecido[]>([]);
  const [caminho, setCaminho] = useState("");

  useEffect(() => {
    apiCode.projetos().then(setProjetos).catch(() => setProjetos([]));
  }, []);

  const escolher = async () => {
    const pasta = await window.spike?.escolherPasta();
    if (pasta) aoAbrir(pasta);
  };

  return (
    <div className="abrir-projeto">
      <div className="abrir-centro">
        <div className="abrir-logo">
          <Logo tamanho={30} />
          <Code2 size={22} />
        </div>
        <h1>Spike CODE</h1>
        <p>Abra a pasta de um projeto para editar, conversar com o Spike sobre o código e usar o terminal.</p>
        {window.spike ? (
          <button type="button" className="botao primario grande" onClick={escolher} disabled={abrindo}>
            <FolderOpen size={17} /> {abrindo ? "Abrindo…" : "Abrir pasta…"}
          </button>
        ) : (
          <form
            className="abrir-caminho"
            onSubmit={(e) => {
              e.preventDefault();
              if (caminho.trim()) aoAbrir(caminho.trim());
            }}
          >
            <input
              className="selecionavel"
              value={caminho}
              placeholder="C:\caminho\do\projeto"
              aria-label="Caminho da pasta do projeto"
              onChange={(e) => setCaminho(e.target.value)}
            />
            <button type="submit" className="botao primario" disabled={abrindo || !caminho.trim()}>
              Abrir
            </button>
          </form>
        )}
        {projetos.length > 0 && (
          <div className="projetos-conhecidos">
            <h3>
              <FolderSearch size={14} /> Projetos encontrados no seu PC
            </h3>
            {projetos.slice(0, 12).map((p) => (
              <button key={p.caminho} type="button" disabled={abrindo} onClick={() => aoAbrir(p.caminho)}>
                <span>{p.nome}</span>
                <small>{p.caminho}</small>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
