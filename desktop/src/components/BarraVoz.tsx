import { Hand, Mic, MicOff, Moon, Power, Sun, X } from "lucide-react";
import { type ControleVoz, rotuloDaVoz } from "../lib/useVoz";
import { BotaoIcone } from "./ui";
import "./barraVoz.css";

/** Faixa da voz: aparece só com a voz ligada (ou se ela falhou ao ligar). */
export function BarraVoz({ controle }: { controle: ControleVoz }) {
  const { voz, ligar, comando } = controle;
  if (!voz || voz.situacao === "desligada") return null;

  if (voz.situacao === "erro") {
    return (
      <div className="barra-voz erro" role="alert">
        <MicOff size={16} />
        <p className="barra-voz-texto">{voz.erro}</p>
        <button type="button" className="botao" onClick={() => void ligar(true)}>
          Tentar de novo
        </button>
        <BotaoIcone dica="Fechar" onClick={() => void ligar(false)}>
          <X size={15} />
        </BotaoIcone>
      </div>
    );
  }

  const ligada = voz.situacao === "ligada";
  const acordada = voz.ativacao === "ativo";
  return (
    <div className="barra-voz" role="status">
      <span className={`orbe ${ligada && acordada ? voz.atividade : "parada"}`} aria-hidden="true" />
      <strong>{rotuloDaVoz(voz)}</strong>
      <p className="barra-voz-texto selecionavel">
        {voz.voce && <span className="voce">{voz.voce}</span>}
        {voz.resposta ? <span>{voz.resposta}</span> : voz.aviso && <span className="nota">{voz.aviso}</span>}
      </p>
      {ligada && (
        <>
          {voz.atividade === "falando" ? (
            <BotaoIcone dica="Interromper a fala" onClick={() => void comando("interromper")}>
              <Hand size={16} />
            </BotaoIcone>
          ) : (
            acordada && (
              <BotaoIcone dica="Falar agora" onClick={() => void comando("falar")} desativado={voz.atividade !== "ocioso"}>
                <Mic size={16} />
              </BotaoIcone>
            )
          )}
          <BotaoIcone dica={acordada ? "Descansar (solta o microfone)" : "Acordar"} onClick={() => void comando("descansar")}>
            {acordada ? <Moon size={16} /> : <Sun size={16} />}
          </BotaoIcone>
        </>
      )}
      <BotaoIcone dica="Desligar a voz" onClick={() => void ligar(false)} desativado={voz.situacao === "desligando"}>
        <Power size={16} />
      </BotaoIcone>
    </div>
  );
}
