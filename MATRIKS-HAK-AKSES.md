# Matriks Hak Akses — e-Naskah KORTIPA (Koperasi Jasa Karyawan Perumda Tirta Patriot)

Pembagian peran mengikuti organ koperasi, yaitu Pengurus (Ketua, Sekretaris, Bendahara/pengurus unit) dan Pengawas, dengan alur
**Konsep (Staf) → Paraf (Bendahara/Pengurus Unit) → Tanda tangan (Ketua) → Penomoran & pengiriman (Sekretaris)**.
Hak akses ditegakkan di server (`app.py`), tidak hanya disembunyikan di tampilan.

## Peran pengguna

| Kode | Peran | Uraian |
|---|---|---|
| `superadmin` | **Super Admin** (Pengelola Aplikasi) | Memegang seluruh hak akses, termasuk akun pengguna, pengaturan, dan cadangan data. |
| `ketua` | **Ketua Pengurus** (Penandatangan) | Mewakili koperasi dan menandatangani naskah. Melihat seluruh naskah, menyetujui semua konsep, dan memberi disposisi. |
| `sekretaris` | **Sekretaris** (Pengelola Naskah & Arsip) | Mengagendakan surat masuk, memberi nomor dan mengirim naskah keluar, serta mengelola arsip. |
| `pengurus` | **Bendahara / Pengurus Unit** (Pemeriksa/Paraf) | Bendahara, manajer, atau pengurus unit (simpan pinjam, usaha). Memeriksa dan memaraf konsep unitnya. |
| `staf` | **Staf / Karyawan Koperasi** (Konseptor) | Menyusun konsep naskah unitnya, mengajukannya untuk diperiksa, dan menindaklanjuti disposisi. |
| `pengawas` | **Pengawas Koperasi** (baca saja) | Melihat seluruh arsip, agenda, dan log aktivitas untuk pemeriksaan, tanpa mengubah apa pun. |

## Matriks

✓ = diizinkan · – = tidak diizinkan

| Hak akses | Super Admin | Ketua | Sekretaris | Bendahara/Pengurus Unit | Staf Koperasi | Pengawas |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| **NASKAH KOPERASI** | | | | | | |
| Melihat seluruh arsip naskah keluar | ✓ | ✓ | ✓ | – | – | ✓ |
| Melihat naskah unit kerja sendiri | ✓ | – | – | ✓ | ✓ | – |
| Membuat konsep & mengubah konsep milik sendiri | ✓ | ✓ | ✓ | ✓ | ✓ | – |
| Mengubah konsep naskah unit sendiri | ✓ | – | – | ✓ | – | – |
| Mengubah konsep naskah semua unit | ✓ | – | ✓ | – | – | – |
| Memeriksa & menyetujui (paraf) naskah unit sendiri | ✓ | – | – | ✓ | – | – |
| Memeriksa & menyetujui (paraf) naskah semua unit | ✓ | ✓ | – | – | – | – |
| Memfinalkan, memberi nomor, & mengoreksi naskah bernomor | ✓ | – | ✓ | – | – | – |
| Menandai naskah Terkirim / Dibatalkan | ✓ | ✓ | ✓ | – | – | – |
| Menghapus naskah yang sudah diajukan/bernomor | ✓ | – | – | – | – | – |
| Mengekspor daftar arsip (CSV) | ✓ | ✓ | ✓ | ✓ | – | ✓ |
| **SURAT MASUK** | | | | | | |
| Melihat seluruh agenda surat masuk | ✓ | ✓ | ✓ | – | – | ✓ |
| Melihat surat masuk yang didisposisikan kepadanya/unitnya | ✓ | – | – | ✓ | ✓ | – |
| Mencatat agenda surat masuk & mengunggah lampiran | ✓ | – | ✓ | – | – | – |
| Memberi / menginput disposisi | ✓ | ✓ | ✓ | – | – | – |
| Mencatat tindak lanjut & menandai selesai | ✓ | ✓ | ✓ | ✓ | ✓ | – |
| Menghapus agenda surat masuk | ✓ | – | – | – | – | – |
| **TEMPLATE** | | | | | | |
| Mengelola (menghapus) template tersimpan milik siapa pun | ✓ | – | ✓ | – | – | – |
| **SISTEM** | | | | | | |
| Mengubah kop, pejabat, unit, klasifikasi, format nomor | ✓ | – | – | – | – | – |
| Mengelola akun, peran, & reset password pengguna | ✓ | – | – | – | – | – |
| Mengelola data anggota (impor, tambah, ubah, hapus) | ✓ | – | ✓ | – | – | – |
| Mencadangkan, memulihkan, & menghapus data | ✓ | – | – | – | – | – |
| Melihat log aktivitas (jejak audit) | ✓ | – | – | – | – | ✓ |
| Mengganti password akun sendiri | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

