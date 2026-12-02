import { GitBranch, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { apiCode } from "../api/cliente";
import { BotaoIcone } from "../components/ui";
import type { Codigo } from "./useCodigo";

type Avisar = (tipo: "sucesso" | "info" | "aviso" | "erro", texto: string) => void;
const LETRA = { modificado: "M", novo: "N", apagado: "A", conflito: "!" } as const;

/** Mudanças desde o último commit: ver o diff e commitar. Enviar (push) é com você, no terminal. */
export function Git({ codigo, avisar }: { codigo: Codigo; avisar: Avisar }) {
  const { workspace, git } = codigo;
  const [mensagem, setMensagem] = useState("");
  const [gravando, setGravando] = useState(false);
  const { atualizarGit } = codigo;

  useEffect(() => void atualizarGit(), [atualizarGit]);

  if (!workspace) return null;
  if (!git?.git) {
    return (
      <div className="lateral-painel">
        <p className="lateral-nota">Este projeto ainda não usa git. Para começar, rode no terminal:</p>
        <button type="button" className="botao" onClick={() => codigo.colarComando("git init")}>
          git init
        </button>
        <button type="button" className="botao" onClick={() => void atualizarGit()}>
          Conferir de novo
        </button>
      </div>
    );
  }
  return (
    <div className="lateral-painel">
      <div className="git-ramo">
        <GitBranch size={14} />
        <span>{git.ramo}</span>
        {git.a_frente > 0 && <small>{git.a_frente} não enviados</small>}
        <BotaoIcone dica="Atualizar" onClick={() => void atualizarGit()}>
          <RefreshCw size={14} />
        </BotaoIcone>
      </div>
      <form
        className="git-commit"
        onSubmit={async (e) => {
          e.preventDefault();
          setGravando(true);
          try {
            const r = await apiCode.commit(workspace.id, mensagem.trim());
            setMensagem("");
            avisar("sucesso", r.fora.length ? `Commit feito. Ficaram de fora: ${r.fora.join(", ")}` : "Commit feito.");
            void atualizarGit();
          } catch (erro) {
            avisar("erro", `Não commitei: ${(erro as Error).message}`);
          } finally {
            setGravando(false);
          }
        }}
      >
        <textarea
          className="campo selecionavel"
          rows={2}
          maxLength={200}
          value={mensagem}
          placeholder="Mensagem do commit"
          aria-label="Mensagem do commit"
          onChange={(e) => setMensagem(e.target.value)}
        />
        <button
          type="submit"
          className="botao primario"
          disabled={gravando || mensagem.trim().length < 3 || git.arquivos.length === 0}
        >
          Commitar tudo
        </button>
      </form>
      <div className="lateral-lista">
        {git.arquivos.length === 0 && <p className="lateral-nota">Nada mudou desde o último commit.</p>}
        {git.arquivos.map((a) => (
          <button key={a.caminho} type="button" title={a.caminho} onClick={() => void codigo.comparar(a.caminho, a.tipo)}>
            <span>{a.caminho}</span>
            <small className={`git-${a.tipo}`} title={a.tipo}>
              {LETRA[a.tipo]}
            </small>
          </button>
        ))}
      </div>
    </div>
  );
}
