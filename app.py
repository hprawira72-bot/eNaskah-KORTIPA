"""
e-Naskah KORTIPA — Arsip & Template Naskah Koperasi Jasa Karyawan Perumda Tirta Patriot
Server lokal dengan login & hak akses berbasis peran (hanya pustaka standar Python 3.8+).

Menjalankan:
    python app.py                       -> buka http://127.0.0.1:8001
    python app.py --port 8080           -> pakai port lain
    python app.py --lan                 -> bisa diakses komputer lain di jaringan kantor
    python app.py --reset-password superadmin
                                        -> atur ulang password akun (mis. bila Super Admin lupa)

Akun awal : superadmin / adminsuper1234  (segera ganti setelah masuk)

Data disimpan di  data/kortipa.db  (SQLite) dan salinan harian di  data/backup/.
"""
import argparse
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import sys
import threading
import time
import traceback
import webbrowser
from datetime import date, datetime
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
BACKUP = DATA / "backup"
DB_PATH = DATA / "kortipa.db"
INDEX = BASE / "index.html"
MAX_BODY = 60 * 1024 * 1024
SESSION_TTL = 10 * 3600          # sesi berakhir setelah 10 jam tanpa aktivitas
MAX_FAILS, LOCK_SECONDS = 5, 300  # 5 kali salah -> akun dikunci 5 menit
PBKDF2_ITER = 200_000
COOKIE = "sid_kortipa"            # nama cookie khusus, agar tidak bentrok dengan aplikasi lain di komputer yang sama

# ======================================================================
#  HAK AKSES
# ======================================================================
PERMS = [
    ("naskah.lihat_semua", "Naskah", "Melihat seluruh arsip naskah keluar"),
    ("naskah.lihat_unit", "Naskah", "Melihat naskah unit kerja sendiri"),
    ("naskah.buat", "Naskah", "Membuat konsep naskah & mengubah konsep milik sendiri"),
    ("naskah.ubah_unit", "Naskah", "Mengubah konsep naskah unit sendiri"),
    ("naskah.ubah_semua", "Naskah", "Mengubah konsep naskah semua unit"),
    ("naskah.setujui_unit", "Naskah", "Memeriksa & menyetujui (paraf) naskah unit sendiri"),
    ("naskah.setujui_semua", "Naskah", "Memeriksa & menyetujui (paraf) naskah semua unit"),
    ("naskah.nomor", "Naskah", "Memfinalkan, memberi nomor, & mengoreksi naskah bernomor"),
    ("naskah.status", "Naskah", "Menandai naskah Terkirim / Dibatalkan"),
    ("naskah.hapus", "Naskah", "Menghapus naskah yang sudah diajukan/bernomor"),
    ("naskah.ekspor", "Naskah", "Mengekspor daftar arsip (CSV)"),
    ("masuk.lihat_semua", "Surat Masuk", "Melihat seluruh agenda surat masuk"),
    ("masuk.lihat_dispo", "Surat Masuk", "Melihat surat masuk yang didisposisikan kepadanya/unitnya"),
    ("masuk.catat", "Surat Masuk", "Mencatat agenda surat masuk & mengunggah lampiran"),
    ("masuk.disposisi", "Surat Masuk", "Memberi / menginput disposisi"),
    ("masuk.tindak", "Surat Masuk", "Mencatat tindak lanjut & menandai selesai"),
    ("masuk.hapus", "Surat Masuk", "Menghapus agenda surat masuk"),
    ("template.kelola", "Template", "Mengelola (menghapus) template tersimpan milik siapa pun"),
    ("pengaturan.kelola", "Sistem", "Mengubah kop, pejabat, unit, klasifikasi, format nomor"),
    ("pengguna.kelola", "Sistem", "Mengelola akun, peran, & reset password pengguna"),
    ("data.cadangan", "Sistem", "Mencadangkan, memulihkan, & menghapus data"),
    ("anggota.kelola", "Sistem", "Mengelola data anggota (impor, tambah, ubah, hapus)"),
    ("log.lihat", "Sistem", "Melihat log aktivitas (jejak audit)"),
]
ALL = [p[0] for p in PERMS]
ROLES = {
    "superadmin": {
        "nama": "Super Admin",
        "ket": "Pengelola aplikasi. Memegang seluruh hak akses, termasuk akun pengguna, pengaturan, dan cadangan data.",
        "perms": ALL,
    },
    "ketua": {
        "nama": "Ketua Pengurus (Penandatangan)",
        "ket": "Mewakili koperasi dan menandatangani naskah. Melihat seluruh naskah, menyetujui semua konsep, dan memberi disposisi surat masuk.",
        "perms": ["naskah.lihat_semua", "naskah.buat", "naskah.setujui_semua", "naskah.status", "naskah.ekspor",
                  "masuk.lihat_semua", "masuk.disposisi", "masuk.tindak"],
    },
    "sekretaris": {
        "nama": "Sekretaris (Pengelola Naskah & Arsip)",
        "ket": "Mengagendakan surat masuk, memberi nomor dan mengirim naskah keluar, serta mengelola arsip koperasi.",
        "perms": ["naskah.lihat_semua", "naskah.buat", "naskah.ubah_semua", "naskah.nomor", "naskah.status", "naskah.ekspor",
                  "masuk.lihat_semua", "masuk.catat", "masuk.disposisi", "masuk.tindak", "template.kelola", "anggota.kelola"],
    },
    "pengurus": {
        "nama": "Bendahara / Pengurus Unit (Pemeriksa/Paraf)",
        "ket": "Bendahara, manajer, atau pengurus yang membawahi unit (simpan pinjam, usaha). Memeriksa dan memaraf konsep di unitnya, serta menindaklanjuti disposisi.",
        "perms": ["naskah.lihat_unit", "naskah.buat", "naskah.ubah_unit", "naskah.setujui_unit", "naskah.ekspor",
                  "masuk.lihat_dispo", "masuk.tindak"],
    },
    "staf": {
        "nama": "Staf / Karyawan Koperasi (Konseptor)",
        "ket": "Menyusun konsep naskah unitnya (mis. perjanjian pinjaman, surat keterangan), mengajukannya untuk diperiksa, dan menindaklanjuti disposisi.",
        "perms": ["naskah.lihat_unit", "naskah.buat", "masuk.lihat_dispo", "masuk.tindak"],
    },
    "pengawas": {
        "nama": "Pengawas Koperasi — baca saja",
        "ket": "Organ pengawas koperasi. Dapat melihat seluruh arsip, agenda, dan log aktivitas untuk keperluan pemeriksaan, tanpa mengubah apa pun.",
        "perms": ["naskah.lihat_semua", "naskah.ekspor", "masuk.lihat_semua", "log.lihat"],
    },
}
ROLE_ORDER = ["superadmin", "ketua", "sekretaris", "pengurus", "staf", "pengawas"]

# Kode & format nomor bawaan per jenis naskah (harus sama dengan index.html)
DEF_FMT = "{urut}/{jenis}/{instansi}/{bulan}/{tahun}"
JENIS = {
    "peraturan": ("PK", DEF_FMT), "keputusan": ("SK-PENG", DEF_FMT), "surat_edaran": ("SE-PENG", DEF_FMT),
    "surat_tugas": ("ST", DEF_FMT), "surat_dinas": ("SKEL", DEF_FMT), "undangan": ("UND", DEF_FMT), "memo": ("MEMO", DEF_FMT),
    "surat_keterangan": ("SKET", DEF_FMT), "ket_lunas": ("SKL", DEF_FMT), "perjanjian_pinjaman": ("PPA", DEF_FMT),
    "surat_kuasa": ("SKU", DEF_FMT), "berita_acara": ("BA", DEF_FMT), "surat_pengantar": ("SP", DEF_FMT),
    "pengumuman": ("PENG", DEF_FMT), "laporan": ("LAP", DEF_FMT), "notulen": ("NOT", DEF_FMT), "perjanjian": ("PKS", DEF_FMT),
    "peringatan": ("SPER", DEF_FMT), "kontrak_kerja": ("PKK", DEF_FMT),
}
DEFAULT_UNITS = {"PENG": "Pengurus", "PGW": "Pengawas", "SEKR": "Sekretariat", "KEU": "Bendahara & Keuangan",
                 "USP": "Unit Simpan Pinjam", "USAHA": "Unit Usaha / Toko"}
ROMAWI = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


# ======================================================================
#  PASSWORD
# ======================================================================
def password_problem(pw):
    if not isinstance(pw, str) or len(pw) < 6:
        return "Password minimal 6 karakter."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"[0-9]", pw):
        return "Password harus kombinasi huruf dan angka."
    return None


def hash_pw(pw):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, PBKDF2_ITER)
    return f"pbkdf2_sha256${PBKDF2_ITER}${salt.hex()}${dk.hex()}"


def check_pw(pw, stored):
    try:
        _, it, salt, h = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(dk.hex(), h)
    except Exception:
        return False


