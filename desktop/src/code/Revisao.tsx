import { DiffEditor } from "@monaco-editor/react";
import { Check, Columns2, FileDiff, FilePlus2, FileX2, Rows2, X } from "lucide-react";
import { useState } from "react";
import type { Proposta } from "../api/tipos";
import { contarLinhas } from "./diff";
import "./monaco";
import type { Codigo } from "./useCodigo";

const LINGUAGEM: Record<string, string> = {
  py: "python",
  ts: "typescript",
  tsx: "typescript",
  js: "javascript",
  jsx: "javascript",
  json: "json",
  css: "css",
  html: "html",
  md: "markdown",
};

/** Revisão das alterações que o Brakion propôs: nada é gravado sem o seu "Aceitar". */
export function Revisao({ codigo, aoFechar }: { codigo: Codigo; aoFechar: () => void }) {
  const { pendentes } = codigo;
  const [selecionada, setSelecionada] = useState<number | null>(null);
  const [lado, setLado] = useState(false);
  const proposta: Proposta | undefined = pendentes.find((p) => p.id === selecionada) ?? pendentes[0];

  if (!proposta) {
    return (
      <div className="revisao vazia">
        <p>Nenhuma alteração esperando revisão.</p>
        <button type="button" className="botao" onClick={aoFechar}>
          Voltar ao editor
        </button>
      </div>
    );
  }

  const { adicionadas, removidas } = contarLinhas(proposta.original ?? "", proposta.novo);
  const extensao = proposta.caminho.split(".").pop() ?? "";

  return (
    <div className="revisao">
      <div className="revisao-topo">
        <button type="button" className="botao" onClick={aoFechar}>
          Voltar ao editor
        </button>
        <div className="revisao-abas" role="tablist" aria-label="Alterações propostas">
          {pendentes.map((p) => (
            <button
              key={p.id}
              type="button"
              role="tab"
              aria-selected={p.id === proposta.id}
              className={`revisao-aba ${p.id === proposta.id ? "ativa" : ""}`}
              title={p.caminho}
              onClick={() => setSelecionada(p.id)}
            >
              {p.excluir ? <FileX2 size={14} /> : p.novo_arquivo ? <FilePlus2 size={14} /> : <FileDiff size={14} />}
              <span>{p.caminho.split("/").pop()}</span>
            </button>
          ))}
        </div>
        <div className="revisao-acoes">
          <button
            type="button"
            className="botao-icone"
            aria-label={lado ? "Ver em linha" : "Ver lado a lado"}
            data-dica={lado ? "Ver em linha" : "Ver lado a lado"}
            onClick={() => setLado((l) => !l)}
          >
            {lado ? <Rows2 size={16} /> : <Columns2 size={16} />}
          </button>
          <button type="button" className="botao" onClick={() => void codigo.decidirProposta(proposta.id, "rejeitar")}>
            <X size={15} /> Rejeitar
          </button>
          <button type="button" className="botao primario" onClick={() => void codigo.decidirProposta(proposta.id, "aceitar")}>
            <Check size={15} /> Aceitar
          </button>
        </div>
      </div>
      <div className="revisao-info">
        <strong title={proposta.caminho}>{proposta.caminho}</strong>
        {proposta.excluir && <span className="etiqueta perigo">excluir</span>}
        {proposta.novo_arquivo && <span className="etiqueta">arquivo novo</span>}
        <span className="contagem">
          <span className="mais">+{adicionadas}</span> <span className="menos">−{removidas}</span>
        </span>
        {proposta.resumo && <p className="selecionavel" title={proposta.resumo}>{proposta.resumo}</p>}
      </div>
      <div className="revisao-diff">
        <DiffEditor
          key={`${proposta.id}-${lado}`}
          original={proposta.original ?? ""}
          modified={proposta.novo}
          language={LINGUAGEM[extensao] ?? extensao}
          theme="spike"
          options={{
            readOnly: true,
            renderSideBySide: lado,
            useInlineViewWhenSpaceIsLimited: true,
            minimap: { enabled: false },
            fontSize: 13,
            scrollBeyondLastLine: false,
            automaticLayout: true,
            renderOverviewRuler: false,
          }}
        />
      </div>
      <p className="revisao-nota">
        Ao aceitar, o arquivo anterior é guardado em data/backups. Se ele mudar depois da proposta, nada é aplicado.
      </p>
    </div>
  );
}
