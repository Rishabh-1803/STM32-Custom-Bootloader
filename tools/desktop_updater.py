"""STM32F411 desktop updater. All serial work runs outside the Tk event loop."""
from datetime import datetime
from pathlib import Path
from queue import Queue, Empty
import sys
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from serial.tools import list_ports
from update_session import prepare, transfer, default_header
from verify_recovery import load_key

INK, TEAL, PAPER = "#142c40", "#006c62", "#f2f6f9"


class Updater:
    def __init__(self, root):
        self.root = root
        root.title("Blackpill  |  Firmware updater")
        root.configure(bg=PAPER)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(4, weight=1)
        self.queue = Queue()
        self.busy = False
        self.path = None
        self.port_map = {}
        self.selected = tk.StringVar()
        self.transport = tk.StringVar(value="USB CDC")
        self.current = tk.StringVar()
        self.status = tk.StringVar(value="Choose a signed package to begin.")
        self.file = tk.StringVar(value="No package selected")
        self.percent = tk.StringVar(value="0%")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), foreground=INK)
        style.configure("TFrame", background=PAPER)
        style.configure("TLabel", background=PAPER)
        style.configure("TButton", padding=(12, 7), background="#dfe8ef", borderwidth=0)
        style.configure("Primary.TButton", background=TEAL, foreground="white")
        style.map("Primary.TButton", background=[("disabled", "#c1cfd7"), ("active", "#00564f")])
        style.configure("Horizontal.TProgressbar", background=TEAL, troughcolor="#dce5ec",
                        borderwidth=0, thickness=8)
        header = tk.Frame(root, bg=INK, padx=24, pady=16)
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(header, text="Blackpill firmware updater", fg="white", bg=INK,
                 font=("Segoe UI", 17, "bold")).pack(side="left")
        tk.Label(header, text="STM32F411   /   Ed25519", fg="#91e0d3", bg=INK,
                 font=("Segoe UI", 10, "bold")).pack(side="right")

        def row(index):
            frame = ttk.Frame(root)
            frame.grid(row=index, column=0, sticky="nsew", padx=24, pady=(14, 0))
            return frame

        files = row(1)
        files.columnconfigure(0, weight=1)
        ttk.Label(files, text="01   SIGNED PACKAGE", foreground=TEAL).grid(sticky="w")
        ttk.Label(files, textvariable=self.file, width=32, anchor="w").grid(row=1, column=0, sticky="ew")
        self.browse = ttk.Button(files, text="Choose file…", command=self.choose)
        self.browse.grid(row=1, column=1, padx=(8, 0))
        self.verify = ttk.Button(files, text="Verify offline", command=lambda: self.start("verify"))
        self.verify.grid(row=1, column=2, padx=(8, 0))

        device = row(2)
        device.columnconfigure(1, weight=1)
        for col, title in enumerate(("Transport", "Serial port", "", "Confirmed version")):
            ttk.Label(device, text=title).grid(row=0, column=col, sticky="w")
        self.mode = ttk.Combobox(device, values=("USB CDC", "UART"), textvariable=self.transport,
                                 state="readonly", width=11)
        self.ports = ttk.Combobox(device, textvariable=self.selected, state="readonly", width=25)
        self.refresh = ttk.Button(device, text="Refresh", command=self.scan)
        self.version = ttk.Entry(device, textvariable=self.current, width=16)
        for col, item in enumerate((self.mode, self.ports, self.refresh, self.version)):
            item.grid(row=1, column=col, sticky="ew", padx=(0, 10 if col < 3 else 0), pady=4)
        ttk.Label(device, text="Hold KEY through RESET, then release KEY. Use the confirmed version from readback for staging.",
                  wraplength=680).grid(row=2, column=0, columnspan=4, sticky="w", pady=(4, 0))
        actions = row(3)
        actions.columnconfigure(0, weight=1)
        ttk.Label(actions, text="02   TRANSFER", foreground=TEAL).grid(row=0, column=0, sticky="w")
        self.ram = ttk.Button(actions, text="Test in RAM", command=lambda: self.start("ram"))
        self.ram.grid(row=0, column=1, padx=10)
        self.flash = ttk.Button(actions, text="Stage to flash…", style="Primary.TButton",
                                command=lambda: self.start("stage"))
        self.flash.grid(row=0, column=2)
        self.bar = ttk.Progressbar(actions, maximum=100)
        self.bar.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(12, 5))
        ttk.Label(actions, textvariable=self.status, wraplength=590).grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Label(actions, textvariable=self.percent).grid(row=2, column=2, sticky="e")
        history = row(4)
        history.columnconfigure(0, weight=1)
        history.rowconfigure(1, weight=1)
        ttk.Label(history, text="SESSION LOG", foreground=TEAL).grid(row=0, column=0, sticky="w")
        ttk.Button(history, text="Save log…", command=self.save).grid(row=0, column=1, sticky="e")
        self.logbox = tk.Text(history, height=8, width=80, state="disabled", wrap="word",
                              bg=INK, fg="#e3f5ff", font=("Consolas", 10), bd=0, padx=12, pady=9)
        self.logbox.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(6, 20))
        scroll = ttk.Scrollbar(history, command=self.logbox.yview)
        scroll.grid(row=1, column=2, sticky="ns", pady=(6, 20))
        self.logbox.configure(yscrollcommand=scroll.set)
        self.controls = [self.browse, self.verify, self.mode, self.ports, self.refresh,
                         self.version, self.ram, self.flash]
        self.scan()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(80, self.poll)

    def log(self, text):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", f"{datetime.now():%H:%M:%S}  {text}\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def scan(self):
        try:
            self.port_map = {f"{p.device}  ·  {p.description}": p.device for p in sorted(list_ports.comports())}
        except OSError as error:
            self.port_map = {}
            self.log(str(error))
        self.ports["values"] = tuple(self.port_map)
        if self.selected.get() not in self.port_map:
            self.selected.set("")
        self.log(f"{len(self.port_map)} serial port(s) found. Offline verification is available.")

    def choose(self):
        path = filedialog.askopenfilename(filetypes=[("Signed firmware", "*.signed"), ("All files", "*")])
        if path:
            self.path = Path(path)
            self.file.set(self.path.name)
            self.start("verify")

    def save(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="blackpill-session.txt")
        if path:
            try:
                Path(path).write_text(self.logbox.get("1.0", "end-1c"), encoding="utf-8")
            except OSError as error:
                messagebox.showerror("Cannot save log", str(error))

    def finish(self, text):
        self.busy = False
        for item in self.controls:
            item.state(["!disabled"])
        self.status.set(text)
        self.log(text)

    def start(self, action):
        if self.busy:
            return
        self.bar["value"] = 0
        self.percent.set("0%")
        try:
            if self.path is None:
                raise ValueError("Choose a signed package first.")
            update = prepare(self.path, self.current.get().strip(), self.port_map.get(self.selected.get(), ""),
                             self.transport.get() == "UART", action == "stage")
            self.log(f"{self.path.name}\n{update.report}")
            if action == "verify":
                self.finish("Signature and vectors verified." + (" Version check skipped." if update.current is None else " Version check passed."))
                return
            if not update.port:
                raise ValueError("Select the board's serial port and retry.")
        except (ValueError, OSError) as error:
            self.finish(f"Stopped before transfer. {error}")
            return
        target = f"{self.transport.get()} on {update.port}"
        if update.stage and not messagebox.askokcancel(
                "Replace staged candidate?",
                f"{target}\nConfirmed v{update.current} → candidate v{update.version}\n\n"
                "This replaces the sector 7 candidate. Keep the board powered. Continue?"):
            self.finish("Cancelled before opening the port.")
            return
        self.busy = True
        for item in self.controls:
            item.state(["disabled"])
        self.status.set("Sending package…")
        self.log(f"{target} · {action} · {len(update.data)} bytes")
        Thread(target=self.send, args=(update,), daemon=True).start()

    def send(self, update):
        try:
            result = transfer(update, lambda n, total: self.queue.put(("progress", n * 100 // total)),
                              lambda line: self.queue.put(("log", line)))
        except Exception as error:
            result = f"Transfer failed. {error}"
        self.queue.put(("done", result))

    def poll(self):
        try:
            while True:
                kind, value = self.queue.get_nowait()
                if kind == "progress":
                    self.bar["value"] = value
                    self.percent.set(f"{value}%")
                    if value == 100:
                        self.status.set("Data acknowledged. Checking the receiver…")
                elif kind == "log":
                    self.log(value)
                    self.status.set(value)
                else:
                    self.finish(value)
        except Empty:
            pass
        self.root.after(80, self.poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("Transfer in progress", "Keep power connected until the transfer finishes.")
        else:
            self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    window.withdraw()
    app = Updater(window)
    window.update_idletasks()
    window.minsize(window.winfo_reqwidth(), window.winfo_reqheight() - 65)
    if "--self-test" in sys.argv:
        load_key(default_header())
        window.destroy()
    else:
        window.deiconify()
        window.mainloop()