# ======================================================================
#  DATABASE (SQLite, satu koneksi dijaga kunci)
# ======================================================================
class DB:
    TABLES = ["naskah", "masuk", "presets", "files", "users", "resetreq", "anggota"]

    def __init__(self, path):
        self.c = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.lock = threading.RLock()
        self.c.execute("PRAGMA journal_mode=WAL")
        for t in self.TABLES:
            self.c.execute(f"CREATE TABLE IF NOT EXISTS {t}(id TEXT PRIMARY KEY, doc TEXT NOT NULL)")
        self.c.execute("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)")
        self.c.execute("CREATE TABLE IF NOT EXISTS counters(k TEXT PRIMARY KEY, v INTEGER)")
        self.c.execute("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, username TEXT, exp REAL)")
        self.c.execute("CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, user TEXT, aksi TEXT, detail TEXT, ip TEXT)")

    def q(self, sql, args=()):
        with self.lock:
            return self.c.execute(sql, args).fetchall()

    def all(self, t):
        return [json.loads(r[0]) for r in self.q(f"SELECT doc FROM {t}")]

    def get(self, t, i):
        r = self.q(f"SELECT doc FROM {t} WHERE id=?", (i,))
        return json.loads(r[0][0]) if r else None

    def put(self, t, i, doc):
        self.q(f"INSERT OR REPLACE INTO {t}(id,doc) VALUES(?,?)", (i, json.dumps(doc, ensure_ascii=False)))

    def delete(self, t, i):
        self.q(f"DELETE FROM {t} WHERE id=?", (i,))

    def kv_get(self, k, default=None):
        r = self.q("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r[0][0]) if r else default

    def kv_set(self, k, v):
        self.q("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", (k, json.dumps(v, ensure_ascii=False)))

    def counters(self):
        return {k: v for k, v in self.q("SELECT k,v FROM counters")}

    def counter_set(self, k, v):
        self.q("INSERT OR REPLACE INTO counters(k,v) VALUES(?,?)", (k, v))

    def log(self, user, aksi, detail="", ip=""):
        self.q("INSERT INTO audit(ts,user,aksi,detail,ip) VALUES(?,?,?,?,?)", (time.time(), user, aksi, detail, ip))


db: DB = None  # diisi di main()


def daily_backup():
    BACKUP.mkdir(parents=True, exist_ok=True)
    target = BACKUP / f"kortipa-{date.today().isoformat()}.db"
    if DB_PATH.exists() and not target.exists():
        with db.lock:
            dst = sqlite3.connect(str(target))
            db.c.backup(dst)
            dst.close()
        for p in sorted(BACKUP.glob("kortipa-*.db"))[:-30]:
            p.unlink(missing_ok=True)


# ======================================================================
#  PEMBARUAN OTOMATIS KOP & IDENTITAS (Akta Perubahan AD No. 05/2026)
# ======================================================================
# Nilai resmi menurut Akta Pendirian No. 02/2011, SK Badan Hukum 37/BH/INDAGKOP/VII/2011,
# dan Akta Pernyataan Keputusan Rapat Perubahan AD No. 05 tanggal 19 Mei 2026 (harus sama dengan index.html).
AKTA_KOP = {
    "nama": "KOPERASI JASA KARYAWAN PERUMDA TIRTA PATRIOT",
    "sebutan": "KOPERASI JASA KARYAWAN PERUMDA TIRTA PATRIOT",
    "namaPendek": "Koperasi Jasa Karyawan Perumda Tirta Patriot",
    "badanHukum": "Badan Hukum No. 37/BH/INDAGKOP/VII/2011 · Perubahan AD No. 05 Tgl. 19 Mei 2026",
    "alamat": "Jl. Perjuangan No. 99, Kel. Marga Mulya, Kec. Bekasi Utara, Kota Bekasi, Jawa Barat",
    "kedudukan": "Jalan Perjuangan Nomor 99, Kelurahan Marga Mulya, Kecamatan Bekasi Utara, Kota Bekasi",
    "akta": "badan hukum koperasi primer yang didirikan berdasarkan Akta Pendirian Nomor 02 tanggal 7 Juli 2011 yang dibuat di hadapan Titik Krisna Murti Wikaningsih Hastuti, S.H., M.Kn., Notaris di Kota Bekasi, dan telah disahkan dengan Keputusan Menteri Negara Koperasi dan Usaha Kecil dan Menengah Republik Indonesia Nomor 37/BH/INDAGKOP/VII/2011 tanggal 20 Juli 2011, dengan perubahan Anggaran Dasar terakhir berdasarkan Akta Pernyataan Keputusan Rapat Perubahan Anggaran Dasar Nomor 05 tanggal 19 Mei 2026 yang dibuat di hadapan Shintawaty Meirindrasari, S.H., M.Kn., Notaris di Kota Bekasi, yang telah diterima dan dicatat dalam Sistem Administrasi Badan Hukum Nomor AHU-0002744.AH.01.39.TAHUN 2026 tanggal 19 Mei 2026"
}
MIGRASI_KOP = "kop-akta-05-2026"
OLD_ALAMAT = "Jalan Perjuangan Nomor 99, Kelurahan Marga Mulya, Kecamatan Bekasi Utara, Kota Bekasi, Jawa Barat"


def _kosong(v):
    v = str(v or "").strip()
    return not v or "\u2026" in v or "..." in v


def migrate_settings(force=False, by="sistem"):
    """Sekali jalan: ganti isian kop lama/titik-titik dengan data akta. Isian yang diubah pengguna setelahnya tidak disentuh."""
    done = db.kv_get("migrasi", {}) or {}
    st = db.kv_get("settings")
    if not st or (done.get(MIGRASI_KOP) and not force):
        return []
    ch = []
    nama_lama = re.compile(r"karyawan\s+(perumda|pdam|perusahaan)", re.I)
    for k in ("nama", "sebutan"):
        v = st.get(k, "")
        if _kosong(v) or (nama_lama.search(v) and not re.search(r"jasa", v, re.I)):
            st[k] = AKTA_KOP[k]
            ch.append(k)
    v = st.get("namaPendek", "")
    if _kosong(v) or (nama_lama.search(v) and v != AKTA_KOP["namaPendek"]):
        st["namaPendek"] = AKTA_KOP["namaPendek"]
        ch.append("namaPendek")
    if "37/BH/INDAGKOP" not in str(st.get("badanHukum", "")):
        st["badanHukum"] = AKTA_KOP["badanHukum"]
        ch.append("badanHukum")
    if _kosong(st.get("alamat")) or st.get("alamat") == OLD_ALAMAT:
        st["alamat"] = AKTA_KOP["alamat"]
        ch.append("alamat")
    if _kosong(st.get("kedudukan")):
        st["kedudukan"] = AKTA_KOP["kedudukan"]
        ch.append("kedudukan")
    a = str(st.get("akta", ""))
    if "37/BH/INDAGKOP" not in a or "Nomor 05 tanggal 19 Mei 2026" not in a:
        st["akta"] = AKTA_KOP["akta"]
        ch.append("akta")
    if ch:
        db.kv_set("settings", st)
        db.log(by, "Kop & identitas diperbarui sesuai Akta Perubahan AD No. 05/2026", ", ".join(ch))
    done[MIGRASI_KOP] = time.time()
    db.kv_set("migrasi", done)
    return ch


def seed_and_migrate():
    if not db.q("SELECT 1 FROM users LIMIT 1"):
        db.put("users", "superadmin", {
            "username": "superadmin", "nama": "Super Admin", "jabatan": "Pengelola Aplikasi", "unit": "", "nip": "",
            "role": "superadmin", "aktif": True, "pw": hash_pw("adminsuper1234"), "pw_default": True,
            "mustChange": False, "created": time.time(), "fails": 0, "lockUntil": 0,
        })
        print(" Akun awal dibuat -> superadmin / adminsuper1234 (segera ganti password!)")
    # Migrasi otomatis dari versi sebelumnya (data/state.json)
    old = DATA / "state.json"
    if old.exists() and not db.q("SELECT 1 FROM naskah LIMIT 1") and not db.q("SELECT 1 FROM masuk LIMIT 1"):
        try:
            import_state(json.loads(old.read_text("utf-8")), {p.stem: json.loads(p.read_text("utf-8")) for p in (DATA / "files").glob("*.json")})
            old.rename(old.with_suffix(".json.migrated"))
            print(" Data versi lama (state.json) berhasil dipindahkan ke database.")
        except Exception as e:
            print(" Gagal memindahkan data lama:", e)


def import_state(st, files):
    with db.lock:
        if st.get("settings"):
            db.kv_set("settings", st["settings"])
        for r in st.get("naskah", []):
            r.setdefault("createdBy", "superadmin")
            r.setdefault("riwayat", [])
            if r.get("jenis") not in JENIS:
                continue
            if r.get("status") not in ("Draf", "Diajukan", "Disetujui", "Final", "Terkirim", "Dibatalkan"):
                r["status"] = "Draf"
            db.put("naskah", r["id"], r)
        for m in st.get("masuk", []):
            m.setdefault("riwayat", [])
            db.put("masuk", m["id"], m)
        for p in st.get("presets", []):
            p.setdefault("createdBy", "superadmin")
            db.put("presets", p["id"], p)
        for k, v in (st.get("counters") or {}).items():
            db.counter_set(k, int(v))
        if st.get("anggota"):
            db.q("DELETE FROM anggota")
            for a in st["anggota"]:
                if a.get("id") and a.get("no"):
                    db.put("anggota", a["id"], a)
        for k, v in (files or {}).items():
            if ID_RE.match(k):
                db.put("files", k, v)


# ======================================================================
#  ATURAN AKSES
# ======================================================================
def can(u, p):
    return p in ROLES.get(u["role"], {}).get("perms", [])


def settings():
    return db.kv_get("settings", {}) or {}


def unit_name(code):
    for x in settings().get("unit") or []:
        if x.get("k") == code:
            return x.get("n")
    return DEFAULT_UNITS.get(code, code)


def nk_view(u, r):
    if can(u, "naskah.lihat_semua") or r.get("createdBy") == u["username"] or (can(u, "naskah.lihat_unit") and r.get("unit") == u["unit"]):
        return True
    # penanda tangan yang tercantum pada naskah final boleh melihat naskah itu (untuk menandatanganinya), tanpa hak mengubah
    return r.get("status") in ("Final", "Terkirim") and any(signer_match(u, sl) for sl in doc_slots(r).values())


def nk_edit(u, r):
    s = r.get("status")
    if s == "Dibatalkan" or r.get("ttdDigital"):     # naskah bertanda tangan elektronik dikunci
        return False
    if s != "Draf":
        return can(u, "naskah.nomor")
    return (can(u, "naskah.ubah_semua") or can(u, "naskah.nomor") or (can(u, "naskah.ubah_unit") and r.get("unit") == u["unit"])
            or (can(u, "naskah.buat") and r.get("createdBy") == u["username"]))


def nk_approve(u, r):
    return can(u, "naskah.setujui_semua") or (can(u, "naskah.setujui_unit") and r.get("unit") == u["unit"])


def nk_delete(u, r):
    if r.get("urut") or r.get("status") != "Draf":
        return can(u, "naskah.hapus")
    return nk_edit(u, r)


def unit_allowed(u, unit):
    return can(u, "naskah.ubah_semua") or can(u, "naskah.nomor") or unit == u["unit"]


def mk_view(u, m):
    if can(u, "masuk.lihat_semua"):
        return True
    if can(u, "masuk.lihat_dispo"):
        tj = m.get("tujuanDispo") or []
        return (u.get("jabatan") and u["jabatan"] in tj) or (u.get("unit") and unit_name(u["unit"]) in tj)
    return False


def public_user(u):
    out = {k: u.get(k) for k in ("username", "nama", "jabatan", "unit", "nip", "role", "aktif", "created", "lastLogin", "mustChange", "pw_default", "lockUntil")}
    out["adaTtd"] = bool(u.get("ttdImg"))
    return out


def build_nomor(rec):
    d = rec.get("data") or {}
    if d.get("nomorManual"):
        return str(d.get("nomor") or "").strip()
    st = settings()
    j = rec["jenis"]
    kode, fmt = JENIS[j]
    fmt = (st.get("fmt") or {}).get(j) or fmt
    kode = (st.get("kj") or {}).get(j) or kode
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", d.get("tanggal") or "")
    y, mo = (int(m.group(1)), int(m.group(2))) if m else (date.today().year, date.today().month)
    tok = {"kode": d.get("kode", ""), "urut": str(rec["urut"]).zfill(3), "unit": d.get("unit", ""),
           "instansi": st.get("singkatan") or "KORTIPA", "jenis": kode, "bulan": ROMAWI[mo - 1], "tahun": str(y)}
    return re.sub(r"\{(\w+)\}", lambda x: tok.get(x.group(1), x.group(0)), fmt)


def tahun_of(iso):
    m = re.match(r"^(\d{4})-", iso or "")
    return int(m.group(1)) if m else date.today().year


def hist(u, aksi, catatan=""):
    h = {"ts": time.time(), "user": u["username"], "nama": u.get("nama") or u["username"], "aksi": aksi}
    if catatan:
        h["catatan"] = catatan
    return h


# ======================================================================
#  ENDPOINT
# ======================================================================
def ep_ping(h, u, b):
    return {"ok": True, "app": "e-naskah", "auth": bool(h.current_user())}


def ep_login(h, u, b):
    name = str((b or {}).get("username", "")).strip().lower()
    pw = str((b or {}).get("password", ""))
    with db.lock:
        usr = db.get("users", name)
        if usr and usr.get("lockUntil", 0) > time.time():
            mins = int((usr["lockUntil"] - time.time()) // 60) + 1
            raise ApiError(429, f"Akun dikunci sementara karena terlalu banyak percobaan salah. Coba lagi dalam {mins} menit.")
        if not usr or not check_pw(pw, usr["pw"]):
            if usr:
                usr["fails"] = usr.get("fails", 0) + 1
                if usr["fails"] >= MAX_FAILS:
                    usr["lockUntil"], usr["fails"] = time.time() + LOCK_SECONDS, 0
                db.put("users", name, usr)
            db.log(name or "-", "Gagal masuk", "Nama pengguna atau password salah", h.client_address[0])
            raise ApiError(401, "Nama pengguna atau password salah.")
        if not usr.get("aktif", True):
            raise ApiError(403, "Akun Anda dinonaktifkan. Hubungi Super Admin.")
        usr["fails"], usr["lockUntil"], usr["lastLogin"] = 0, 0, time.time()
        db.put("users", name, usr)
        tok = secrets.token_urlsafe(32)
        db.q("DELETE FROM sessions WHERE exp<?", (time.time(),))
        db.q("INSERT INTO sessions(token,username,exp) VALUES(?,?,?)", (tok, name, time.time() + SESSION_TTL))
        db.log(name, "Masuk", "", h.client_address[0])
    h.set_cookie = f"{COOKIE}={tok}; HttpOnly; SameSite=Strict; Path=/"
    return {"ok": True}


def ep_logout(h, u, b):
    tok = h.session_token()
    if tok:
        db.q("DELETE FROM sessions WHERE token=?", (tok,))
    if u:
        db.log(u["username"], "Keluar")
    h.set_cookie = f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
    return {"ok": True}


def ep_lupa(h, u, b):
    name = str((b or {}).get("username", "")).strip().lower()[:32]
    note = str((b or {}).get("catatan", "")).strip()[:300]
    if not name:
        raise ApiError(400, "Isi nama pengguna Anda.")
    with db.lock:
        recent = [r for r in db.all("resetreq") if r["username"] == name and r["status"] == "Menunggu"]
        if db.get("users", name) and not recent and len(db.all("resetreq")) < 500:
            rid = secrets.token_hex(8)
            db.put("resetreq", rid, {"id": rid, "username": name, "catatan": note, "ts": time.time(), "status": "Menunggu", "ip": h.client_address[0]})
        db.log(name, "Permintaan reset password", note, h.client_address[0])
    # Jawaban selalu sama agar tidak membocorkan nama pengguna yang terdaftar
    return {"ok": True, "pesan": "Permintaan reset password telah dikirim ke Super Admin. Hubungi Super Admin untuk menerima password sementara."}


def ep_bootstrap(h, u, b):
    perms = ROLES[u["role"]]["perms"]
    out = {
        "me": public_user(u), "perms": perms,
        "roles": {"order": ROLE_ORDER, "roles": ROLES, "perms": PERMS},
        "settings": settings() or None,
        "naskah": [r for r in db.all("naskah") if nk_view(u, r)],
        "masuk": [m for m in db.all("masuk") if mk_view(u, m)],
        "presets": db.all("presets"),
        "counters": db.counters(),
        "anggota": sorted(db.all("anggota"), key=lambda x: x.get("nama", "").lower()),
    }
    if can(u, "pengguna.kelola"):
        out["resetPending"] = len([r for r in db.all("resetreq") if r["status"] == "Menunggu"])
    return out


def ep_password(h, u, b):
    lama, baru = str(b.get("lama", "")), str(b.get("baru", ""))
    if not check_pw(lama, u["pw"]):
        raise ApiError(400, "Password lama salah.")
    p = password_problem(baru)
    if p:
        raise ApiError(400, p)
    if lama == baru:
        raise ApiError(400, "Password baru harus berbeda dari password lama.")
    with db.lock:
        u = db.get("users", u["username"])
        u["pw"], u["mustChange"], u["pw_default"] = hash_pw(baru), False, False
        db.put("users", u["username"], u)
        db.q("DELETE FROM sessions WHERE username=? AND token<>?", (u["username"], h.session_token()))
        db.log(u["username"], "Ganti password")
    return {"ok": True}


_SETTINGS_LOGGED = {}


def ep_settings(h, u, b):
    if not can(u, "pengaturan.kelola"):
        raise ApiError(403, "Anda tidak berhak mengubah pengaturan.")
    if not isinstance(b, dict):
        raise ApiError(400, "Data pengaturan tidak valid.")
    if len(str(b.get("logo", ""))) > 3_000_000:
        raise ApiError(413, "Logo terlalu besar.")
    db.kv_set("settings", b)
    # Pengaturan tersimpan otomatis saat mengetik; catat di log paling sering 1x per 10 menit per pengguna
    if time.time() - _SETTINGS_LOGGED.get(u["username"], 0) > 600:
        _SETTINGS_LOGGED[u["username"]] = time.time()
        db.log(u["username"], "Ubah pengaturan")
    return {"ok": True}


# ---------- Naskah ----------
def _naskah_fields(rec, b):
    d = b.get("data")
    if not isinstance(d, dict):
        raise ApiError(400, "Isi naskah tidak valid.")
    rec["data"] = d
    rec["tanggal"] = str(d.get("tanggal") or "")
    rec["tahun"] = tahun_of(rec["tanggal"])
    rec["unit"] = str(d.get("unit") or "")
    rec["kode"] = str(d.get("kode") or "")
    rec["hal"] = str(b.get("hal") or "")[:500]
    rec["tujuan"] = str(b.get("tujuan") or "")[:500]


def _check_manual(rec):
    no = build_nomor(rec)
    if not no:
        raise ApiError(400, "Nomor manual masih kosong.")
    for o in db.all("naskah"):
        if o["id"] != rec["id"] and o.get("nomor") == no and o.get("status") != "Dibatalkan":
            raise ApiError(409, f"Nomor {no} sudah dipakai naskah lain ({o.get('hal')}).")
    return no


def ep_naskah_create(h, u, b):
    if not can(u, "naskah.buat"):
        raise ApiError(403, "Anda tidak berhak membuat naskah.")
    j = b.get("jenis")
    if j not in JENIS:
        raise ApiError(400, "Jenis naskah tidak dikenal.")
    rec = {"id": secrets.token_hex(8), "jenis": j, "urut": None, "status": "Draf", "nomor": "(belum bernomor)",
           "createdBy": u["username"], "createdByNama": u.get("nama"), "created": time.time() * 1000}
    _naskah_fields(rec, b)
    if not unit_allowed(u, rec["unit"]):
        raise ApiError(403, f"Anda hanya dapat membuat naskah untuk unit {u['unit'] or '-'}.")
    rec["updated"] = time.time() * 1000
    rec["riwayat"] = [hist(u, "Konsep dibuat")]
    db.put("naskah", rec["id"], rec)
    db.log(u["username"], "Buat naskah", f"{j}: {rec['hal']}")
    return rec


def ep_naskah_update(h, u, b, nid):
    with db.lock:
        rec = db.get("naskah", nid)
        if not rec or not nk_view(u, rec):
            raise ApiError(404, "Naskah tidak ditemukan.")
        if rec.get("ttdDigital"):
            raise ApiError(403, "Naskah sudah ditandatangani secara elektronik sehingga isinya dikunci. Batalkan tanda tangan terlebih dahulu untuk mengoreksi.")
        if not nk_edit(u, rec):
            raise ApiError(403, "Naskah ini tidak dapat Anda ubah pada status " + rec["status"] + ".")
        _naskah_fields(rec, b)
        if not unit_allowed(u, rec["unit"]):
            raise ApiError(403, f"Anda hanya dapat memakai unit {u['unit'] or '-'}.")
        if rec["status"] in ("Final", "Terkirim"):
            rec["nomor"] = _check_manual(rec) if rec["data"].get("nomorManual") else build_nomor(rec) if rec.get("urut") else rec["nomor"]
            rec["riwayat"].append(hist(u, "Koreksi naskah bernomor"))
        rec["updated"] = time.time() * 1000
        db.put("naskah", nid, rec)
    db.log(u["username"], "Ubah naskah", f"{rec['nomor']} {rec['hal']}")
    return rec


AKSI_LABEL = {"ajukan": "Diajukan untuk diperiksa", "setujui": "Disetujui / diparaf", "kembalikan": "Dikembalikan untuk diperbaiki",
              "final": "Difinalkan & diberi nomor", "kirim": "Ditandai terkirim", "batal": "Dibatalkan"}


def ep_naskah_aksi(h, u, b, nid):
    aksi, cat = b.get("aksi"), str(b.get("catatan") or "")[:1000]
    with db.lock:
        rec = db.get("naskah", nid)
        if not rec or not nk_view(u, rec):
            raise ApiError(404, "Naskah tidak ditemukan.")
        s = rec["status"]
        deny = ApiError(403, f"Aksi tidak diizinkan untuk peran Anda atau status naskah ({s}).")
        if aksi == "ajukan":
            if s != "Draf" or not nk_edit(u, rec):
                raise deny
            rec["status"] = "Diajukan"
        elif aksi == "setujui":
            if s != "Diajukan" or not nk_approve(u, rec):
                raise deny
            rec["status"] = "Disetujui"
        elif aksi == "kembalikan":
            if s not in ("Diajukan", "Disetujui") or not (nk_approve(u, rec) or can(u, "naskah.nomor")):
                raise deny
            rec["status"] = "Draf"
        elif aksi == "final":
            if s not in ("Draf", "Diajukan", "Disetujui") or not can(u, "naskah.nomor"):
                raise deny
            if rec["data"].get("nomorManual"):
                rec["nomor"] = _check_manual(rec)
            else:
                if not rec.get("urut"):
                    key = f"{rec['jenis']}|{rec['tahun']}"
                    used = [o.get("urut") or 0 for o in db.all("naskah") if o["jenis"] == rec["jenis"] and o.get("tahun") == rec["tahun"]]
                    rec["urut"] = max([db.counters().get(key, 0)] + used) + 1
                    db.counter_set(key, rec["urut"])
                rec["nomor"] = build_nomor(rec)
            rec["status"] = "Final"
        elif aksi == "kirim":
            if s != "Final" or not can(u, "naskah.status"):
                raise deny
            rec["status"] = "Terkirim"
        elif aksi == "batal":
            if s == "Dibatalkan" or not can(u, "naskah.status"):
                raise deny
            rec["status"] = "Dibatalkan"
        else:
            raise ApiError(400, "Aksi tidak dikenal.")
        rec["riwayat"].append(hist(u, AKSI_LABEL[aksi], cat))
        rec["updated"] = time.time() * 1000
        db.put("naskah", nid, rec)
    db.log(u["username"], "Naskah: " + AKSI_LABEL[aksi], f"{rec['nomor']} {rec['hal']}")
    return {"rec": rec, "counters": db.counters()}


def ep_naskah_delete(h, u, b, nid):
    rec = db.get("naskah", nid)
    if not rec or not nk_view(u, rec):
        raise ApiError(404, "Naskah tidak ditemukan.")
    if not nk_delete(u, rec):
        raise ApiError(403, "Anda tidak berhak menghapus naskah ini.")
    db.delete("naskah", nid)
    db.log(u["username"], "Hapus naskah", f"{rec['nomor']} {rec['hal']}")
    return {"ok": True}


# ---------- Template tersimpan ----------
def ep_preset_create(h, u, b):
    if not can(u, "naskah.buat"):
        raise ApiError(403, "Anda tidak berhak menyimpan template.")
    if b.get("jenis") not in JENIS or not isinstance(b.get("data"), dict):
        raise ApiError(400, "Template tidak valid.")
    p = {"id": secrets.token_hex(8), "jenis": b["jenis"], "nama": str(b.get("nama") or "Template")[:120], "data": b["data"],
         "createdBy": u["username"], "createdByNama": u.get("nama")}
    db.put("presets", p["id"], p)
    db.log(u["username"], "Simpan template", p["nama"])
    return p


def ep_preset_delete(h, u, b, pid):
    p = db.get("presets", pid)
    if not p:
        raise ApiError(404, "Template tidak ditemukan.")
    if p.get("createdBy") != u["username"] and not can(u, "template.kelola"):
        raise ApiError(403, "Hanya pembuat template atau Sekretaris yang dapat menghapusnya.")
    db.delete("presets", pid)
    db.log(u["username"], "Hapus template", p["nama"])
    return {"ok": True}


# ---------- Surat masuk ----------
MK_META = ["tglTerima", "tglSurat", "asal", "nomor", "sifat", "hal", "ringkasan"]
MK_DISPO = ["tujuanDispo", "instruksi", "catatan", "batas"]
MK_TINDAK = ["status", "tindakLanjut"]


def _mk_apply(u, m, b, new=False):
    changed = []
    groups = [(MK_META, can(u, "masuk.catat"), "Data agenda diubah"),
              (MK_DISPO, can(u, "masuk.disposisi"), "Disposisi diperbarui"),
              (MK_TINDAK, can(u, "masuk.tindak") or can(u, "masuk.disposisi") or can(u, "masuk.catat"), None)]
    for keys, ok, label in groups:
        if not ok:
            continue
        diff = False
        for k in keys:
            if k in b and b[k] != m.get(k):
                if k in ("tujuanDispo", "instruksi"):
                    if not isinstance(b[k], list):
                        continue
                    m[k] = [str(x)[:200] for x in b[k]][:50]
                else:
                    m[k] = str(b[k])[:5000]
                diff = True
                if k == "status":
                    changed.append("Status → " + m[k])
        if diff and label and not new:
            changed.append(label)
    if m.get("status") not in ("Baru", "Didisposisi", "Selesai"):
        m["status"] = "Baru"
    if m["status"] == "Baru" and m.get("tujuanDispo"):
        m["status"] = "Didisposisi"
    return changed


def ep_masuk_create(h, u, b):
    if not can(u, "masuk.catat"):
        raise ApiError(403, "Anda tidak berhak mencatat surat masuk.")
    if not str(b.get("asal", "")).strip() or not str(b.get("hal", "")).strip():
        raise ApiError(400, "Asal surat dan hal wajib diisi.")
    with db.lock:
        m = {"id": secrets.token_hex(8), "created": time.time() * 1000, "file": None, "tujuanDispo": [], "instruksi": [], "status": "Baru",
             "createdBy": u["username"]}
        _mk_apply(u, m, b, new=True)
        y = tahun_of(m.get("tglTerima"))
        key = f"masuk|{y}"
        used = [x.get("urut") or 0 for x in db.all("masuk") if tahun_of(x.get("tglTerima")) == y]
        m["urut"] = max([db.counters().get(key, 0)] + used) + 1
        db.counter_set(key, m["urut"])
        m["agenda"] = f"{str(m['urut']).zfill(4)}/SM/{y}"
        m["riwayat"] = [hist(u, "Diagendakan")]
        if m.get("tujuanDispo"):
            m["riwayat"].append(hist(u, "Disposisi diberikan"))
        db.put("masuk", m["id"], m)
    db.log(u["username"], "Catat surat masuk", f"{m['agenda']} {m.get('asal')}")
    return m


def ep_masuk_update(h, u, b, mid):
    with db.lock:
        m = db.get("masuk", mid)
        if not m or not mk_view(u, m):
            raise ApiError(404, "Surat masuk tidak ditemukan.")
        ch = _mk_apply(u, m, b)
        for c in ch:
            m.setdefault("riwayat", []).append(hist(u, c, b.get("tindakLanjut", "") if c.startswith("Status") else ""))
        db.put("masuk", mid, m)
    if ch:
        db.log(u["username"], "Ubah surat masuk", f"{m['agenda']}: {', '.join(ch)}")
    return m


def ep_masuk_delete(h, u, b, mid):
    if not can(u, "masuk.hapus"):
        raise ApiError(403, "Anda tidak berhak menghapus surat masuk.")
    m = db.get("masuk", mid)
    if not m:
        raise ApiError(404, "Surat masuk tidak ditemukan.")
    db.delete("masuk", mid)
    db.delete("files", mid)
    db.log(u["username"], "Hapus surat masuk", f"{m['agenda']} {m.get('asal')}")
    return {"ok": True}


def ep_file_get(h, u, b, fid):
    m = db.get("masuk", fid)
    if not m or not mk_view(u, m):
        raise ApiError(404, "Lampiran tidak ditemukan.")
    f = db.get("files", fid)
    if not f:
        raise ApiError(404, "Lampiran tidak ditemukan.")
    return f


def ep_file_put(h, u, b, fid):
    if not can(u, "masuk.catat"):
        raise ApiError(403, "Anda tidak berhak mengunggah lampiran.")
    with db.lock:
        m = db.get("masuk", fid)
        if not m:
            raise ApiError(404, "Surat masuk tidak ditemukan.")
        if not str(b.get("data", "")).startswith("data:"):
            raise ApiError(400, "Berkas tidak valid.")
        db.put("files", fid, {"name": str(b.get("name"))[:200], "type": str(b.get("type"))[:100], "data": b["data"]})
        m["file"] = {"name": str(b.get("name"))[:200], "size": int(b.get("size") or 0)}
        m.setdefault("riwayat", []).append(hist(u, "Lampiran diunggah", m["file"]["name"]))
        db.put("masuk", fid, m)
    db.log(u["username"], "Unggah lampiran", m["agenda"])
    return m


# ---------- Pengguna ----------
def _need(u, p):
    if not can(u, p):
        raise ApiError(403, "Anda tidak memiliki hak akses untuk fitur ini.")


def _active_admins(exclude=None):
    return [x for x in db.all("users") if x["role"] == "superadmin" and x.get("aktif", True) and x["username"] != exclude]


def ep_users(h, u, b):
    _need(u, "pengguna.kelola")
    return {"users": [public_user(x) for x in sorted(db.all("users"), key=lambda x: x["username"])],
            "reset": sorted(db.all("resetreq"), key=lambda r: -r["ts"])[:100]}


def _user_fields(x, b):
    for k in ("nama", "jabatan", "unit", "nip"):
        if k in b:
            x[k] = str(b[k] or "").strip()[:150]
    if "role" in b:
        if b["role"] not in ROLES:
            raise ApiError(400, "Peran tidak dikenal.")
        x["role"] = b["role"]
    if "aktif" in b:
        x["aktif"] = bool(b["aktif"])
    if not x.get("nama"):
        raise ApiError(400, "Nama lengkap wajib diisi.")
    if x["role"] in ("pengurus", "staf") and not x.get("unit"):
        raise ApiError(400, "Peran ini wajib memiliki unit kerja.")


def ep_user_create(h, u, b):
    _need(u, "pengguna.kelola")
    name = str(b.get("username", "")).strip().lower()
    if not USERNAME_RE.match(name):
        raise ApiError(400, "Nama pengguna 3–32 karakter: huruf kecil, angka, titik, minus, atau garis bawah.")
    with db.lock:
        if db.get("users", name):
            raise ApiError(409, "Nama pengguna sudah dipakai.")
        p = password_problem(b.get("password"))
        if p:
            raise ApiError(400, p)
        x = {"username": name, "role": "staf", "aktif": True, "created": time.time(), "fails": 0, "lockUntil": 0,
             "mustChange": bool(b.get("mustChange", True))}
        _user_fields(x, b)
        x["pw"] = hash_pw(b["password"])
        db.put("users", name, x)
    db.log(u["username"], "Tambah pengguna", f"{name} ({ROLES[x['role']]['nama']})")
    return public_user(x)


def ep_user_update(h, u, b, name):
    _need(u, "pengguna.kelola")
    with db.lock:
        x = db.get("users", name)
        if not x:
            raise ApiError(404, "Pengguna tidak ditemukan.")
        before = (x["role"], x.get("aktif", True))
        _user_fields(x, b)
        if before[0] == "superadmin" and (x["role"] != "superadmin" or not x.get("aktif", True)) and not _active_admins(exclude=name):
            raise ApiError(400, "Harus ada minimal satu Super Admin aktif.")
        note = []
        if b.get("password"):
            p = password_problem(b["password"])
            if p:
                raise ApiError(400, p)
            x["pw"], x["mustChange"], x["pw_default"], x["fails"], x["lockUntil"] = hash_pw(b["password"]), name != u["username"], False, 0, 0
            note.append("reset password")
            for r in db.all("resetreq"):
                if r["username"] == name and r["status"] == "Menunggu":
                    r["status"], r["oleh"], r["selesai"] = "Selesai", u["username"], time.time()
                    db.put("resetreq", r["id"], r)
        if b.get("buka_kunci"):
            x["fails"], x["lockUntil"] = 0, 0
            note.append("buka kunci")
        db.put("users", name, x)
        if b.get("password") or not x.get("aktif", True) or before[0] != x["role"]:
            db.q("DELETE FROM sessions WHERE username=? AND token<>?", (name, h.session_token()))
    db.log(u["username"], "Ubah pengguna", f"{name} ({ROLES[x['role']]['nama']}{', ' + ', '.join(note) if note else ''})")
    return public_user(x)


def ep_user_delete(h, u, b, name):
    _need(u, "pengguna.kelola")
    if name == u["username"]:
        raise ApiError(400, "Anda tidak dapat menghapus akun sendiri.")
    x = db.get("users", name)
    if not x:
        raise ApiError(404, "Pengguna tidak ditemukan.")
    if x["role"] == "superadmin" and not _active_admins(exclude=name):
        raise ApiError(400, "Harus ada minimal satu Super Admin aktif.")
    db.delete("users", name)
    db.q("DELETE FROM sessions WHERE username=?", (name,))
    db.log(u["username"], "Hapus pengguna", name)
    return {"ok": True}


def ep_reset_tolak(h, u, b, rid):
    _need(u, "pengguna.kelola")
    r = db.get("resetreq", rid)
    if not r:
        raise ApiError(404, "Permintaan tidak ditemukan.")
    r["status"], r["oleh"], r["selesai"] = "Ditolak", u["username"], time.time()
    db.put("resetreq", rid, r)
    db.log(u["username"], "Tolak permintaan reset", r["username"])
    return {"ok": True}


# ---------- Audit & data ----------
def ep_audit(h, u, b):
    _need(u, "log.lihat")
    rows = db.q("SELECT ts,user,aksi,detail,ip FROM audit ORDER BY id DESC LIMIT 2000")
    return [{"ts": r[0], "user": r[1], "aksi": r[2], "detail": r[3], "ip": r[4]} for r in rows]


def ep_backup(h, u, b):
    _need(u, "data.cadangan")
    db.log(u["username"], "Unduh cadangan")
    return {"app": "e-naskah-kortipa", "versi": 2, "dibuat": datetime.now().isoformat(timespec="seconds"),
            "settings": settings(), "naskah": db.all("naskah"), "masuk": db.all("masuk"), "presets": db.all("presets"),
            "counters": db.counters(), "users": db.all("users"), "anggota": db.all("anggota"), "files": {r[0]: json.loads(r[1]) for r in db.q("SELECT id,doc FROM files")}}


def ep_restore(h, u, b):
    _need(u, "data.cadangan")
    st = b.get("state") if b.get("versi", 1) == 1 else b
    if not isinstance(st, dict) or "naskah" not in st:
        raise ApiError(400, "Berkas bukan cadangan e-Naskah.")
    daily_backup()
    with db.lock:
        for t in ("naskah", "masuk", "presets", "files", "counters"):
            db.q(f"DELETE FROM {t}")
        import_state(st, b.get("files") or {})
        users = st.get("users") if b.get("versi") == 2 else None
        if users and any(x.get("role") == "superadmin" for x in users):
            db.q("DELETE FROM users")
            for x in users:
                db.put("users", x["username"], x)
    db.log(u["username"], "Pulihkan cadangan", f"{len(st.get('naskah', []))} naskah, {len(st.get('masuk', []))} surat masuk")
    migrate_settings(force=True, by=u["username"])
    return {"ok": True}


def ep_reset(h, u, b):
    _need(u, "data.cadangan")
    if b.get("konfirmasi") != "HAPUS":
        raise ApiError(400, "Konfirmasi tidak sesuai.")
    daily_backup()
    with db.lock:
        for t in ("naskah", "masuk", "presets", "files", "counters"):
            db.q(f"DELETE FROM {t}")
    db.log(u["username"], "Hapus semua data arsip")
    return {"ok": True}


# ---------- Data anggota (master) ----------
ANG_FIELDS = ("no", "nama", "npp", "unit", "jabatan", "status")


def _ang_clean(r):
    x = {k: str((r or {}).get(k) or "").strip()[:200] for k in ANG_FIELDS}
    if re.fullmatch(r"\d+\.0", x["no"]):          # angka dari Excel, mis. 12.0
        x["no"] = x["no"][:-2]
    s = x["status"].lower()
    if re.search(r"keluar|non|berhenti|tidak|pasif|mundur", s):
        x["status"] = "Nonaktif"
    elif "verif" in s:
        x["status"] = "Perlu verifikasi"
    else:
        x["status"] = "Aktif"
    return x


def _cell_str(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return str(v).strip()


def _parse_csv(raw):
    import csv, io
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:5000]
    delim = max([",", ";", "\t", "|"], key=lambda c: sample.count(c))
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    return [{"name": "CSV", "rows": rows}]


def _parse_xlsx(raw):
    import io, zipfile
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
    z = zipfile.ZipFile(io.BytesIO(raw))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).findall("pr:Relationship", ns)}
    out = []
    for sh in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", ns):
        target = rels.get(sh.get("{%s}id" % ns["r"]), "")
        path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        if path not in z.namelist():
            continue
        rows = []
        for row in ET.fromstring(z.read(path)).iter("{%s}row" % ns["m"]):
            cells = {}
            for c in row.findall("m:c", ns):
                ref = re.match(r"([A-Z]+)", c.get("r") or "A")
                col = 0
                for ch in ref.group(1):
                    col = col * 26 + ord(ch) - 64
                t, v = c.get("t"), c.find("m:v", ns)
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
                else:
                    val = v.text if v is not None else ""
                    if t not in ("str", "b") and val and re.fullmatch(r"-?\d+(\.\d+)?(E-?\d+)?", val):
                        val = _cell_str(float(val))
                cells[col - 1] = (val or "").strip()
            if cells and any(cells.values()):
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        out.append({"name": sh.get("name"), "rows": rows})
    return out


