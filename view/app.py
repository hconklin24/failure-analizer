from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

from controller.main_controller import MainController
from controller.settings_controller import EnvSettingsController


class FailureAnalyzerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        # Use a stable ttk theme and explicit colors so widgets render
        # correctly in macOS dark mode.
        try:
            style = ttk.Style()
            style.theme_use("clam")
            style.configure("TFrame", background="#2b2f33")
            style.configure("TLabel", background="#2b2f33", foreground="#ffffff")
            style.configure("TEntry", fieldbackground="#3a3f43", foreground="#ffffff")
            style.configure("TButton", background="#3a3f43", foreground="#ffffff")
            style.configure("TNotebook", background="#2b2f33")
            style.configure("TCheckbutton", background="#2b2f33", foreground="#ffffff")
        except Exception:
            # If styling fails for some reason, fall back silently.
            pass

        self.title("Failure Analyzer")
        self.geometry("700x560")
        self.resizable(False, False)
        self.configure(bg="#2b2f33")

        self.controller = MainController()
        self.env_entries: dict[str, tk.Entry] = {}

        self._build_ui()
        self._load_settings()

    def _build_ui(self) -> None:
        notebook = ttk.Notebook(self)
        notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        notebook.add(self._build_runs_tab(notebook), text="Runs")
        notebook.add(self._build_settings_tab(notebook), text="Settings")

    def _build_runs_tab(self, parent: ttk.Notebook) -> ttk.Frame:
        frame = ttk.Frame(parent)

        source_label = ttk.Label(frame, text="Pipeline source:")
        source_label.grid(row=0, column=0, sticky="w", pady=(12, 4))

        self.source_combo = ttk.Combobox(
            frame,
            values=self.controller.get_run_sources(),
            state="readonly",
            width=24,
        )
        self.source_combo.current(0)
        self.source_combo.grid(row=0, column=1, sticky="w", padx=(4, 0), pady=(12, 4))

        load_button = ttk.Button(frame, text="Refresh runs", command=self._refresh_runs)
        load_button.grid(row=0, column=2, sticky="e", padx=(8, 0), pady=(12, 4))

        agent_label = ttk.Label(frame, text="Analysis agent:")
        agent_label.grid(row=1, column=0, sticky="w", pady=(4, 4))

        agents = self.controller.get_analysis_agents()
        self._agent_keys = [key for key, _ in agents]
        self.agent_combo = ttk.Combobox(
            frame,
            values=[name for _, name in agents],
            state="readonly",
            width=24,
        )
        self.agent_combo.current(0)
        self.agent_combo.grid(row=1, column=1, sticky="w", padx=(4, 0), pady=(4, 4))

        runs_label = ttk.Label(frame, text="Available runs:")
        runs_label.grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 4))

        self.runs_listbox = tk.Listbox(
            frame,
            height=12,
            width=80,
            bg="#3a3f43",
            fg="#ffffff",
            selectbackground="#5a5f64",
            selectforeground="#ffffff",
            highlightthickness=0,
        )
        self.runs_listbox.grid(row=3, column=0, columnspan=3, sticky="nsew")

        self.analyze_button = ttk.Button(frame, text="Analyze selected run", command=self._analyze_selected_run)
        self.analyze_button.grid(row=4, column=2, sticky="e", pady=(10, 12))

        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(3, weight=1)

        self._refresh_runs()
        return frame

    def _build_settings_tab(self, parent: ttk.Notebook) -> ttk.Frame:
        frame = ttk.Frame(parent)

        description = ttk.Label(
            frame,
            text="Manage pipeline environment variables and model settings.",
            wraplength=640,
            justify="left",
        )
        description.grid(row=0, column=0, columnspan=2, sticky="w", pady=(12, 14))

        keys = [
            "CLAUDE_API_KEY",
            "ADO_ORG_URL",
            "ADO_PROJECT",
            "ADO_PAT",
            "GITHUB_TOKEN",
            "MODEL_NAME",
            "LOG_DOWNLOAD_DIR",
        ]

        for index, key in enumerate(keys, start=1):
            label = ttk.Label(frame, text=f"{key}:")
            label.grid(row=index, column=0, sticky="w", padx=(0, 8), pady=6)

            # Mask secret values (API key, token) so they aren't shoulder-surfable.
            show = "*" if key in EnvSettingsController.SECRET_KEYS else ""
            entry = ttk.Entry(frame, width=56, show=show)
            entry.grid(row=index, column=1, sticky="w", pady=6)
            self.env_entries[key] = entry

        save_button = ttk.Button(frame, text="Save settings", command=self._save_settings)
        save_button.grid(row=len(keys) + 1, column=1, sticky="e", pady=(18, 12))

        reload_button = ttk.Button(frame, text="Reload from .env", command=self._load_settings)
        reload_button.grid(row=len(keys) + 1, column=0, sticky="w", pady=(18, 12))

        # --- Evaluations (Layer 4) — opt-in because it makes real API calls ----
        # The toggle is intentionally not persisted: it defaults off every session
        # so evaluations can never run unattended from a stale setting.
        self.evals_enabled = tk.BooleanVar(value=False)

        ttk.Separator(frame, orient="horizontal").grid(
            row=len(keys) + 2, column=0, columnspan=2, sticky="ew", pady=(8, 10)
        )

        evals_label = ttk.Label(
            frame,
            text=(
                "Evaluations run the analysis agent against the bundled sample "
                "logs and score each output. This makes real Claude API calls "
                "and consumes tokens."
            ),
            wraplength=640,
            justify="left",
        )
        evals_label.grid(row=len(keys) + 3, column=0, columnspan=2, sticky="w", pady=(0, 6))

        enable_check = ttk.Checkbutton(
            frame,
            text="Enable evaluations (off by default each session)",
            variable=self.evals_enabled,
        )
        enable_check.grid(row=len(keys) + 4, column=0, columnspan=2, sticky="w")

        self.run_evals_button = ttk.Button(
            frame, text="Run evaluations", command=self._run_evaluations
        )
        self.run_evals_button.grid(row=len(keys) + 5, column=0, sticky="w", pady=(8, 12))

        return frame

    def _refresh_runs(self) -> None:
        source = self.source_combo.get()
        self.runs_listbox.delete(0, tk.END)
        # Listing Azure DevOps runs calls out to ADO and can fail on missing
        # config or connectivity; surface that instead of killing the handler.
        try:
            runs = self.controller.get_available_runs(source)
        except Exception as exc:
            messagebox.showerror("Could not load runs", str(exc))
            return
        for run in runs:
            self.runs_listbox.insert(tk.END, run)
        # Auto-select the first available run so it is visible immediately.
        if self.runs_listbox.size() > 0:
            self.runs_listbox.selection_set(0)
            self.runs_listbox.activate(0)

    def _analyze_selected_run(self) -> None:
        selection = self.runs_listbox.curselection()
        if not selection:
            messagebox.showwarning("No selection", "Please choose a run to analyze.")
            return

        run_name = self.runs_listbox.get(selection[0])
        source = self.source_combo.get()
        agent_key = self._agent_keys[self.agent_combo.current()]

        # The API call blocks, so run it off the Tk main thread to keep the UI
        # responsive, then marshal the result back via self.after(...).
        self.analyze_button.configure(state="disabled", text="Analyzing…")
        thread = threading.Thread(
            target=self._run_analysis, args=(run_name, source, agent_key), daemon=True
        )
        thread.start()

    def _run_analysis(self, run_name: str, source: str, agent_key: str) -> None:
        try:
            result = self.controller.analyze_run(run_name, source, agent_key)
        except Exception as exc:  # surface API/key errors in the UI
            message = str(exc)
            self.after(0, lambda: self._on_analysis_error(message))
            return
        self.after(0, lambda: self._on_analysis_done(run_name, result))

    def _on_analysis_done(self, run_name: str, result: str) -> None:
        self._reset_analyze_button()
        self._show_result_window(f"Analysis: {run_name}", result)

    def _on_analysis_error(self, message: str) -> None:
        self._reset_analyze_button()
        messagebox.showerror("Analysis failed", message)

    def _reset_analyze_button(self) -> None:
        self.analyze_button.configure(state="normal", text="Analyze selected run")

    def _run_evaluations(self) -> None:
        if not self.evals_enabled.get():
            messagebox.showinfo(
                "Evaluations disabled",
                "Tick 'Enable evaluations' first — this makes real API calls "
                "that consume tokens.",
            )
            return

        count = self.controller.eval_case_count()
        proceed = messagebox.askyesno(
            "Run evaluations?",
            f"This will make {count} real Claude API call(s) and consume tokens.\n\n"
            "Continue?",
        )
        if not proceed:
            return

        self.run_evals_button.configure(state="disabled", text="Running…")
        thread = threading.Thread(target=self._run_evaluations_worker, daemon=True)
        thread.start()

    def _run_evaluations_worker(self) -> None:
        try:
            report = self.controller.run_evaluations()
        except Exception as exc:  # surface API/key errors in the UI
            message = str(exc)
            self.after(0, lambda: self._on_evals_error(message))
            return
        text = report.format_text()
        self.after(0, lambda: self._on_evals_done(text))

    def _on_evals_done(self, text: str) -> None:
        self._reset_evals_button()
        self._show_result_window("Evaluation report", text)

    def _on_evals_error(self, message: str) -> None:
        self._reset_evals_button()
        messagebox.showerror("Evaluation failed", message)

    def _reset_evals_button(self) -> None:
        self.run_evals_button.configure(state="normal", text="Run evaluations")

    def _show_result_window(self, title: str, body: str) -> None:
        window = tk.Toplevel(self)
        window.title(title)
        window.geometry("640x420")
        window.configure(bg="#2b2f33")

        text = scrolledtext.ScrolledText(
            window,
            wrap="word",
            bg="#3a3f43",
            fg="#ffffff",
            insertbackground="#ffffff",
            highlightthickness=0,
            relief="flat",
        )
        text.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        text.insert("1.0", body)
        text.configure(state="disabled")

    def _load_settings(self) -> None:
        values = self.controller.get_env_settings()
        for key, entry in self.env_entries.items():
            entry.delete(0, tk.END)
            entry.insert(0, values.get(key, ""))

    def _save_settings(self) -> None:
        values = {key: entry.get().strip() for key, entry in self.env_entries.items()}
        self.controller.save_env_settings(values)
        messagebox.showinfo("Settings saved", "Environment variables were saved to .env")


def main() -> None:
    app = FailureAnalyzerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
