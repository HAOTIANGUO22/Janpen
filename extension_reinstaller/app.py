import json
import os
import argparse
import shutil
import subprocess
import sys
import time
import winreg
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import BooleanVar, END, filedialog, messagebox, ttk
from typing import Optional, Tuple
import tkinter as tk


APP_DIR = Path(__file__).resolve().parent
BACKUP_DIR = APP_DIR / "backups"
VDH_EXTENSION_ID = "lmjnegcaeklhafolokijcfjliaokphfk"


@dataclass(frozen=True)
class Browser:
    name: str
    process_name: str
    user_data_dir: Path
    policy_key: str
    external_extension_key: str
    store_update_url: str
    exe_candidates: Tuple[Path, ...]


LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", ""))
PROGRAMFILES = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
PROGRAMFILES_X86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))

BROWSERS = {
    "Chrome": Browser(
        name="Chrome",
        process_name="chrome",
        user_data_dir=LOCALAPPDATA / "Google" / "Chrome" / "User Data",
        policy_key=r"Software\Policies\Google\Chrome\ExtensionInstallForcelist",
        external_extension_key=r"Software\Google\Chrome\Extensions",
        store_update_url="https://clients2.google.com/service/update2/crx",
        exe_candidates=(
            PROGRAMFILES / "Google" / "Chrome" / "Application" / "chrome.exe",
            PROGRAMFILES_X86 / "Google" / "Chrome" / "Application" / "chrome.exe",
            LOCALAPPDATA / "Google" / "Chrome" / "Application" / "chrome.exe",
        ),
    ),
    "Edge": Browser(
        name="Edge",
        process_name="msedge",
        user_data_dir=LOCALAPPDATA / "Microsoft" / "Edge" / "User Data",
        policy_key=r"Software\Policies\Microsoft\Edge\ExtensionInstallForcelist",
        external_extension_key=r"Software\Microsoft\Edge\Extensions",
        store_update_url="https://edge.microsoft.com/extensionwebstorebase/v1/crx",
        exe_candidates=(
            PROGRAMFILES / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            PROGRAMFILES_X86 / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            LOCALAPPDATA / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ),
    ),
}


class ReinstallerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("浏览器扩展重装器")
        self.geometry("760x560")
        self.minsize(720, 520)

        self.browser_var = tk.StringVar(value="Chrome")
        self.profile_var = tk.StringVar(value="Default")
        self.extension_id_var = tk.StringVar(value=VDH_EXTENSION_ID)
        self.source_var = tk.StringVar(value="Chrome Web Store")
        self.local_path_var = tk.StringVar(value="")
        self.force_close_var = BooleanVar(value=True)
        self.restart_var = BooleanVar(value=True)

        self._build_ui()

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=16)
        root.pack(fill="both", expand=True)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(8, weight=1)

        ttk.Label(root, text="浏览器").grid(row=0, column=0, sticky="w", pady=6)
        browser_box = ttk.Combobox(root, textvariable=self.browser_var, values=list(BROWSERS), state="readonly")
        browser_box.grid(row=0, column=1, sticky="ew", pady=6)

        ttk.Label(root, text="Profile").grid(row=1, column=0, sticky="w", pady=6)
        ttk.Entry(root, textvariable=self.profile_var).grid(row=1, column=1, sticky="ew", pady=6)

        ttk.Label(root, text="扩展 ID").grid(row=2, column=0, sticky="w", pady=6)
        ttk.Entry(root, textvariable=self.extension_id_var).grid(row=2, column=1, sticky="ew", pady=6)

        ttk.Label(root, text="安装来源").grid(row=3, column=0, sticky="w", pady=6)
        sources = ("Chrome Web Store", "Microsoft Edge Add-ons", "Unpacked local folder")
        ttk.Combobox(root, textvariable=self.source_var, values=sources, state="readonly").grid(
            row=3, column=1, sticky="ew", pady=6
        )

        ttk.Label(root, text="本地扩展目录").grid(row=4, column=0, sticky="w", pady=6)
        path_row = ttk.Frame(root)
        path_row.grid(row=4, column=1, sticky="ew", pady=6)
        path_row.columnconfigure(0, weight=1)
        ttk.Entry(path_row, textvariable=self.local_path_var).grid(row=0, column=0, sticky="ew")
        ttk.Button(path_row, text="选择", command=self.pick_local_folder).grid(row=0, column=1, padx=(8, 0))

        ttk.Checkbutton(root, text="执行前关闭浏览器", variable=self.force_close_var).grid(
            row=5, column=1, sticky="w", pady=4
        )
        ttk.Checkbutton(root, text="完成后重新打开浏览器", variable=self.restart_var).grid(
            row=6, column=1, sticky="w", pady=4
        )

        buttons = ttk.Frame(root)
        buttons.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(10, 8))
        ttk.Button(buttons, text="重新安装扩展", command=self.reinstall).pack(side="left")
        ttk.Button(buttons, text="一键重装 Video DownloadHelper", command=self.quick_vdh).pack(side="left", padx=8)
        ttk.Button(buttons, text="只清理旧扩展", command=self.uninstall_only).pack(side="left", padx=8)
        ttk.Button(buttons, text="移除安装策略", command=self.remove_policy).pack(side="left")
        ttk.Button(buttons, text="打开 profile 目录", command=self.open_profile_dir).pack(side="right")

        self.log = tk.Text(root, height=15, wrap="word")
        self.log.grid(row=8, column=0, columnspan=2, sticky="nsew")
        self.log.configure(font=("Consolas", 10))

        self.write_log("准备好了。填好扩展 ID 后点击重新安装。")

    def pick_local_folder(self) -> None:
        folder = filedialog.askdirectory(title="选择未打包扩展目录")
        if folder:
            self.local_path_var.set(folder)

    def selected_browser(self) -> Browser:
        return BROWSERS[self.browser_var.get()]

    def profile_dir(self) -> Path:
        return self.selected_browser().user_data_dir / self.profile_var.get().strip()

    def extension_id(self) -> str:
        return self.extension_id_var.get().strip().lower()

    def write_log(self, message: str) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        self.log.insert(END, f"[{now}] {message}\n")
        self.log.see(END)
        self.update_idletasks()

    def reinstall(self) -> None:
        try:
            self.validate_inputs()
            browser = self.selected_browser()
            extension_id = self.extension_id()
            self.write_log(f"开始完整重装 {browser.name} 扩展：{extension_id}")
            if self.force_close_var.get():
                self.close_browser(browser)
            self.remove_install_entries(browser, extension_id)
            self.clean_profile_extension(browser, extension_id)
            self.install_extension(browser, extension_id)
            if self.restart_var.get():
                self.launch_browser(browser)
                if self.source_var.get() != "Unpacked local folder":
                    self.wait_for_install(browser, extension_id)
            self.write_log("完成。已执行卸载、清理、重新触发下载和安装。")
            messagebox.showinfo("完成", "扩展完整重装流程已执行。")
        except Exception as exc:
            self.write_log(f"失败：{exc}")
            messagebox.showerror("失败", str(exc))

    def quick_vdh(self) -> None:
        self.browser_var.set("Chrome")
        self.profile_var.set("Default")
        self.extension_id_var.set(VDH_EXTENSION_ID)
        self.source_var.set("Chrome Web Store")
        self.reinstall()

    def uninstall_only(self) -> None:
        try:
            self.validate_inputs(check_source=False)
            browser = self.selected_browser()
            extension_id = self.extension_id()
            if self.force_close_var.get():
                self.close_browser(browser)
            self.clean_profile_extension(browser, extension_id)
            self.write_log("旧扩展已清理。")
            messagebox.showinfo("完成", "旧扩展已清理。")
        except Exception as exc:
            self.write_log(f"失败：{exc}")
            messagebox.showerror("失败", str(exc))

    def remove_policy(self) -> None:
        try:
            browser = self.selected_browser()
            extension_id = self.extension_id()
            removed = remove_forcelist_policy(browser.policy_key, extension_id)
            removed = remove_external_extension_registry(browser.external_extension_key, extension_id) or removed
            if removed:
                self.write_log("已移除本工具写入的安装策略。")
            else:
                self.write_log("没有找到匹配的安装策略。")
        except Exception as exc:
            self.write_log(f"失败：{exc}")
            messagebox.showerror("失败", str(exc))

    def open_profile_dir(self) -> None:
        path = self.profile_dir()
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)

    def validate_inputs(self, check_source: bool = True) -> None:
        extension_id = self.extension_id()
        if not extension_id or len(extension_id) < 16:
            raise ValueError("请填写有效的扩展 ID。")
        if not self.profile_var.get().strip():
            raise ValueError("请填写 profile 名称，例如 Default 或 Profile 1。")
        if check_source and self.source_var.get() == "Unpacked local folder":
            local_path = Path(self.local_path_var.get().strip())
            if not local_path.is_dir():
                raise ValueError("请选择有效的本地未打包扩展目录。")
            if not (local_path / "manifest.json").is_file():
                raise ValueError("本地扩展目录里没有 manifest.json。")

    def close_browser(self, browser: Browser) -> None:
        self.write_log(f"关闭 {browser.name}...")
        subprocess.run(
            ["taskkill", "/IM", f"{browser.process_name}.exe", "/F"],
            capture_output=True,
            text=True,
            check=False,
        )
        time.sleep(1.5)

    def remove_install_entries(self, browser: Browser, extension_id: str) -> None:
        removed_policy = remove_forcelist_policy(browser.policy_key, extension_id)
        removed_external = remove_external_extension_registry(browser.external_extension_key, extension_id)
        if removed_policy or removed_external:
            self.write_log("已移除旧的安装入口。")
        else:
            self.write_log("没有找到旧的安装入口。")

    def clean_profile_extension(self, browser: Browser, extension_id: str) -> None:
        profile_dir = self.profile_dir()
        profile_dir.mkdir(parents=True, exist_ok=True)
        BACKUP_DIR.mkdir(exist_ok=True)

        deleted = delete_extension_artifacts(
            profile_dir,
            browser.process_name,
            self.profile_var.get(),
            extension_id,
            self.write_log,
        )
        if not deleted:
            self.write_log("没有找到旧扩展文件目录。")

        for prefs_name in ("Preferences", "Secure Preferences"):
            prefs_path = profile_dir / prefs_name
            if prefs_path.exists():
                changed = remove_extension_from_preferences(prefs_path, extension_id)
                if changed:
                    self.write_log(f"已清理 {prefs_name}，原文件已备份。")

    def install_extension(self, browser: Browser, extension_id: str) -> None:
        source = self.source_var.get()
        if source == "Unpacked local folder":
            self.write_log("本地未打包扩展会在启动浏览器时通过 --load-extension 加载。")
            return

        update_url = (
            "https://edge.microsoft.com/extensionwebstorebase/v1/crx"
            if source == "Microsoft Edge Add-ons"
            else "https://clients2.google.com/service/update2/crx"
        )
        method = install_store_extension(browser, extension_id, update_url)
        self.write_log(f"已写入{method}：{extension_id}")

    def launch_browser(self, browser: Browser) -> None:
        exe = find_browser_exe(browser)
        if not exe:
            self.write_log(f"找不到 {browser.name} 可执行文件，请手动打开浏览器。")
            return

        args = [str(exe)]
        if self.source_var.get() == "Unpacked local folder":
            args.append(f"--load-extension={Path(self.local_path_var.get()).resolve()}")
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.write_log(f"已启动 {browser.name}。")

    def wait_for_install(self, browser: Browser, extension_id: str) -> None:
        extension_dir = self.profile_dir() / "Extensions" / extension_id
        self.write_log("等待浏览器重新下载扩展...")
        if wait_for_extension_directory(extension_dir, timeout_seconds=90):
            self.write_log("已检测到扩展重新下载完成。")
        else:
            self.write_log("还没有检测到扩展目录，浏览器可能仍在后台下载或需要手动确认。")


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def find_browser_exe(browser: Browser) -> Optional[Path]:
    for candidate in browser.exe_candidates:
        if candidate.exists():
            return candidate
    return None


