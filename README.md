# NEXUS GMAIL SENDER

Kirim email dan lampiran dari terminal Ubuntu melalui Gmail API resmi (OAuth 2.0).
Password Gmail tidak pernah diminta, dan email hanya terkirim setelah Anda menjawab `ya`.

![Panel pengiriman email](docs/images/07-mengirim.png)

- Banyak penerima, CC, BCC, pesan teks atau HTML
- Pemindai file dengan filter ekstensi, nama, dan ukuran
- Preview dan konfirmasi sebelum setiap pengiriman
- Pengiriman dilanjutkan saat jaringan putus, tanpa email ganda
- Riwayat pengiriman tanpa menyimpan isi email
- Login bisa dilakukan lewat SSH

> Proyek ini tidak berafiliasi dengan Google. Semua data pada gambar adalah contoh.

**Daftar isi:** [Instalasi](#1-instalasi) · [Google Cloud](#2-siapkan-google-cloud) ·
[Login](#3-login) · [Kirim email](#4-kirim-email) · [Riwayat](#5-riwayat) ·
[Perintah](#daftar-perintah) · [Masalah umum](#masalah-umum) · [Keamanan](#keamanan-dan-data) ·
[Pengembangan](#pengembangan) · [Lisensi](#lisensi)

## 1. Instalasi

Butuh Ubuntu dengan Python 3.10 atau lebih baru.

```bash
sudo apt install git python3 python3-venv
git clone https://github.com/januarplus62/nexus-gmail-sender.git
cd nexus-gmail-sender
./install.sh
```

Installer membuat `.venv` di folder ini dan perintah `~/.local/bin/kirim`, tanpa sudo.
Jika folder dipindah, jalankan `./install.sh` lagi.

Periksa hasilnya:

```bash
kirim gmail --check
```

## 2. Siapkan Google Cloud

Setiap pengguna memakai OAuth client miliknya sendiri. Langkah ini cukup sekali dan gratis.

1. **Buat project.** Buka <https://console.cloud.google.com/>, klik pemilih project di kiri atas,
   lalu **New Project**. Pastikan project itu yang terpilih.
2. **Aktifkan Gmail API.** Buka
   <https://console.cloud.google.com/apis/library/gmail.googleapis.com>, lalu klik **Enable**.
3. **Isi identitas aplikasi.** Buka <https://console.cloud.google.com/auth/overview>, klik
   **Get started**, isi nama aplikasi dan email, lalu pilih Audience **External**. Jangan memakai
   kata "Google" atau "Gmail" pada nama aplikasi.
4. **Daftarkan akun pengirim.** Buka <https://console.cloud.google.com/auth/audience>, lalu
   **Test users > Add users**, dan masukkan alamat Gmail yang akan dipakai mengirim.
5. **Buat client.** Buka <https://console.cloud.google.com/auth/clients>, klik **Create client**,
   pilih **Desktop app**, lalu **Create**.
6. **Unduh JSON** saat itu juga. File ini rahasia: jangan dibagikan atau di-commit.

Ringkasannya juga tersedia di terminal:

![Panduan Google Cloud di terminal](docs/images/01-panduan-google-cloud.png)

## 3. Login

Pasang file JSON tadi, lalu login:

```bash
kirim gmail --setup ~/Downloads/client_secret_xxx.json
kirim gmail --login
```

**Di komputer dengan layar**, browser terbuka sendiri. Pilih akun, centang izin mengirim email, lalu
klik **Continue**.

**Lewat SSH** (atau dengan `--no-browser`), login dilakukan dari browser laptop atau HP:

![Login dari perangkat lain](docs/images/02-login.png)

1. Buka alamat `https://accounts.google.com/...` yang tampil di browser perangkat Anda.
2. Pilih akun, centang izin mengirim email, lalu **Continue**.
3. Browser menampilkan halaman "tidak dapat dijangkau". Ini normal.
4. Salin seluruh alamat `http://127.0.0.1:53682/?...` dari address bar, lalu tempel ke terminal.

Alamat hasil itu memuat kode login, jadi jangan dibagikan. Jika muncul "Google hasn't verified this
app", itu karena aplikasi memakai OAuth client buatan Anda sendiri yang belum diverifikasi Google.

Login selesai jika muncul panel ini:

![Login berhasil](docs/images/03-login-berhasil.png)

## 4. Kirim email

### Lewat menu

```bash
kirim gmail
```

![Dashboard](docs/images/04-dashboard.png)

Pilih `1`, lalu ikuti pertanyaannya. Isi pesan diakhiri dengan satu baris berisi titik (`.`).

### Lewat perintah

```bash
# Paling sederhana; subject, pesan, dan file akan ditanyakan
kirim gmail --to ayu@example.com

# Lengkap dengan lampiran
kirim gmail --to "Ayu <ayu@example.com>" --subject "Laporan" --message "Terlampir" --file a.pdf b.xlsx

# Pilih file dari folder dan seluruh subfoldernya
kirim gmail --to ayu@example.com --scan-folder ~/Documents --ext pdf,xlsx --max-size 5MB

# Pesan HTML tanpa lampiran
kirim gmail --to ayu@example.com --subject Info --html --message-file surat.html --no-attachment
```

### Memilih file

Ketik nomor file, misalnya `1,2` atau `1,3-5`, atau `semua`:

![Memilih file](docs/images/05-pilih-file.png)

### Preview dan konfirmasi

Periksa penerima, isi, dan lampiran. Hanya jawaban `ya` atau `y` yang mengirim email:

![Preview dan konfirmasi](docs/images/06-preview.png)

### Hasil

![Email terkirim](docs/images/08-terkirim.png)

- **BERHASIL**: Gmail menerima email dan memberi message ID. Ini bukan bukti email sampai di kotak
  masuk; alamat yang salah akan menghasilkan email pantulan.
- **GAGAL**: email tidak terkirim.
- **TIDAK PASTI**: koneksi putus di akhir. Periksa folder Terkirim sebelum mengirim ulang.

## 5. Riwayat

```bash
kirim gmail --history
```

![Riwayat pengiriman](docs/images/09-riwayat.png)

## Daftar perintah

| Perintah | Fungsi |
|---|---|
| `kirim gmail` | Buka dashboard |
| `--setup FILE` / `--setup-guide` | Pasang OAuth client / tampilkan panduan |
| `--login` / `--logout` | Login atau tambah akun / cabut izin dan hapus token |
| `--accounts` / `--switch EMAIL` | Daftar akun / ganti akun aktif |
| `--to`, `--cc`, `--bcc`, `--name` | Penerima |
| `--subject`, `--message`, `--message-file`, `--html` | Isi email |
| `--file`, `--folder`, `--scan-folder`, `--all` | Lampiran |
| `--ext`, `--filter-name`, `--min-size`, `--max-size` | Filter file |
| `--dry-run` | Preview tanpa mengirim |
| `--history` / `--clear-history` | Lihat / hapus riwayat |
| `--check` | Periksa instalasi |

Seluruh opsi: `kirim gmail --help`.

## Batasan

| Hal | Nilai |
|---|---|
| Total lampiran | 25 MB; di atas 18 MB muncul peringatan karena server selain Gmail bisa menolak |
| Penerima per email | 50 |
| Penerima per 24 jam | 400 (batas akun Gmail pribadi sekitar 500) |
| Jeda antar pengiriman | 5 detik |

Format: PDF, DOC, DOCX, XLS, XLSX, CSV, TXT, ZIP, RAR, PNG, JPG, JPEG, MP4, MP3, JSON.

## Masalah umum

| Masalah | Solusi |
|---|---|
| `kirim: command not found` | Buka terminal baru, atau tambahkan `~/.local/bin` ke `PATH` |
| `Error 403: access_denied` | Tambahkan akun Anda di **Audience > Test users** |
| "Gmail API belum diaktifkan" | Klik **Enable** pada langkah 2.2, tunggu beberapa menit |
| "Izin mengirim email tidak dicentang" | Ulangi login dan centang izinnya |
| Login kedaluwarsa setiap 7 hari | Berlaku selama status aplikasi "Testing". Login ulang, atau klik **Publish app** di halaman Audience lalu login lagi |
| **Publish app** tidak bisa diklik | Lengkapi halaman **Branding** terlebih dahulu |

## Keamanan dan data

| Isi | Lokasi | Permission |
|---|---|---|
| OAuth client dan token | `~/.config/nexus-gmail-sender/` | 0600, folder 0700 |
| Riwayat, termasuk alamat dan subject | `~/.local/share/nexus-gmail-sender/history.db` | 0600 |
| Log (token disensor) | `logs/nexus.log` | 0600 |

- Izin yang diminta hanya mengirim email (`gmail.send`) dan melihat alamat akun. Kotak masuk tidak
  dapat dibaca.
- Kredensial dan riwayat disimpan di luar folder proyek, dan `.gitignore` menolak file sejenis.
- Token tidak dienkripsi; perlindungannya adalah permission file.
- Isi file dicocokkan dengan ekstensinya. Program, DOCX/XLSX bermakro, dan ZIP berisi file executable
  ditolak. Isi arsip RAR dan arsip di dalam ZIP tidak diperiksa.
- Pemindaian melewati symlink, file tersembunyi, file kredensial, dan milik pengguna lain. Direktori
  sistem tidak dapat dipindai.

Jika file JSON OAuth terlanjur tersebar, hapus client itu di Google Cloud dan buat yang baru.

## Pengembangan

```bash
.venv/bin/python -m unittest
```

Tes memakai server Google tiruan di localhost dan folder data sementara, sehingga tidak mengirim email
dan tidak menyentuh data Anda.

## Hapus instalasi

```bash
./uninstall.sh
```

## Lisensi

[MIT](LICENSE). Bebas dipakai, diubah, dan disebarkan dengan menyertakan teks lisensinya.
