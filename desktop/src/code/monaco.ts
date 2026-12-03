// Monaco 100% local: sem CDN (a CSP do app bloquearia, e o Brakion não depende de internet
// para editar). Os "workers" de linguagem são empacotados pelo Vite.
import { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import EditorWorker from "monaco-editor/editor/editor.worker?worker";
import CssWorker from "monaco-editor/language/css/css.worker?worker";
import HtmlWorker from "monaco-editor/language/html/html.worker?worker";
import JsonWorker from "monaco-editor/language/json/json.worker?worker";
import TsWorker from "monaco-editor/language/typescript/ts.worker?worker";

self.MonacoEnvironment = {
  getWorker(_id: string, rotulo: string) {
    if (rotulo === "json") return new JsonWorker();
    if (rotulo === "css" || rotulo === "scss" || rotulo === "less") return new CssWorker();
    if (rotulo === "html" || rotulo === "handlebars" || rotulo === "razor") return new HtmlWorker();
    if (rotulo === "typescript" || rotulo === "javascript") return new TsWorker();
    return new EditorWorker();
  },
};

// Tema nas cores oficiais do Brakion.AI.
monaco.editor.defineTheme("spike", {
  base: "vs-dark",
  inherit: true,
  rules: [
    { token: "comment", foreground: "64748B", fontStyle: "italic" },
    { token: "keyword", foreground: "A5B4FC" },
    { token: "string", foreground: "6EE7B7" },
    { token: "number", foreground: "FCD34D" },
    { token: "type", foreground: "F0ABFC" },
    { token: "function", foreground: "7DD3FC" },
  ],
  colors: {
    "editor.background": "#0B0F17",
    "editor.foreground": "#E2E8F0",
    "editorLineNumber.foreground": "#3B4760",
    "editorLineNumber.activeForeground": "#94A3B8",
    "editor.lineHighlightBackground": "#131926",
    "editor.selectionBackground": "#6366F155",
    "editorCursor.foreground": "#38BDF8",
    "editorIndentGuide.background1": "#1C2436",
    "editorWidget.background": "#1C2436",
    "editorWidget.border": "#28334A",
    "diffEditor.insertedTextBackground": "#34D39922",
    "diffEditor.removedTextBackground": "#F8717122",
    "diffEditor.insertedLineBackground": "#34D39914",
    "diffEditor.removedLineBackground": "#F8717114",
    "scrollbarSlider.background": "#28334A88",
  },
});

loader.config({ monaco });

export { monaco };
