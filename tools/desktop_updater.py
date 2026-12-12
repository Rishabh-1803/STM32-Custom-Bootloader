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

def enable_dpi():
    """Request native rendering before Tk creates its first window."""
    if sys.platform == "win32":
        import ctypes
        user = ctypes.windll.user32
        try:
            # Windows 10 per-monitor v2. A manifest may already set awareness.
            if user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return
        except AttributeError:
            pass
        user.SetProcessDPIAware()


class Updater:
    def __init__(self, root):
        self.root = root
        root.title("STM32F411 Blackpill Firmware Updater")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=1)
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
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        # Point sizes follow Tk's display scaling. Leave system colours intact.
        self.unit = max(1, round(root.winfo_fpixels("1i") / 12))
        u = self.unit
        menu = tk.Menu(root)
        files = tk.Menu(menu, tearoff=False)
        files.add_command(label="Open package...", command=self.choose, accelerator="Ctrl+O")
        files.add_command(label="Save log as...", command=self.save, accelerator="Ctrl+S")
        files.add_separator()
        files.add_command(label="Exit", command=self.close)
        menu.add_cascade(label="File", menu=files)
        menu.add_command(label="Refresh ports", command=self.scan)
        menu.add_command(label="Help", command=self.help)
        root.configure(menu=menu)
        root.bind("<Control-o>", lambda e: self.choose())
        root.bind("<Control-s>", lambda e: self.save())

        def group(index, label):
            frame = ttk.LabelFrame(root, text=label, padding=u)
            frame.grid(row=index, column=0, sticky="nsew", padx=2*u, pady=(u, 0))
            return frame

        package = group(0, "Firmware package")
        package.columnconfigure(0, weight=1)
        self.filename = ttk.Entry(package, textvariable=self.file, state="readonly", width=40)
        self.filename.grid(row=0, column=0, sticky="ew")
        self.browse = ttk.Button(package, text="Browse...", command=self.choose)
        self.browse.grid(row=0, column=1, padx=u)
        self.verify = ttk.Button(package, text="Verify offline", command=lambda: self.start("verify"))
        self.verify.grid(row=0, column=2)

        device = group(1, "Connection")
        device.columnconfigure(1, weight=1)
        for col, label in enumerate(("Interface", "Serial port", "", "Confirmed version")):
            ttk.Label(device, text=label).grid(row=0, column=col, sticky="w")
        self.mode = ttk.Combobox(device, values=("USB CDC", "UART"), textvariable=self.transport,
                                 state="readonly", width=11)
        self.ports = ttk.Combobox(device, textvariable=self.selected, state="readonly", width=31)
        self.refresh = ttk.Button(device, text="Refresh", command=self.scan)
        self.version = ttk.Entry(device, textvariable=self.current, width=16)
        for col, item in enumerate((self.mode, self.ports, self.refresh, self.version)):
            item.grid(row=1, column=col, sticky="ew", padx=(0, u if col < 3 else 0), pady=u//2)
        self.hint = tk.StringVar()
        ttk.Label(device, textvariable=self.hint).grid(row=2, column=0, columnspan=4, sticky="w")

        actions = group(2, "Transfer")
        actions.columnconfigure(0, weight=1)
        self.bar = ttk.Progressbar(actions, maximum=100)
        self.bar.grid(row=0, column=0, sticky="ew")
        ttk.Label(actions, textvariable=self.percent, width=5, anchor="e").grid(row=0, column=1)
        self.ram = ttk.Button(actions, text="Test in RAM", command=lambda: self.start("ram"))
        self.ram.grid(row=0, column=2, padx=u)
        self.flash = ttk.Button(actions, text="Stage to flash...", command=lambda: self.start("stage"))
        self.flash.grid(row=0, column=3)

        history = group(3, "Session log")
        history.columnconfigure(0, weight=1)
        history.rowconfigure(0, weight=1)
        self.logbox = tk.Text(history, height=10, width=86, state="disabled", wrap="char",
                              font=("Consolas", 10), relief="sunken", bd=1, padx=u, pady=u)
        self.logbox.grid(row=0, column=0, columnspan=2, sticky="nsew")
        scroll = ttk.Scrollbar(history, command=self.logbox.yview)
        scroll.grid(row=0, column=2, sticky="ns")
        self.logbox.configure(yscrollcommand=scroll.set)
        ttk.Button(history, text="Save log...", command=self.save).grid(row=1, column=1, sticky="e", pady=(u, 0))
        status = ttk.Frame(root, relief="sunken", padding=u//2)
        status.grid(row=4, column=0, sticky="ew", pady=(u, 0))
        status.columnconfigure(0, weight=1)
        self.state_label = ttk.Label(status, textvariable=self.status, width=1, anchor="w")
        self.state_label.grid(row=0, column=0, sticky="ew")
        status.bind("<Configure>", lambda e: self.state_label.configure(wraplength=max(100, e.width-3*u)))
        ttk.Sizegrip(status).grid(row=0, column=1, sticky="se")
        self.controls = [self.browse, self.verify, self.mode, self.ports, self.refresh,
                         self.version, self.ram, self.flash]
        self.selected.trace_add("write", self.buttons)
        self.current.trace_add("write", self.buttons)
        self.scan()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(80, self.poll)

    def help(self):
        messagebox.showinfo("Using the updater",
            "Browse verifies the file automatically. Verify offline repeats that check.\n\n"
            "For transfer, hold KEY through RESET, release KEY and refresh ports. Select the "
            "board or UART bridge. A listed port does not guarantee a connected board.\n\n"
            "Test in RAM leaves flash unchanged. Staging requires the confirmed version from "
            "readback. After staging, reset with KEY released and verify promotion separately.")

    def buttons(self, *_):
        ready = not self.busy and self.path is not None and self.selected.get() in self.port_map
        self.ram.state(["!disabled" if ready else "disabled"])
        self.flash.state(["!disabled" if ready and self.current.get().strip() else "disabled"])
        self.verify.state(["!disabled" if self.path and not self.busy else "disabled"])

    def log(self, text):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", f"{datetime.now():%H:%M:%S}  {text}\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def scan(self):
        if self.busy:
            return
        hidden = 0
        try:
            ports = sorted(list_ports.comports())
            self.port_map = {}
            for p in ports:
                if "bluetooth" in str(p.description).lower() or "BTHENUM" in str(p.hwid).upper():
                    hidden += 1
                    continue
                self.port_map[f"{p.device} - {p.description}"] = p.device
        except OSError as error:
            self.port_map = {}
            self.log(str(error))
        self.ports["values"] = tuple(self.port_map)
        if self.selected.get() not in self.port_map:
            self.selected.set("")
        self.hint.set("Select the board or UART bridge. Port identity is not verified." if self.port_map
                      else "Offline mode. Connect a board or UART bridge, then click Refresh.")
        self.log(f"Port scan: {len(self.port_map)} available, {hidden} Bluetooth hidden. No board queried.")
        self.buttons()

    def choose(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(filetypes=[("Firmware packages", "*.signed *.enc"), ("All files", "*")])
        if path:
            self.path = Path(path)
            self.file.set(str(self.path))
            self.filename.xview_moveto(1)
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
        self.buttons()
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
                label = ("Envelope signature verified. Device decryption pending. "
                         if update.data.startswith(b"F4E1") else "Signature and vectors verified. ")
                version = "No confirmed version entered." if update.current is None else "Version check passed."
                self.finish("Offline: " + label + version)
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
    enable_dpi()
    window = tk.Tk()
    window.withdraw()
    app = Updater(window)
    window.update_idletasks()
    window.minsize(window.winfo_reqwidth(), window.winfo_reqheight() - app.unit * 7)
    if "--self-test" in sys.argv:
        load_key(default_header())
        window.destroy()
    else:
        window.deiconify()
        window.mainloop()
