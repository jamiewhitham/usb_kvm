#!/usr/bin/env python3
import re
import tkinter as tk
from tkinter import ttk, messagebox
import usb_kvm_core as core


class KVMSetupApp:
    def __init__(self, root):
        self.root = root
        self.root.title("USB-KVM Monitor Switcher Setup")
        self.root.geometry("760x600")
        self.root.minsize(700, 540)

        self.config = core.load_config()
        self.usb_devices = []
        self.monitors = []
        self.selected_profile_idx = None

        self._build_ui()
        self.refresh_hardware()
        self.refresh_profile_list()
        self.refresh_service_banner()

    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        srv_frame = ttk.LabelFrame(self.root, text="Background Service Status (systemd --user)")
        srv_frame.pack(fill="x", **pad)

        self.srv_label = ttk.Label(srv_frame, text="Checking service...", font=("Sans", 10, "bold"))
        self.srv_label.pack(side="left", padx=10, pady=8)

        ttk.Button(srv_frame, text="Remove Service", command=self.on_remove_service).pack(side="right", padx=6, pady=6)
        ttk.Button(srv_frame, text="Install / Restart Service", command=self.on_install_service).pack(side="right", padx=6, pady=6)

        main_pane = ttk.PanedWindow(self.root, orient="horizontal")
        main_pane.pack(fill="both", expand=True, **pad)

        left_frame = ttk.LabelFrame(main_pane, text="Saved Setups (Home / Work)")
        main_pane.add(left_frame, weight=1)

        self.profile_listbox = tk.Listbox(left_frame, exportselection=False, font=("Sans", 10))
        self.profile_listbox.pack(fill="both", expand=True, padx=8, pady=8)
        self.profile_listbox.bind("<<ListboxSelect>>", self.on_select_profile)

        btn_row = ttk.Frame(left_frame)
        btn_row.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(btn_row, text="+ New Setup", command=self.on_new_profile).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(btn_row, text="Delete", command=self.on_delete_profile).pack(side="right", fill="x", expand=True, padx=(4, 0))

        right_frame = ttk.LabelFrame(main_pane, text="Hardware & Input Mapping")
        main_pane.add(right_frame, weight=2)

        form = ttk.Frame(right_frame)
        form.pack(fill="both", expand=True, padx=12, pady=10)
        form.columnconfigure(1, weight=1)

        ttk.Label(form, text="Setup Name:").grid(row=0, column=0, sticky="w", pady=5)
        name_row = ttk.Frame(form)
        name_row.grid(row=0, column=1, sticky="ew", pady=5)
        self.var_name = tk.StringVar(value="Home Desk")
        ttk.Entry(name_row, textvariable=self.var_name).pack(side="left", fill="x", expand=True)
        self.var_enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(name_row, text="Active", variable=self.var_enabled).pack(side="right", padx=(8, 0))

        ttk.Button(form, text="Rescan Connected USB & Monitors", command=self.refresh_hardware).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(4, 10)
        )

        ttk.Label(form, text="USB Switch Device:").grid(row=2, column=0, sticky="w", pady=5)
        self.var_usb = tk.StringVar()
        self.combo_usb = ttk.Combobox(form, textvariable=self.var_usb, state="readonly")
        self.combo_usb.grid(row=2, column=1, sticky="ew", pady=5)

        ttk.Label(form, text="Target Monitor:").grid(row=3, column=0, sticky="w", pady=5)
        self.var_mon = tk.StringVar()
        self.combo_mon = ttk.Combobox(form, textvariable=self.var_mon, state="readonly")
        self.combo_mon.grid(row=3, column=1, sticky="ew", pady=5)
        self.combo_mon.bind("<<ComboboxSelected>>", self.on_monitor_changed)

        ttk.Label(form, text="When USB Unplugs\n(Switch to Other PC):").grid(row=4, column=0, sticky="w", pady=8)
        away_row = ttk.Frame(form)
        away_row.grid(row=4, column=1, sticky="ew", pady=8)
        self.var_away = tk.StringVar()
        self.combo_away = ttk.Combobox(away_row, textvariable=self.var_away, state="readonly")
        self.combo_away.pack(side="left", fill="x", expand=True)
        ttk.Button(away_row, text="Test", width=6, command=lambda: self.test_input(self.var_away.get())).pack(side="right", padx=(6, 0))

        ttk.Label(form, text="When USB Plugs In\n(Switch to This PC):").grid(row=5, column=0, sticky="w", pady=8)
        home_row = ttk.Frame(form)
        home_row.grid(row=5, column=1, sticky="ew", pady=8)
        self.var_home = tk.StringVar()
        self.combo_home = ttk.Combobox(home_row, textvariable=self.var_home, state="readonly")
        self.combo_home.pack(side="left", fill="x", expand=True)
        ttk.Button(home_row, text="Test", width=6, command=lambda: self.test_input(self.var_home.get())).pack(side="right", padx=(6, 0))

        ttk.Separator(form, orient="horizontal").grid(row=6, column=0, columnspan=2, sticky="ew", pady=14)
        ttk.Button(
            form, text="Save Setup & Apply to Service", command=self.on_save_profile
        ).grid(row=7, column=0, columnspan=2, sticky="ew", ipady=6)

    def refresh_service_banner(self):
        state, msg = core.get_service_status()
        color = "#1b7a2b" if state == "active" else "#b35900"
        self.srv_label.config(text=msg, foreground=color)

    def refresh_hardware(self):
        self.root.config(cursor="watch")
        self.root.update()
        try:
            self.usb_devices = core.scan_usb_devices()
            self.monitors = core.scan_monitors()
        finally:
            self.root.config(cursor="")

        usb_labels = [f"{d['id']} - {d['name']}" for d in self.usb_devices]
        self.combo_usb["values"] = usb_labels
        if usb_labels and not self.var_usb.get():
            self.combo_usb.current(0)

        mon_labels = [
            f"{m['model']} [SN: {m['serial']}]" if m["serial"] else f"{m['model']} [Bus: {m['bus']}]"
            for m in self.monitors
        ]
        self.combo_mon["values"] = mon_labels
        if mon_labels:
            if not self.var_mon.get():
                self.combo_mon.current(0)
            self.on_monitor_changed()
        else:
            messagebox.showwarning("No Monitors Found", "ddcutil found no DDC/CI monitors.")

    def _get_selected_monitor(self):
        idx = self.combo_mon.current()
        return self.monitors[idx] if 0 <= idx < len(self.monitors) else None

    def on_monitor_changed(self, event=None):
        mon = self._get_selected_monitor()
        if not mon:
            return
        options = [f"{label} ({code})" for label, code in mon["inputs"].items()]
        self.combo_away["values"] = options
        self.combo_home["values"] = options
        if len(options) >= 2:
            if self.var_away.get() not in options:
                self.combo_away.current(0)
            if self.var_home.get() not in options:
                self.combo_home.current(1)
        elif options:
            self.combo_away.current(0)
            self.combo_home.current(0)

    def _parse_input_choice(self, text):
        m = re.search(r"^(.*)\s+\((0x[0-9a-fA-F]+)\)$", text)
        return (m.group(1).strip(), m.group(2).lower()) if m else (text, "0x11")

    def test_input(self, choice_text):
        mon = self._get_selected_monitor()
        if mon and choice_text:
            _, code = self._parse_input_choice(choice_text)
            core.set_monitor_input({"monitor_serial": mon["serial"], "monitor_bus": mon["bus"]}, code)

    def refresh_profile_list(self):
        self.profile_listbox.delete(0, "end")
        for p in self.config.get("profiles", []):
            status = "ON" if p.get("enabled", True) else "OFF"
            self.profile_listbox.insert("end", f"[{status}] {p['name']} ({p['usb_id']})")

    def on_new_profile(self):
        self.selected_profile_idx = None
        self.profile_listbox.selection_clear(0, "end")
        self.var_name.set(f"Setup {len(self.config.get('profiles', [])) + 1}")
        self.var_enabled.set(True)

    def on_select_profile(self, event=None):
        sel = self.profile_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        self.selected_profile_idx = idx
        p = self.config["profiles"][idx]

        self.var_name.set(p.get("name", ""))
        self.var_enabled.set(p.get("enabled", True))

        usb_val = f"{p['usb_id']} - {p.get('usb_name', 'Saved Device')}"
        vals = list(self.combo_usb["values"])
        matched = next((v for v in vals if v.startswith(p["usb_id"])), None)
        if matched:
            self.var_usb.set(matched)
        else:
            self.combo_usb["values"] = [usb_val] + vals
            self.var_usb.set(usb_val)

        for i, m in enumerate(self.monitors):
            if (p.get("monitor_serial") and m["serial"] == p["monitor_serial"]) or m["model"] == p.get("monitor_model"):
                self.combo_mon.current(i)
                self.on_monitor_changed()
                break

        self.var_away.set(f"{p['away_input_label']} ({p['away_input_code']})")
        self.var_home.set(f"{p['home_input_label']} ({p['home_input_code']})")

    def on_save_profile(self):
        name = self.var_name.get().strip() or "Unnamed Setup"
        usb_str = self.var_usb.get().strip()
        mon = self._get_selected_monitor()
        if not usb_str or not mon:
            messagebox.showwarning("Incomplete", "Select both a USB device and a monitor.")
            return

        usb_id = usb_str.split(" - ")[0].strip().lower()
        usb_name = usb_str.split(" - ", 1)[1].strip() if " - " in usb_str else ""
        away_label, away_code = self._parse_input_choice(self.var_away.get())
        home_label, home_code = self._parse_input_choice(self.var_home.get())

        entry = {
            "name": name,
            "enabled": self.var_enabled.get(),
            "usb_id": usb_id,
            "usb_name": usb_name,
            "monitor_model": mon["model"],
            "monitor_serial": mon["serial"],
            "monitor_bus": mon["bus"],
            "away_input_label": away_label,
            "away_input_code": away_code,
            "home_input_label": home_label,
            "home_input_code": home_code,
            }
        
        profiles = self.config.setdefault("profiles", [])
        if self.selected_profile_idx is not None and 0 <= self.selected_profile_idx < len(profiles):
            profiles[self.selected_profile_idx] = entry
        else:
            profiles.append(entry)
            self.selected_profile_idx = len(profiles) - 1
            core.save_config(self.config)
            self.refresh_profile_list()
            self.profile_listbox.selection_set(self.selected_profile_idx)
            try:
                core.install_or_restart_service()
                self.refresh_service_banner()
                messagebox.showinfo("Saved & Active", f"Saved '{name}' and restarted the KVM service!")
            except Exception as e:
                messagebox.showerror("Service Error", str(e))
    def on_delete_profile(self):
        if self.selected_profile_idx is None:
            return
        del self.config["profiles"][self.selected_profile_idx]
        self.selected_profile_idx = None
        core.save_config(self.config)
        self.refresh_profile_list()
    def on_install_service(self):
        try:
            core.install_or_restart_service()
            self.refresh_service_banner()
            messagebox.showinfo("Service Ready", "usb-kvm.service is installed and running!")
        except Exception as e:
            messagebox.showerror("Service Error", str(e))

    def on_remove_service(self):
        core.remove_service()
        self.refresh_service_banner()
        messagebox.showinfo("Service Removed", "Background service stopped and removed.")


if __name__ == "__main__":
    missing = core.check_dependencies()
    if missing:
        print(f"Missing required tools: sudo apt install {' '.join(missing)}")
    else:
        root = tk.Tk()
        KVMSetupApp(root)
        root.mainloop()
