# e-Naskah KORTIPA — Arsip & Template Naskah Koperasi Jasa Karyawan Perumda Tirta Patriot

Aplikasi lokal untuk membuat naskah koperasi dari template, memberi nomor otomatis, mengarsipkan
naskah keluar, dan mencatat agenda surat masuk beserta lembar disposisi, dengan login dan hak akses per peran.

## Menjalankan dengan VS Code

1. Pasang **Python 3.8+** (python.org) dan ekstensi **Python** (Microsoft) di VS Code.
2. **File → Open Folder…** lalu pilih folder yang berisi `app.py` ini.
3. Tekan **F5** → **"Jalankan e-Naskah"**, atau di terminal VS Code:
   ```
   python app.py
   ```
4. Browser terbuka di **http://127.0.0.1:8001**. Hentikan dengan **Ctrl+C**.

Tidak perlu `pip install` apa pun. Opsi: `python app.py --port 8080`, `python app.py --lan`
(akses dari komputer lain di jaringan kantor).

## Login & hak akses

Akun awal: **`superadmin`** / **`adminsuper1234`**, segera ganti setelah masuk.
Peran: Super Admin, Ketua, Sekretaris, Bendahara/Pengurus Unit, Staf/Karyawan Koperasi, dan Pengawas.
Rincian ada di **MATRIKS-HAK-AKSES.md** dan menu **Matriks Hak Akses**.

- Password minimal 6 karakter, kombinasi huruf dan angka. Ada tombol 👁 untuk menampilkan password.
- **Lupa password:** klik *Lupa password?* di halaman masuk, lalu Super Admin memberi password sementara.
- **Super Admin lupa password:** `python app.py --reset-password superadmin`

## Data anggota

Menu **Data Anggota** menyimpan daftar anggota (No. Anggota, nama, NPP, unit kerja, jabatan, status).
Klik **Impor dari aplikasi KORTIPA lama**, lalu pilih berkas ekspor atau database anggota:

- **Excel** (`.xlsx`), **CSV** (pemisah koma atau titik koma), **database SQLite** (`.db`/`.sqlite`), atau **JSON**
- Tabel dan kolom nama/nomor anggota dikenali otomatis, dan bisa dipilih manual bila perlu
- Bisa **digabung** (perbarui berdasarkan No. Anggota) atau **ganti semua**
- Ada opsi melengkapi nol di depan (Excel sering mengubah `0012` menjadi `12`)

Setelah diimpor, kolom nama di **Pengaturan → Pejabat penanda tangan** dan di template berubah menjadi dropdown.
Contohnya penanda tangan, peminjam di Perjanjian Pinjaman, anggota di Surat Keterangan, dan notulis.
Saat nama dipilih, **No. Anggota terisi otomatis**. Untuk peminjam, NPP dan unit kerja juga ikut terisi.
Status mengikuti aplikasi lama: **Aktif**, **Perlu verifikasi**, dan **Nonaktif**. Dropdown menampilkan anggota Aktif dan Perlu verifikasi (dengan keterangan), sedangkan anggota Nonaktif tidak ditampilkan.
Berkas `members.json` dari aplikasi KORTIPA lama dikenali otomatis (kolom `id` → No. Anggota, `name` → Nama, `status` → Status).
Kolom pribadi seperti NIK, telepon, alamat, dan rekening bank **tidak diimpor**.

## Tanda tangan digital

Menu **Tanda Tangan Digital** (semua pengguna):

1. **Buat spesimen** sekali saja: gambar tanda tangan di layar (bisa dengan jari di HP) atau unggah gambar.
2. Setelah naskah **Final (bernomor)**, penanda tangan membuka naskah lalu klik **✍ Tanda tangan digital**.
   Masukkan password sebagai konfirmasi, lalu centang pernyataan persetujuan.
3. Surat menampilkan gambar tanda tangan, **kode QR**, waktu, dan **kode verifikasi** di bawah nama pejabat.

- Yang bisa menandatangani hanya pejabat yang **nama/No. Anggota akunnya sama** dengan penanda tangan di naskah
  (utama dan, bila ada, penanda tangan kedua seperti Sekretaris).
- Saat ditandatangani, sidik digital (SHA-256) isi naskah direkam dan **isi naskah dikunci**.
  Untuk mengoreksi, tanda tangan harus dibatalkan dulu (oleh penanda tangan atau Super Admin, wajib disertai alasan).
