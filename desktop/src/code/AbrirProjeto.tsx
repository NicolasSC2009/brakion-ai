import { Code2, FolderOpen, FolderPlus, FolderSearch } from "lucide-react";
import { useEffect, useState } from "react";
import { apiCode } from "../api/cliente";
import type { ProjetoConhecido } from "../api/tipos";
import { Logo } from "../components/Logo";
import { Modal } from "../components/ui";

/** Tela inicial do Brakion CODE: escolher a pasta do projeto. */
export function AbrirProjeto({
  abrindo,
  aoAbrir,
  aoCriar,
}: {
  abrindo: boolean;
  aoAbrir: (caminho: string) => void;
  aoCriar: (pasta: string, nome: string) => void;
}) {
  const [novo, setNovo] = useState<{ pasta: string; nome: string } | null>(null);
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
        <h1>Brakion CODE</h1>
        <p>Abra a pasta de um projeto para editar, conversar com o Brakion sobre o código e usar o terminal.</p>
        {window.spike ? (
          <div className="abrir-botoes">
            <button type="button" className="botao primario grande" onClick={escolher} disabled={abrindo}>
              <FolderOpen size={17} /> {abrindo ? "Abrindo…" : "Abrir pasta…"}
            </button>
            <button type="button" className="botao grande" onClick={() => setNovo({ pasta: "", nome: "" })} disabled={abrindo}>
              <FolderPlus size={17} /> Criar projeto
            </button>
          </div>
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
        {novo && (
          <Modal titulo="Criar projeto" aoFechar={() => setNovo(null)}>
            <form
              className="form-projeto"
              onSubmit={(e) => {
                e.preventDefault();
                aoCriar(novo.pasta, novo.nome.trim());
                setNovo(null);
              }}
            >
              <label>
                Nome da pasta
                <input className="campo" autoFocus maxLength={60} value={novo.nome} onChange={(e) => setNovo({ ...novo, nome: e.target.value })} />
              </label>
              <label>
                Onde criar
                <span className="campo-com-botao">
                  <input className="campo" value={novo.pasta} readOnly placeholder="Escolha a pasta" />
                  <button
                    type="button"
                    className="botao"
                    onClick={async () => {
                      const pasta = await window.spike?.escolherPasta();
                      if (pasta) setNovo({ ...novo, pasta });
                    }}
                  >
                    Escolher…
                  </button>
                </span>
              </label>
              <div className="modal-acoes">
                <button type="button" className="botao" onClick={() => setNovo(null)}>
                  Cancelar
                </button>
                <button type="submit" className="botao primario" disabled={!novo.nome.trim() || !novo.pasta}>
                  Criar
                </button>
              </div>
            </form>
          </Modal>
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