def _parse_sqlite(raw):
    tmp = DATA / f"impor-{secrets.token_hex(6)}.db"
    tmp.write_bytes(raw)
    out = []
    try:
        c = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'"):
            try:
                cur = c.execute(f'SELECT * FROM "{t}" LIMIT 20000')
            except sqlite3.Error:
                continue
            cols = [d[0] for d in cur.description]
            rows = [[_cell_str(v) for v in r] for r in cur.fetchall()]
            # tabel dokumen JSON (seperti database aplikasi ini): buka isi kolom doc
            if cols == ["id", "doc"] and rows:
                try:
                    docs = [json.loads(r[1]) for r in rows]
                    keys = list(dict.fromkeys(k for d in docs for k in d if not isinstance(d[k], (dict, list))))
                    out.append({"name": t, "rows": [keys] + [[_cell_str(d.get(k)) for k in keys] for d in docs]})
                    continue
                except Exception:
                    pass
            out.append({"name": t, "rows": [cols] + rows})
        c.close()
    finally:
        tmp.unlink(missing_ok=True)
    return out


def _parse_json(raw):
    obj = json.loads(raw.decode("utf-8-sig"))
    found = []

    def walk(o, name):
        if isinstance(o, list) and o and all(isinstance(x, dict) for x in o[:20]):
            keys = list(dict.fromkeys(k for d in o for k in d if not isinstance(d.get(k), (dict, list))))
            found.append({"name": name or "data", "rows": [keys] + [[_cell_str(d.get(k)) for k in keys] for d in o]})
        elif isinstance(o, dict):
            for k, v in o.items():
                walk(v, k)
    walk(obj, "")
    return found


