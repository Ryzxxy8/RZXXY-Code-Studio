
"use client";

import { useEffect, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  Code2,
  Folder,
  Terminal,
  Bot,
  GitBranch,
  Settings,
  FileCode,
  Plus,
  Save,
  Trash2,
} from "lucide-react";

type FileItem = {
  id: string;
  name: string;
  language: string;
  content: string;
};

const initialFiles: FileItem[] = [
  {
    id: "main-python",
    name: "main.py",
    language: "python",
    content: 'print("Hello, RZXXY Code Studio!")\n\nname = "RZX"\nprint(name)',
  },
];

function getLanguage(filename: string) {
  const extension = filename.split(".").pop()?.toLowerCase();

  const languageMap: Record<string, string> = {
    py: "python",
    js: "javascript",
    jsx: "javascript",
    ts: "typescript",
    tsx: "typescript",
    html: "html",
    css: "css",
    json: "json",
    md: "markdown",
  };

  return languageMap[extension ?? ""] ?? "plaintext";
}

export default function Home() {
  const [files, setFiles] = useState<FileItem[]>(initialFiles);
  const [activeId, setActiveId] = useState("main-python");
  const [loaded, setLoaded] = useState(false);
  const [saveStatus, setSaveStatus] = useState("All changes saved");

  const activeFile = files.find((file) => file.id === activeId);

  // Load saved files from browser storage
  useEffect(() => {
    try {
      const saved = localStorage.getItem("rzx-code-studio-files");

      if (saved) {
        const parsed = JSON.parse(saved) as FileItem[];

        if (Array.isArray(parsed) && parsed.length > 0) {
          setFiles(parsed);
          setActiveId(parsed[0].id);
        }
      }
    } catch {
      console.error("Could not load saved files.");
    }

    setLoaded(true);
  }, []);

  // Auto-save changes
  useEffect(() => {
    if (!loaded) return;

    setSaveStatus("Saving...");

    const timer = window.setTimeout(() => {
      try {
        localStorage.setItem(
          "rzx-code-studio-files",
          JSON.stringify(files)
        );
        setSaveStatus("All changes saved");
      } catch {
        setSaveStatus("Save failed");
      }
    }, 500);

    return () => window.clearTimeout(timer);
  }, [files, loaded]);

  function addFile() {
    const filename = window.prompt(
      "Enter a file name:",
      "untitled.py"
    );

    if (!filename || !filename.trim()) return;

    const cleanName = filename.trim();

    if (files.some((file) => file.name === cleanName)) {
      window.alert("A file with this name already exists.");
      return;
    }

    const newFile: FileItem = {
      id: `${Date.now()}`,
      name: cleanName,
      language: getLanguage(cleanName),
      content: "",
    };

    setFiles((current) => [...current, newFile]);
    setActiveId(newFile.id);
  }

  function deleteFile(id: string) {
    if (files.length <= 1) {
      window.alert("At least one file must remain.");
      return;
    }

    const confirmed = window.confirm("Delete this file?");

    if (!confirmed) return;

    const updatedFiles = files.filter((file) => file.id !== id);
    setFiles(updatedFiles);

    if (activeId === id) {
      setActiveId(updatedFiles[0].id);
    }
  }

  function updateCode(value: string) {
    setFiles((current) =>
      current.map((file) =>
        file.id === activeId
          ? { ...file, content: value }
          : file
      )
    );
  }

  function saveNow() {
    try {
      localStorage.setItem(
        "rzx-code-studio-files",
        JSON.stringify(files)
      );
      setSaveStatus("All changes saved");
    } catch {
      setSaveStatus("Save failed");
    }
  }

  return (
    <main className="studio">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">R</div>
          RZXXY Code Studio
        </div>

        <div className="top-actions">
          <span>● Workspace Ready</span>
          <button className="btn" onClick={saveNow}>
            <Save size={14} /> Save
          </button>
          <button className="btn">
            <Settings size={14} /> Settings
          </button>
        </div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <div className="explorer-heading">
            <div className="side-label">EXPLORER</div>
            <button
              className="icon-btn"
              onClick={addFile}
              title="Create new file"
              aria-label="Create new file"
            >
              <Plus size={17} />
            </button>
          </div>

          <div className="side-label project-label">
            RZXXY PROJECT
          </div>

          {files.map((file) => (
            <div
              key={file.id}
              className={`file-row ${activeId === file.id ? "active" : ""}`}
            >
              <button
                className="file-open"
                onClick={() => setActiveId(file.id)}
              >
                <FileCode size={15} />
                <span>{file.name}</span>
              </button>

              <button
                className="file-delete"
                onClick={() => deleteFile(file.id)}
                title={`Delete ${file.name}`}
                aria-label={`Delete ${file.name}`}
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}

          <button className="new-file-btn" onClick={addFile}>
            <Plus size={14} /> New File
          </button>

          <div className="side-label tools-label">TOOLS</div>
          <div className="file-row tool-row">
            <Terminal size={16} /> Terminal
          </div>
          <div className="file-row tool-row">
            <Bot size={16} /> AI Assistant
          </div>
          <div className="file-row tool-row">
            <GitBranch size={16} /> Source Control
          </div>
          <div className="file-row tool-row">
            <Settings size={16} /> Settings
          </div>
        </aside>

        <section className="main">
          <div className="tabs">
            {activeFile ? (
              <span className="tab active">
                <Code2 size={14} />
                {activeFile.name}
              </span>
            ) : (
              <span className="tab">No file selected</span>
            )}
          </div>

          {activeFile && (
            <>
              <div className="editor-toolbar">
                <span className="language-label">
                  {activeFile.language.toUpperCase()}
                </span>
                <span className="editor-status">
                  {saveStatus}
                </span>
              </div>

              <div className="editor-wrap monaco-wrap">
                <Editor
                  height="100%"
                  language={activeFile.language}
                  value={activeFile.content}
                  onChange={(value) => updateCode(value ?? "")}
                  theme="vs-dark"
                  options={{
                    minimap: { enabled: false },
                    fontSize: 14,
                    fontFamily: "DM Mono, monospace",
                    lineNumbers: "on",
                    roundedSelection: true,
                    scrollBeyondLastLine: false,
                    automaticLayout: true,
                    tabSize: 2,
                    wordWrap: "on",
                    padding: { top: 16 },
                  }}
                />
              </div>
            </>
          )}

          <div className="bottom">
            <div className="bottom-head">
              <span>
                <Terminal size={14} /> TERMINAL
              </span>
              <span>Preview only</span>
            </div>

            <div className="terminal">
              <p>
                <span className="prompt">RZX $</span> Workspace initialized.
              </p>
              <p className="hint">
                Files are saved in this browser automatically.
              </p>
              <p className="hint">
                Secure code execution is not connected yet.
              </p>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