## Alur status naskah

```
Draf ──Ajukan──▶ Diajukan ──Setujui (paraf)──▶ Disetujui ──Final & beri nomor──▶ Final ──Tandai terkirim──▶ Terkirim
  ▲                 │                              │
  └───Kembalikan────┴──────────────────────────────┘              (Batalkan: dari status mana pun)
```

| Aksi | Siapa |
|---|---|
| Ajukan | Pembuat konsep / pengubah yang berhak (status Draf) |
| Setujui (paraf) | Bendahara/Pengurus Unit (unitnya), Ketua (semua unit), Super Admin |
| Kembalikan (wajib catatan) | Penyetuju, Sekretaris, Super Admin |
| Final & beri nomor | Sekretaris, Super Admin |
| Tandai terkirim / Batalkan (wajib alasan) | Ketua, Sekretaris, Super Admin |

## Ketentuan tambahan

- **Lingkup unit:** Bendahara/Pengurus Unit dan Staf hanya melihat dan menyusun naskah unit kerjanya sendiri. Surat masuk hanya tampil bila didisposisikan ke jabatan atau unitnya.
- **Penguncian:** naskah yang sudah diajukan, disetujui, atau bernomor tidak dapat diubah konseptor. Koreksi hanya oleh Sekretaris dan tercatat di riwayat.
- **Nomor** diberikan server secara berurutan per jenis per tahun, sehingga tidak ganda walau dipakai banyak pengguna. Nomor manual dicek agar tidak sama dengan naskah lain.
- **Password:** minimal 6 karakter, kombinasi huruf dan angka, disimpan sebagai hash PBKDF2-SHA256. Akun dikunci 5 menit setelah 5 kali salah. Sesi berakhir setelah 10 jam tanpa aktivitas.
- **Lupa password:** pengguna mengirim permintaan dari halaman masuk, lalu Super Admin memberi password sementara yang wajib diganti saat masuk berikutnya. Super Admin yang lupa password menjalankan `python app.py --reset-password superadmin` di terminal.
- **Pengawas** sengaja dibuat baca saja agar fungsi pengawasan terpisah dari pengurus yang menjalankan.
- **Tanda tangan digital** dapat dilakukan pengguna peran apa pun, asalkan nama/No. Anggota akunnya sama dengan penanda tangan pada naskah yang sudah Final, dan dikonfirmasi dengan password. Penanda tangan yang tercantum pada naskah Final dapat melihat naskah tersebut untuk menandatanganinya walaupun berbeda unit, tetapi tidak dapat mengubahnya. Naskah bertanda tangan dikunci dari perubahan. Pembatalan tanda tangan hanya oleh penanda tangan sendiri atau Super Admin, dengan alasan.
- **Data anggota** dapat dipakai semua pengguna sebagai dropdown nama (No. Anggota terisi otomatis), tetapi hanya Super Admin dan Sekretaris yang dapat mengimpor atau mengubahnya.
- **Minimal satu Super Admin aktif** harus selalu ada. Super Admin tidak dapat menghapus akunnya sendiri.
- **Jejak audit:** masuk/keluar, percobaan gagal, perubahan naskah, disposisi, akun, pengaturan, dan cadangan tercatat di Log Aktivitas.