def ep_anggota_parse(h, u, b):
    _need(u, "anggota.kelola")
    import base64
    name = str(b.get("name") or "").lower()
    data = str(b.get("data") or "")
    raw = base64.b64decode(data.split(",", 1)[1] if data.startswith("data:") else data)
    try:
        if name.endswith(".xlsx") or name.endswith(".xlsm") or raw[:2] == b"PK":
            sheets = _parse_xlsx(raw)
        elif raw[:16] == b"SQLite format 3\x00":
            sheets = _parse_sqlite(raw)
        elif name.endswith(".json"):
            sheets = _parse_json(raw)
        elif name.endswith(".xls"):
            raise ApiError(400, "Format .xls lama belum didukung. Buka di Excel lalu simpan sebagai .xlsx atau .csv.")
        else:
            sheets = _parse_csv(raw)
    except ApiError:
        raise
    except Exception as e:
        raise ApiError(400, f"Berkas tidak dapat dibaca ({e}). Gunakan .xlsx, .csv, .db, atau .json.")
    sheets = [s for s in sheets if len(s["rows"]) >= 2]
    if not sheets:
        raise ApiError(400, "Tidak ditemukan tabel berisi data di berkas ini.")
    for s in sheets:
        s["rows"] = s["rows"][:20001]
    return {"sheets": sheets}


