#!/usr/bin/env python3
import sys
import re
import json
import time
import shutil
import subprocess
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "usb-kvm"
CONFIG_FILE = CONFIG_DIR / "config.json"
SERVICE_DIR = Path.home() / ".config" / "systemd" / "user"
SERVICE_FILE = SERVICE_DIR / "usb-kvm.service"
CORE_PATH = Path(__file__).resolve()


def check_dependencies():
    return [cmd for cmd in ("ddcutil", "lsusb", "udevadm") if not shutil.which(cmd)]


def scan_usb_devices():
    devices = []
    try:
        out = subprocess.check_output(["lsusb"], text=True, stderr=subprocess.DEVNULL)
        for line in out.splitlines():
            m = re.search(r"ID\s+([0-9a-fA-F]{4}:[0-9a-fA-F]{4})\s+(.*)", line)
            if m:
                vid_pid, name = m.group(1).lower(), m.group(2).strip()
                if "root hub" not in name.lower():
                    devices.append({"id": vid_pid, "name": name or "Unknown USB Device"})
    except Exception as e:
        print(f"Error scanning USB: {e}", file=sys.stderr)
    return devices


def scan_monitors():
    monitors = []
    try:
        detect_out = subprocess.check_output(
            ["ddcutil", "detect"], text=True, stderr=subprocess.DEVNULL
        )
    except Exception as e:
        print(f"Error running ddcutil detect: {e}", file=sys.stderr)
        return monitors

    blocks = re.split(r"\n(?=Display \d+|Invalid display)", detect_out)
    for block in blocks:
        disp_match = re.search(r"^Display (\d+)", block)
        if not disp_match:
            continue
        disp_num = disp_match.group(1)
        model_m = re.search(r"Model:\s*(.+)", block)
        serial_m = re.search(r"Serial number:\s*(.+)", block)
        bus_m = re.search(r"I2C bus:\s*/dev/i2c-(\d+)", block)

        model = model_m.group(1).strip() if model_m else f"Display {disp_num}"
        serial = serial_m.group(1).strip() if serial_m else ""
        bus = bus_m.group(1).strip() if bus_m else ""

        inputs = {}
        try:
            cmd = ["ddcutil", "--display", disp_num, "capabilities"]
            cap_out = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL)
            in_60, in_vals = False, False
            for line in cap_out.splitlines():
                if re.search(r"Feature:\s*60\b", line):
                    in_60 = True
                    continue
                if in_60:
                    if "Values:" in line:
                        in_vals = True
                        continue
                    if in_vals:
                        vm = re.match(r"^\s*([0-9a-fA-F]{2}):\s*(.+)$", line)
                        if vm:
                            inputs[vm.group(2).strip()] = f"0x{vm.group(1).lower()}"
                        else:
                            break
        except Exception:
            pass

        if not inputs:
            inputs = {
                "HDMI-1 (Default)": "0x11",
                "HDMI-2 (Default)": "0x12",
                "DisplayPort-1 (Default)": "0x0f",
                "DisplayPort-2 (Default)": "0x10",
            }

        monitors.append({
            "display_num": disp_num,
            "model": model,
            "serial": serial,
            "bus": bus,
            "inputs": inputs,
        })
    return monitors


def set_monitor_input(profile, hex_code):
    cmd = ["ddcutil"]
    serial = profile.get("monitor_serial", "")
    bus = profile.get("monitor_bus", "")

    if serial and serial.lower() not in ("", "unspecified"):
        cmd.extend(["--sn", serial])
    elif bus:
        cmd.extend(["--bus", str(bus)])

    cmd.extend(["setvcp", "60", hex_code])
    print(f"[usb-kvm] Running: {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, check=False)


def load_config():
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text())
        except Exception:
            pass
    return {"profiles": []}


def save_config(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2))


def get_service_status():
    if not SERVICE_FILE.exists():
        return "not_installed", "Service file not installed yet."
    try:
        res = subprocess.run(
            ["systemctl", "--user", "is-active", "usb-kvm.service"],
            capture_output=True, text=True
        )
        state = res.stdout.strip()
        return state, f"Service installed - status: {state}"
    except Exception as e:
        return "unknown", f"Could not query systemd: {e}"


def install_or_restart_service():
    SERVICE_DIR.mkdir(parents=True, exist_ok=True)
    unit_lines = [
        "[Unit]",
        "Description=USB-Triggered DDC/CI Monitor KVM Switcher",
        "After=graphical-session.target",
        "",
        "[Service]",
        f"ExecStart=/usr/bin/python3 {CORE_PATH}",
        "Restart=always",
        "RestartSec=3",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    SERVICE_FILE.write_text("\n".join(unit_lines))
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", "usb-kvm.service"], check=True)
    subprocess.run(["systemctl", "--user", "restart", "usb-kvm.service"], check=True)


def remove_service():
    if SERVICE_FILE.exists():
        subprocess.run(["systemctl", "--user", "disable", "--now", "usb-kvm.service"], check=False)
        SERVICE_FILE.unlink()
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)


def is_usb_present(vid_pid):
    res = subprocess.run(
        ["lsusb", "-d", vid_pid],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    return res.returncode == 0


def run_daemon():
    print("[usb-kvm] Starting USB KVM background daemon...", flush=True)
    cfg = load_config()
    profiles = [p for p in cfg.get("profiles", []) if p.get("enabled", True)]

    states = {}
    for p in profiles:
        uid = p["usb_id"].lower()
        states[uid] = "connected" if is_usb_present(uid) else "disconnected"
        print(f"[usb-kvm] Watching '{p['name']}' USB {uid} (initial: {states[uid]})", flush=True)

    proc = subprocess.Popen(
        ["udevadm", "monitor", "--kernel", "--subsystem-match=usb"],
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1
    )

    try:
        for line in proc.stdout:
            if "remove" not in line and "add" not in line:
                continue

            time.sleep(0.5)
            cfg = load_config()
            profiles = [p for p in cfg.get("profiles", []) if p.get("enabled", True)]

            for p in profiles:
                uid = p["usb_id"].lower()
                present = is_usb_present(uid)
                prev = states.get(uid, "connected" if present else "disconnected")

                if not present and prev == "connected":
                    states[uid] = "disconnected"
                    print(f"[usb-kvm] [{p['name']}] USB {uid} removed -> {p['away_input_label']}", flush=True)
                    set_monitor_input(p, p["away_input_code"])

                elif present and prev == "disconnected":
                    states[uid] = "connected"
                    print(f"[usb-kvm] [{p['name']}] USB {uid} attached -> {p['home_input_label']}", flush=True)
                    set_monitor_input(p, p["home_input_code"])
    except KeyboardInterrupt:
        proc.terminate()


if __name__ == "__main__":
    run_daemon()
