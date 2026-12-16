# ============================================================================
# PRGTOK ARSIV SISTEMI - main.py
# Surum: 2.1.0  (bkz. SURUM_GECMISI.md)
#
# v2.1.0 ARAYUZ DEGISIKLIKLERI:
#   - "Ayarlar" ve "Klasor Yapisi" menuleri kaldirildi.
#   - Sonuc tablosunda "Dosya Konumu" ve "Son Islem Tarihi" sutunlari var.
#   - Tarama sirasinda ilerleme cubugu (yuzde + sayi, ör: 3/120) gosterilir.
#   - Sag ust kosede son tarama tarih/saati otomatik gosterilir.
#   - Tema acik/beyaz: ana arka plan beyaz, sol menu ve kart kutulari
#     yine koyu lacivert kaliyor (Poliport logosu ile uyum icin).
#   - Logo gorunur sekilde sol menude buyutuldu.
# ============================================================================

import sys
import os
import platform
import subprocess
import threading
from queue import Empty, SimpleQueue
from pathlib import Path
from tkinter import filedialog, ttk, messagebox, Toplevel

import customtkinter as ctk
import tkinter as tk
from PIL import Image, ImageTk, ImageOps

from motor import (
    SURUM,
    klasor_tara,
    ozet_sayilar,
    zorla_yeniden_oku,
    tum_dosyalari_yeniden_tara,
    tarih_kontrolu,
    son_tarama_bilgisi_oku,
    BELGE_KLASORLERI,
    anahtar_kelimeleri_oku,
    anahtar_kelime_ekle,
    anahtar_kelime_sil,
    VARSAYILAN_KULLANICI_KORUMALI_KLASORLER,
    korumali_klasorleri_oku,
    korumali_klasor_ekle,
    korumali_klasor_sil,
)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

APP_TITLE = f"PRGTOK Arşiv Sistemi v{SURUM}"

# Koyu lacivert tema (v2.0.0 ile aynı renk paleti - kullanıcı talebiyle geri alındı)
RENK_ANA_ARKA = "#071320"        # ana alan arka plani (koyu lacivert)
RENK_KART = "#10283D"            # ozet/kategori kartlari
RENK_PANEL = "#0B1E30"           # tablo paneli
RENK_SIDEBAR = "#071827"         # sol menu arka plani
RENK_METIN_KOYU = "#DCEBFF"      # koyu zemin uzerindeki acik yazi rengi


def dosyayi_ac(tam_yol):
    try:
        if platform.system() == "Windows":
            os.startfile(tam_yol)  # noqa
        elif platform.system() == "Darwin":
            subprocess.run(["open", tam_yol], check=False)
        else:
            subprocess.run(["xdg-open", tam_yol], check=False)
    except Exception as e:
        messagebox.showerror("Açılamadı", f"Dosya açılamadı:\n{e}")


class PRGTOKApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1050x630")
        self.after(180, lambda: self.state("zoomed") if sys.platform=="win32" else None)
        self.minsize(700, 410)
        self.configure(fg_color=RENK_ANA_ARKA)

        self.ana_klasor = ctk.StringVar(value="Henüz klasör seçilmedi")
        self.assets = Path(__file__).parent / "assets"
        self._tam_yol_haritasi = {}
        self._tarama_guncellemeleri = SimpleQueue()

        self._ikon_ayarla()
        self._build_ui()
        self._son_tarama_etiketini_guncelle()

    def _img(self, filename, size):
        path = self.assets / filename
        if path.exists():
            return ctk.CTkImage(Image.open(path), size=size)
        return None

    def _ikon_ayarla(self):
        """Pencere/taskbar simgesini SYMN Arşiv ikonuna ayarlar.
        Windows'ta .ico kullanilir (iconbitmap); diger isletim
        sistemlerinde .ico desteklenmedigi icin .png ile iconphoto
        kullanilir, bulunamazsa sessizce atlanir (program calismayi
        durdurmaz)."""
        ico_yolu = self.assets / "app_icon.ico"
        png_yolu = self.assets / "app_icon.png"
        try:
            if platform.system() == "Windows" and ico_yolu.exists():
                self.iconbitmap(str(ico_yolu))
            elif png_yolu.exists():
                from tkinter import PhotoImage
                self._icon_photo = PhotoImage(file=str(png_yolu))
                self.iconphoto(True, self._icon_photo)
        except Exception:
            pass  # Ikon ayarlanamasa da program calismaya devam etsin

    def _build_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkScrollableFrame(self, width=218, corner_radius=0, fg_color=RENK_SIDEBAR)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(20, weight=1)

        logo = self._img("logo.png", (44, 44))
        self.logo_button = ctk.CTkButton(
            self.sidebar, image=logo, text="" if logo else "Poliport",
            fg_color="transparent", hover_color="#0B2A44", command=self.anasayfa
        )
        self.logo_button.grid(row=0, column=0, padx=18, pady=(14, 2), sticky="ew")

        ctk.CTkLabel(
            self.sidebar, text="PRGTOK Arşiv Sistemi", font=("Arial", 14, "bold"), anchor="w"
        ).grid(row=1, column=0, padx=24, pady=(0, 1), sticky="ew")

        ctk.CTkLabel(
            self.sidebar, text=f"v{SURUM}", font=("Arial", 10), anchor="w",
            text_color="#7FA8C9"
        ).grid(row=2, column=0, padx=24, pady=(0, 10), sticky="ew")

        menu = [
            ("🏠 Anasayfa", self.anasayfa),
            ("📄 Tüm Belgeler", self.anasayfa),
            ("📊 İşlem Raporları", self.rapor_bilgi),
            ("🔑 Anahtar Kelimeler", self.anahtar_kelimeler_penceresi_ac),
            ("🔒 Korumalı Klasörler", self.korumali_klasorler_penceresi_ac),
            ("✏️ Manuel Düzeltme", self.manuel_duzeltme_ac),
        ]
        # NOT: menu 7 ogeye cikinca (Korumali Klasorler eklendi) asagidaki
        # "HIZLI ISLEMLER" bolumu ile satir numaralari CAKISIYORDU (ikisi de
        # eskiden row=9 kullaniyordu, bu yuzden butonlar ust uste biniyordu).
        # Artik menu 3..9 arasi satirlari kullaniyor, "HIZLI ISLEMLER" ve
        # altindaki butonlar 10'dan baslayacak sekilde kaydirildi. Ayrica
        # butonlar biraz daha kompakt (kucuk yukseklik/bosluk) yapildi ki
        # sidebar'a daha rahat sigsin.
        for i, (txt, cmd) in enumerate(menu, start=3):
            ctk.CTkButton(
                self.sidebar, text=txt, anchor="w", height=26, font=("Arial", 12), command=cmd
            ).grid(row=i, column=0, padx=14, pady=2, sticky="ew")

        ctk.CTkLabel(
            self.sidebar, text="HIZLI İŞLEMLER", anchor="w", font=("Arial", 11, "bold"),
            text_color="#AFC3D5"
        ).grid(row=10, column=0, padx=24, pady=(10, 3), sticky="ew")

        ctk.CTkButton(
            self.sidebar, text="📂 Klasör Seç", height=27, font=("Arial", 12), command=self.klasor_sec
        ).grid(row=11, column=0, padx=16, pady=2, sticky="ew")

        self.btn_tara = ctk.CTkButton(
            self.sidebar, text="🚀 Klasörü Tara", height=27, font=("Arial", 12),
            fg_color="#0B7A32", hover_color="#0A632A", command=self.tara
        )
        self.btn_tara.grid(row=12, column=0, padx=16, pady=2, sticky="ew")

        self.btn_yenile = ctk.CTkButton(
            self.sidebar, text="🔄 Yenile", height=26, font=("Arial", 12), fg_color="#27394A", command=self.yenile_ve_tara
        )
        self.btn_yenile.grid(row=13, column=0, padx=16, pady=2, sticky="ew")

        self.btn_zorla = ctk.CTkButton(
            self.sidebar, text="♻️ Okunamayanları Tekrar Dene", height=27, font=("Arial", 12),
            fg_color="#6B2F00", hover_color="#8B3D00", command=self.zorla_oku
        )
        self.btn_zorla.grid(row=14, column=0, padx=16, pady=2, sticky="ew")

        self.btn_tumunu = ctk.CTkButton(
            self.sidebar, text="🧠 Tümünü Yeniden Tara", height=27, font=("Arial", 12),
            fg_color="#5A1E8C", hover_color="#7327B0", command=self.tumunu_yeniden_tara
        )
        self.btn_tumunu.grid(row=15, column=0, padx=16, pady=2, sticky="ew")

        self.btn_tarih = ctk.CTkButton(
            self.sidebar, text="📅 Tarih Kontrolü (PDF)", height=27, font=("Arial", 12),
            command=self.tarih_sorgula,
        )
        self.btn_tarih.grid(row=16, column=0, padx=16, pady=2, sticky="ew")

        self.signature = ctk.CTkFrame(self.sidebar, fg_color="#06111D")
        self.signature.grid(row=21, column=0, padx=12, pady=(4, 8), sticky="sew")
        ctk.CTkLabel(
            self.signature, text="S.SEYMEN", font=("Arial", 13, "bold"), text_color="#DCEBFF"
        ).pack(padx=10, pady=(7, 1))
        ctk.CTkLabel(
            self.signature, text=f"Versiyon: {SURUM}", font=("Arial", 9), text_color="#AFC3D5"
        ).pack(padx=10, pady=(0, 7))

        self.main = ctk.CTkFrame(self, corner_radius=0, fg_color=RENK_ANA_ARKA)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_columnconfigure(0, weight=1)
        self.main.grid_rowconfigure(7, weight=1, minsize=110)

        # Liman fotoğrafı genişliğe göre kırpılır, yazı sağda kalır.
        self.banner = tk.Canvas(self.main, height=72, highlightthickness=0, bd=0, bg=RENK_PANEL)
        self.banner.grid(row=0,column=0,padx=16,pady=(9,0),sticky="ew")
        self.photo_source = None
        for name in ("header.jpg","terminal.jpg"):
            path = self.assets / name
            if path.is_file():
                with Image.open(path) as src:
                    self.photo_source = src.convert("RGB")
                break
        def banner_ciz(event):
            w,h = event.width,event.height
            if min(w,h)<5:
                return
            bar = self.banner
            bar.delete("all")
            if self.photo_source is not None:
                img = ImageOps.fit(self.photo_source,(w,h),method=Image.Resampling.LANCZOS,centering=(.5,.44))
                mask = Image.new("L",(w,1))
                mask.putdata([int(225*max(0,min(1,(x/w-.47)/.33))) for x in range(w)])
                img.paste((6,24,41),(0,0,w,h),mask.resize((w,h)))
                self.banner_photo = ImageTk.PhotoImage(img,master=bar)
                bar.create_image(0,0,image=self.banner_photo,anchor="nw")
            size = max(12,min(26,int(w*.023),int(h*.42)))
            bar.create_text(w-18,h*.60 if h>=65 else h*.5,text="PRGTOK Arşiv Sistemi",
                            font=("Segoe UI",-size,"bold"),fill="white",anchor="e")
            if h>=65:
                bar.create_text(w-19,h*.29,text="POLİPORT   /   PREGATE",fill="#9DE8FF",
                                font=("Segoe UI",-max(10,size//2),"bold"),anchor="e")
        self.banner.bind("<Configure>",banner_ciz)
        self.top_bar = ctk.CTkFrame(self.main, fg_color="transparent")
        self.top_bar.grid(row=1, column=0, padx=18, pady=(12, 0), sticky="ew")
        self.top_bar.grid_columnconfigure(0, weight=1)

        self.path_bar = ctk.CTkFrame(self.top_bar, fg_color=RENK_PANEL)
        self.path_bar.grid(row=0, column=0, sticky="ew")
        self.path_bar.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(self.path_bar, text="Seçili Klasör:", font=("Arial", 13, "bold")).grid(
            row=0, column=0, padx=12, pady=3
        )
        ctk.CTkEntry(self.path_bar, textvariable=self.ana_klasor).grid(
            row=0, column=1, padx=8, pady=3, sticky="ew"
        )
        ctk.CTkButton(self.path_bar, text="Seç", width=90, command=self.klasor_sec).grid(
            row=0, column=2, padx=8, pady=3
        )

        self.son_tarama_label = ctk.CTkLabel(
            self.top_bar, text="Son tarama: —", font=("Arial", 12, "bold"),
            text_color="#83E0FF", anchor="e"
        )
        self.son_tarama_label.grid(row=1, column=0, padx=(12, 4), sticky="e")

        self.progress_frame = ctk.CTkFrame(self.main, height=1, fg_color="transparent")
        self.progress_frame.grid(row=2, column=0, padx=18, pady=(8, 0), sticky="ew")
        self.progress_frame.grid_columnconfigure(0, weight=1)
        self.progress_frame.grid_remove()
        self.progress_bar = ctk.CTkProgressBar(self.progress_frame)
        self.progress_bar.set(0)
        self.progress_label = ctk.CTkLabel(
            self.progress_frame, text="", font=("Arial", 12, "bold"), text_color=RENK_METIN_KOYU
        )

        self.stats_frame = ctk.CTkFrame(self.main, fg_color="transparent")
        self.stats_frame.grid(row=4, column=0, padx=18, pady=6, sticky="ew")
        for i in range(5):
            self.stats_frame.grid_columnconfigure(i, weight=1)

        self.stat_labels = {}
        stat_names = [
            ("TOPLAM", "Toplam Belge"),
            ("TANK BASINC RAPORU", "Tank Basınç"),
            ("OKUNAMAYAN PDF", "Okunamayan PDF"),
            ("FARKLI FORMAT DOSYALAR", "Farklı Format"),
            ("YABANCI PLAKA", "Yabancı Plaka"),
        ]
        for i, (key, label) in enumerate(stat_names):
            card = ctk.CTkFrame(self.stats_frame, fg_color=RENK_KART, corner_radius=12)
            card.grid(row=0, column=i, padx=6, sticky="ew")
            ctk.CTkLabel(card, text=label, font=("Arial", 12)).pack(pady=0)
            val = ctk.CTkLabel(card, text="0", font=("Arial", 17, "bold"))
            val.pack(pady=0)
            self.stat_labels[key] = val

        self.cat_host = ctk.CTkFrame(self.main,height=115,fg_color=RENK_PANEL)
        self.cat_host.grid(row=5,column=0,padx=12,pady=4,sticky="ew")
        self.cat_host.pack_propagate(False)
        self.cat_frame = ctk.CTkScrollableFrame(self.cat_host, height=115, fg_color=RENK_PANEL, corner_radius=12)
        self.cat_frame.pack(fill="both",expand=True)
        for i in range(4):
            self.cat_frame.grid_columnconfigure(i, weight=1)

        categories = [
            ("TANK BASINC RAPORU", "Tank basınç raporu"),
            ("ISOPA", "ISOPA"),
            ("T9", "T9"),
            ("RUHSAT", "Ruhsat"),
            ("TASIT KARTI", "Taşıt kartı"),
            ("TASIT UYGUNLUK MUAYENE SERTIFIKASI", "Muayene sertifikası"),
            ("TASIT UYGUNLUK GECICI BELGE", "Geçici uygunluk"),
            ("TRAFIK SIGORTASI", "Trafik sigortası"),
            ("TEHLIKELI MADDE SIGORTASI", "Tehlikeli madde sigortası"),
            ("FENNI MUAYENE", "Fenni muayene"),
            ("SIZDIRMAZLIK", "Sızdırmazlık"),
            ("YUKSEKTE CALISABILIR SAGLIK RAPORU", "Sağlık raporu"),
            ("SRC5", "SRC5"),
            ("YABANCI PLAKA", "Yabancı plaka"),
            ("DIGER BELGELER", "Diğer belgeler"),
            ("FARKLI FORMAT DOSYALAR", "Farklı formatlar"),
            ("OKUNAMAYAN PDF", "Okunamayan PDF"),
            ("ESKI DOSYALAR", "Eski dosyalar"),
            ("TARIHI GECMIS", "Tarihi geçmiş"),
        ]
        self.cat_labels = {}
        for i, (cat, label) in enumerate(categories):
            r, c = divmod(i, 4)
            box = ctk.CTkFrame(self.cat_frame, fg_color=RENK_KART, corner_radius=10)
            box.grid(row=r, column=c, padx=6, pady=6, sticky="ew")
            val = ctk.CTkLabel(box, text="0", height=25, text_color="#9DE8FF", font=("Arial", 13, "bold"))
            val.pack(side="right", padx=7)
            ctk.CTkLabel(box, text=label, wraplength=120, height=25, font=("Arial", 11)).pack(side="left", padx=3)
            self.cat_labels[cat] = val

        self.table_frame = ctk.CTkFrame(self.main, fg_color=RENK_PANEL, corner_radius=12)
        self.table_frame.grid(row=7, column=0, padx=18, pady=(8, 12), sticky="nsew")
        self.table_frame.grid_rowconfigure(1, weight=1)
        self.table_frame.grid_columnconfigure(0, weight=1)

        self.result_title = ctk.CTkLabel(
            self.table_frame, text="Tarama Sonuçları", font=("Arial", 15, "bold"), anchor="w"
        )
        self.result_title.grid(row=0, column=0, padx=14, pady=3, sticky="w")
        nav = ctk.CTkFrame(self.table_frame,fg_color=RENK_PANEL)
        nav.grid(row=0,column=0,padx=8,sticky="e")
        ctk.CTkButton(nav,text="‹",width=34,command=lambda:self._sayfa_goster(-1)).pack(side="left")
        self.sayfa_label=ctk.CTkLabel(nav,text="0 kayıt")
        self.sayfa_label.pack(side="left",padx=6)
        ctk.CTkButton(nav,text="›",width=34,command=lambda:self._sayfa_goster(1)).pack(side="left")

        columns = [
            "Plaka", "Şasi No", "Belge Türü", "İşlem Durumu", "Hata", "Yeni Dosya Adı", "Tank No",
            "Yabancı Plaka", "Geçerlilik Tarihi", "Dosya Konumu", "Son İşlem Tarihi",
        ]
        col_widths = {"Hata": 315, "Şasi No": 175, "Belge Türü": 245, "İşlem Durumu": 180,"Yeni Dosya Adı": 220, "Dosya Konumu": 340, "Son İşlem Tarihi": 130}

        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Arsiv.Treeview",background="#10283D",fieldbackground="#10283D",
                        foreground="#E4F0FA",borderwidth=0,rowheight=25,font=("Segoe UI",9))
        style.configure("Arsiv.Treeview.Heading",background="#1A405C",foreground="white",
                        relief="flat",padding=5,font=("Segoe UI",9,"bold"))
        style.map("Arsiv.Treeview",background=[("selected","#246B9C")],foreground=[("selected","white")])
        style.map("Arsiv.Treeview.Heading",background=[("active","#28516F")])
        self.tree = ttk.Treeview(self.table_frame, style="Arsiv.Treeview", columns=columns, show="headings", height=5)
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=col_widths.get(col, 135), stretch=False, anchor="w")
        self.tree.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="nsew")
        self.tree.bind("<Double-1>", self._tabloda_cift_tik)

        for axis, row, col, sticky in (("x",2,0,"ew"),("y",1,1,"ns")):
            bar = ttk.Scrollbar(self.table_frame, orient="horizontal" if axis=="x" else "vertical", command=getattr(self.tree,axis+"view"))
            bar.grid(row=row,column=col,sticky=sticky)
            self.tree.configure(**{axis+"scrollcommand":bar.set})
        def uyum(event):
            if event.widget is not self:
                return
            oran = self.main._get_widget_scaling()
            w, h = event.width/oran, event.height/oran
            n = max(2,min(5,int((w-310)/170)))
            banner_h = max(38,min(150,round((h-540)*.35)))
            cat_h = min(220 if h>=850 else 185 if h>=690 else 135 if h>=590 else 72,
                        ((len(categories)+n-1)//n)*(40 if h>=850 else 32)+28)
            durum = (n,h<560,banner_h,cat_h,h>=850,oran)
            if getattr(self,"_son_olcu",None)==durum:
                return
            self._son_olcu = durum
            for i, val in enumerate(self.cat_labels.values()):
                val.master.grid_configure(row=i//n,column=i%n,padx=2,pady=2)
            for i in range(5):
                self.cat_frame.grid_columnconfigure(i,weight=int(i<n),uniform="sayi")
            self.banner.configure(height=round(banner_h*oran))
            self.cat_host.configure(height=cat_h)
            for val in self.cat_labels.values():
                val.configure(height=35 if h>=850 else 25)
            if h<560:
                self.stats_frame.grid_remove()
            else:
                self.stats_frame.grid()
        self.bind("<Configure>",uyum,add="+")
        self.status = ctk.CTkLabel(
            self.main, text="● Sistem hazır", anchor="w", text_color="#78D9AF"
        )
        self.status.grid(row=8, column=0, padx=18, pady=(0, 8), sticky="ew")

    def anasayfa(self):
        self.ozet_yenile()
        self.result_title.configure(text="Tarama Sonuçları")
        self.status.configure(text="● Anasayfa")

    def klasor_sec(self):
        yol = filedialog.askdirectory(title="Taranacak ana klasörü seç")
        if yol:
            self.ana_klasor.set(yol)
            self.ozet_yenile()
            self._son_tarama_etiketini_guncelle()
            self.status.configure(text="● Klasör seçildi")

    def _durum_guncelle(self, msg):
        self.status.configure(text="● " + str(msg)[:120])

    def _son_tarama_etiketini_guncelle(self):
        yol = self.ana_klasor.get()
        if not os.path.isdir(yol):
            self.son_tarama_label.configure(text="Son tarama: —")
            return
        bilgi = son_tarama_bilgisi_oku(yol)
        if not bilgi:
            self.son_tarama_label.configure(text="Son tarama: henüz yapılmadı")
        else:
            self.son_tarama_label.configure(
                text=f"Son tarama: {bilgi['tarih_saat']}  •  {bilgi['dosya_sayisi']} dosya"
            )

    def _set_tarama_butonlari(self, enabled):
        durum = "normal" if enabled else "disabled"
        for btn in (self.btn_tara, self.btn_zorla, self.btn_tumunu, self.btn_yenile, self.btn_tarih):
            btn.configure(state=durum)

    def _arka_planda_calistir(self, is_yap, bitince):
        def calistir():
            try:
                sonuc = is_yap()
                self._tarama_guncellemeleri.put(("bitti", (sonuc, None)))
            except Exception as hata:
                self._tarama_guncellemeleri.put(("bitti", (None, hata)))

        def guncellemeleri_al():
            son = {}
            for _ in range(256):
                try:
                    tur, veri = self._tarama_guncellemeleri.get_nowait()
                except Empty:
                    break
                son[tur] = veri
            if "durum" in son:
                self._durum_guncelle(son["durum"])
            if "ilerleme" in son:
                n, toplam = son["ilerleme"]
                oran = n / toplam if toplam else 0
                self.progress_bar.set(oran)
                self.progress_label.configure(text=f"{n} / {toplam}  (%{int(oran * 100)})")
            if "bitti" in son:
                bitince(*son["bitti"])
            else:
                self.after(100, guncellemeleri_al)

        threading.Thread(target=calistir, daemon=True).start()
        self.after(100, guncellemeleri_al)

    def _tarama_durumu(self, mesaj):
        self._tarama_guncellemeleri.put(("durum", mesaj))

    def _ilerleme_goster(self):
        self.progress_frame.grid()
        self.progress_bar.set(0)
        self.progress_bar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.progress_label.grid(row=1, column=0, sticky="w")
        self.progress_label.configure(text="0 / 0  (%0)")

    def _ilerleme_gizle(self):
        self.progress_frame.grid_remove()
        self.progress_bar.grid_forget()
        self.progress_label.grid_forget()

    def _ilerleme_guncelle(self, n, toplam):
        self._tarama_guncellemeleri.put(("ilerleme", (n, toplam)))

    def tara(self):
        yol = self.ana_klasor.get()
        if not os.path.isdir(yol):
            messagebox.showwarning("Klasör seç", "Önce taranacak ana klasörü seç.")
            return
        self.status.configure(text="● Tarama başladı...")
        self._set_tarama_butonlari(False)
        self._ilerleme_goster()

        def is_yap():
            return klasor_tara(
                yol,
                log_callback=self._tarama_durumu,
                progress_callback=self._ilerleme_guncelle,
            )

        def bitince(df, hata):
            self._set_tarama_butonlari(True)
            self._ilerleme_gizle()
            if self.ana_klasor.get() != yol:
                self._durum_guncelle("● Önceki klasördeki işlem tamamlandı.")
                return
            if hata is not None:
                messagebox.showerror("Hata", str(hata))
                self.status.configure(text="● Hata oluştu")
                return
            self.status.configure(text=f"● Tarama tamamlandı. İşlenen kayıt: {len(df)}")
            self.ozet_yenile()
            self._son_tarama_etiketini_guncelle()
            self.tablo_doldur(df)

        self._arka_planda_calistir(is_yap, bitince)

    def yenile_ve_tara(self):
        """'Yenile' butonu artık sadece ekrandaki özet sayılarını değil,
        yeni/henüz sınıflandırılmamış (bilinen kategori klasörlerinin VE
        korumalı klasörlerin İÇİNDE OLMAYAN, ana klasöre düz düşen) PDF
        dosyalarını da tarar — tıpkı 'Klasörü Tara' butonu gibi. Zaten
        sınıflandırılmış binlerce dosya/klasörün İÇİNE HİÇ GİRİLMEZ, bu
        yüzden arşiv büyük olsa da bu işlem hızlı kalır."""
        self.tara()

    def tablo_doldur(self, df):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._tam_yol_haritasi.clear()

        if df is None or df.empty:
            self.sayfa_label.configure(text="0 kayıt")
            if hasattr(self,"_veri"):
                del self._veri
            return



        self._veri = df.fillna("")
        self._sayfa = 0
        self._sayfa_goster(0)

    def _sayfa_goster(self, yon):
        if not hasattr(self, "_veri"):
            return
        df = self._veri
        gosterim_kolonlari = list(self.tree["columns"])
        adet = max(1,(len(df)+299)//300)
        self._sayfa = max(0,min(adet-1,self._sayfa+yon))
        self.sayfa_label.configure(text=f"{self._sayfa+1} / {adet}  ·  {len(df)} kayıt")
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._tam_yol_haritasi.clear()
        bas = self._sayfa * 300
        for row in df.iloc[bas:bas+300].to_dict("records"):
            tam_yol = row.get("Tam Yol", "") or os.path.join(
                str(row.get("Yeni Klasör", "")), str(row.get("Yeni Dosya Adı", ""))
            )
            son_islem_tarihi = row.get("İşlem Tarihi", "")

            deger_haritasi = {
                "Hata": row.get("Hata", ""),
                "Yeni Dosya Adı": row.get("Yeni Dosya Adı", ""),
                "Belge Türü": row.get("Belge Türü", ""),
                "Plaka": row.get("Plaka", ""),
                "Tank No": row.get("Tank No", ""),
                "Şasi No": row.get("Şasi No", ""),
                "Yabancı Plaka": row.get("Yabancı Plaka", ""),
                "Geçerlilik Tarihi": row.get("Geçerlilik Tarihi", ""),
                "Dosya Konumu": row.get("Yeni Klasör", ""),
                "Son İşlem Tarihi": son_islem_tarihi,
                "İşlem Durumu": row.get("İşlem Durumu", ""),
            }
            values = [str(deger_haritasi.get(col, "")) for col in gosterim_kolonlari]
            item_id = self.tree.insert("", "end", values=values)
            self._tam_yol_haritasi[item_id] = str(tam_yol)

    def _tabloda_cift_tik(self, event):
        secili = self.tree.selection()
        if not secili:
            return
        item_id = secili[0]
        tam_yol = self._tam_yol_haritasi.get(item_id, "")
        if tam_yol and os.path.isfile(tam_yol):
            dosyayi_ac(tam_yol)
        else:
            messagebox.showwarning("Bulunamadı", "Dosya konumu bulunamadı veya dosya taşınmış olabilir.")

    def ozet_yenile(self):
        yol = self.ana_klasor.get()
        if not os.path.isdir(yol):
            return
        ozet = ozet_sayilar(yol)
        for key, lbl in self.stat_labels.items():
            lbl.configure(text=str(ozet.get(key, 0)))
        for key, lbl in self.cat_labels.items():
            lbl.configure(text=str(ozet.get(key, 0)))

    def zorla_oku(self):
        yol = self.ana_klasor.get()
        if not os.path.isdir(yol):
            messagebox.showwarning("Klasör seç", "Önce ana klasörü seç.")
            return
        self.status.configure(text="● Okunamayan PDF'ler tekrar deneniyor...")
        self._set_tarama_butonlari(False)
        self._ilerleme_goster()

        def is_yap():
            return zorla_yeniden_oku(
                yol,
                log_callback=self._tarama_durumu,
                progress_callback=self._ilerleme_guncelle,
            )

        def bitince(df, hata):
            self._set_tarama_butonlari(True)
            self._ilerleme_gizle()
            if self.ana_klasor.get() != yol:
                self._durum_guncelle("● Önceki klasördeki işlem tamamlandı.")
                return
            if hata is not None:
                messagebox.showerror("Hata", str(hata))
                self.status.configure(text="● Hata oluştu")
                return
            self.status.configure(text=f"● İşlem tamamlandı. İşlenen: {len(df)} dosya")
            self.ozet_yenile()
            if df is not None and not df.empty:
                self.tablo_doldur(df)

        self._arka_planda_calistir(is_yap, bitince)

    def tumunu_yeniden_tara(self):
        yol = self.ana_klasor.get()
        if not os.path.isdir(yol):
            messagebox.showwarning("Klasör seç", "Önce ana klasörü seç.")
            return
        onay = messagebox.askyesno(
            "Tümünü Yeniden Tara",
            "Bu işlem desteklenen PDF, Word, Excel ve resim dosyalarını yeniden "
            "okuyup sınıflandırır. Tarihi geçmiş klasörü dahildir. Korumalı klasörler atlanır.\n\n"
            "Bu, normal taramadan ÇOK DAHA UZUN sürebilir. Devam edilsin mi?"
        )
        if not onay:
            return
        self.status.configure(text="● Tümünü yeniden tarama başladı... (bu uzun sürebilir)")
        self._set_tarama_butonlari(False)
        self._ilerleme_goster()

        def is_yap():
            return tum_dosyalari_yeniden_tara(
                yol,
                log_callback=self._tarama_durumu,
                progress_callback=self._ilerleme_guncelle,
            )

        def bitince(df, hata):
            self._set_tarama_butonlari(True)
            self._ilerleme_gizle()
            if self.ana_klasor.get() != yol:
                self._durum_guncelle("● Önceki klasördeki işlem tamamlandı.")
                return
            if hata is not None:
                messagebox.showerror("Hata", str(hata))
                self.status.configure(text="● Hata oluştu")
                return
            self.status.configure(text=f"● Tümünü yeniden tarama tamamlandı. İşlenen: {len(df)} dosya")
            self.ozet_yenile()
            self._son_tarama_etiketini_guncelle()
            if df is not None and not df.empty:
                self.tablo_doldur(df)

        self._arka_planda_calistir(is_yap, bitince)

    def tarih_sorgula(self):
        yol = self.ana_klasor.get()
        if not os.path.isdir(yol):
            messagebox.showwarning("Klasör seç", "Önce ana klasörü seç.")
            return
        self._set_tarama_butonlari(False)
        self._ilerleme_goster()
        self.status.configure(text="● PDF tarih kontrolü başladı…")

        def bitince(df, hata):
            self._set_tarama_butonlari(True)
            self._ilerleme_gizle()
            if self.ana_klasor.get() != yol:
                self._durum_guncelle("● Önceki klasördeki işlem tamamlandı.")
                return
            if hata is not None:
                self._durum_guncelle(f"● Tarih kontrolü hatası: {hata}")
                return
            gecmis = (df["İşlem Durumu"] == "TARİHİ GEÇMİŞ").sum() if not df.empty else 0
            self._durum_guncelle(f"● Tarih kontrolü tamamlandı. Taranan: {len(df)} • Tarihi geçmiş: {gecmis}")
            self.ozet_yenile()
            self.tablo_doldur(df)

        self._arka_planda_calistir(
            lambda: tarih_kontrolu(yol, self._tarama_durumu, self._ilerleme_guncelle),
            bitince,
        )

    def rapor_bilgi(self):
        messagebox.showinfo(
            "Raporlar",
            "Raporlar seçili klasör / ISLEM RAPORLARI klasöründe oluşur.\n\n"
            "Her rapor dosyasının adında o taramanın yapıldığı gün ve saat "
            "yer alır (örn. ISLEM RAPORU 16-06-2026 09-04-12.xlsx)."
        )

    # ------------------------------------------------------------------
    # MANUEL DUZELTME MODULU
    # ------------------------------------------------------------------
    def manuel_duzeltme_ac(self):
        """main_paned.py'deki Manuel Düzeltme aracını yeni bir pencere
        olarak açar. Ana klasör seçiliyse otomatik olarak o klasörü
        Manuel Düzeltme aracına da iletir."""
        try:
            import importlib.util
            import sys

            # main_paned.py'nin yolunu bul (ana programla aynı klasörde)
            paned_yolu = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "main_paned.py"
            )
            if not os.path.exists(paned_yolu):
                messagebox.showerror(
                    "Modül Bulunamadı",
                    "main_paned.py dosyası bulunamadı.\n"
                    "Lütfen main_paned.py'nin main.py ile aynı klasörde "
                    "olduğundan emin olun."
                )
                return

            # main_paned modülünü dinamik olarak yükle
            spec = importlib.util.spec_from_file_location(
                "main_paned", paned_yolu)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            # Yeni Toplevel pencere oluştur
            pencere = Toplevel(self)
            pencere.title("PRGTOK Manuel Düzeltme")
            pencere.geometry("1080x640")
            pencere.minsize(710, 410)

            # Uygulamayı bu pencereye başlat
            uygulama = mod.ManualCorrectionApp(pencere)

            # Ana klasör seçiliyse otomatik ilet
            ana_klasor = self.ana_klasor.get()
            if ana_klasor and os.path.isdir(ana_klasor):
                pencere.after(200, lambda: uygulama.set_root_folder(
                    __import__("pathlib").Path(ana_klasor)
                ))

        except ImportError as e:
            messagebox.showerror(
                "Eksik Paket",
                f"Manuel Düzeltme modülü açılırken bir paket bulunamadı:\n{e}\n\n"
                "Gerekli paketleri kurmak için:\n"
                "py -m pip install pymupdf pillow"
            )
        except Exception as e:
            messagebox.showerror(
                "Hata",
                f"Manuel Düzeltme penceresi açılamadı:\n{e}"
            )

    # ------------------------------------------------------------------
    # ANAHTAR KELIME YONETIMI
    # ------------------------------------------------------------------
    def anahtar_kelimeler_penceresi_ac(self):
        yol = self.ana_klasor.get()
        if not os.path.isdir(yol):
            messagebox.showwarning("Klasör seç", "Önce ana klasörü seç. Anahtar kelimeler seçili klasöre özeldir.")
            return

        pencere = Toplevel(self)
        pencere.title("Anahtar Kelimeler")
        pencere.geometry("760x620")
        pencere.configure(bg=RENK_ANA_ARKA)
        pencere.transient(self)

        ctk.CTkLabel(
            pencere, text="Anahtar Kelimeler", font=("Arial", 18, "bold")
        ).pack(padx=16, pady=(16, 4), anchor="w")
        ctk.CTkLabel(
            pencere,
            text=(
                "Bir kategoriye kelime eklerseniz, o kategori için programın "
                "kendi otomatik kuralları artık kullanılmaz; sadece buraya "
                "eklediğiniz kelimeler aranır. Bu klasöre özeldir ve klasör "
                "değiştirirseniz farklı kelimeler kullanabilirsiniz."
            ),
            font=("Arial", 11), text_color="#7FA8C9", wraplength=700, justify="left"
        ).pack(padx=16, pady=(0, 12), anchor="w")

        scroll = ctk.CTkScrollableFrame(pencere, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        scroll.grid_columnconfigure(0, weight=1)

        self._ak_pencere = pencere
        self._ak_scroll = scroll
        self._ak_klasor = yol
        self._anahtar_kelimeler_listesini_ciz()

        ctk.CTkButton(
            pencere, text="Kapat", command=pencere.destroy, fg_color="#5A1E1E", hover_color="#7A2A2A"
        ).pack(padx=16, pady=(0, 16), anchor="e")

    def _anahtar_kelimeler_listesini_ciz(self):
        """Anahtar kelime penceresinin icerigini (her kategori + kelimeleri)
        sifirdan yeniden cizer. Ekleme/silme sonrasi tekrar cagrilir."""
        for w in self._ak_scroll.winfo_children():
            w.destroy()

        kayitli = anahtar_kelimeleri_oku(self._ak_klasor)

        for i, kategori in enumerate(BELGE_KLASORLERI.keys()):
            kutu = ctk.CTkFrame(self._ak_scroll, fg_color=RENK_KART, corner_radius=10)
            kutu.grid(row=i, column=0, padx=4, pady=6, sticky="ew")
            kutu.grid_columnconfigure(0, weight=1)

            override_mi = kategori in kayitli and len(kayitli[kategori]) > 0
            baslik_renk = "#FFC857" if override_mi else "#DCEBFF"
            baslik_metin = kategori + ("  •  özel kelimelerle çalışıyor" if override_mi else "  •  otomatik kurallarla çalışıyor")
            ctk.CTkLabel(kutu, text=baslik_metin, font=("Arial", 13, "bold"), text_color=baslik_renk).grid(
                row=0, column=0, columnspan=3, padx=12, pady=(10, 4), sticky="w"
            )

            kelimeler = kayitli.get(kategori, [])
            if kelimeler:
                for j, kelime in enumerate(kelimeler):
                    ctk.CTkLabel(kutu, text=f"• {kelime}", font=("Arial", 12)).grid(
                        row=1 + j, column=0, padx=(20, 6), pady=2, sticky="w"
                    )
                    ctk.CTkButton(
                        kutu, text="Sil", width=56, height=24, fg_color="#5A1E1E", hover_color="#7A2A2A",
                        command=lambda kat=kategori, kel=kelime: self._anahtar_kelime_sil_ve_yenile(kat, kel)
                    ).grid(row=1 + j, column=1, padx=(0, 12), pady=2, sticky="e")
                son_satir = 1 + len(kelimeler)
            else:
                ctk.CTkLabel(kutu, text="(henüz özel kelime eklenmedi)", font=("Arial", 11), text_color="#7FA8C9").grid(
                    row=1, column=0, padx=20, pady=2, sticky="w"
                )
                son_satir = 2

            giris = ctk.CTkEntry(kutu, placeholder_text="Yeni anahtar kelime yazın...")
            giris.grid(row=son_satir, column=0, padx=(20, 6), pady=(6, 10), sticky="ew")
            giris.bind("<Return>", lambda e, kat=kategori, ent=giris: self._anahtar_kelime_ekle_ve_yenile(kat, ent))
            ctk.CTkButton(
                kutu, text="Ekle", width=56, height=28,
                command=lambda kat=kategori, ent=giris: self._anahtar_kelime_ekle_ve_yenile(kat, ent)
            ).grid(row=son_satir, column=1, padx=(0, 12), pady=(6, 10), sticky="e")

    def _anahtar_kelime_ekle_ve_yenile(self, kategori, giris_widget):
        kelime = giris_widget.get().strip()
        if not kelime:
            return
        anahtar_kelime_ekle(self._ak_klasor, kategori, kelime)
        self._anahtar_kelimeler_listesini_ciz()

    def _anahtar_kelime_sil_ve_yenile(self, kategori, kelime):
        anahtar_kelime_sil(self._ak_klasor, kategori, kelime)
        self._anahtar_kelimeler_listesini_ciz()


    # ------------------------------------------------------------------
    # KORUMALI KLASORLER YONETIMI
    # ------------------------------------------------------------------
    def korumali_klasorler_penceresi_ac(self):
        yol = self.ana_klasor.get()
        if not os.path.isdir(yol):
            messagebox.showwarning(
                "Klasör seç", "Önce ana klasörü seç. Korumalı klasörler seçili klasöre özeldir."
            )
            return

        pencere = Toplevel(self)
        pencere.title("Korumalı Klasörler")
        pencere.geometry("760x560")
        pencere.configure(bg=RENK_ANA_ARKA)
        pencere.transient(self)

        ctk.CTkLabel(
            pencere, text="Korumalı Klasörler", font=("Arial", 18, "bold")
        ).pack(padx=16, pady=(16, 4), anchor="w")
        ctk.CTkLabel(
            pencere,
            text=(
                "Buradaki klasörlerin (ve tüm alt klasörlerinin) İÇİNE program "
                "kesinlikle girmez: ne tarama sırasında içindeki dosyaları başka "
                "yere taşır, ne de dışarıdan bu klasöre bir dosya ekler. Klasörün "
                "kendi iç düzeni olduğu gibi korunur. Varsayılan klasörler her "
                "zaman korumalıdır ve silinemez; alta kendi klasör adınızı "
                "ekleyip istediğiniz zaman kaldırabilirsiniz. Bu liste seçili "
                "ana klasöre özeldir."
            ),
            font=("Arial", 11), text_color="#7FA8C9", wraplength=700, justify="left"
        ).pack(padx=16, pady=(0, 12), anchor="w")

        scroll = ctk.CTkScrollableFrame(pencere, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        scroll.grid_columnconfigure(0, weight=1)

        self._kk_pencere = pencere
        self._kk_scroll = scroll
        self._kk_klasor = yol
        self._korumali_klasorler_listesini_ciz()

        ctk.CTkButton(
            pencere, text="Kapat", command=pencere.destroy, fg_color="#5A1E1E", hover_color="#7A2A2A"
        ).pack(padx=16, pady=(0, 16), anchor="e")

    def _korumali_klasorler_listesini_ciz(self):
        """Korumalı klasörler penceresinin içeriğini (varsayılanlar + kullanıcı
        eklediği özel klasörler) sıfırdan yeniden çizer. Ekleme/silme sonrası
        tekrar çağrılır."""
        for w in self._kk_scroll.winfo_children():
            w.destroy()

        _, ozel = korumali_klasorleri_oku(self._kk_klasor)

        kutu_varsayilan = ctk.CTkFrame(self._kk_scroll, fg_color=RENK_KART, corner_radius=10)
        kutu_varsayilan.grid(row=0, column=0, padx=4, pady=6, sticky="ew")
        kutu_varsayilan.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            kutu_varsayilan, text="Varsayılan (her zaman korumalı, silinemez)",
            font=("Arial", 13, "bold"), text_color="#DCEBFF"
        ).grid(row=0, column=0, padx=12, pady=(10, 4), sticky="w")
        for j, isim in enumerate(sorted(VARSAYILAN_KULLANICI_KORUMALI_KLASORLER)):
            ctk.CTkLabel(kutu_varsayilan, text=f"• {isim}", font=("Arial", 12)).grid(
                row=1 + j, column=0, padx=(20, 12), pady=(2, 8 if j == len(VARSAYILAN_KULLANICI_KORUMALI_KLASORLER) - 1 else 2), sticky="w"
            )

        kutu_ozel = ctk.CTkFrame(self._kk_scroll, fg_color=RENK_KART, corner_radius=10)
        kutu_ozel.grid(row=1, column=0, padx=4, pady=6, sticky="ew")
        kutu_ozel.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            kutu_ozel, text="Sizin eklediğiniz ek klasörler", font=("Arial", 13, "bold"), text_color="#DCEBFF"
        ).grid(row=0, column=0, columnspan=2, padx=12, pady=(10, 4), sticky="w")

        if ozel:
            for j, isim in enumerate(ozel):
                ctk.CTkLabel(kutu_ozel, text=f"• {isim}", font=("Arial", 12)).grid(
                    row=1 + j, column=0, padx=(20, 6), pady=2, sticky="w"
                )
                ctk.CTkButton(
                    kutu_ozel, text="Sil", width=56, height=24, fg_color="#5A1E1E", hover_color="#7A2A2A",
                    command=lambda isim=isim: self._korumali_klasor_sil_ve_yenile(isim)
                ).grid(row=1 + j, column=1, padx=(0, 12), pady=2, sticky="e")
            son_satir = 1 + len(ozel)
        else:
            ctk.CTkLabel(
                kutu_ozel, text="(henüz ek klasör eklenmedi)", font=("Arial", 11), text_color="#7FA8C9"
            ).grid(row=1, column=0, padx=20, pady=2, sticky="w")
            son_satir = 2

        giris = ctk.CTkEntry(kutu_ozel, placeholder_text="Yeni korumalı klasör adı yazın (örn. Kontrol Formları)")
        giris.grid(row=son_satir, column=0, padx=(20, 6), pady=(6, 10), sticky="ew")
        giris.bind("<Return>", lambda e, ent=giris: self._korumali_klasor_ekle_ve_yenile(ent))
        ctk.CTkButton(
            kutu_ozel, text="Ekle", width=56, height=28,
            command=lambda ent=giris: self._korumali_klasor_ekle_ve_yenile(ent)
        ).grid(row=son_satir, column=1, padx=(0, 12), pady=(6, 10), sticky="e")

    def _korumali_klasor_ekle_ve_yenile(self, giris_widget):
        isim = giris_widget.get().strip()
        if not isim:
            return
        korumali_klasor_ekle(self._kk_klasor, isim)
        self._korumali_klasorler_listesini_ciz()

    def _korumali_klasor_sil_ve_yenile(self, isim):
        korumali_klasor_sil(self._kk_klasor, isim)
        self._korumali_klasorler_listesini_ciz()


if __name__ == "__main__":
    app = PRGTOKApp()
    app.mainloop()
