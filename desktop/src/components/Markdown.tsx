import { Check, Copy } from "lucide-react";
import { type ComponentProps, type ReactNode, useState } from "react";
import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import "./markdown.css";

export function textoDe(no: ReactNode): string {
  if (typeof no === "string" || typeof no === "number") return String(no);
  if (Array.isArray(no)) return no.map(textoDe).join("");
  if (no && typeof no === "object" && "props" in no) {
    return textoDe((no as { props: { children?: ReactNode } }).props.children);
  }
  return "";
}

export function BotaoCopiar({ texto, rotulo = "Copiar" }: { texto: string; rotulo?: string }) {
  const [copiado, setCopiado] = useState(false);
  return (
    <button
      type="button"
      className="botao-copiar"
      aria-label={rotulo}
      onClick={async () => {
        await navigator.clipboard.writeText(texto);
        setCopiado(true);
        setTimeout(() => setCopiado(false), 1500);
      }}
    >
      {copiado ? <Check size={14} /> : <Copy size={14} />}
      <span>{copiado ? "Copiado" : rotulo}</span>
    </button>
  );
}

function BlocoCodigo(props: ComponentProps<"pre">) {
  const filho = props.children as { props?: { className?: string; children?: ReactNode } };
  const linguagem = /language-(\S+)/.exec(filho?.props?.className ?? "")?.[1] ?? "texto";
  return (
    <div className="bloco-codigo">
      <div className="bloco-codigo-topo">
        <span>{linguagem}</span>
        <BotaoCopiar texto={textoDe(filho?.props?.children).replace(/\n$/, "")} rotulo="Copiar código" />
      </div>
      <pre>{props.children}</pre>
    </div>
  );
}

function Link(props: ComponentProps<"a">) {
  return (
    <a
      href={props.href}
      onClick={(e) => {
        e.preventDefault();
        // Links abrem no navegador do sistema, nunca dentro do app.
        if (props.href && /^https?:\/\//.test(props.href)) {
          if (window.spike) window.spike.abrirLink(props.href);
          else window.open(props.href, "_blank", "noopener");
        }
      }}
    >
      {props.children}
    </a>
  );
}

export function Markdown({ texto }: { texto: string }) {
  return (
    <div className="markdown selecionavel">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: true, ignoreMissing: true }]]}
        components={{ pre: BlocoCodigo, a: Link }}
      >
        {texto}
      </ReactMarkdown>
    </div>
  );
}
