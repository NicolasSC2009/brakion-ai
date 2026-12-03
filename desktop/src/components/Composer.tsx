import { ArrowUp, Square } from "lucide-react";
import { forwardRef, useImperativeHandle, useLayoutEffect, useRef, useState } from "react";
import "./composer.css";

export interface ComposerRef {
  preencher: (texto: string) => void;
  focar: () => void;
}

interface Props {
  gerando: boolean;
  desativado: boolean;
  aoEnviar: (texto: string) => boolean;
  aoParar: () => void;
  placeholder?: string;
}

/** Caixa de mensagem: Enter envia, Shift+Enter quebra linha, cresce com o texto. */
export const Composer = forwardRef<ComposerRef, Props>(function Composer(
  { gerando, desativado, aoEnviar, aoParar, placeholder = "Pergunte qualquer coisa ao Brakion..." },
  ref,
) {
  const [texto, setTexto] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);

  useImperativeHandle(ref, () => ({
    preencher: (novo) => {
      setTexto(novo);
      requestAnimationFrame(() => {
        area.current?.focus();
        area.current?.setSelectionRange(novo.length, novo.length);
      });
    },
    focar: () => area.current?.focus(),
  }));

  useLayoutEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
  }, [texto]);

  const enviar = () => {
    if (gerando || desativado || !texto.trim()) return;
    if (aoEnviar(texto)) setTexto("");
  };

  const podeEnviar = !gerando && !desativado && texto.trim().length > 0;

  return (
    <div className={`composer ${desativado ? "desativado" : ""}`}>
      <textarea
        ref={area}
        className="selecionavel"
        value={texto}
        rows={1}
        maxLength={20000}
        placeholder={desativado ? "Esperando a conexão com o cérebro…" : placeholder}
        aria-label="Mensagem para o Brakion"
        onChange={(e) => setTexto(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            enviar();
          }
        }}
        autoFocus
      />
      <div className="composer-barra">
        <span className="composer-dica">Shift + Enter para nova linha</span>
        {gerando ? (
          <button type="button" className="botao-enviar parar" onClick={aoParar} aria-label="Parar a resposta">
            <Square size={14} fill="currentColor" />
          </button>
        ) : (
          <button
            type="button"
            className="botao-enviar"
            onClick={enviar}
            disabled={!podeEnviar}
            aria-label="Enviar mensagem"
          >
            <ArrowUp size={18} />
          </button>
        )}
      </div>
    </div>
  );
});
