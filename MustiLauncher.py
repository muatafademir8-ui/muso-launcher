import json
import os
import threading
import urllib.request
import urllib.parse
import zipfile
import shutil
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from pathlib import Path

APP_NAME = "MustiLauncher"
DATA_DIR = Path(os.getenv("APPDATA", Path.home())) / APP_NAME
DATA_DIR.mkdir(parents=True, exist_ok=True)
CATALOG_FILE = DATA_DIR / "catalog.json"
DEFAULT_FOLDER_FILE = DATA_DIR / "default_folder.txt"
REMOTE_CATALOG_URL_FILE = DATA_DIR / "remote_catalog_url.txt"
DOWNLOAD_DIR = Path.home() / "Downloads" / APP_NAME

BG = "#101318"
SIDEBAR = "#171d26"
PANEL = "#1c2531"
PANEL2 = "#263343"
RED = "#df3948"
WHITE = "#f1f4f8"
MUTED = "#aab5c2"
GREEN = "#55c58a"


def load_catalog():
    """Yerel önbelleği yükler; hem liste hem de {"games": [...]} biçimini destekler."""
    if not CATALOG_FILE.exists():
        return []
    try:
        data = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("games", [])
        return data if isinstance(data, list) else []
    except Exception:
        return []


def google_drive_file_id(url):
    """Google Drive paylaşım URL'sinden dosya kimliğini çıkarır."""
    parsed = urllib.parse.urlparse(url.strip())
    if "drive.google.com" not in parsed.netloc and "drive.usercontent.google.com" not in parsed.netloc:
        return None

    parts = parsed.path.strip("/").split("/")
    file_id = None
    if "d" in parts:
        try:
            file_id = parts[parts.index("d") + 1]
        except IndexError:
            pass
    if not file_id:
        file_id = urllib.parse.parse_qs(parsed.query).get("id", [None])[0]
    if not file_id:
        raise ValueError("Google Drive bağlantısından dosya kimliği bulunamadı.")
    return file_id


def google_drive_direct_url(url):
    """Google Drive paylaşım bağlantısını indirilebilir URL'ye dönüştürür."""
    file_id = google_drive_file_id(url)
    if not file_id:
        return url.strip()
    return "https://drive.usercontent.google.com/download?id=" + urllib.parse.quote(file_id) + "&export=download&confirm=t"


