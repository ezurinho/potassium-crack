#!/usr/bin/env python3
"""Arreglar Potassium: fallback one click fix for the Potassium crack.

Uses the same repair sequence as the Installer Repair button and --repair:
copies missing runtime files (never downgrades a newer crack), re-adds the
single auth-host POTASSIUM-CRACK hosts block, trusts the local CA in
CurrentUser Root and LocalMachine Root, writes a fresh fake user.bin, starts the local auth server
and the watcher, then prints a clear OK/BAD diagnose.

Modes:
  python Arreglar-Potassium.py                Tkinter GUI
  python Arreglar-Potassium.py --silent       hidden, log to Crack\\fix.log and stdout
  python Arreglar-Potassium.py --test DIR     sandbox mode, nothing real is changed
  --close                                     close Potassium.exe first (off by default)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_setup():
    try:
        import PotassiumSetup as mod
        return mod
    except Exception:
        pass
    cands = []
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        cands.append(mei)
    cands += [os.path.join(HERE, "..", "installer"), os.path.join(HERE, ".."), HERE]
    for d in cands:
        d = os.path.abspath(d)
        p = os.path.join(d, "PotassiumSetup.py")
        if os.path.isfile(p):
            if d not in sys.path:
                sys.path.insert(0, d)
            import PotassiumSetup as mod
            return mod
    raise ImportError("PotassiumSetup.py not found")


setup = _load_setup()
core = setup.core
TITLE = "Arreglar Potassium"


def newer_installed(crack_dir=None):
    base = crack_dir or setup.Paths().crack
    return setup.newer_installed(base)


def close_potassium():
    return setup.close_potassium()


def fix(paths, logf, close=False):
    return setup.repair(paths, logf, close=close, tool="Arreglar-Potassium")


def run_fix(sandbox=None, pot_dir=None, logf=None, gui_cb=None, close=False):
    paths = setup.Paths(sandbox=sandbox, pot_dir=pot_dir)
    return setup.run_repair(sandbox=sandbox, pot_dir=pot_dir, logf=logf, gui_cb=gui_cb, close=close,
                            log_path=paths.fix_log, header="Arreglar-Potassium", tool="Arreglar-Potassium")


def parse_args(argv):
    opts = {"silent": False, "test": None, "dir": None, "close": False, "help": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--silent":
            opts["silent"] = True
            i += 1
        elif a == "--close":
            opts["close"] = True
            i += 1
        elif a == "--test" and i + 1 < len(argv):
            opts["test"] = argv[i + 1]
            i += 2
        elif a.startswith("--test="):
            opts["test"] = a.split("=", 1)[1]
            i += 1
        elif a == "--dir" and i + 1 < len(argv):
            opts["dir"] = argv[i + 1]
            i += 2
        elif a.startswith("--dir="):
            opts["dir"] = a.split("=", 1)[1]
            i += 1
        elif a in ("-h", "--help"):
            opts["help"] = True
            i += 1
        else:
            i += 1
    return opts


USAGE = (
    "Arreglar-Potassium: one click fix for the Potassium crack.\n"
    "  python Arreglar-Potassium.py               open the GUI\n"
    "  python Arreglar-Potassium.py --silent      run hidden, log to Crack\\fix.log\n"
    "  python Arreglar-Potassium.py --test DIR    sandbox run inside DIR\n"
    "  --close                                    close Potassium.exe first (off by default)\n"
    "  --dir PATH                                 Potassium install folder\n"
)


def run_gui(opts):
    import threading
    import tkinter as tk

    BG = "#0e1016"
    CARD = "#151a24"
    LINE = "#242b3a"
    FG = "#f3f4f6"
    MUTED = "#94a3b8"
    ACCENT = "#8b5cf6"
    OK = "#22c55e"
    BAD = "#f87171"

    root = tk.Tk()
    root.title(TITLE)
    root.configure(bg=BG)
    root.geometry("640x520")
    root.minsize(560, 440)
    try:
        root.update_idletasks()
        x = max(0, (root.winfo_screenwidth() - 640) // 2)
        y = max(0, (root.winfo_screenheight() - 520) // 3)
        root.geometry("640x520+%d+%d" % (x, y))
    except Exception:
        pass

    head = tk.Frame(root, bg=BG)
    head.pack(fill="x", padx=22, pady=(18, 4))
    tk.Label(head, text="Arreglar Potassium", font=("Segoe UI", 20, "bold"), bg=BG, fg=FG).pack(anchor="w")
    tk.Label(head, text="One click: repairs the crack, restarts the hidden server and checks everything.",
             font=("Segoe UI", 9), bg=BG, fg=MUTED).pack(anchor="w")
    tk.Frame(root, bg=ACCENT, height=2).pack(fill="x", padx=22, pady=(10, 10))

    status = tk.Label(root, text="Fixing...", font=("Segoe UI", 11, "bold"), bg=BG, fg=ACCENT, anchor="w")
    status.pack(fill="x", padx=22)

    box = tk.Text(root, height=15, font=("Consolas", 9), bg=CARD, fg=FG, relief="flat",
                  highlightbackground=LINE, highlightthickness=1, wrap="word", padx=10, pady=8)
    box.pack(fill="both", expand=True, padx=22, pady=(6, 10))
    box.configure(state="disabled")

    foot = tk.Frame(root, bg=BG)
    foot.pack(fill="x", padx=22, pady=(0, 16))
    close_var = tk.BooleanVar(value=bool(opts.get("close")))

    def append(msg):
        def add():
            box.configure(state="normal")
            box.insert("end", msg + "\n")
            box.see("end")
            box.configure(state="disabled")
        try:
            root.after(0, add)
        except Exception:
            pass

    def clear():
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.configure(state="disabled")

    state = {"running": False}

    def work(do_close):
        try:
            res = run_fix(sandbox=None, pot_dir=opts.get("dir"), gui_cb=append, close=do_close)
            ok = res["ok"]
        except Exception as e:
            append("Error: %s" % e)
            ok = False

        def done():
            state["running"] = False
            run_btn.configure(state="normal")
            if ok:
                status.configure(text="Done. Everything looks good.", fg=OK)
            else:
                status.configure(text="Done with problems. Check the BAD lines above.", fg=BAD)

        try:
            root.after(0, done)
        except Exception:
            pass

    def start():
        if state["running"]:
            return
        state["running"] = True
        run_btn.configure(state="disabled")
        clear()
        status.configure(text="Fixing...", fg=ACCENT)
        threading.Thread(target=work, args=(bool(close_var.get()),), daemon=True).start()

    run_btn = tk.Button(foot, text="Run again", command=start, font=("Segoe UI", 10, "bold"),
                        bg="#1f2937", fg=FG, activebackground="#374151", activeforeground=FG,
                        relief="flat", padx=16, pady=6, cursor="hand2")
    run_btn.pack(side="right", padx=(8, 0))
    close_btn = tk.Button(foot, text="Close", command=root.destroy, font=("Segoe UI", 10, "bold"),
                          bg=ACCENT, fg="#0b0714", activebackground="#a78bfa", activeforeground="#0b0714",
                          relief="flat", padx=18, pady=6, cursor="hand2")
    close_btn.pack(side="right")
    chk = tk.Checkbutton(foot, text="Close Potassium first", variable=close_var, font=("Segoe UI", 9),
                         bg=BG, fg=MUTED, activebackground=BG, activeforeground=FG,
                         selectcolor=CARD, highlightthickness=0, bd=0)
    chk.pack(side="left")

    root.after(150, start)
    root.mainloop()
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    opts = parse_args(argv)
    if opts["help"]:
        print(USAGE)
        return 0
    headless = opts["silent"] or bool(opts["test"])
    if not headless:
        try:
            return run_gui(opts)
        except Exception:
            pass
    res = run_fix(sandbox=opts["test"], pot_dir=opts["dir"], close=opts["close"])
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
