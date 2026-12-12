# Macro Studio

<p align="center">
  <img src="assets/aemeath-logo.png" width="96" height="96" alt="Logo Macro Studio">
</p>

<h2 align="center">Macro Studio</h2>
<p align="center">Perekam macro desktop untuk Windows</p>

Macro Studio menangkap gerakan mouse, klik, scroll, dan tombol keyboard pada jendela yang dipilih, lalu menyimpan langkahnya sebagai berkas `.mcr` untuk ditinjau dan diputar ulang.

## Tampilan aplikasi

![Tampilan final Macro Studio](docs/screenshots/macro-studio-final.png)

### Bagian antarmuka

| Bagian | Fungsi |
| --- | --- |
| **Rekam** | Memulai rekaman pada jendela target yang dipilih. Aksi baru muncul di tabel langkah. |
| **Stop, Putar, Jeda** | Menghentikan rekaman, menjalankan macro, atau menjeda dan melanjutkan playback. |
| **Hentikan darurat** | Menghentikan proses rekam atau playback yang sedang aktif. |
| **Buka macro / Simpan** | Membuka dan menyimpan macro dalam format `.mcr`. |
| **Mode mini** | Menampilkan kontrol ringkas. Saat rekam atau playback dimulai, panel mini tampil otomatis dan jendela utama dipulihkan setelah proses selesai. |
| **Jendela target** | Memilih aplikasi yang akan direkam atau menerima playback. Tombol muat ulang memperbarui daftar jendela. Indikator di bawahnya menunjukkan apakah target sedang aktif. |
| **Kecepatan playback** | Memilih kecepatan 0.5×, 1×, 1.5×, 2×, atau nilai lain dari daftar kustom. |
| **Langkah macro** | Meninjau nomor, waktu, aksi, rincian, dan status tiap langkah. Pilih satu atau beberapa baris untuk menghapus langkah. |
| **Status dan log** | Menunjukkan keadaan aplikasi, berkas yang dibuka, dan catatan proses terbaru. |

Menu **Berkas** berisi perintah rekaman baru, buka, simpan, dan keluar. Menu **Pengaturan** digunakan untuk mengubah shortcut serta jumlah pengulangan playback.

## Cara menggunakan

1. Buka `MacroStudio.exe`.
2. Pada **Jendela target**, pilih aplikasi yang ingin direkam. Tekan tombol muat ulang bila aplikasinya belum muncul.
3. Tekan **Rekam**. Macro Studio mengaktifkan target; rekaman dimulai setelah target terkonfirmasi aktif.
4. Lakukan aksi pada target, lalu tekan **Stop**.
5. Tinjau daftar langkah. Hapus baris yang tidak diperlukan, lalu tekan **Simpan** untuk menyimpan berkas `.mcr`.
6. Pilih kecepatan dan jumlah pengulangan, lalu tekan **Putar** untuk menjalankan macro.

Saat playback, aplikasi berusaha menjaga jendela target tetap aktif. Jika fokus berpindah, Macro Studio akan mencoba mengaktifkan kembali target sebelum mengirim langkah selanjutnya. Aplikasi lain dapat terganggu selama playback; hentikan macro sebelum menggunakannya.

## Shortcut awal

| Aksi | Shortcut |
| --- | --- |
| Rekam | `Ctrl+Alt+R` |
| Stop | `Ctrl+Alt+T` |
| Putar | `Ctrl+Alt+P` |
| Jeda / lanjut | `Ctrl+Alt+J` |
| Simpan | `Ctrl+Alt+S` |
| Hentikan darurat | `Ctrl+Shift+F12` |

Shortcut bisa dikustomisasi langsung: buka **Pengaturan → Shortcut & playback**, klik kolom aksi, lalu tekan kombinasi tombol yang diinginkan (modifier seperti `Ctrl`, `Alt`, atau `Shift` harus disertakan). Kombinasi yang sama akan ditolak. Jumlah putaran `1–100` menjalankan macro sebanyak angka tersebut; nilai `0` mengulang tanpa batas sampai dihentikan.

## Unduh dan build

- Jalankan aplikasi dari [dist/MacroStudio.exe](dist/MacroStudio.exe). EXE ini dapat dijalankan tanpa memasang Python.
- Untuk menjalankan dari source, buka `Jalankan.bat`. Saat pertama dijalankan, skrip menyiapkan Python dan dependensi yang diperlukan.
- Untuk membuat EXE, jalankan `Build-EXE.bat`. Hasil build ditulis ke `dist/MacroStudio.exe`.

## Format macro

Macro disimpan sebagai data langkah di berkas `.mcr`, bukan sebagai program yang dapat dieksekusi. Saat membuka berkas, aplikasi memeriksa format, tipe aksi, waktu, tombol, koordinat, ukuran, dan checksum. Berkas yang rusak atau tidak sesuai format akan ditolak.

Impor Jitbit `.mcr` berbasis teks tersedia untuk gerakan mouse, klik kiri, dan tombol keyboard yang didukung. Macro hasil impor menggunakan koordinat layar; posisikan jendela target seperti saat macro dibuat. Berkas sumber impor tidak ditimpa ketika hasilnya disimpan.

## Keamanan

Macro dapat mengirim tombol dan klik seperti pengguna. Tinjau langkah sebelum playback, gunakan hanya berkas dari sumber tepercaya, dan jangan merekam kata sandi atau data pribadi. Checksum mendeteksi perubahan atau kerusakan berkas, tetapi tidak mengenkripsi isi dan tidak membuktikan siapa pembuatnya. Macro Studio tidak mengirim input ke proses tersembunyi dan tidak mencoba melewati anti-cheat atau batas keamanan Windows.
