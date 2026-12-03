import { ArchiveRestore, FolderOpen } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { api } from "../api/cliente";
import type { Ajuste, Conversa, Preferencias, Saude, Sistema } from "../api/tipos";
import { horaCurta } from "../lib/tempo";
import { type ControleVoz, rotuloDaVoz } from "../lib/useVoz";
import "./projetos.css";
import "./configuracoes.css";

export const SECOES = ["Aparência", "Assistente", "Voz", "CODE", "Sistema", "Arquivadas"] as const;
export type Secao = (typeof SECOES)[number];

type Avisar = (tipo: "sucesso" | "info" | "aviso" | "erro", texto: string) => void;

interface Props {
  secao: Secao;
  aoSecao: (s: Secao) => void;
  prefs: Preferencias;
  mudarPrefs: (m: Partial<Preferencias>) => void;
  controleVoz: ControleVoz;
  saude: Saude | null;
  avisar: Avisar;
  aoRestaurar: (conversa: Conversa) => void;
}

export function Configuracoes(props: Props) {
  const { secao, aoSecao } = props;
  return (
    <div className="ajustes">
      <div className="ajustes-corpo">
        <nav className="ajustes-nav" aria-label="Seções das configurações">
          <h1>Configurações</h1>
          {SECOES.map((s) => (
            <button key={s} type="button" aria-current={s === secao} onClick={() => aoSecao(s)}>
              {s}
            </button>
          ))}
        </nav>
        <div className="ajustes-conteudo">
          <h2>{secao === "Arquivadas" ? "Conversas arquivadas" : secao}</h2>
          {secao === "Aparência" && <Aparencia {...props} />}
          {secao === "Assistente" && <AjustesDoCerebro grupo="assistente" avisar={props.avisar} />}
          {secao === "Voz" && <SecaoVoz {...props} />}
          {secao === "CODE" && <SecaoCode {...props} />}
          {secao === "Sistema" && <SecaoSistema {...props} />}
          {secao === "Arquivadas" && <Arquivadas {...props} />}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- controles

function Linha({ rotulo, ajuda, children }: { rotulo: string; ajuda?: string; children: ReactNode }) {
  return (
    <div className="ajuste">
      <div className="ajuste-rotulo">
        <span>{rotulo}</span>
        {ajuda && <small>{ajuda}</small>}
      </div>
      <div className="ajuste-controle">{children}</div>
    </div>
  );
}

function Chave({
  rotulo,
  valor,
  aoMudar,
  desativada,
}: {
  rotulo: string;
  valor: boolean;
  aoMudar: (v: boolean) => void;
  desativada?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={valor}
      aria-label={rotulo}
      className="chave"
      disabled={desativada}
      onClick={() => aoMudar(!valor)}
    >
      <i />
    </button>
  );
}

function Escolha<T extends string | number>({
  rotulo,
  valor,
  opcoes,
  aoMudar,
}: {
  rotulo: string;
  valor: T;
  opcoes: [T, string][];
  aoMudar: (v: T) => void;
}) {
  return (
    <select
      className="campo"
      aria-label={rotulo}
      value={valor}
      onChange={(e) => aoMudar(opcoes[e.target.selectedIndex][0])}
    >
      {opcoes.map(([v, nome]) => (
        <option key={v} value={v}>
          {nome}
        </option>
      ))}
    </select>
  );
}

// ---------------------------------------------------------------- seções

function Aparencia({ prefs, mudarPrefs }: Props) {
  return (
    <>
      <Linha rotulo="Tamanho do texto">
        <Escolha
          rotulo="Tamanho do texto"
          valor={prefs.tamanho_fonte}
          opcoes={[
            ["pequena", "Pequeno"],
            ["normal", "Normal"],
            ["grande", "Grande"],
          ]}
          aoMudar={(tamanho_fonte) => mudarPrefs({ tamanho_fonte })}
        />
      </Linha>
      <Linha rotulo="Largura da conversa">
        <Escolha
          rotulo="Largura da conversa"
          valor={prefs.largura_chat}
          opcoes={[
            ["normal", "Normal"],
            ["larga", "Larga"],
          ]}
          aoMudar={(largura_chat) => mudarPrefs({ largura_chat })}
        />
      </Linha>
      <Linha rotulo="Animações">
        <Chave rotulo="Animações" valor={prefs.animacoes} aoMudar={(animacoes) => mudarPrefs({ animacoes })} />
      </Linha>
    </>
  );
}

function SecaoCode({ prefs, mudarPrefs }: Props) {
  return (
    <>
      <Linha rotulo="Tamanho da fonte do editor">
        <Escolha
          rotulo="Tamanho da fonte do editor"
          valor={prefs.editor_fonte}
          opcoes={[11, 12, 13, 14, 15, 16, 18, 20, 22].map((n) => [n, `${n} px`] as [number, string])}
          aoMudar={(editor_fonte) => mudarPrefs({ editor_fonte })}
        />
      </Linha>
      <Linha rotulo="Tamanho da tabulação">
        <Escolha
          rotulo="Tamanho da tabulação"
          valor={prefs.editor_tab}
          opcoes={[
            [2, "2 espaços"],
            [4, "4 espaços"],
          ]}
          aoMudar={(editor_tab) => mudarPrefs({ editor_tab })}
        />
      </Linha>
      <Linha rotulo="Quebrar linhas longas">
        <Chave
          rotulo="Quebrar linhas longas"
          valor={prefs.editor_quebra_linha}
          aoMudar={(editor_quebra_linha) => mudarPrefs({ editor_quebra_linha })}
        />
      </Linha>
      <Linha rotulo="Minimapa">
        <Chave
          rotulo="Minimapa"
          valor={prefs.editor_minimapa}
          aoMudar={(editor_minimapa) => mudarPrefs({ editor_minimapa })}
        />
      </Linha>
      <Linha rotulo="Modo inicial do chat" ajuda="Consulta só lê. Assistido pode propor alterações, que você aceita ou não.">
        <Escolha
          rotulo="Modo inicial do chat"
          valor={prefs.code_modo_padrao}
          opcoes={[
            ["consulta", "Consulta"],
            ["assistido", "Assistido"],
          ]}
          aoMudar={(code_modo_padrao) => mudarPrefs({ code_modo_padrao })}
        />
      </Linha>
      <Linha rotulo="Terminal padrão">
        <Escolha
          rotulo="Terminal padrão"
          valor={prefs.code_shell}
          opcoes={[
            ["powershell", "Windows PowerShell"],
            ["pwsh", "PowerShell 7"],
            ["cmd", "Prompt de Comando"],
          ]}
          aoMudar={(code_shell) => mudarPrefs({ code_shell })}
        />
      </Linha>
    </>
  );
}

function SecaoVoz({ controleVoz, avisar }: Props) {
  const { voz, ocupada, ligar } = controleVoz;
  return (
    <>
      <Linha
        rotulo="Assistente de voz"
        ajuda={`${rotuloDaVoz(voz)}. Começa sempre desligado; com ele desligado, o microfone fica fechado.`}
      >
        <Chave
          rotulo="Assistente de voz"
          valor={ocupada}
          desativada={!voz || voz.situacao === "desligando"}
          aoMudar={(v) => void ligar(v)}
        />
      </Linha>
      <p className="ajuste-nota">
        Chame dizendo "{voz?.frase ?? "Hey Jarvis"}": não existe modelo pronto para "Hey Brakion". Essa chamada é reconhecida
        no seu PC. Com o reconhecimento "groq", a frase que vem depois é enviada ao Groq; com "local", o áudio não sai do
        PC.
      </p>
      <AjustesDoCerebro grupo="voz" avisar={avisar} />
      <p className="ajuste-nota">Mudanças na voz valem ao desligar e ligar a voz de novo.</p>
    </>
  );
}

function AjustesDoCerebro({ grupo, avisar }: { grupo: Ajuste["grupo"]; avisar: Avisar }) {
  const [lista, setLista] = useState<Ajuste[] | null>(null);
  const [dispositivos, setDispositivos] = useState<{ microfones: string[]; alto_falantes: string[] }>({
    microfones: [],
    alto_falantes: [],
  });

  useEffect(() => {
    api
      .ajustes()
      .then((r) => {
        setLista(r.ajustes);
        setDispositivos(r.dispositivos);
      })
      .catch((erro: Error) => {
        setLista([]);
        avisar("erro", `Não consegui ler as configurações: ${erro.message}`);
      });
  }, [avisar]);

  const mudar = useCallback(
    async (ajuste: Ajuste, valor: Ajuste["valor"]) => {
      if (valor === ajuste.valor) return;
      try {
        const r = await api.mudarAjuste(ajuste.id, valor);
        setLista((l) => l && l.map((a) => (a.id === ajuste.id ? { ...a, valor: r.valor } : a)));
        avisar("sucesso", `${ajuste.rotulo}: salvo.`);
      } catch (erro) {
        setLista((l) => l && [...l]); // volta o campo ao valor gravado
        avisar("erro", (erro as Error).message);
      }
    },
    [avisar],
  );

  if (lista === null) return <p className="ajuste-nota">Carregando…</p>;
  return lista
    .filter((a) => a.grupo === grupo)
    .map((a) => (
      <Linha
        key={a.id}
        rotulo={a.rotulo}
        ajuda={[a.ajuda, a.aplica === "conversas_novas" ? "Vale nas próximas conversas." : ""].filter(Boolean).join(" ")}
      >
        <ControleAjuste ajuste={a} dispositivos={dispositivos} aoMudar={(v) => void mudar(a, v)} />
      </Linha>
    ));
}

function ControleAjuste({
  ajuste: a,
  dispositivos,
  aoMudar,
}: {
  ajuste: Ajuste;
  dispositivos: { microfones: string[]; alto_falantes: string[] };
  aoMudar: (valor: Ajuste["valor"]) => void;
}) {
  const [texto, setTexto] = useState(String(a.valor ?? ""));
  useEffect(() => setTexto(String(a.valor ?? "")), [a]);

  if (a.tipo === "booleano") return <Chave rotulo={a.rotulo} valor={a.valor === true} aoMudar={aoMudar} />;
  if (a.tipo === "opcao") {
    return (
      <Escolha rotulo={a.rotulo} valor={String(a.valor)} opcoes={a.opcoes.map((o) => [o, o])} aoMudar={aoMudar} />
    );
  }
  if (a.tipo === "dispositivo") {
    const nomes = a.id === "audio.microfone" ? dispositivos.microfones : dispositivos.alto_falantes;
    const atual = a.valor === null ? "" : String(a.valor);
    const opcoes: [string, string][] = [["", "Padrão do Windows"], ...nomes.map((n) => [n, n] as [string, string])];
    if (atual && !nomes.includes(atual)) opcoes.push([atual, atual]);
    return <Escolha rotulo={a.rotulo} valor={atual} opcoes={opcoes} aoMudar={(v) => aoMudar(v || null)} />;
  }
  if (a.tipo === "texto") {
    return (
      <input
        className="campo selecionavel"
        aria-label={a.rotulo}
        maxLength={30}
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        onBlur={() => (texto.trim() ? aoMudar(texto.trim()) : setTexto(String(a.valor)))}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
      />
    );
  }
  const gravar = () => aoMudar(Number(texto));
  return (
    <span className="deslizante">
      <input
        type="range"
        aria-label={a.rotulo}
        min={a.minimo ?? 0}
        max={a.maximo ?? 100}
        step={a.tipo === "inteiro" ? 1 : 0.01}
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        onPointerUp={gravar}
        onKeyUp={gravar}
      />
      <output>{texto.replace(".", ",")}</output>
    </span>
  );
}

function SecaoSistema({ saude, avisar }: Props) {
  const [sistema, setSistema] = useState<Sistema | null>(null);
  const carregar = useCallback(() => {
    api
      .sistema()
      .then(setSistema)
      .catch((erro: Error) => avisar("erro", `Não consegui ler o sistema: ${erro.message}`));
  }, [avisar]);
  useEffect(carregar, [carregar]);

  if (!sistema) return <p className="ajuste-nota">Carregando…</p>;
  const tentar = (p: Promise<unknown>) => p.then(carregar).catch((e: Error) => avisar("erro", e.message));
  return (
    <>
      <Linha
        rotulo="Ligar a voz junto com o Windows"
        ajuda="Desligado: nada do Brakion abre sozinho. Ligado: o assistente de voz da bandeja abre ao ligar o PC."
      >
        <Chave
          rotulo="Ligar a voz junto com o Windows"
          valor={sistema.iniciar_com_windows}
          aoMudar={(v) => void tentar(api.iniciarComWindows(v))}
        />
      </Linha>
      {(
        [
          ["dados", "Pasta de dados"],
          ["backups", "Backups dos arquivos alterados"],
          ["logs", "Logs"],
        ] as const
      ).map(([alvo, nome]) => (
        <Linha key={alvo} rotulo={nome} ajuda={sistema.pastas[alvo]}>
          <button type="button" className="botao" onClick={() => void tentar(api.abrirPasta(alvo))}>
            <FolderOpen size={15} /> Abrir
          </button>
        </Linha>
      ))}
      <Linha rotulo="Versão" ajuda={`Python ${sistema.python} · Windows ${sistema.windows}`}>
        <span className="valor-texto">{sistema.versao}</span>
      </Linha>
      <Linha rotulo="Habilidades do assistente">
        <span className="valor-texto">{saude?.ferramentas ?? "–"}</span>
      </Linha>
      <h3>Avisos e erros recentes</h3>
      {sistema.erros_recentes.length === 0 ? (
        <p className="ajuste-nota">Nenhum aviso recente no log.</p>
      ) : (
        <ul className="erros-log selecionavel">
          {[...sistema.erros_recentes].reverse().map((e, i) => (
            <li key={`${e.quando}-${i}`} className={e.nivel === "WARNING" ? undefined : "log-erro"}>
              <small>
                {e.quando} · {e.origem}
              </small>
              {e.texto}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function Arquivadas({ avisar, aoRestaurar }: Props) {
  const [lista, setLista] = useState<Conversa[] | null>(null);
  useEffect(() => {
    api
      .conversas(true)
      .then(setLista)
      .catch((erro: Error) => {
        setLista([]);
        avisar("erro", erro.message);
      });
  }, [avisar]);

  if (lista === null) return <p className="ajuste-nota">Carregando…</p>;
  if (lista.length === 0) return <p className="ajuste-nota">Nenhuma conversa arquivada.</p>;
  return lista.map((c) => (
    <Linha key={c.id} rotulo={c.titulo} ajuda={horaCurta(c.atualizada)}>
      <button
        type="button"
        className="botao"
        onClick={async () => {
          try {
            const restaurada = await api.mudarConversa(c.id, { arquivada: false });
            setLista((l) => l && l.filter((x) => x.id !== c.id));
            aoRestaurar(restaurada);
          } catch (erro) {
            avisar("erro", (erro as Error).message);
          }
        }}
      >
        <ArchiveRestore size={15} /> Restaurar
      </button>
    </Linha>
  ));
}