def download_catalog_bytes(url):
    """Kataloğu indirir; HTML izin sayfasını JSON gibi yorumlamaz."""
    file_id = google_drive_file_id(url)
    candidates = []
    if file_id:
        candidates = [
            "https://drive.usercontent.google.com/download?id=" + urllib.parse.quote(file_id) + "&export=download&confirm=t",
            "https://drive.google.com/uc?export=download&id=" + urllib.parse.quote(file_id),
        ]
    else:
        candidates = [url.strip()]

    last_error = None
    for candidate in candidates:
        request = urllib.request.Request(
            candidate,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MustiLauncher/1.3",
                "Accept": "application/json,text/plain,*/*",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                raw = response.read()
                content_type = response.headers.get("Content-Type", "").lower()

            sample = raw[:500].lstrip().lower()
            if "text/html" in content_type or sample.startswith(b"<!doctype html") or sample.startswith(b"<html"):
                raise ValueError(
                    "Google Drive JSON yerine web sayfası gönderdi. "
                    "catalog.json dosyasının bağlantısını kullandığından emin ol. "
                    "Bağlantıyı gizli sekmede, Google hesabına giriş yapmadan açmayı dene."
                )
            return raw
        except Exception as exc:
            last_error = exc

    raise RuntimeError(f"Google Drive kataloğu indirilemedi: {last_error}")


def save_catalog(items):
    CATALOG_FILE.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def safe_extract_zip(zip_path, destination):
    """Extract ZIP entries only inside destination (prevents path traversal)."""
    destination = Path(destination).resolve()
    with zipfile.ZipFile(zip_path, "r") as archive:
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if target != destination and destination not in target.parents:
                raise ValueError("ZIP arşivinde güvenli olmayan dosya yolu bulundu.")
        archive.extractall(destination)


class MustiLauncher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MustiLauncher")
        self.geometry("1120x720")
        self.minsize(900, 600)
        self.configure(bg=BG)
        self.catalog = load_catalog()
        self.selected_index = None
        self.busy = False
        self._style()
        self._build()
        self.refresh_games()

    def _style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Treeview", background=PANEL, foreground=WHITE,
            fieldbackground=PANEL, rowheight=34, borderwidth=0,
            font=("Segoe UI", 10)
        )
        style.configure(
            "Treeview.Heading", background=SIDEBAR, foreground=WHITE,
            font=("Segoe UI", 9, "bold"), relief="flat"
        )
        style.map("Treeview", background=[("selected", "#394b60")],
                  foreground=[("selected", WHITE)])
        style.configure("TProgressbar", troughcolor=PANEL2,
                        background=RED, bordercolor=PANEL2, lightcolor=RED,
                        darkcolor=RED)

    def button(self, parent, text, command, primary=False):
        return tk.Button(
            parent, text=text, command=command,
            bg=RED if primary else PANEL2, fg=WHITE,
            activebackground="#b92d3a", activeforeground=WHITE,
            relief="flat", bd=0, padx=15, pady=9,
            font=("Segoe UI", 9, "bold"), cursor="hand2"
        )

    def label(self, parent, text, size=10, color=WHITE, bold=False, **kwargs):
        return tk.Label(
            parent, text=text, bg=kwargs.pop("bg", PANEL),
            fg=color, font=("Segoe UI", size, "bold" if bold else "normal"),
            **kwargs
        )

    def _build(self):
        header = tk.Frame(self, bg=BG, padx=22, pady=16)
        header.pack(fill="x")
        self.label(header, "MUSTI", 23, WHITE, True, bg=BG).pack(side="left")
        self.label(header, "GAMING", 23, RED, True, bg=BG).pack(side="left", padx=(7, 0))
        self.label(header, "GAME LIBRARY", 9, MUTED, True, bg=BG).pack(side="left", padx=25)
        self.button(header, "Yenile", self.refresh_games).pack(
            side="right", padx=(0, 8)
        )
        self.button(header, "Online Mağazayı Yenile", self.refresh_online_catalog).pack(
            side="right", padx=(0, 8)
        )

        hero = tk.Frame(self, bg=PANEL, padx=22, pady=18)
        hero.pack(fill="x", padx=22)
        self.label(hero, "Oyun kütüphanen", 20, WHITE, True).pack(anchor="w")
        self.label(
            hero, "Oyun seç, kurulum klasörünü belirle ve hazır olduğunda başlat.",
            10, MUTED
        ).pack(anchor="w", pady=(5, 0))

        content = tk.Frame(self, bg=BG, padx=22, pady=18)
        content.pack(fill="both", expand=True)

        left = tk.Frame(content, bg=SIDEBAR, width=275)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.label(left, "KÜTÜPHANE", 10, MUTED, True, bg=SIDEBAR).pack(
            anchor="w", padx=16, pady=(17, 10)
        )
        self.game_list = tk.Listbox(
            left, bg=SIDEBAR, fg=WHITE, selectbackground="#394b60",
            selectforeground=WHITE, relief="flat", bd=0,
            font=("Segoe UI", 10), activestyle="none",
            highlightthickness=0
        )
        self.game_list.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        self.game_list.bind("<<ListboxSelect>>", self.on_select)
        self.count_label = self.label(left, "0 oyun", 9, MUTED, bg=SIDEBAR)
        self.count_label.pack(anchor="w", padx=16, pady=(0, 15))

        right = tk.Frame(content, bg=PANEL, padx=22, pady=20)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self.game_title = self.label(right, "Bir oyun seç", 22, WHITE, True)
        self.game_title.pack(anchor="w")
        self.game_version = self.label(right, "", 9, MUTED, bg=PANEL)
        self.game_version.pack(anchor="w", pady=(4, 14))

        self.description = tk.Label(
            right, text="Kütüphanenden bir oyun seçtiğinde açıklaması burada görünecek.",
            bg=PANEL, fg=MUTED, font=("Segoe UI", 10),
            justify="left", anchor="nw", wraplength=690, height=4
        )
        self.description.pack(fill="x", anchor="w")

        tk.Frame(right, bg="#354252", height=1).pack(fill="x", pady=14)

        self.label(right, "KURULUM KLASÖRÜ", 9, MUTED, True).pack(anchor="w")
        folder_row = tk.Frame(right, bg=PANEL)
        folder_row.pack(fill="x", pady=(7, 5))
        self.folder_var = tk.StringVar()
        self.folder_entry = tk.Entry(
            folder_row, textvariable=self.folder_var, bg=PANEL2, fg=WHITE,
            insertbackground=WHITE, relief="flat", font=("Segoe UI", 9)
        )
        self.folder_entry.pack(side="left", fill="x", expand=True, ipady=9)
        self.button(folder_row, "+", self.choose_folder).pack(side="left", padx=(8, 0))
        self.label(
            right, "ZIP oyun arşivleri seçtiğin klasöre çıkarılır. EXE kurulum dosyaları klasöre indirilir; kurulumunu kendin başlatırsın.",
            8, MUTED, wraplength=680, justify="left"
        ).pack(anchor="w", pady=(2, 14))

        actions = tk.Frame(right, bg=PANEL)
        actions.pack(fill="x")
        self.install_button = self.button(actions, "Oyunu İndir / Kur", self.install_selected, True)
        self.install_button.pack(side="left")
        self.play_button = self.button(actions, "OYNA", self.play_selected)
        self.play_button.pack(side="left", padx=8)
        self.exe_button = self.button(actions, "Oyun EXE'sini Seç", self.choose_executable)
        self.exe_button.pack(side="left")

        self.status_var = tk.StringVar(value="Hazır")
        self.status_label = self.label(right, "", 9, MUTED)
        self.status_label.config(textvariable=self.status_var)
        self.status_label.pack(anchor="w", pady=(16, 5))
        self.progress = ttk.Progressbar(right, mode="determinate", maximum=100)
        self.progress.pack(fill="x")

        footer = self.label(
            self, "Musti Gaming  •  MustiLauncher  •  Windows 10 / 11",
            8, "#778391", bg=BG
        )
        footer.pack(pady=(0, 10))

    def refresh_games(self):
        self.catalog = load_catalog()
        self.game_list.delete(0, tk.END)
        for game in self.catalog:
            title = game.get("title", "İsimsiz")
            self.game_list.insert(tk.END, "  " + title)
        self.count_label.config(text=f"{len(self.catalog)} oyun")
        if self.catalog:
            self.game_list.selection_set(0)
            self.show_game(0)
        else:
            self.selected_index = None
            self.game_title.config(text="Henüz oyun eklenmedi")
            self.game_version.config(text="")
            self.description.config(text="Online mağazayı yenileyerek Musti Depo kataloğundaki oyunları yükleyebilirsin.")
            saved_folder = DEFAULT_FOLDER_FILE.read_text(encoding="utf-8").strip() if DEFAULT_FOLDER_FILE.exists() else ""
            self.folder_var.set(saved_folder)
            self.status_var.set("Kütüphane boş — önce + ile klasör seçebilirsin")

    def refresh_online_catalog(self):
        """Herkese açık Google Drive catalog.json dosyasını indirip yerel listeyi yeniler."""
        saved_url = (
            REMOTE_CATALOG_URL_FILE.read_text(encoding="utf-8").strip()
            if REMOTE_CATALOG_URL_FILE.exists() else ""
        )
        url = simpledialog.askstring(
            "Online mağaza",
            "Google Drive'daki catalog.json dosyasının paylaşım bağlantısını yapıştır:",
            initialvalue=saved_url,
            parent=self
        )
        if not url:
            return
        url = url.strip()
        if not url.startswith("https://"):
            messagebox.showerror("Bağlantı hatası", "HTTPS bağlantısı gerekli.", parent=self)
            return
        REMOTE_CATALOG_URL_FILE.write_text(url, encoding="utf-8")
        self._set_busy(True, "Online mağaza yükleniyor...")
        threading.Thread(target=self._fetch_online_catalog, args=(url,), daemon=True).start()

    def _fetch_online_catalog(self, url):
        try:
            raw = download_catalog_bytes(url)
            data = json.loads(raw.decode("utf-8-sig"))
            if isinstance(data, dict):
                games = data.get("games", [])
            else:
                games = data
            if not isinstance(games, list):
                raise ValueError("catalog.json içinde 'games' listesi bulunamadı.")

            # Kullanıcının bilgisayarındaki kurulum ve EXE bilgilerini koru.
            old_by_title = {
                str(g.get("title", "")).casefold(): g for g in self.catalog
                if isinstance(g, dict)
            }
            clean_games = []
            for item in games:
                if not isinstance(item, dict) or not item.get("title"):
                    continue
                game = dict(item)
                previous = old_by_title.get(str(game["title"]).casefold(), {})
                for key in ("install_dir", "executable"):
                    if previous.get(key):
                        game[key] = previous[key]
                clean_games.append(game)

            if not clean_games and games:
                raise ValueError("Katalogdaki oyun kayıtları geçerli görünmüyor.")
            self.catalog = clean_games
            save_catalog(self.catalog)
            self.after(0, self._online_catalog_success)
        except Exception as exc:
            self.after(0, lambda err=str(exc): self._online_catalog_error(err))

    def _online_catalog_success(self):
        self._set_busy(False, "Online mağaza güncellendi.")
        self.progress["value"] = 0
        self.refresh_games()
        messagebox.showinfo(
            "Musti Depo",
            f"Online katalog yüklendi. {len(self.catalog)} oyun bulundu.",
            parent=self
        )

    def _online_catalog_error(self, error):
        self._set_busy(False, "Online mağaza yüklenemedi.")
        self.progress["value"] = 0
        messagebox.showerror(
            "Online mağaza hatası",
            "Katalog yüklenemedi. Ayrıntı:\\n\\n" + error,
            parent=self
        )

    def on_select(self, _event=None):
        selected = self.game_list.curselection()
        if selected:
            self.show_game(selected[0])

    def show_game(self, index):
        if index < 0 or index >= len(self.catalog):
            return
        self.selected_index = index
        game = self.catalog[index]
        self.game_title.config(text=game.get("title", "İsimsiz"))
        version = game.get("version", "")
        self.game_version.config(text=f"SÜRÜM  {version}" if version else "SÜRÜM BELİRTİLMEDİ")
        self.description.config(
            text=game.get("description", "Bu oyun için henüz açıklama eklenmemiş.")
        )
        self.folder_var.set(game.get("install_dir", ""))
        installed = bool(game.get("executable")) and Path(game.get("executable", "")).is_file()
        self.status_var.set("Yüklü ve başlatılmaya hazır" if installed else "Kurulum klasörü seçebilirsin")

    def current_game(self):
        if self.selected_index is None or self.selected_index >= len(self.catalog):
            return None
        return self.catalog[self.selected_index]

    def choose_folder(self):
        # Klasör seçimi oyun seçilmeden de çalışır.
        game = self.current_game()
        current = self.folder_var.get().strip()
        initial = (
            (game.get("install_dir") if game else "")
            or current
            or str(Path.home())
        )

        try:
            self.lift()
            self.focus_force()
            folder = filedialog.askdirectory(
                parent=self,
                title="Oyunların indirileceği / kurulacağı klasörü seç",
                initialdir=initial if Path(initial).is_dir() else str(Path.home()),
                mustexist=True
            )
        except Exception as exc:
            messagebox.showerror("Klasör seçilemedi", str(exc), parent=self)
            return

        if not folder:
            self.status_var.set("Klasör seçimi iptal edildi")
            return

        selected = Path(folder)
        if not selected.is_dir():
            messagebox.showerror("Geçersiz klasör", "Seçilen konum bir klasör değil.", parent=self)
            return

        self.folder_var.set(str(selected))
        if game:
            game["install_dir"] = str(selected)
            save_catalog(self.catalog)
            self.status_var.set("Bu oyun için klasör kaydedildi")
        else:
            DEFAULT_FOLDER_FILE.write_text(str(selected), encoding="utf-8")
            self.status_var.set("Varsayılan oyun klasörü kaydedildi")

    def choose_executable(self):
        game = self.current_game()
        if not game:
            messagebox.showinfo("Oyun seç", "Önce bir oyun seç.")
            return
        initial = self.folder_var.get().strip() or str(Path.home())
        path = filedialog.askopenfilename(
            title="Oyunun çalıştırılabilir EXE dosyasını seç",
            initialdir=initial,
            filetypes=[("Windows uygulaması", "*.exe"), ("Tüm dosyalar", "*.*")]
        )
        if path:
            game["executable"] = path
            if not game.get("install_dir"):
                game["install_dir"] = str(Path(path).parent)
                self.folder_var.set(game["install_dir"])
            save_catalog(self.catalog)
            self.status_var.set("Oyun dosyası kaydedildi")

    def _set_busy(self, busy, message):
        self.busy = busy
        if busy:
            self.progress["value"] = 0
            self.install_button.config(state="disabled")
        else:
            self.install_button.config(state="normal")
        self.status_var.set(message)

    def install_selected(self):
        game = self.current_game()
        if not game:
            messagebox.showinfo("Oyun seç", "Önce bir oyun seç.")
            return
        url = game.get("url", "").strip()
        folder = self.folder_var.get().strip()
        if not url.startswith("https://"):
            messagebox.showerror("Bağlantı hatası", "Bu oyun için HTTPS indirme bağlantısı eklenmemiş.")
            return
        if not folder:
            messagebox.showwarning("Klasör seç", "Önce açıklamanın altındaki 'Klasör Seç' düğmesiyle kurulum klasörünü belirle.")
            return
        if self.busy:
            return
        try:
            url = google_drive_direct_url(url)
        except Exception as exc:
            messagebox.showerror("Bağlantı hatası", str(exc), parent=self)
            return
        game["install_dir"] = folder
        save_catalog(self.catalog)
        threading.Thread(
            target=self._download_and_install,
            args=(self.selected_index, url, folder),
            daemon=True
        ).start()

    def _download_and_install(self, index, url, folder):
        try:
            self.after(0, lambda: self._set_busy(True, "İndiriliyor..."))
            Path(folder).mkdir(parents=True, exist_ok=True)
            parsed_name = Path(urllib.parse.urlparse(url).path).name or "game-download.zip"
            download_path = DOWNLOAD_DIR / parsed_name
            DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
            request = urllib.request.Request(url, headers={"User-Agent": "MustiLauncher/1.3"})
            with urllib.request.urlopen(request, timeout=60) as response, open(download_path, "wb") as out:
                total = int(response.headers.get("Content-Length", 0) or 0)
                downloaded = 0
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        percent = min(100, downloaded * 100 / total)
                        self.after(
                            0,
                            lambda value=percent: self.progress.configure(value=value)
                        )
            if zipfile.is_zipfile(download_path):
                self.after(0, lambda: self._set_busy(True, "Arşiv açılıyor..."))
                safe_extract_zip(download_path, folder)
                self.after(0, lambda: self._finish_install(
                    index, f"Arşiv {folder} klasörüne çıkarıldı. Şimdi 'Oyun EXE'sini Seç' ile çalıştırma dosyasını belirle."
                ))
            else:
                target = Path(folder) / download_path.name
                shutil.copy2(download_path, target)
                self.after(0, lambda: self._finish_install(
                    index, f"Dosya indirildi: {target}. Bu bir ZIP değil; gerekiyorsa kurulumunu kendin tamamla."
                ))
        except Exception as exc:
            self.after(0, lambda err=str(exc): self._finish_error(err))

    def _finish_install(self, index, message):
        self._set_busy(False, message)
        if 0 <= index < len(self.catalog):
            self.show_game(index)
            self.game_list.selection_clear(0, tk.END)
            self.game_list.selection_set(index)

    def _finish_error(self, error):
        self._set_busy(False, "İşlem başarısız")
        messagebox.showerror("İndirme / kurulum hatası", error)

    def play_selected(self):
        game = self.current_game()
        if not game:
            messagebox.showinfo("Oyun seç", "Önce bir oyun seç.")
            return
        executable = game.get("executable", "").strip()
        if not executable:
            messagebox.showinfo(
                "Oyun dosyası seçilmedi",
                "Önce oyunu indirip kur. Ardından 'Oyun EXE'sini Seç' düğmesiyle oyunun .exe dosyasını seç."
            )
            return
        path = Path(executable)
        if not path.is_file():
            messagebox.showerror("Dosya bulunamadı", "Kayıtlı oyun EXE dosyası bulunamadı. Yeniden seç.")
            return
        try:
            os.startfile(str(path))
        except Exception as exc:
            messagebox.showerror("Başlatılamadı", str(exc))



if __name__ == "__main__":
    app = MustiLauncher()
    app.mainloop()
