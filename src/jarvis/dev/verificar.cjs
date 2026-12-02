// Confere tipos, imports e dependências de um projeto JS/TS a partir do RASCUNHO (disco +
// propostas), só analisando o texto com o TypeScript do app. Nenhum código do projeto roda:
// nem vite.config, nem plugins, nem scripts.
// Entrada (stdin): { raiz, arquivos: { "caminho/rel": "conteúdo" }, excluidos: [...] }
const fs = require("node:fs");
const path = require("node:path");
const { builtinModules } = require("node:module");
const ts = require(process.argv[2]);

const entrada = JSON.parse(fs.readFileSync(0, "utf-8"));
const chave = (p) => path.resolve(p).replace(/\\/g, "/").toLowerCase();
const raiz = path.resolve(entrada.raiz);
const virtuais = new Map();
const nomeReal = new Map();
for (const [rel, texto] of Object.entries(entrada.arquivos)) {
  const abs = path.join(raiz, rel);
  virtuais.set(chave(abs), texto);
  nomeReal.set(chave(abs), abs.replace(/\\/g, "/"));
}
const excluidos = new Set(entrada.excluidos.map((r) => chave(path.join(raiz, r))));
const pastasVirtuais = new Set();
for (const k of virtuais.keys()) {
  for (let p = path.posix.dirname(k); p.length > 3 && !pastasVirtuais.has(p); p = path.posix.dirname(p)) pastasVirtuais.add(p);
}
const existe = (p) => {
  const k = chave(p);
  return !excluidos.has(k) && (virtuais.has(k) || ts.sys.fileExists(p));
};
const ler = (p) => {
  const k = chave(p);
  if (excluidos.has(k)) return undefined;
  return virtuais.has(k) ? virtuais.get(k) : ts.sys.readFile(p);
};
const pastaExiste = (p) => pastasVirtuais.has(chave(p)) || ts.sys.directoryExists(p);
const relativo = (p) => path.relative(raiz, p).replace(/\\/g, "/");
const IGNORAR = /(^|\/)(node_modules|dist|build|out|coverage|\.git|\.next|android|ios)(\/|$)/;

// Todos os arquivos do rascunho (sem pastas pesadas).
const todos = new Map();
for (const p of ts.sys.readDirectory(raiz, [".ts", ".tsx", ".mts", ".js", ".jsx", ".mjs", ".json"], ["**/node_modules", "**/dist", "**/build"], ["**/*"])) {
  if (!IGNORAR.test(relativo(p)) && !excluidos.has(chave(p))) todos.set(chave(p), p.replace(/\\/g, "/"));
}
for (const [k, p] of nomeReal) if (!IGNORAR.test(relativo(p))) todos.set(k, p);

const erros = [];
const visto = new Set();
const anotar = (texto) => {
  if (!visto.has(texto) && erros.length < 40) {
    visto.add(texto);
    erros.push(texto);
  }
};

function instalado(pasta) {
  for (let p = pasta; p.length >= raiz.length; p = path.dirname(p)) {
    if (ts.sys.directoryExists(path.join(p, "node_modules"))) return true;
    if (p === raiz) break;
  }
  return false;
}

// Sem node_modules, só o que não depende dos tipos das bibliotecas.
const SEM_INSTALAR = new Set([2305, 2614, 2724, 6133, 6192, 6196, 2552]);
const aliases = [];

