"use client";

import { useState } from "react";
import {
  Code2,
  Folder,
  Terminal,
  Play,
  Bot,
  GitBranch,
  Settings,
  Search,
  FileCode,
} from "lucide-react";

export default function Home() {
  const [code, setCode] = useState(
    'print("Hello, RZXXY Code Studio!")\n\nname = "RZX"\nprint(name)'
  );

  return (
    <main className="studio">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">R</div>
          RZXXY Code Studio
        </div>
        <div className="top-actions">
          <span>● Workspace Ready</span>
          <button className="btn">Settings</button>
        </div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <div className="side-label">EXPLORER</div>
          <div className="file-row active">
            <FileCode size={16} /> main.py
          </div>
          <div className="file-row">
            <Folder size={16} /> projects
          </div>
          <div className="side-label">TOOLS</div>
          <div className="file-row"><Terminal size={16} /> Terminal</div>
          <div className="file-row"><Bot size={16} /> AI Assistant</div>
          <div className="file-row"><GitBranch size={16} /> Source Control</div>
          <div className="file-row"><Settings size={16} /> Settings</div>
        </aside>

        <section className="main">
          <div className="tabs">
            <span className="tab active">
              <Code2 size={14} /> main.py
            </span>
          </div>

          <div className="editor-wrap">
            <div className="line-numbers">1{"\n"}2{"\n"}3{"\n"}4{"\n"}5</div>
            <textarea
              className="editor"
              value={code}
              onChange={(event) => setCode(event.target.value)}
              spellCheck={false}
              aria-label="Python code editor"
            />
          </div>

          <div className="bottom">
            <div className="bottom-head">
              <span><Terminal size={14} /> TERMINAL</span>
              <span>Python · Preview only</span>
            </div>
            <div className="terminal">
              <p><span className="prompt">RZX $</span> Workspace initialized.</p>
              <p className="hint">Code execution sandbox is not connected yet.</p>
              <p className="hint">Your code is editable. Run will be enabled after sandbox setup.</p>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