- **Kode QR** berisi alamat `…/?verifikasi=KODE`. Saat dipindai, yang tampil **hanya ringkasan surat itu**:
  nomor, tanggal, hal, penanda tangan, waktu, dan status utuh/berubah. Data anggota, data pegawai, isi surat,
  dan gambar tanda tangan tidak ditampilkan. Isi **Alamat verifikasi QR** di Pengaturan (mis. alamat Tailscale server)
  agar QR bisa dibuka dari HP.
- Ini **tanda tangan elektronik tidak tersertifikasi** (UU ITE & PP 71/2019), cocok untuk administrasi internal.
  Untuk dokumen dengan pihak luar yang butuh pembuktian kuat, gunakan TTE tersertifikasi dari PSrE resmi atau tanda tangan basah.

## Kode klasifikasi arsip

Panduan lengkap ada di **[PANDUAN-KLASIFIKASI-ARSIP.md](PANDUAN-KLASIFIKASI-ARSIP.md)**. Isinya: daftar 50 kode
KORTIPA (01 Kelembagaan s.d. 09 Umum), kode bawaan per jenis surat, cara memakai filter klasifikasi di Arsip,
opsi mencantumkan kode di nomor surat, dan saran masa simpan.
Kode yang sesuai **terpilih otomatis** saat membuat naskah. Instalasi lama bisa memuat daftarnya lewat
**Pengaturan → Muat daftar klasifikasi rinci KORTIPA**.

## Logo

Logo resmi KORTIPA (`assets/logo-kortipa.png`) sudah tertanam di aplikasi dan tampil otomatis di:
- kop semua surat dan lembar disposisi;
- bagian atas judul untuk naskah tanpa kop, seperti perjanjian;
- halaman masuk dan halaman verifikasi QR.

Di **Pengaturan → Logo pada surat**, logo bisa disembunyikan atau diganti dengan gambar lain.

## Dasar Akta & AD/ART

Template dilengkapi dari dokumen dasar koperasi berikut:

| Dokumen | Keterangan |
|---|---|
| Akta Pendirian No. 02, 7 Juli 2011 | Memuat Anggaran Dasar; Notaris Titik Krisna Murti Wikaningsih Hastuti, S.H., M.Kn. |
| SK pengesahan badan hukum | Menteri Negara Koperasi & UKM No. **37/BH/INDAGKOP/VII/2011**, 20 Juli 2011 |
| Perubahan AD | Akta No. 06/2021 (AHU-0001945.AH.01.27.TAHUN 2021); Akta No. 03/2023 (AHU-0002902.AH.01.38.TAHUN 2023) |
| **Perubahan AD terakhir** | **Akta No. 05, 19 Mei 2026**, Notaris Shintawaty Meirindrasari, S.H., M.Kn.; tercatat di SABH No. AHU-0002744.AH.01.39.TAHUN 2026. Nama resmi: **Koperasi Jasa Karyawan Perumda Tirta Patriot**; perubahan modal serta Pengurus & Pengawas periode 2026–2030 |
| Anggaran Rumah Tangga | Disahkan Rapat Anggota 25 September 2013 |

Pasal rujukan dicantumkan langsung di naskah:

| Ketentuan | Dipakai di |
|---|---|
| Alamat kedudukan: Jl. Perjuangan No. 99, Kel. Marga Mulya, Kec. Bekasi Utara (AD Ps. 1) | Kop, identitas perjanjian |
| Pengurus (Ketua, Sekretaris, Bendahara) mewakili koperasi di dalam & di luar pengadilan (AD Ps. 22–23) | Identitas Pihak Pertama di semua perjanjian |
| Simpanan pokok Rp500.000, cicil maks. 10× (AD Ps. 6; ART Ps. 4); SIMPATI PATRIOT | Peraturan Khusus, Perjanjian Pinjaman |
| Pinjaman: setelah simpanan pokok lunas, maks. sesuai RAT, dianalisis Pengurus, sisa angsuran min. 3 bulan + antrian (ART Ps. 4–5) | Peraturan Khusus, Surat Edaran, Perjanjian Pinjaman |
| Peraturan Khusus ditetapkan dengan persetujuan Rapat Anggota (AD Ps. 48; ART Ps. 25) | Peraturan Khusus (ada peringatan bila belum dicantumkan) |
| Undangan & materi Rapat Anggota min. 14 hari sebelumnya; RAT maks. 6 bulan setelah tutup buku (AD Ps. 16 & 18) | Undangan (peringatan otomatis) |
| Kuorum > ½ anggota; rapat kedua bila tidak tercapai (AD Ps. 14); BA ditandatangani Pimpinan & Sekretaris Rapat (AD Ps. 17) | Notula / Berita Acara Rapat (hitung kuorum otomatis) |
| Laporan Tahunan ditandatangani semua Pengurus (AD Ps. 36); pembagian SHU (ART Ps. 14) | Laporan / LPJ (3 penanda tangan) |
| Manajer diangkat dengan SK Pengurus & kontrak kerja bermeterai (AD Ps. 32–34; ART Ps. 19) | Keputusan Pengurus, **Perjanjian Kerja** (baru) |
| Sanksi berjenjang: peringatan → pemberhentian (AD Ps. 46; ART Ps. 21–22) | **Surat Peringatan Anggota** (baru) |

