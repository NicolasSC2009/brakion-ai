// Analisa JS/TS vindo da entrada padrão e devolve os erros de SINTAXE em JSON. Não executa nada.
const ts = require(process.argv[2]);
const sufixo = process.argv[3];
const texto = require("node:fs").readFileSync(0, "utf-8");
const arquivo = ts.createSourceFile(`arquivo${sufixo}`, texto, ts.ScriptTarget.Latest, true);
const erros = (arquivo.parseDiagnostics || []).map((d) => ({
  linha: arquivo.getLineAndCharacterOfPosition(d.start).line + 1,
  texto: ts.flattenDiagnosticMessageText(d.messageText, " "),
}));
process.stdout.write(JSON.stringify(erros));