def extension_artifact_paths(profile_dir: Path, extension_id: str) -> Tuple[Path, ...]:
    return (
        profile_dir / "Extensions" / extension_id,
        profile_dir / "Local Extension Settings" / extension_id,
        profile_dir / "Sync Extension Settings" / extension_id,
        profile_dir / "Extension Rules" / extension_id,
        profile_dir / "Extension Scripts" / extension_id,
        profile_dir / "IndexedDB" / f"chrome-extension_{extension_id}_0.indexeddb.leveldb",
        profile_dir / "IndexedDB" / f"chrome-extension_{extension_id}_0.indexeddb.blob",
        profile_dir / "File System" / f"chrome-extension_{extension_id}_0",
    )


def delete_extension_artifacts(
    profile_dir: Path,
    process_name: str,
    profile_name: str,
    extension_id: str,
    log,
) -> bool:
    BACKUP_DIR.mkdir(exist_ok=True)
    deleted = False
    for path in extension_artifact_paths(profile_dir, extension_id):
        if not path.exists():
            continue
        backup_target = BACKUP_DIR / f"{process_name}_{profile_name}_{extension_id}_{stamp()}_{path.name}"
        if path.is_dir():
            shutil.copytree(path, backup_target)
            shutil.rmtree(path)
        else:
            shutil.copy2(path, backup_target)
            path.unlink()
        log(f"已删除 {path.name}，备份在 {backup_target}")
        deleted = True
    return deleted