Di **Pengaturan → Terapkan data Akta & AD/ART**, alamat, baris akta di kop, kedudukan, dan identitas badan hukum
yang masih kosong/titik-titik diisi otomatis.

> **Perlu dicek:** nomor pasal AD yang dirujuk di template (mis. Pasal 5, 14, 16, 18, 23, 36, 46, 48) berasal dari
> Anggaran Dasar 2011. Akta No. 05/2026 hanya mengubah modal serta susunan Pengurus dan Pengawas, tetapi isi perubahan
> AD tahun 2021 (Akta No. 06) dan 2023 (Akta No. 03) belum diperiksa. Jika perubahan itu menggeser nomor pasal,
> sesuaikan rujukannya. Masa jabatan Pengurus periode 2026–2030 sejalan dengan AD (5 tahun), sedangkan ART 2013 masih
> menyebut 3 tahun.
>
> **Kop terisi otomatis.** Saat versi ini pertama kali dijalankan, isian kop yang masih lama atau titik-titik
> (nama, badan hukum, alamat, identitas akta) diganti dengan data Akta Perubahan No. 05/2026, cukup sekali.
> Isian yang Anda ubah sendiri setelahnya tidak ditimpa lagi. Bagian kop yang masih titik-titik, misalnya telepon
> dan pos-el, tidak dicetak sampai diisi di **Pengaturan**. Tombol **Terapkan data Akta & AD/ART terbaru** tetap ada
> untuk menerapkan ulang secara manual.

## Unduh Word

Tombol **Unduh Word (.docx)** membuat berkas Word asli, tanpa perlu dirapikan lagi di Word:
- Kertas **A4** (21 × 29,7 cm), margin atas 1,6 cm, kanan 2 cm, bawah 2 cm, kiri 2,5 cm. Sama dengan hasil cetak.
- Huruf Arial 12, rata kiri-kanan, jarak paragraf dan tinggi baris sama dengan pratinjau.
- Kop dengan logo, tabel, titik dua sejajar, kolom tanda tangan rata tengah, gambar tanda tangan digital,
  dan kode QR ikut tertanam.
- Blok tanda tangan dijaga tidak terpotong ke halaman berikutnya.

## Format surat

Isi surat otomatis dirapikan:
- Seluruh teks rata kiri-kanan (justify), dengan jarak paragraf seragam.
- Baris `label : isi` (mis. `hari/tanggal : Senin, 5 Januari 2027`) menjadi tabel yang titik duanya sejajar.
- Baris yang diawali `1.`, `a.`, atau `-` menjadi daftar berindentasi.
- **Pisahkan paragraf dengan satu baris kosong.**

## Sambungan otomatis ke aplikasi KORTIPA

Di **Pengaturan → Sambungan ke aplikasi KORTIPA** (khusus Super Admin), isi lokasi folder `data` milik aplikasi KORTIPA,
misalnya `C:\Users\Anggaran\Documents\kortipa\data`. Lalu klik **Uji folder**, centang **Sinkron otomatis**, dan klik **Simpan**.

e-Naskah membaca folder itu setiap 1–60 menit, sesuai pilihan. **Hanya membaca, tidak mengubah apa pun** di aplikasi KORTIPA.

| Sumber | Yang terjadi di e-Naskah |
|---|---|
| `members.json` | Anggota baru ditambahkan. Perubahan **nama/status** (Aktif / Perlu verifikasi / Nonaktif) diperbarui dan dicatat di riwayat anggota. NPP/unit/jabatan yang diisi di e-Naskah tidak ditimpa. |
| `applications.json` | Setiap pengajuan pinjaman yang **Disetujui / Dicairkan** otomatis dibuatkan **konsep Perjanjian Pinjaman Anggota**: nama, No. Anggota, jumlah, jangka waktu, jasa, dan tujuan terisi. Konsep muncul di Dasbor Sekretaris untuk diperiksa & difinalkan. |
| Status pengajuan berubah | Dicatat di riwayat perjanjian terkait. Jika **Lunas**, diberi catatan bahwa Surat Keterangan Lunas dapat dibuat. |

