import { Copy, Minus, X } from "lucide-react";
import { noElectron } from "../api/cliente";
import "./barraTitulo.css";

/** Barra de título integrada ao design (a janela não tem moldura do Windows). */
export function BarraTitulo({ titulo }: { titulo: string }) {
  return (
    <header className="barra-titulo">
      <span className="barra-titulo-texto">{titulo}</span>
      {noElectron && (
        <div className="controles-janela">
          <button type="button" aria-label="Minimizar" onClick={() => window.spike?.janela.minimizar()}>
            <Minus size={15} />
          </button>
          <button type="button" aria-label="Maximizar" onClick={() => window.spike?.janela.maximizar()}>
            <Copy size={13} />
          </button>
          <button
            type="button"
            aria-label="Fechar"
            className="fechar"
            onClick={() => window.spike?.janela.fechar()}
          >
            <X size={16} />
          </button>
        </div>
      )}
    </header>
  );
}