def wait_for_extension_directory(extension_dir: Path, timeout_seconds: int = 90) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if extension_dir.exists() and any(extension_dir.iterdir()):
            return True
        time.sleep(2)
    return False


def remove_extension_from_preferences(path: Path, extension_id: str) -> bool:
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return False

    changed = False
    extensions = data.get("extensions")
    if isinstance(extensions, dict):
        for key in ("settings", "toolbar", "commands"):
            section = extensions.get(key)
            if isinstance(section, dict) and extension_id in section:
                section.pop(extension_id, None)
                changed = True
        pinned = extensions.get("pinned_extensions")
        if isinstance(pinned, list) and extension_id in pinned:
            extensions["pinned_extensions"] = [item for item in pinned if item != extension_id]
            changed = True

    if not changed:
        return False

    backup_path = path.with_name(f"{path.name}.{stamp()}.bak")
    shutil.copy2(path, backup_path)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return True


def set_forcelist_policy(policy_key: str, extension_id: str, update_url: str) -> None:
    value = f"{extension_id};{update_url}"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, policy_key, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as key:
        existing_names = []
        try:
            count = winreg.QueryInfoKey(key)[1]
            for index in range(count):
                name, current_value, _ = winreg.EnumValue(key, index)
                existing_names.append(name)
                if isinstance(current_value, str) and current_value.lower().startswith(extension_id.lower() + ";"):
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
                    return
        except OSError:
            pass

        next_index = 1
        used_numbers = {int(name) for name in existing_names if name.isdigit()}
        while next_index in used_numbers:
            next_index += 1
        winreg.SetValueEx(key, str(next_index), 0, winreg.REG_SZ, value)


def set_external_extension_registry(external_key: str, extension_id: str, update_url: str) -> None:
    key_path = external_key + "\\" + extension_id
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "update_url", 0, winreg.REG_SZ, update_url)


def install_store_extension(browser: Browser, extension_id: str, update_url: str) -> str:
    try:
        set_forcelist_policy(browser.policy_key, extension_id, update_url)
        return "用户级安装策略"
    except PermissionError:
        set_external_extension_registry(browser.external_extension_key, extension_id, update_url)
        return "外部扩展注册表"


def remove_forcelist_policy(policy_key: str, extension_id: str) -> bool:
    removed = False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, policy_key, 0, winreg.KEY_ALL_ACCESS) as key:
            names_to_delete = []
            count = winreg.QueryInfoKey(key)[1]
            for index in range(count):
                name, value, _ = winreg.EnumValue(key, index)
                if isinstance(value, str) and value.lower().startswith(extension_id.lower() + ";"):
                    names_to_delete.append(name)
            for name in names_to_delete:
                winreg.DeleteValue(key, name)
                removed = True
    except (FileNotFoundError, PermissionError):
        return False
    return removed