def ep_anggota_impor(h, u, b):
    _need(u, "anggota.kelola")
    rows = [_ang_clean(r) for r in (b.get("rows") or [])]
    rows = [r for r in rows if r["no"] and r["nama"]]
    if not rows:
        raise ApiError(400, "Tidak ada baris dengan No. Anggota dan Nama yang terisi.")
    mode = b.get("mode")
    with db.lock:
        if mode == "ganti":
            db.q("DELETE FROM anggota")
        exist = {x["no"]: x for x in db.all("anggota")}
        baru = ubah = 0
        for r in rows:
            if r["no"] in exist:
                o = exist[r["no"]]
                r["id"], r["riwayat"], r["sumber"] = o["id"], o.get("riwayat", []), o.get("sumber")
                for f in ("nama", "status"):
                    if (o.get(f) or "") != r[f]:
                        r["riwayat"].append({"ts": time.time(), "aksi": f"{f}: {o.get(f) or '-'} → {r[f]} (impor berkas)", "oleh": u["username"]})
                for f in ("npp", "unit", "jabatan"):          # jangan hapus isian lokal bila berkas tidak memuatnya
                    if not r[f] and o.get(f):
                        r[f] = o[f]
                ubah += 1
            else:
                r["id"] = secrets.token_hex(6)
                exist[r["no"]] = r
                baru += 1
            db.put("anggota", r["id"], r)
    db.log(u["username"], "Impor data anggota", f"{baru} baru, {ubah} diperbarui (mode {mode or 'gabung'})")
    return {"baru": baru, "ubah": ubah, "anggota": db.all("anggota")}