Pengamanan:
- Pengajuan yang menunggu, ditolak, dibatalkan, atau sudah lunas tidak dibuatkan konsep.
- Kolom yang tidak dikenali tidak ditebak: pengajuan dilewati dan dicatat di **Riwayat sinkronisasi**.
- Jasa > 3 dianggap % per tahun lalu dikonversi ke % per bulan, dengan catatan untuk diperiksa.
- Jika berkas sedang ditulis aplikasi KORTIPA, sinkron dicoba lagi pada jadwal berikutnya.
- e-Naskah harus berjalan di **komputer yang sama** dengan folder data aplikasi KORTIPA. Pengguna lain bisa membuka e-Naskah lewat jaringan (`python app.py --lan`).

## Template (19 jenis)

| Kelompok | Template |
|---|---|
| Naskah Pengurus | Peraturan Khusus, Keputusan Pengurus, Surat Edaran Pengurus, Surat Tugas |
| Korespondensi | Surat Keluar, Surat Undangan (termasuk RAT), Memo Internal |
| Keanggotaan & Simpan Pinjam | Surat Keterangan Anggota, Surat Keterangan Lunas, **Perjanjian Pinjaman Anggota** |
| Naskah Khusus | Surat Kuasa, Berita Acara, Surat Pengantar, Pengumuman (mis. SHU), Laporan / LPJ Pengurus, Notula / Berita Acara Rapat, **Perjanjian Kerja Sama**, **Surat Peringatan Anggota**, **Perjanjian Kerja Manajer/Karyawan** |

Naskah pengurus dan surat keluar bisa ditandatangani **Ketua dan Sekretaris** bersama.
Kosongkan "jabatan penanda tangan kedua" jika cukup satu tanda tangan.
Format nomor bawaan: `001/SK-PENG/KORTIPA/XII/2026` (bisa diubah di Pengaturan).

### Dasar hukum klausul perjanjian

Klausul **Perjanjian Kerja Sama** dan **Perjanjian Pinjaman Anggota** disusun dengan merujuk:

- KUHPerdata: Pasal 1313, 1320, 1338 (syarat sah & kebebasan berkontrak), 1754–1769 (pinjam-meminjam), dan 1266 (dikesampingkan untuk pengakhiran)
- UU No. 25 Tahun 1992 tentang Perkoperasian beserta perubahannya, antara lain UU No. 6 Tahun 2023 (Cipta Kerja) dan UU No. 4 Tahun 2023 (P2SK). Koperasi yang hanya melayani anggota (*closed loop*) tetap diawasi Kementerian Koperasi.
- PP No. 7 Tahun 2021 tentang Kemudahan, Pelindungan, dan Pemberdayaan Koperasi dan UMKM (kerja sama/kemitraan)
- PP No. 36 Tahun 2021 tentang Pengupahan beserta perubahannya: potong gaji untuk cicilan utang harus berdasarkan perjanjian tertulis, dan total potongan paling banyak 50% upah
- Permenkop UKM No. 8 Tahun 2023 tentang Usaha Simpan Pinjam oleh Koperasi: bunga pinjaman paling tinggi 24% per tahun. Aplikasi memberi peringatan bila jasa melebihi batas ini.
- UU No. 27 Tahun 2022 tentang Pelindungan Data Pribadi, dan UU No. 10 Tahun 2020 tentang Bea Meterai (meterai Rp10.000)
- Anggaran Dasar, ART, dan Peraturan Khusus KORTIPA

> **Penting:** template ini bukan nasihat hukum. Mohon ditelaah bagian hukum/notaris sebelum dipakai.
> RUU Perkoperasian baru sedang dibahas DPR (ditargetkan terbit Januari 2027). Bila sudah diundangkan,
> perbarui daftar "Dasar hukum" di kedua template perjanjian.

## Data

`data/kortipa.db` (SQLite) dan salinan otomatis harian di `data/backup/` (30 hari terakhir).
Menu **Pengaturan → Unduh cadangan** menghasilkan satu berkas `.json` berisi semuanya.

## Yang perlu disesuaikan dulu (menu Pengaturan)

Nomor badan hukum, alamat sekretariat, logo, nama pengurus & pengawas, unit, kode klasifikasi,
format nomor, serta isi Peraturan Khusus simpan pinjam (besaran simpanan, plafon, jasa, denda).
