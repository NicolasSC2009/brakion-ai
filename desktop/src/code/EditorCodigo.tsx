import Editor, { type OnMount } from "@monaco-editor/react";
import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Modal } from "../components/ui";
import "./monaco";
import type { Codigo } from "./useCodigo";

/** Abas + Monaco. Cada arquivo é um "modelo" próprio (o desfazer de cada aba é separado). */
export function EditorCodigo({ codigo }: { codigo: Codigo }) {
  const { abas, abaAtiva, conflito } = codigo;
  const salvarRef = useRef(codigo.salvar);
  salvarRef.current = codigo.salvar;
  const ativaRef = useRef(abaAtiva?.caminho);
  ativaRef.current = abaAtiva?.caminho;

  const aoMontar: OnMount = (editor, monaco) => {
    // Ctrl+S dentro do editor salva a aba ativa.
    editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => {
      if (ativaRef.current) void salvarRef.current(ativaRef.current);
    });
  };

  // Ctrl+W fecha a aba (fora do editor também).
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.key.toLowerCase() === "w" && ativaRef.current) {
        e.preventDefault();
        codigo.fecharAba(ativaRef.current);
      }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [codigo]);

  if (abas.length === 0) {
    return (
      <div className="editor-vazio">
        <p>Abra um arquivo no explorador à esquerda.</p>
        <p className="atalhos">
          <kbd>Ctrl S</kbd> salvar · <kbd>Ctrl W</kbd> fechar aba · <kbd>Ctrl F</kbd> procurar no arquivo
        </p>
      </div>
    );
  }

  return (
    <div className="editor">
      <div className="abas" role="tablist">
        {abas.map((aba) => {
          const sujo = aba.conteudo !== aba.salvo;
          const nome = aba.caminho.split("/").pop();
          return (
            <div
              key={aba.caminho}
              role="tab"
              aria-selected={aba.caminho === abaAtiva?.caminho}
              className={`aba ${aba.caminho === abaAtiva?.caminho ? "ativa" : ""}`}
              title={aba.caminho}
              onClick={() => codigo.setAtiva(aba.caminho)}
              onAuxClick={(e) => e.button === 1 && codigo.fecharAba(aba.caminho)}
            >
              <span>{nome}</span>
              <button
                type="button"
                className={`fechar-aba ${sujo ? "suja" : ""}`}
                aria-label={sujo ? `${nome} tem alterações não salvas. Fechar` : `Fechar ${nome}`}
                onClick={(e) => {
                  e.stopPropagation();
                  codigo.fecharAba(aba.caminho);
                }}
              >
                {sujo ? <span className="ponto-sujo" /> : <X size={13} />}
              </button>
            </div>
          );
        })}
      </div>
      {abaAtiva &&
        (abaAtiva.somenteLeitura ? (
          <div className="editor-vazio">
            <p>
              {abaAtiva.caminho} não abre no editor: {abaAtiva.somenteLeitura}.
            </p>
          </div>
        ) : (
          <Editor
            path={abaAtiva.caminho}
            language={abaAtiva.linguagem}
            value={abaAtiva.conteudo}
            theme="spike"
            onMount={aoMontar}
            onChange={(valor) => codigo.editar(abaAtiva.caminho, valor ?? "")}
            options={{
              fontFamily: "Cascadia Code, JetBrains Mono, Consolas, monospace",
              fontSize: 13.5,
              lineHeight: 21,
              minimap: { enabled: false },
              smoothScrolling: true,
              scrollBeyondLastLine: false,
              renderWhitespace: "selection",
              tabSize: 4,
              automaticLayout: true,
              padding: { top: 10 },
              bracketPairColorization: { enabled: true },
            }}
          />
        ))}

      {conflito && (
        <Modal
          titulo="O arquivo mudou no disco"
          aoFechar={codigo.fecharConflito}
          acoes={
            <>
              <button type="button" className="botao" onClick={codigo.fecharConflito} autoFocus>
                Cancelar
              </button>
              <button type="button" className="botao" onClick={() => void codigo.recarregarDoDisco(conflito.caminho)}>
                Recarregar do disco
              </button>
              <button type="button" className="botao perigo" onClick={() => void codigo.salvar(conflito.caminho, true)}>
                Sobrescrever
              </button>
            </>
          }
        >
          <p>
            {conflito.caminho} foi alterado fora do editor depois que você abriu. Recarregar descarta o que você editou;
            sobrescrever apaga a mudança de fora.
          </p>
        </Modal>
      )}
    </div>
  );
}