def remove_external_extension_registry(external_key: str, extension_id: str) -> bool:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, external_key + "\\" + extension_id)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def reinstall_extension_cli(
    browser_name: str,
    profile: str,
    extension_id: str,
    source: str,
    local_path: str = "",
    force_close: bool = True,
    restart: bool = True,
) -> None:
    browser = BROWSERS[browser_name]
    profile_dir = browser.user_data_dir / profile
    profile_dir.mkdir(parents=True, exist_ok=True)

    def log(message: str) -> None:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")

    log(f"开始重装 {browser.name} 扩展：{extension_id}")
    if force_close:
        log(f"关闭 {browser.name}...")
        subprocess.run(
            ["taskkill", "/IM", f"{browser.process_name}.exe", "/F"],
            capture_output=True,
            text=True,
            check=False,
        )
        time.sleep(1.5)

    removed_policy = remove_forcelist_policy(browser.policy_key, extension_id)
    removed_external = remove_external_extension_registry(browser.external_extension_key, extension_id)
    if removed_policy or removed_external:
        log("已移除旧的安装入口。")
    else:
        log("没有找到旧的安装入口。")

    deleted = delete_extension_artifacts(profile_dir, browser.process_name, profile, extension_id, log)
    if not deleted:
        log("没有找到旧扩展文件目录。")

    for prefs_name in ("Preferences", "Secure Preferences"):
        prefs_path = profile_dir / prefs_name
        if prefs_path.exists() and remove_extension_from_preferences(prefs_path, extension_id):
            log(f"已清理 {prefs_name}，原文件已备份。")

    if source == "unpacked":
        local = Path(local_path)
        if not local.is_dir() or not (local / "manifest.json").is_file():
            raise ValueError("本地扩展目录无效，或缺少 manifest.json。")
        launch_args = [f"--load-extension={local.resolve()}"]
        log("将通过 --load-extension 加载本地未打包扩展。")
    else:
        update_url = (
            "https://edge.microsoft.com/extensionwebstorebase/v1/crx"
            if source == "edge"
            else "https://clients2.google.com/service/update2/crx"
        )
        method = install_store_extension(browser, extension_id, update_url)
        launch_args = []
        log(f"已写入{method}。")

    if restart:
        exe = find_browser_exe(browser)
        if exe:
            subprocess.Popen([str(exe), *launch_args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log(f"已启动 {browser.name}。")
            if source != "unpacked":
                extension_dir = profile_dir / "Extensions" / extension_id
                log("等待浏览器重新下载扩展...")
                if wait_for_extension_directory(extension_dir, timeout_seconds=90):
                    log("已检测到扩展重新下载完成。")
                else:
                    log("还没有检测到扩展目录，浏览器可能仍在后台下载或需要手动确认。")
        else:
            log(f"找不到 {browser.name} 可执行文件，请手动打开浏览器。")
    log("完成。已执行卸载、清理、重新触发下载和安装。")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reinstall Chrome/Edge extensions.")
    parser.add_argument("--quick-vdh", action="store_true", help="一键重装 Chrome 的 Video DownloadHelper。")
    parser.add_argument("--browser", choices=sorted(BROWSERS), default="Chrome")
    parser.add_argument("--profile", default="Default")
    parser.add_argument("--extension-id", default=VDH_EXTENSION_ID)
    parser.add_argument("--source", choices=("chrome", "edge", "unpacked"), default="chrome")
    parser.add_argument("--local-path", default="")
    parser.add_argument("--no-close", action="store_true")
    parser.add_argument("--no-restart", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("This tool is intended for Windows.")
    args = parse_args()
    if args.quick_vdh:
        reinstall_extension_cli(
            browser_name="Chrome",
            profile=args.profile,
            extension_id=VDH_EXTENSION_ID,
            source="chrome",
            force_close=not args.no_close,
            restart=not args.no_restart,
        )
    else:
        app = ReinstallerApp()
        app.mainloop()
