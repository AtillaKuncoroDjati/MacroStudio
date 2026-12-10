# Macro Studio

Perekam macro desktop Windows dengan daftar langkah yang bisa ditinjau sebelum diputar. Versi rilis dikemas sebagai satu file EXE dengan ikon dan logo Macro Studio.

## Fitur

- Rekam gerakan mouse, klik, scroll, dan tombol keyboard.
- Pilih jendela target dan lihat status fokusnya secara langsung.
- Rekaman otomatis memfokuskan target. Jika Windows tidak mengizinkannya, aplikasi membatalkan proses dan menjelaskan alasannya.
- Playback menjaga jendela target tetap aktif. Jika fokus berpindah, aplikasi mencoba mengaktifkan target lagi dan menunggu sebelum mengirim langkah berikutnya.
- Playback berhenti jika target ditutup atau aksi mouse berada di luar batas jendela target.
- Jeda, lanjutkan, ubah kecepatan, hapus langkah, atau hentikan segera.
- Mode Mini untuk kontrol ringkas.
- Shortcut global dan jumlah putaran dapat diatur di **Pengaturan → Shortcut & playback**.
- Putaran playback bisa diatur dari 1 sampai 100 kali. Nilai 0 mengulang terus hingga tombol Stop atau shortcut Stop ditekan.
- Saat rekam atau playback dimulai, jendela utama masuk ke panel kontrol mini yang mengambang. Panel menunjukkan status, progress, dan nomor putaran; jendela utama dipulihkan setelah proses selesai.
- Ukuran awal jendela menyesuaikan ruang layar agar area log dan kontrol bawah tetap terlihat tanpa harus memaksimalkan aplikasi.
- Simpan macro sebagai `.mcr`. File berisi data langkah, bukan program yang dapat dieksekusi. Saat dibuka, format, tipe aksi, waktu, tombol, koordinat, ukuran file, dan checksum diperiksa.
- Impor macro Jitbit `.mcr` berbasis teks untuk gerakan mouse, klik kiri, dan tombol keyboard yang didukung. Macro impor memakai koordinat layar; atur jendela target pada posisi yang sama sebelum playback. Macro sumber tidak ditimpa saat disimpan.

Shortcut awal: Rekam `Ctrl+Alt+R`, Stop `Ctrl+Alt+T`, Putar `Ctrl+Alt+P`, Jeda `Ctrl+Alt+J`, Simpan `Ctrl+Alt+S`, Stop darurat `Ctrl+Shift+F12`.

## Menjalankan

Klik dua kali `Jalankan.bat`. Saat pertama kali dibuka, aplikasi menyiapkan Python dan memasang dependensi yang diperlukan.

## Membuat EXE

Klik dua kali `Build-EXE.bat`. Hasil rilis satu file ada di `dist\MacroStudio-2.0.16.exe` dan dapat dijalankan tanpa memasang Python.

## Alur penggunaan

1. Klik **Muat ulang**, lalu pilih jendela yang ingin dikendalikan.
2. Klik **Rekam**. Macro Studio mengaktifkan jendela target dan mulai merekam setelah status target terkonfirmasi.
3. Lakukan langkah yang diperlukan di aplikasi target, lalu tekan **Stop**.
4. Periksa daftar langkah, simpan sebagai `.mcr`, lalu tekan **Putar**.
5. Atur pengulangan dari **Pengaturan**: `1–100` untuk jumlah putaran tertentu, atau `0` untuk mengulang tanpa batas. Tekan Stop untuk mengakhiri pengulangan tanpa batas.
6. Selama playback, jendela target akan diaktifkan kembali jika fokus berpindah. Ini membuat aplikasi lain sulit digunakan sampai playback dihentikan. Jangan merekam kredensial atau data sensitif.

## Catatan keamanan

Checksum `.mcr` mendeteksi file yang rusak atau berubah; checksum tidak mengenkripsi atau membuktikan siapa pembuat file. Buka hanya file dari sumber tepercaya. Macro dapat menekan tombol dan melakukan klik seperti pengguna, jadi tinjau daftar langkah sebelum diputar. Aplikasi tidak mengirim input khusus ke proses tersembunyi dan tidak mencoba melewati anti-cheat atau batas keamanan Windows.