def ep_anggota_save(h, u, b, aid=None):
    _need(u, "anggota.kelola")
    r = _ang_clean(b)
    if not r["no"] or not r["nama"]:
        raise ApiError(400, "No. Anggota dan Nama wajib diisi.")
    with db.lock:
        for x in db.all("anggota"):
            if x["no"] == r["no"] and x["id"] != aid:
                raise ApiError(409, f"No. Anggota {r['no']} sudah dipakai oleh {x['nama']}.")
        old = db.get("anggota", aid) if aid else None
        if aid and not old:
            raise ApiError(404, "Anggota tidak ditemukan.")
        r["riwayat"] = (old or {}).get("riwayat", [])
        if old:
            r["sumber"] = old.get("sumber")
            for f in ("no", "nama", "status", "unit", "jabatan", "npp"):
                if (old.get(f) or "") != r[f]:
                    r["riwayat"].append({"ts": time.time(), "aksi": f"{f}: {old.get(f) or '-'} → {r[f] or '-'}", "oleh": u["username"]})
        else:
            r["riwayat"].append({"ts": time.time(), "aksi": "Ditambahkan manual", "oleh": u["username"]})
        r["id"] = aid or secrets.token_hex(6)
        db.put("anggota", r["id"], r)
    db.log(u["username"], "Ubah data anggota" if aid else "Tambah anggota", f"{r['no']} {r['nama']}")
    return r


def ep_anggota_create(h, u, b):
    return ep_anggota_save(h, u, b)


def ep_anggota_update(h, u, b, aid):
    return ep_anggota_save(h, u, b, aid)


def ep_anggota_delete(h, u, b, aid):
    _need(u, "anggota.kelola")
    x = db.get("anggota", aid)
    if not x:
        raise ApiError(404, "Anggota tidak ditemukan.")
    db.delete("anggota", aid)
    db.log(u["username"], "Hapus anggota", f"{x['no']} {x['nama']}")
    return {"ok": True}


# ======================================================================
#  SINKRONISASI DENGAN APLIKASI KORTIPA (membaca folder data/ — hanya baca)
# ======================================================================
SYNC_DEFAULT = {"aktif": False, "folder": "", "interval": 5, "buatKonsep": True}
SYNC_LOCK = threading.Lock()
SYS_USER = {"username": "sinkron", "nama": "Sinkron aplikasi KORTIPA"}
_KEYS = {
    "id": ["id", "application_id", "applicationId", "kode", "code", "no_pengajuan", "nomor"],
    "member": ["member_id", "memberId", "anggota_id", "no_anggota", "member", "anggota"],
    "amount": ["amount", "principal", "jumlah", "nominal", "loan_amount", "loanAmount", "plafon", "pokok", "total"],
    "tenor": ["tenor", "term", "months", "jangka_waktu", "duration", "installments", "lama", "period"],
    "rate": ["interest", "interest_rate", "interestRate", "rate", "jasa", "bunga", "margin"],
    "status": ["status", "state"],
    "purpose": ["purpose", "tujuan", "keperluan", "note", "notes", "keterangan", "description"],
}


def _pick(d, kind):
    low = {str(k).lower(): k for k in d}
    for k in _KEYS[kind]:
        if k.lower() in low and d[low[k.lower()]] not in (None, ""):
            return d[low[k.lower()]]
    return None


def _num(v):
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.\-]", "", str(v or ""))
    if s.count(".") > 1 or (s.count(".") == 1 and len(s.split(".")[1]) == 3 and "," not in s):
        s = s.replace(".", "")
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _read_json(folder, name):
    p = Path(folder) / name
    if not p.exists():
        return None
    return json.loads(p.read_text("utf-8-sig"))


def loan_approved(status):
    """Hanya pengajuan yang sudah disetujui/dicairkan. 'Menunggu persetujuan', ditolak, batal, dan lunas tidak dibuatkan konsep baru."""
    s = str(status or "").lower()
    if re.search(r"belum|tidak|menunggu|pending|diajukan|proses|review|tolak|reject|batal|cancel|draf|draft|lunas|selesai", s):
        return False
    return bool(re.search(r"disetujui|setuju|approv|cair|aktif|berjalan|disburs|terverifikasi", s))


def sync_cfg():
    c = dict(SYNC_DEFAULT)
    c.update(db.kv_get("sync", {}) or {})
    return c


def _sync_log(entry):
    log = db.kv_get("sync_log", []) or []
    log.insert(0, entry)
    db.kv_set("sync_log", log[:100])


def run_sync(by="otomatis"):
    """Baca members.json & applications.json dari folder aplikasi KORTIPA, lalu perbarui e-Naskah."""
    if not SYNC_LOCK.acquire(blocking=False):
        return {"ok": False, "ringkas": "Sinkronisasi lain sedang berjalan."}
    t0, det = time.time(), []
    try:
        cfg = sync_cfg()
        folder = (cfg.get("folder") or "").strip()
        if not folder or not Path(folder).is_dir():
            raise ApiError(400, f"Folder data aplikasi KORTIPA tidak ditemukan: {folder or '(belum diisi)'}")
        members = _read_json(folder, "members.json")
        if not isinstance(members, list):
            raise ApiError(400, "members.json tidak ditemukan di folder tersebut. Pastikan yang dipilih adalah folder 'data' aplikasi KORTIPA.")
        # ---- 1. Anggota: tambah baru & catat perubahan nama/status ----
        baru = ubah = 0
        with db.lock:
            exist = {x["no"]: x for x in db.all("anggota")}
            for m in members:
                if not isinstance(m, dict) or not m.get("id") or not m.get("name"):
                    continue
                src = _ang_clean({"no": m.get("id"), "nama": m.get("name"), "status": m.get("status") or "Aktif"})
                cur = exist.get(src["no"])
                if not cur:
                    src.update(id=secrets.token_hex(6), sumber="aplikasi KORTIPA",
                               riwayat=[{"ts": time.time(), "aksi": "Ditambahkan dari aplikasi KORTIPA", "oleh": by}])
                    db.put("anggota", src["id"], src)
                    exist[src["no"]] = src
                    baru += 1
                    continue
                perubahan = [(f, cur.get(f), src[f]) for f in ("nama", "status") if (cur.get(f) or "") != src[f]]
                if perubahan:
                    for f, a, b in perubahan:
                        cur.setdefault("riwayat", []).append({"ts": time.time(), "aksi": f"{'Status' if f == 'status' else 'Nama'}: {a or '-'} → {b}", "oleh": by})
                        cur[f] = b
                        det.append(f"{cur['no']} {cur['nama']}: {f} {a or '-'} → {b}")
                    cur["sumber"] = "aplikasi KORTIPA"
                    db.put("anggota", cur["id"], cur)
                    ubah += 1
        # ---- 2. Pinjaman disetujui → konsep Perjanjian Pinjaman Anggota ----
        apps = _read_json(folder, "applications.json")
        konsep = dilewati = 0
        if isinstance(apps, list) and cfg.get("buatKonsep"):
            tpl = db.kv_get("tpl_ppa")
            links = db.kv_get("sync_loans", {}) or {}
            for a in apps:
                if not isinstance(a, dict):
                    continue
                aid = str(_pick(a, "id") or "").strip()
                status = str(_pick(a, "status") or "")
                if not aid:
                    continue
                if aid in links:                       # sudah dibuat: catat perubahan status pengajuan
                    rec = db.get("naskah", links[aid]["naskah"])
                    if rec and links[aid].get("status") != status:
                        lunas = bool(re.search(r"lunas", status, re.I))
                        rec["riwayat"].append(hist(SYS_USER, f"Status pengajuan {aid} di aplikasi KORTIPA: {links[aid].get('status') or '-'} → {status}",
                                                   "Pinjaman telah lunas — Surat Keterangan Lunas dapat dibuat." if lunas else ""))
                        db.put("naskah", rec["id"], rec)
                        det.append(f"{aid}: status {links[aid].get('status') or '-'} → {status}")
                        links[aid]["status"] = status
                    continue
                if not loan_approved(status):
                    continue
                if not tpl:
                    det.append(f"{aid}: belum ada template — buka Pengaturan → Sambungan lalu klik Simpan sekali.")
                    dilewati += 1
                    continue
                mid = str(_pick(a, "member") or "").strip()
                amount, tenor, rate = _num(_pick(a, "amount")), _num(_pick(a, "tenor")), _num(_pick(a, "rate"))
                kurang = [n for n, v in (("No. Anggota", mid), ("jumlah", amount), ("jangka waktu", tenor)) if not v]
                if kurang:
                    det.append(f"{aid}: dilewati, kolom {', '.join(kurang)} tidak dikenali. Kolom tersedia: {', '.join(map(str, a.keys()))}")
                    dilewati += 1
                    continue
                ang = next((x for x in db.all("anggota") if x["no"] == mid), None)
                catatan_jasa = ""
                if rate is not None and rate > 3:      # kemungkinan persen per tahun → per bulan
                    catatan_jasa = f" Jasa di aplikasi {rate:g} dianggap % per tahun → {rate / 12:.2f}% per bulan; mohon diperiksa."
                    rate = round(rate / 12, 2)
                d = dict(tpl)
                d.update(tanggal=date.today().isoformat(), p_nama=(ang or {}).get("nama", ""), p_noang=mid,
                         jumlah=str(int(amount)), tenor=str(int(tenor)), nomor="", nomorManual=False)
                if rate is not None:
                    d["jasa"] = f"{rate:g}"
                purpose = _pick(a, "purpose")
                if purpose:
                    d["tujuan_pinjam"] = str(purpose)[:200]
                if (ang or {}).get("npp"):
                    d["p_npp"] = ang["npp"]
                if (ang or {}).get("unit"):
                    d["p_unit"] = ang["unit"]
                rec = {"id": secrets.token_hex(8), "jenis": "perjanjian_pinjaman", "urut": None, "status": "Draf", "nomor": "(belum bernomor)",
                       "createdBy": "sinkron", "createdByNama": SYS_USER["nama"], "created": time.time() * 1000, "updated": time.time() * 1000,
                       "data": d, "tanggal": d["tanggal"], "tahun": date.today().year, "unit": d.get("unit", ""), "kode": d.get("kode", ""),
                       "hal": d.get("hal") or "Pinjaman Uang Anggota", "tujuan": d["p_nama"] or mid,
                       "sumber": {"aplikasi": "KORTIPA", "pengajuan": aid, "status": status},
                       "riwayat": [hist(SYS_USER, f"Konsep dibuat otomatis dari pengajuan {aid} (status: {status}) di aplikasi KORTIPA.",
                                        ("Anggota tidak ditemukan di Data Anggota. " if not ang else "") + catatan_jasa.strip())]}
                db.put("naskah", rec["id"], rec)
                links[aid] = {"naskah": rec["id"], "status": status}
                det.append(f"{aid}: konsep perjanjian dibuat untuk {d['p_nama'] or mid} ({int(amount):,} / {int(tenor)} bln)".replace(",", "."))
                konsep += 1
            db.kv_set("sync_loans", links)
        ringkas = f"Anggota: {baru} baru, {ubah} berubah dari {len(members)}. Pinjaman: {konsep} konsep perjanjian baru" + (f", {dilewati} dilewati" if dilewati else "") + \
                  ("" if isinstance(apps, list) else " (applications.json tidak ada)") + "."
        res = {"ok": True, "ts": time.time(), "oleh": by, "ringkas": ringkas, "detail": det[:200], "detik": round(time.time() - t0, 2)}
        if baru or ubah or konsep or dilewati:
            db.log(by if by != "otomatis" else "sinkron", "Sinkronisasi aplikasi KORTIPA", ringkas)
    except ApiError as e:
        res = {"ok": False, "ts": time.time(), "oleh": by, "ringkas": e.msg, "detail": det}
    except Exception as e:
        res = {"ok": False, "ts": time.time(), "oleh": by, "ringkas": f"Gagal membaca data ({e}). Akan dicoba lagi pada jadwal berikutnya.", "detail": det}
    finally:
        SYNC_LOCK.release()
    _sync_log(res)
    c = db.kv_get("sync", {}) or {}
    c["last"] = {k: res.get(k) for k in ("ok", "ts", "ringkas")}
    db.kv_set("sync", c)
    return res


