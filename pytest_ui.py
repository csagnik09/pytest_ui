import queue
import shlex
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText
import webbrowser


BASE_DIR = Path(__file__).resolve().parent


class PytestRunnerUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Pytest Test Runner")
        self.root.geometry("900x600")

        self.output_queue: queue.Queue = queue.Queue()
        self.process = None

        self.project_dir_var = tk.StringVar(value=str(BASE_DIR))
        self.target_var = tk.StringVar(value="")
        self.pytest_args_var = tk.StringVar(value="")
        self.create_report_var = tk.BooleanVar(value=False)
        self.report_file_var = tk.StringVar(value="report.html")
        self.status_var = tk.StringVar(value="Ready")
        self.discovered_tests = []
        self.test_vars = {}

        self._build_ui()
        self.root.after(100, self._poll_output_queue)

    def _build_ui(self):
        control_frame = ttk.Frame(self.root, padding=12)
        control_frame.pack(fill="x")

        ttk.Label(control_frame, text="Pytest project folder:").grid(row=0, column=0, sticky="w")
        ttk.Entry(
            control_frame,
            textvariable=self.project_dir_var,
            width=64,
        ).grid(row=0, column=1, columnspan=3, padx=8, pady=6, sticky="we")
        ttk.Button(control_frame, text="Browse", command=self.browse_project_folder).grid(
            row=0, column=4, padx=8, pady=6
        )

        ttk.Label(control_frame, text="Test target (optional):").grid(row=1, column=0, sticky="w")
        ttk.Entry(
            control_frame,
            textvariable=self.target_var,
            width=64,
        ).grid(row=1, column=1, columnspan=4, padx=8, pady=6, sticky="we")

        ttk.Label(control_frame, text="Extra pytest args (optional):").grid(
            row=2, column=0, sticky="w"
        )
        ttk.Entry(
            control_frame,
            textvariable=self.pytest_args_var,
            width=64,
        ).grid(row=2, column=1, columnspan=4, padx=8, pady=6, sticky="we")

        self.run_button = ttk.Button(control_frame, text="Run tests", command=self.run_tests)
        self.run_button.grid(row=3, column=0, padx=8, pady=(8, 2), sticky="w")

        self.discover_button = ttk.Button(
            control_frame, text="Discover tests", command=self.discover_tests
        )
        self.discover_button.grid(row=4, column=0, padx=8, pady=(4, 6), sticky="w")

        ttk.Checkbutton(
            control_frame,
            text="Generate HTML report (requires pytest-html)",
            variable=self.create_report_var,
        ).grid(row=3, column=1, padx=8, pady=(8, 2), sticky="w")

        ttk.Label(control_frame, text="Report file:").grid(row=3, column=2, sticky="e")
        ttk.Entry(control_frame, textvariable=self.report_file_var, width=20).grid(
            row=3, column=3, padx=8, pady=(8, 2), sticky="w"
        )

        ttk.Button(control_frame, text="Open report", command=self.open_report).grid(
            row=3, column=4, padx=8, pady=(8, 2), sticky="e"
        )
        ttk.Button(control_frame, text="Clear logs", command=self.clear_logs).grid(
            row=4, column=4, padx=8, pady=(4, 6), sticky="e"
        )

        status_frame = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        status_frame.pack(fill="x")
        ttk.Label(status_frame, text="Status:").pack(side="left")
        ttk.Label(status_frame, textvariable=self.status_var).pack(side="left", padx=4)

        tests_frame = ttk.LabelFrame(self.root, text="Select Tests To Run (optional)", padding=8)
        tests_frame.pack(fill="both", expand=False, padx=12, pady=(0, 8))

        tests_actions = ttk.Frame(tests_frame)
        tests_actions.pack(fill="x")
        ttk.Button(tests_actions, text="Select all", command=self.select_all_tests).pack(side="left")
        ttk.Button(tests_actions, text="Clear selection", command=self.clear_test_selection).pack(
            side="left", padx=8
        )

        self.tests_canvas = tk.Canvas(tests_frame, height=180, highlightthickness=0)
        self.tests_canvas.pack(side="left", fill="both", expand=True, pady=(8, 0))

        tests_scrollbar = ttk.Scrollbar(
            tests_frame, orient="vertical", command=self.tests_canvas.yview
        )
        tests_scrollbar.pack(side="right", fill="y", pady=(8, 0))
        self.tests_canvas.configure(yscrollcommand=tests_scrollbar.set)

        self.tests_inner_frame = ttk.Frame(self.tests_canvas)
        self.tests_canvas.create_window((0, 0), window=self.tests_inner_frame, anchor="nw")
        self.tests_inner_frame.bind(
            "<Configure>",
            lambda _event: self.tests_canvas.configure(
                scrollregion=self.tests_canvas.bbox("all")
            ),
        )

        ttk.Label(
            self.tests_inner_frame,
            text="Click 'Discover tests' to load test checkboxes.",
        ).pack(anchor="w")

        self.log_box = ScrolledText(self.root, wrap="word", font=("Menlo", 11))
        self.log_box.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.log_box.configure(state="disabled")

    def append_log(self, message: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", message)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def clear_logs(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def browse_project_folder(self):
        selected = filedialog.askdirectory(initialdir=self.project_dir_var.get() or str(BASE_DIR))
        if selected:
            self.project_dir_var.set(selected)

    def run_tests(self):
        if self.process is not None:
            return

        project_dir = Path(self.project_dir_var.get()).expanduser()
        if not project_dir.exists() or not project_dir.is_dir():
            self.status_var.set("Invalid project folder path.")
            return

        cmd = [sys.executable, "-m", "pytest"]
        selected_tests = [node_id for node_id, var in self.test_vars.items() if var.get()]
        if selected_tests:
            cmd.extend(selected_tests)
        elif self.target_var.get().strip():
            cmd.extend(shlex.split(self.target_var.get().strip()))
        if self.pytest_args_var.get().strip():
            cmd.extend(shlex.split(self.pytest_args_var.get().strip()))
        if self.create_report_var.get():
            report_file = self.report_file_var.get().strip() or "report.html"
            cmd.extend([f"--html={report_file}", "--self-contained-html"])

        self.append_log(f"\nRunning command: {' '.join(cmd)}\n\n")
        self.status_var.set("Running...")
        self.run_button.configure(state="disabled")

        thread = threading.Thread(target=self._run_subprocess, args=(cmd, project_dir), daemon=True)
        thread.start()

    def discover_tests(self):
        if self.process is not None:
            self.status_var.set("Wait for current run to complete before discovery.")
            return

        project_dir = Path(self.project_dir_var.get()).expanduser()
        if not project_dir.exists() or not project_dir.is_dir():
            self.status_var.set("Invalid project folder path.")
            return

        self.discover_button.configure(state="disabled")
        self.status_var.set("Discovering tests...")
        self.append_log("\nDiscovering tests using: python -m pytest --collect-only -q\n\n")
        thread = threading.Thread(
            target=self._discover_tests_subprocess, args=(project_dir,), daemon=True
        )
        thread.start()

    def _discover_tests_subprocess(self, project_dir: Path):
        cmd = [sys.executable, "-m", "pytest", "--collect-only", "-q"]
        process = subprocess.Popen(
            cmd,
            cwd=project_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        output_lines = []
        assert process.stdout is not None
        for line in process.stdout:
            output_lines.append(line.rstrip("\n"))
            self.output_queue.put(("log", line))

        return_code = process.wait()
        collected = self._parse_collected_tests(output_lines)
        self.output_queue.put(("tests_discovered", (return_code, collected)))

    def _parse_collected_tests(self, lines):
        tests = []
        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("="):
                continue
            if "collected" in line and "in " in line:
                continue
            if line.startswith("ERROR") or line.startswith("INTERNALERROR"):
                continue
            if "::" in line or line.endswith(".py"):
                tests.append(line)

        # Preserve order and remove duplicates.
        deduped = []
        seen = set()
        for node_id in tests:
            if node_id not in seen:
                deduped.append(node_id)
                seen.add(node_id)
        return deduped

    def _rebuild_test_checkboxes(self):
        for widget in self.tests_inner_frame.winfo_children():
            widget.destroy()

        if not self.discovered_tests:
            ttk.Label(
                self.tests_inner_frame,
                text="No tests discovered. Check logs or project path.",
            ).pack(anchor="w")
            return

        for node_id in self.discovered_tests:
            var = tk.BooleanVar(value=False)
            self.test_vars[node_id] = var
            ttk.Checkbutton(self.tests_inner_frame, text=node_id, variable=var).pack(anchor="w")

    def select_all_tests(self):
        for var in self.test_vars.values():
            var.set(True)

    def clear_test_selection(self):
        for var in self.test_vars.values():
            var.set(False)

    def _run_subprocess(self, cmd, project_dir: Path):
        self.process = subprocess.Popen(
            cmd,
            cwd=project_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.output_queue.put(("log", line))

        return_code = self.process.wait()
        self.output_queue.put(("done", return_code))
        self.process = None

    def _poll_output_queue(self):
        while not self.output_queue.empty():
            event_type, payload = self.output_queue.get()
            if event_type == "log":
                self.append_log(payload)
            elif event_type == "done":
                if payload == 0:
                    self.status_var.set("Completed: all selected tests passed.")
                else:
                    self.status_var.set("Completed: there were test failures.")
                self.run_button.configure(state="normal")
            elif event_type == "tests_discovered":
                return_code, collected_tests = payload
                self.discover_button.configure(state="normal")
                self.discovered_tests = collected_tests
                self.test_vars = {}
                self._rebuild_test_checkboxes()
                if return_code == 0 and collected_tests:
                    self.status_var.set(f"Discovered {len(collected_tests)} tests.")
                elif return_code == 0 and not collected_tests:
                    self.status_var.set("No tests were discovered.")
                else:
                    self.status_var.set(
                        "Discovery finished with errors. Check logs; partial list may be shown."
                    )

        self.root.after(100, self._poll_output_queue)

    def open_report(self):
        project_dir = Path(self.project_dir_var.get()).expanduser()
        report_file = self.report_file_var.get().strip() or "report.html"
        report_path = project_dir / report_file

        if report_path.exists():
            webbrowser.open(report_path.resolve().as_uri())
            self.status_var.set(f"Opened {report_file} in your browser.")
        else:
            self.status_var.set(f"{report_file} not found in selected project folder.")


def main():
    root = tk.Tk()
    PytestRunnerUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