for (const config of [...todos.values()].filter((p) => /(^|\/)tsconfig(\.[\w-]+)?\.json$/.test(p))) {
  const pasta = path.dirname(config);
  const lido = ts.readConfigFile(config, ler);
  if (lido.error) {
    anotar(`${relativo(config)}: ${ts.flattenDiagnosticMessageText(lido.error.messageText, " ")}`);
    continue;
  }
  if (lido.config.files && lido.config.files.length === 0 && !lido.config.include) continue; // só referências
  const dentro = [...todos.values()].filter((p) => chave(p).startsWith(`${chave(pasta)}/`));
  const incluir = lido.config.include || ["**/*"];
  const bases = incluir.map((i) => chave(path.join(pasta, i.split("*")[0])).replace(/\/$/, ""));
  const tirar = (lido.config.exclude || []).map((e) => chave(path.join(pasta, e.split("*")[0])).replace(/\/$/, ""));
  const host = {
    ...ts.sys,
    fileExists: existe,
    readFile: ler,
    directoryExists: pastaExiste,
    readDirectory: () =>
      dentro.filter((p) => {
        const k = chave(p);
        const aceito = /\.(ts|tsx|mts)$/.test(k) || (lido.config.compilerOptions?.allowJs && /\.(jsx?|mjs)$/.test(k));
        return (
          aceito &&
          bases.some((b) => k === b || k.startsWith(`${b}/`)) &&
          !tirar.some((t) => t.length > chave(pasta).length && (k === t || k.startsWith(`${t}/`)))
        );
      }),
  };
  const opcoesLidas = ts.parseJsonConfigFileContent(lido.config, host, pasta, { noEmit: true }, config);
  if (opcoesLidas.fileNames.length === 0) continue;
  const opcoes = { ...opcoesLidas.options, noEmit: true, composite: false, incremental: false, skipLibCheck: true };
  for (const padrao of Object.keys(opcoes.paths || {})) aliases.push(padrao.replace(/\*$/, ""));
  const hostTs = ts.createCompilerHost(opcoes, true);
  Object.assign(hostTs, { fileExists: existe, readFile: ler, directoryExists: pastaExiste });
  const fonteDoDisco = hostTs.getSourceFile.bind(hostTs);
  hostTs.getSourceFile = (nome, versao, ...resto) => {
    const k = chave(nome);
    if (excluidos.has(k)) return undefined;
    if (virtuais.has(k)) return ts.createSourceFile(nome, virtuais.get(k), versao, true);
    return fonteDoDisco(nome, versao, ...resto);
  };
  const temPacotes = instalado(pasta);
  const programa = ts.createProgram(opcoesLidas.fileNames, opcoes, hostTs);
  for (const d of [...programa.getSyntacticDiagnostics(), ...programa.getSemanticDiagnostics()]) {
    if (!d.file || IGNORAR.test(relativo(d.file.fileName))) continue;
    const texto = ts.flattenDiagnosticMessageText(d.messageText, " ");
    if (!temPacotes) {
      const importRelativo = d.code === 2307 && /module '\.{1,2}\//.test(texto);
      const importMeta = d.code === 2339 && texto.includes("ImportMeta");
      const sintaxe = d.code < 2000;
      if (!SEM_INSTALAR.has(d.code) && !importRelativo && !importMeta && !sintaxe) continue;
    }
    const linha = d.file.getLineAndCharacterOfPosition(d.start || 0).line + 1;
    anotar(`${relativo(d.file.fileName)}:${linha}: ${texto.slice(0, 220)}`);
  }
}

// Imports de pacotes que não estão no package.json mais próximo.
const nativos = new Set(builtinModules);
function pacoteMaisProximo(arquivo) {
  for (let p = path.dirname(arquivo); p.length >= raiz.length; p = path.dirname(p)) {
    const texto = ler(path.join(p, "package.json"));
    if (texto !== undefined) {
      try {
        return { pasta: p, dados: JSON.parse(texto) };
      } catch {
        return null;
      }
    }
    if (path.resolve(p) === raiz) break;
  }
  return null;
}
for (const arquivo of todos.values()) {
  if (!/\.(ts|tsx|mts|js|jsx|mjs)$/.test(arquivo) || arquivo.endsWith(".d.ts")) continue;
  const dono = pacoteMaisProximo(arquivo);
  if (!dono) continue;
  const d = dono.dados;
  const declarados = { ...d.dependencies, ...d.devDependencies, ...d.peerDependencies, ...d.optionalDependencies };
  for (const { fileName: nome } of ts.preProcessFile(ler(arquivo) || "", true, true).importedFiles) {
    if (/^[./#]|^node:|^virtual:|^https?:/.test(nome) || aliases.some((a) => a && nome.startsWith(a))) continue;
    const pacote = nome.startsWith("@") ? nome.split("/").slice(0, 2).join("/") : nome.split("/")[0];
    if (nativos.has(pacote) || pacote === d.name || declarados[pacote] || declarados[`@types/${pacote}`]) continue;
    anotar(`${relativo(arquivo)}: usa "${pacote}", que não está em ${relativo(path.join(dono.pasta, "package.json"))}`);
  }
}

// Vite + TypeScript sem os tipos do cliente: import de CSS e import.meta.env não compilam.
for (const pkg of [...todos.values()].filter((p) => p.endsWith("/package.json"))) {
  let d;
  try {
    d = JSON.parse(ler(pkg));
  } catch {
    continue;
  }
  const deps = { ...d.dependencies, ...d.devDependencies };
  if (!deps.vite || !deps.typescript) continue;
  const pasta = `${chave(path.dirname(pkg))}/`;
  const temTipos = [...todos.values()].some(
    (p) => chave(p).startsWith(pasta) && /(\.d\.ts|tsconfig[\w.-]*\.json)$/.test(p) && (ler(p) || "").includes("vite/client"),
  );
  if (!temTipos) anotar(`${relativo(pkg)}: projeto Vite com TypeScript sem src/vite-env.d.ts (/// <reference types="vite/client" />)`);
}

process.stdout.write(JSON.stringify(erros));