def sync_loop():
    while True:
        time.sleep(30)
        try:
            c = sync_cfg()
            if c.get("aktif") and c.get("folder"):
                last = (c.get("last") or {}).get("ts", 0)
                if time.time() - last >= max(1, int(c.get("interval") or 5)) * 60:
                    run_sync()
        except Exception:
            traceback.print_exc()


def ep_sync_get(h, u, b):
    _need(u, "pengaturan.kelola")
    return {"cfg": sync_cfg(), "log": (db.kv_get("sync_log", []) or [])[:30], "tautan": len(db.kv_get("sync_loans", {}) or {})}


def ep_sync_put(h, u, b):
    _need(u, "pengaturan.kelola")
    c = db.kv_get("sync", {}) or {}
    folder = str(b.get("folder") or "").strip().strip('"')
    if b.get("aktif") and not Path(folder).is_dir():
        raise ApiError(400, f"Folder tidak ditemukan di komputer server: {folder}")
    c.update(aktif=bool(b.get("aktif")), folder=folder, interval=max(1, min(1440, int(b.get("interval") or 5))), buatKonsep=bool(b.get("buatKonsep", True)))
    db.kv_set("sync", c)
    if isinstance(b.get("tplPPA"), dict):
        db.kv_set("tpl_ppa", b["tplPPA"])
    db.log(u["username"], "Ubah pengaturan sinkronisasi", f"{'aktif' if c['aktif'] else 'nonaktif'}, tiap {c['interval']} menit, folder {folder}")
    return {"ok": True, "cfg": sync_cfg()}


def ep_sync_test(h, u, b):
    _need(u, "pengaturan.kelola")
    folder = str(b.get("folder") or "").strip().strip('"')
    p = Path(folder)
    if not folder or not p.is_dir():
        raise ApiError(400, f"Folder tidak ditemukan di komputer server: {folder or '(kosong)'}")
    out = {"folder": str(p.resolve())}
    for n in ("members.json", "applications.json", "loan_payments.json"):
        try:
            d = _read_json(folder, n)
            out[n] = None if d is None else (len(d) if isinstance(d, list) else "bukan daftar")
        except Exception as e:
            out[n] = f"tidak terbaca: {e}"
    if out["members.json"] is None:
        raise ApiError(400, "Folder ditemukan, tetapi tidak berisi members.json. Pilih folder 'data' milik aplikasi KORTIPA.")
    return out


def ep_sync_run(h, u, b):
    _need(u, "pengaturan.kelola")
    if isinstance(b.get("tplPPA"), dict):
        db.kv_set("tpl_ppa", b["tplPPA"])
    return run_sync(by=u["username"])


# ======================================================================
#  TANDA TANGAN ELEKTRONIK (spesimen, penandatanganan, verifikasi)
# ======================================================================
KODE_RE = re.compile(r"^[A-Z0-9]{5}-[A-Z0-9]{5}$")


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def doc_hash(rec):
    """Sidik digital isi naskah: berubah bila isi/nomor naskah diubah sedikit pun."""
    payload = json.dumps({"jenis": rec.get("jenis"), "nomor": rec.get("nomor"), "data": rec.get("data")}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def doc_slots(rec):
    d = rec.get("data") or {}
    out = {}
    if (d.get("ttd_nama") or "").strip():
        out["utama"] = {"nama": d.get("ttd_nama", ""), "jabatan": d.get("ttd_jab", ""), "nip": d.get("ttd_nip", "")}
    if (d.get("t2_jab") or "").strip() and (d.get("t2_nama") or "").strip():
        out["kedua"] = {"nama": d.get("t2_nama", ""), "jabatan": d.get("t2_jab", ""), "nip": d.get("t2_nip", "")}
    if (d.get("t3_jab") or "").strip() and (d.get("t3_nama") or "").strip():
        out["ketiga"] = {"nama": d.get("t3_nama", ""), "jabatan": d.get("t3_jab", ""), "nip": d.get("t3_nip", "")}
    return out


def signer_match(u, sl):
    if (u.get("nip") or "").strip() and (sl.get("nip") or "").strip():
        return _norm(u["nip"]) == _norm(sl["nip"])
    return bool(_norm(u.get("nama"))) and _norm(u.get("nama")) == _norm(sl.get("nama"))


def ep_ttd_get(h, u, b):
    return {"img": db.get("users", u["username"]).get("ttdImg") or ""}


def ep_ttd_put(h, u, b):
    img = str(b.get("img") or "")
    if not re.match(r"^data:image/(png|jpeg);base64,", img):
        raise ApiError(400, "Spesimen harus berupa gambar PNG atau JPG.")
    if len(img) > 400_000:
        raise ApiError(413, "Gambar tanda tangan terlalu besar (maks. ±300 KB). Perkecil atau potong gambarnya.")
    with db.lock:
        usr = db.get("users", u["username"])
        usr["ttdImg"] = img
        db.put("users", u["username"], usr)
    db.log(u["username"], "Simpan spesimen tanda tangan")
    return {"ok": True}


def ep_ttd_delete(h, u, b):
    with db.lock:
        usr = db.get("users", u["username"])
        usr.pop("ttdImg", None)
        db.put("users", u["username"], usr)
    db.log(u["username"], "Hapus spesimen tanda tangan")
    return {"ok": True}


def ep_naskah_ttd(h, u, b, nid):
    slot = b.get("slot")
    with db.lock:
        rec = db.get("naskah", nid)
        if not rec or not nk_view(u, rec):
            raise ApiError(404, "Naskah tidak ditemukan.")
        if rec.get("status") not in ("Final", "Terkirim"):
            raise ApiError(400, "Naskah harus sudah Final (bernomor) sebelum ditandatangani secara elektronik.")
        sl = doc_slots(rec).get(slot)
        if not sl:
            raise ApiError(400, "Penanda tangan pada naskah ini tidak ditemukan.")
        if any(x.get("slot") == slot for x in rec.get("ttdDigital", [])):
            raise ApiError(409, f"{sl['jabatan']} sudah menandatangani naskah ini.")
        if not signer_match(u, sl):
            raise ApiError(403, f"Hanya {sl['nama']} ({sl['jabatan']}) yang dapat menandatangani bagian ini. "
                                "Pastikan nama/No. Anggota pada akun Anda sama dengan penanda tangan di naskah.")
        usr = db.get("users", u["username"])
        if not usr.get("ttdImg"):
            raise ApiError(400, "Simpan spesimen tanda tangan Anda terlebih dahulu di menu Tanda Tangan Digital.")
        if not check_pw(str(b.get("password") or ""), usr["pw"]):
            db.log(u["username"], "Gagal tanda tangan elektronik", f"password salah — {rec.get('nomor')}", h.client_address[0])
            raise ApiError(400, "Password salah. Tanda tangan dibatalkan.")
        idx = db.kv_get("ttd_index", {}) or {}
        while True:
            raw = secrets.token_hex(5).upper()
            kode = raw[:5] + "-" + raw[5:]
            if kode not in idx:
                break
        entry = {"slot": slot, "nama": sl["nama"], "jabatan": sl["jabatan"], "nip": sl["nip"], "username": u["username"],
                 "ts": time.time(), "kode": kode, "hash": doc_hash(rec), "img": usr["ttdImg"]}
        rec.setdefault("ttdDigital", []).append(entry)
        rec["riwayat"].append(hist(u, "Ditandatangani secara elektronik", f"{sl['jabatan']} · kode verifikasi {kode}"))
        rec["updated"] = time.time() * 1000
        db.put("naskah", nid, rec)
        idx[kode] = nid
        db.kv_set("ttd_index", idx)
    db.log(u["username"], "Tanda tangan elektronik", f"{rec.get('nomor')} {rec.get('hal')} · {sl['jabatan']} · {kode}")
    return rec


def ep_naskah_ttd_batal(h, u, b, nid):
    slot, alasan = b.get("slot"), str(b.get("alasan") or "").strip()[:500]
    if not alasan:
        raise ApiError(400, "Alasan pembatalan tanda tangan wajib diisi.")
    with db.lock:
        rec = db.get("naskah", nid)
        if not rec or not nk_view(u, rec):
            raise ApiError(404, "Naskah tidak ditemukan.")
        e = next((x for x in rec.get("ttdDigital", []) if x.get("slot") == slot), None)
        if not e:
            raise ApiError(404, "Tanda tangan tidak ditemukan.")
        if e.get("username") != u["username"] and not can(u, "pengguna.kelola"):
            raise ApiError(403, "Hanya penanda tangan sendiri atau Super Admin yang dapat membatalkan tanda tangan.")
        rec["ttdDigital"] = [x for x in rec["ttdDigital"] if x is not e]
        rec["riwayat"].append(hist(u, f"Tanda tangan elektronik {e['jabatan']} dibatalkan", alasan))
        rec["updated"] = time.time() * 1000
        db.put("naskah", nid, rec)
        idx = db.kv_get("ttd_index", {}) or {}
        idx.pop(e["kode"], None)
        db.kv_set("ttd_index", idx)
    db.log(u["username"], "Batalkan tanda tangan elektronik", f"{rec.get('nomor')} · {e['jabatan']} · {e['kode']} · {alasan}")
    return rec


def ep_verifikasi(h, u, b, kode):
    """Publik (tanpa login): untuk dipindai dari kode QR pada naskah."""
    kode = kode.upper()
    if not KODE_RE.match(kode):
        return {"valid": False, "pesan": "Format kode verifikasi tidak dikenal."}
    nid = (db.kv_get("ttd_index", {}) or {}).get(kode)
    rec = db.get("naskah", nid) if nid else None
    e = next((x for x in (rec or {}).get("ttdDigital", []) if x.get("kode") == kode), None)
    if not rec or not e:
        return {"valid": False, "pesan": "Kode tidak terdaftar, atau tanda tangan telah dibatalkan."}
    st = settings()
    return {"valid": True, "utuh": doc_hash(rec) == e["hash"], "instansi": st.get("namaPendek") or "KORTIPA",
            "jenis": rec.get("jenis"), "nomor": rec.get("nomor"), "tanggal": rec.get("tanggal"), "hal": rec.get("hal"),
            "status": rec.get("status"), "kode": kode,
            "penandatangan": [{"nama": x["nama"], "jabatan": x["jabatan"], "ts": x["ts"], "kode": x["kode"], "ini": x is e}
                              for x in rec.get("ttdDigital", [])]}


SEG = r"([A-Za-z0-9_.-]{1,64})"
ROUTES = [
    ("GET", r"/api/ping", ep_ping, False),
    ("POST", r"/api/login", ep_login, False),
    ("POST", r"/api/logout", ep_logout, False),
    ("POST", r"/api/lupa-password", ep_lupa, False),
    ("GET", r"/api/bootstrap", ep_bootstrap, True),
    ("POST", r"/api/password", ep_password, True),
    ("PUT", r"/api/settings", ep_settings, True),
    ("POST", r"/api/naskah", ep_naskah_create, True),
    ("PUT", r"/api/naskah/" + SEG, ep_naskah_update, True),
    ("POST", r"/api/naskah/" + SEG + "/aksi", ep_naskah_aksi, True),
    ("DELETE", r"/api/naskah/" + SEG, ep_naskah_delete, True),
    ("POST", r"/api/presets", ep_preset_create, True),
    ("DELETE", r"/api/presets/" + SEG, ep_preset_delete, True),
    ("POST", r"/api/masuk", ep_masuk_create, True),
    ("PUT", r"/api/masuk/" + SEG, ep_masuk_update, True),
    ("DELETE", r"/api/masuk/" + SEG, ep_masuk_delete, True),
    ("GET", r"/api/files/" + SEG, ep_file_get, True),
    ("PUT", r"/api/files/" + SEG, ep_file_put, True),
    ("GET", r"/api/users", ep_users, True),
    ("POST", r"/api/users", ep_user_create, True),
    ("PUT", r"/api/users/" + SEG, ep_user_update, True),
    ("DELETE", r"/api/users/" + SEG, ep_user_delete, True),
    ("POST", r"/api/reset-req/" + SEG + "/tolak", ep_reset_tolak, True),
    ("GET", r"/api/audit", ep_audit, True),
    ("GET", r"/api/backup", ep_backup, True),
    ("POST", r"/api/restore", ep_restore, True),
    ("POST", r"/api/reset", ep_reset, True),
    ("POST", r"/api/anggota/baca", ep_anggota_parse, True),
    ("POST", r"/api/anggota/impor", ep_anggota_impor, True),
    ("POST", r"/api/anggota", ep_anggota_create, True),
    ("PUT", r"/api/anggota/" + SEG, ep_anggota_update, True),
    ("DELETE", r"/api/anggota/" + SEG, ep_anggota_delete, True),
    ("GET", r"/api/sinkron", ep_sync_get, True),
    ("PUT", r"/api/sinkron", ep_sync_put, True),
    ("POST", r"/api/sinkron/uji", ep_sync_test, True),
    ("POST", r"/api/sinkron/jalankan", ep_sync_run, True),
    ("GET", r"/api/ttd-saya", ep_ttd_get, True),
    ("PUT", r"/api/ttd-saya", ep_ttd_put, True),
    ("DELETE", r"/api/ttd-saya", ep_ttd_delete, True),
    ("POST", r"/api/naskah/" + SEG + "/ttd", ep_naskah_ttd, True),
    ("POST", r"/api/naskah/" + SEG + "/ttd-batal", ep_naskah_ttd_batal, True),
    ("GET", r"/api/verifikasi/" + SEG, ep_verifikasi, False),
]


class Handler(BaseHTTPRequestHandler):
    server_version = "eNaskah"
    set_cookie = None

    def do_GET(self): self.route("GET")
    def do_POST(self): self.route("POST")
    def do_PUT(self): self.route("PUT")
    def do_DELETE(self): self.route("DELETE")

    def session_token(self):
        c = SimpleCookie(self.headers.get("Cookie") or "")
        return c[COOKIE].value if COOKIE in c else None

    def current_user(self):
        tok = self.session_token()
        if not tok:
            return None
        r = db.q("SELECT username,exp FROM sessions WHERE token=?", (tok,))
        if not r or r[0][1] < time.time():
            return None
        u = db.get("users", r[0][0])
        if not u or not u.get("aktif", True):
            return None
        db.q("UPDATE sessions SET exp=? WHERE token=?", (time.time() + SESSION_TTL, tok))
        return u

    def send(self, status, raw, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if self.set_cookie:
            self.send_header("Set-Cookie", self.set_cookie)
        self.end_headers()
        self.wfile.write(raw)

    def send_json(self, obj, status=200):
        self.send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def route(self, method):
        path = urlsplit(self.path).path
        if not path.startswith("/api/"):
            if method == "GET" and path in ("/", "/index.html"):
                return self.send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            return self.send_json({"error": "Tidak ditemukan"}, 404)
        if method != "GET" and self.headers.get("X-Requested-With") != "enaskah":
            return self.send_json({"error": "Permintaan ditolak"}, 403)
        for m, pat, fn, auth in ROUTES:
            mm = re.fullmatch(pat, path) if m == method else None
            if not mm:
                continue
            try:
                u = self.current_user() if auth or fn is ep_logout else None
                if auth and not u:
                    raise ApiError(401, "Sesi Anda berakhir. Silakan masuk kembali.")
                if auth and u.get("mustChange") and fn not in (ep_bootstrap, ep_password):
                    raise ApiError(403, "Anda wajib mengganti password terlebih dahulu.")
                body = None
                if method in ("POST", "PUT"):
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > MAX_BODY:
                        raise ApiError(413, "Data terlalu besar.")
                    raw = self.rfile.read(n) if n else b"{}"
                    try:
                        body = json.loads(raw or b"{}")
                    except ValueError:
                        raise ApiError(400, "Data tidak valid.")
                if method in ("POST", "PUT", "DELETE") and fn not in (ep_login, ep_lupa, ep_logout):
                    daily_backup()
                return self.send_json(fn(self, u, body, *mm.groups()))
            except ApiError as e:
                return self.send_json({"error": e.msg}, e.code)
            except Exception as e:
                traceback.print_exc()
                return self.send_json({"error": "Kesalahan server: " + str(e)}, 500)
        self.send_json({"error": "Tidak ditemukan"}, 404)

    def log_message(self, fmt, *args):
        if "/api/" not in str(args[0] if args else ""):
            sys.stderr.write("  %s\n" % (fmt % args))


def cli_reset_password(name):
    name = name.strip().lower()
    u = db.get("users", name)
    if not u:
        print(f"Pengguna '{name}' tidak ditemukan. Daftar akun:", ", ".join(x["username"] for x in db.all("users")))
        sys.exit(1)
    while True:
        pw = getpass.getpass(f"Password baru untuk {name} (tidak tampil saat diketik): ")
        p = password_problem(pw)
        if p:
            print(" ", p)
            continue
        if getpass.getpass("Ulangi password baru: ") != pw:
            print("  Password tidak sama, ulangi.")
            continue
        break
    u.update(pw=hash_pw(pw), fails=0, lockUntil=0, aktif=True, pw_default=False, mustChange=False)
    db.put("users", name, u)
    db.q("DELETE FROM sessions WHERE username=?", (name,))
    db.log("(terminal)", "Reset password via terminal", name)
    print(f"Password akun '{name}' berhasil diatur ulang.")


def main():
    global db
    ap = argparse.ArgumentParser(description="e-Naskah KORTIPA")
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--lan", action="store_true", help="izinkan akses dari komputer lain di jaringan")
    ap.add_argument("--no-browser", action="store_true", help="jangan buka browser otomatis")
    ap.add_argument("--reset-password", metavar="USERNAME", help="atur ulang password sebuah akun lewat terminal")
    args = ap.parse_args()

    DATA.mkdir(parents=True, exist_ok=True)
    db = DB(DB_PATH)
    seed_and_migrate()
    ch = migrate_settings()
    if ch:
        print(" Kop & identitas diperbarui otomatis sesuai Akta Perubahan AD No. 05/2026:", ", ".join(ch))
    if args.reset_password:
        return cli_reset_password(args.reset_password)

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    try:
        srv = ThreadingHTTPServer((host, args.port), Handler)
    except OSError:
        print(f"Port {args.port} sedang dipakai. Coba: python app.py --port {args.port + 1}")
        sys.exit(1)
    url = f"http://127.0.0.1:{args.port}"
    print("=" * 64)
    print(" e-Naskah KORTIPA — Arsip & Template Naskah Koperasi Jasa Karyawan Perumda Tirta Patriot")
    print(f" Buka di browser : {url}")
    if args.lan:
        print(f" Akses jaringan  : http://<IP-komputer-ini>:{args.port}")
    print(f" Database        : {DB_PATH}")
    print(" Lupa password Super Admin: python app.py --reset-password superadmin")
    print(" Hentikan server : tekan Ctrl+C")
    print("=" * 64)
    threading.Thread(target=sync_loop, daemon=True).start()
    c = sync_cfg()
    if c.get("aktif"):
        print(f" Sinkron KORTIPA : aktif, tiap {c.get('interval')} menit dari {c.get('folder')}")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
