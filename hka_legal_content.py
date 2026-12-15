"""Isi dokumen resmi HKA Fragment. Disusun dari audit kode sumber (hka_server.py, HkaFragment.html, hka-app.js, hka-roblox.js, hka-media.js, hka-tier.js, hka-donate.js).

Format: markdown ringan (lihat hka_legal.render). Token {ENTITY}, {EMAIL}, dll. diisi dari env; bila kosong tampil sebagai penanda.
Hal yang tidak dapat dibuktikan dari kode sengaja tidak diklaim.
"""

DOCS_BODY = r"""
## Pengenalan
HKA Fragment adalah editor kode dan terminal berbasis browser dalam satu halaman. Berkas dapat disimpan di perangkat tanpa akun, atau disimpan di server HKA bila kamu masuk dengan akun. Aplikasi juga menyediakan Asisten AI, mode Roblox yang menjalankan skrip Luau di browser, dan paket Free atau Pro.
Dokumentasi ini disusun dari kode sumber HKA Fragment versi 0.3 (sesuai layar Pengaturan, bagian Tentang). Fitur yang dijelaskan adalah fitur yang ada di kode sumber pada tanggal pembaruan di atas.
> Beberapa fitur hanya tersedia bila pengelola server mengaktifkan dan mengonfigurasinya: masuk dengan akun (Firebase dan Discord), pengiriman email, passkey, pembayaran Pro (Midtrans), trial GPT-6.2 Sol, HKA Code, Host (terminal server), dan GitHub Copilot. Bila fitur tersebut belum aktif, aplikasi menampilkan pesan kesalahan yang menjelaskan penyebabnya.
### Kemampuan utama
- Editor kode dengan banyak tab, pencarian di berkas dan di semua berkas, loncat ke baris, dan pemeriksaan kode.
- 421 jenis berkas dalam 20 kategori, masing-masing dengan ikon dan label sendiri.
- Menjalankan berkas langsung di browser: pratinjau HTML, JavaScript, dan Python (lewat Pyodide).
- Mode Roblox: interpreter Luau, Explorer, Output, dan viewport 3D tanpa Roblox Studio.
- Terminal di browser untuk perintah terkontrol.
- Penyimpanan lokal di browser, penyimpanan akun di server, impor dan ekspor ZIP.
- Asisten AI dengan 13 pilihan penyedia, 7 identitas agent, mode Agent yang dapat membaca dan mengubah berkas, serta persona dan memori.
- Lampiran gambar, video, audio, PDF, dan ZIP untuk AI.
- Keamanan akun: 2FA (TOTP), kode pemulihan, passkey, dan daftar perangkat.
- Paket Free dan Pro, riwayat versi, backup, dan banner akun untuk Pro.
- Antarmuka dalam Bahasa Indonesia, English, Español, dan 日本語.

## Memulai
Buka aplikasi di browser. Kamu tidak perlu masuk untuk mulai menulis kode. Layar Beranda menampilkan pintasan berikut:
- **Buka dari perangkat**: membuka berkas atau folder dari perangkatmu (bergantung dukungan browser).
- **Mulai dengan jenis berkas**: membuat berkas baru dari templat jenis tertentu.
- **Terbaru**: daftar berkas yang baru dibuka.
- **Uji berkas besar**: membuat berkas log 100.000 baris untuk menguji kelancaran scroll dan edit.
- **Buka terminal** dan **Buka asisten**.
Navigasi utama berisi **Beranda**, **Editor**, **Cari**, **Terminal**, **Tier**, **Roblox**, **Donasi**, dan **Pengaturan**.
Aplikasi juga membuka halaman langsung dari alamat; daftar alamatnya ada di bagian [Alamat halaman](#alamat-halaman).

## Registrasi dan login
### Registrasi
Pendaftaran hanya dapat dilakukan lewat penyedia sosial: **Google, GitHub, Apple, atau Microsoft** (lewat Firebase Authentication) dan **Discord** (lewat alur OAuth yang dijalankan server HKA sendiri; aktif bila pengelola mengisi `HKA_DISCORD_ID` dan `HKA_DISCORD_SECRET`). Pilih tab **Daftar**, lalu pilih penyedia. Tidak ada pendaftaran langsung memakai email dan kata sandi.
Setelah daftar, layar **Profil** meminta nama, username, dan kata sandi; tombol **Lewati** tersedia. Akun yang belum memiliki kata sandi kemudian diminta **Buat kata sandi** satu kali lewat layar khusus sebelum aplikasi dipakai (tombol **Keluar** tersedia). Kewajiban ini ditegakkan oleh aplikasi di browser, bukan oleh server.
### Login
- Lewat penyedia sosial yang sama dengan saat mendaftar.
- Lewat username atau email dan kata sandi, setelah kata sandi dibuat.
- Lewat passkey, bila kamu sudah mendaftarkannya (lihat [Keamanan akun](#keamanan-akun)).
- **Lupa kata sandi**: server mengirim kode sekali pakai ke emailmu, lalu kamu membuat kata sandi baru. Ini hanya berjalan bila pengelola sudah mengatur pengiriman email.
- **Lanjut tanpa masuk** memakai aplikasi dalam mode tamu: berkas hanya ada di browser ini dan fitur AI tidak tersedia.
Bila 2FA akunmu aktif, setelah langkah di atas aplikasi meminta kode dari aplikasi autentikator, kode pemulihan, atau passkey. Langkah ini harus selesai dalam 5 menit; lewat dari itu kamu perlu masuk ulang.
### Sesi
Setelah login, server memberi token sesi dan menyimpannya di penyimpanan lokal browser. Masa berlaku bawaan 7 hari (pengelola dapat mengubah lewat `HKA_TOKEN_DAYS`). Bila server menilai login berisiko tinggi, token yang diterbitkan hanya berlaku 24 jam. Tombol **Keluar** menghapus token dari perangkat. Percobaan login yang gagal dibatasi; bila terlalu banyak, aplikasi menampilkan waktu tunggu.
Bila kamu masuk dengan penyedia berbeda memakai email yang sama dan terverifikasi (termasuk Discord), akun dapat dihubungkan ke akun HKA yang sudah ada.

## Keamanan akun
Buka **Pengaturan**, lalu tekan **Keamanan akun (2FA, passkey)**. Halaman ini juga bisa dibuka langsung lewat `/settings/security`.
- **2FA (TOTP)**: aktifkan dengan memindai kode di aplikasi autentikator lalu memasukkan kode enam angka untuk konfirmasi. Secara bawaan server mewajibkan 2FA untuk semua akun (`HKA_MFA_REQUIRED`).
- **Fitur yang menunggu 2FA**: Asisten AI, Terminal, dan Roblox baru terbuka setelah 2FA aktif. Bila belum, server menjawab "Aktifkan 2FA dulu". Daftar fitur ini diatur lewat `HKA_MFA_FEATURES`.
- **Kode pemulihan**: 10 kode sekali pakai, tiap kode 10 karakter. Server hanya menyimpan hash-nya, jadi simpan kodenya sendiri. Kode dapat dibuat ulang dari halaman ini.
- **Passkey**: maksimal 5 per akun. Hanya passkey ES256 yang didukung dan harus diverifikasi dengan biometrik atau PIN. Fitur ini butuh paket `cryptography` di server.
- **Perangkat**: setiap login tercatat per perangkat. Kamu dapat mencabut perangkat dari halaman Keamanan akun.
- **Penilaian risiko**: server menilai login dari perangkat baru, jaringan yang belum pernah dipakai, dan percobaan gagal belakangan ini. Login berisiko tinggi mendapat sesi 24 jam.
- **Email notifikasi**: bila pengiriman email aktif, server dapat mengirim peringatan login dari perangkat baru. Pengiriman dibatasi per jam, per hari, dan per bulan (`HKA_MAIL_HOURLY`, `HKA_MAIL_DAILY`, `HKA_MAIL_MONTHLY`).
>! Kode pemulihan adalah jalan terakhir bila aplikasi autentikatormu hilang. Pengelola tidak dapat membacanya. Penjelasan teknis ada di [Kebijakan Keamanan](/security).

## Pengelolaan akun
Buka **Pengaturan**, bagian **Akun**.
- **Nama tampilan**: maksimal 60 karakter.
- **Foto profil**: gambar JPEG, PNG, atau WebP dengan ukuran data maksimal 150.000 karakter. Tombol **Hapus** menghapus foto.
- **Username**: 3 sampai 20 karakter, hanya huruf kecil, angka, titik, dan garis bawah, dan harus unik.
- **Email**: mengganti email butuh kode 2FA dan kode yang dikirim ke email baru. Email yang sudah dipakai akun lain ditolak.
- **Kata sandi**: minimal 8 karakter dan memuat angka, huruf besar, huruf kecil, dan karakter spesial. Meter kekuatan menilai panjang, ragam karakter, pengulangan, deretan tombol berdekatan seperti `qwer`, dan kata umum, termasuk yang disamarkan dengan `@` atau `0`. Setiap kolom kata sandi punya tombol lihat dan sembunyikan. Mengganti kata sandi dibatasi 5 percobaan per 15 menit. Kata sandi disimpan sebagai hasil hash (lihat [Kebijakan Keamanan](/security)).
- **Banner akun** (khusus Pro): gambar JPEG, PNG, WebP, GIF, atau video WebM dan MP4. Ukuran maksimum bawaan 6 MB (`HKA_BANNER_MAX_MB`). Posisinya dapat digeser dan banner dapat dihapus.
>! Saat ini aplikasi belum menyediakan fitur hapus akun mandiri. Permintaan penghapusan akun diajukan ke {EMAIL_PRIVACY}. Lihat [Ketentuan Penggunaan](/terms) dan [Kebijakan Privasi](/privacy).

## Paket Free dan Pro
Halaman paket dibuka dari tombol **Tier** di navigasi, dari **Pengaturan**, atau lewat `/settings/tier`. Angka di bawah adalah nilai bawaan server dan dapat diubah pengelola.
| | Free | Pro |
|---|---|---|
| Pesan AI per minggu | 200 | 1.000 |
| Penyimpanan akun | sekitar 100 MB | 1 GiB |
| Ekspor proyek | 3 per bulan | Tanpa batas |
| Penyedia AI lewat server HKA | ChatGPT, Claude, Gemini, DeepSeek, Qwen | Semua penyedia, termasuk GitHub Copilot |
| Parameter lanjutan AI | Dibuang oleh server | Diteruskan apa adanya |
| Token keluaran maksimum | 8.192 | Sesuai permintaan |
| Antrean AI | Setelah Pro | Didahulukan |
| Riwayat versi dan backup | Tidak ada | Ada |
| Banner akun | Tidak ada | Ada |
| Dukungan | Biasa | Didahulukan |
Jatah pesan AI dihitung per minggu dan direset Senin pukul 00.00 WIB. Satu pesan dihitung sekali walau diulang dengan ID pesan yang sama. Parameter lanjutan yang dibuang di Free mencakup temperature, top_p, top_k, penalti, seed, dan pengaturan reasoning.
Harga bawaan Pro Rp25.000 untuk 30 hari (`HKA_PRO_PRICE` dan `HKA_PRO_DAYS`). Pembayaran lewat Midtrans Snap dan hanya aktif bila pengelola mengisi `MIDTRANS_SERVER_KEY`; metode yang tampil mengikuti `MIDTRANS_PAYMENTS`. Membuat transaksi dibatasi 8 kali per jam. Status Pro menampilkan tanggal aktif sampai. Akun administrator tampil sebagai Pro tanpa batas waktu.
### Riwayat versi (Pro)
Server menyimpan snapshot berkas teks dengan jeda minimal 120 detik antar snapshot, hingga 30 versi per berkas dan 100 MB total riwayat per akun. Kamu dapat melihat daftar versi dan memulihkan salah satunya.
### Backup (Pro)
Backup menyimpan berkas teks dan folder proyek sebagai ZIP di server. Server menyimpan 5 backup terbaru dengan batas 200 MB teks per backup. Kamu dapat membuat, memulihkan, mengunduh, dan menghapus backup. Membuat backup dibatasi 6 kali per jam.
### Dukungan
Laporan masalah dikirim dari aplikasi, maksimal 5 per jam. Laporan dari akun Pro ditangani lebih dulu.

## Berkas dan proyek
HKA Fragment tidak memiliki entitas "proyek" terpisah. Proyek dibuat dari folder dan berkas di ruang kerja yang berada di jalur `/home/user/`.
- **Berkas baru**: ketik nama (mis. `contoh.js`) lalu tekan tombol tambah. Nama yang kosong tidak dibuat.
- **Tarik berkas** atau unggah dari perangkat; **Impor folder (tanpa sinkron)** memasukkan folder tanpa mengirimnya ke server.
- **Ganti nama**, **Duplikat**, **Hapus berkas**, dan **Hapus dari riwayat** tersedia di menu berkas.
- **Simpan otomatis ke disk** (bila browser mendukung akses disk) menulis perubahan ke berkas di perangkatmu.
- **Ekspor semua berkas** mengunduh seluruh berkas sebagai ZIP. Di paket Free, ekspor dibatasi 3 kali per bulan.
### ZIP
Mengekstrak ZIP hanya untuk akun yang sudah masuk. Berkas teks kecil disimpan langsung, sedangkan berkas besar dan biner dialirkan ke penyimpanan akun. Ekstraksi memakai beberapa pekerja sekaligus. Tanpa akun, impor hanya menerima berkas teks; bila tidak ada berkas teks, aplikasi memberi tahu bahwa gambar dan video butuh akun.
### Penyimpanan
- Tanpa login, berkas tersimpan di browser ini. **Hapus semua data lokal** menghapus berkas dan pengaturan di perangkat.
- Dengan login, berkas disinkronkan ke server. Kuota bawaan sekitar 100 MB untuk Free dan 1 GiB untuk Pro (dapat diubah pengelola). Berkas teks dapat sampai 8 MB; berkas yang lebih besar, biner, gambar, dan ZIP disimpan sebagai berkas di disk server.
- Jalur berkas harus berada di `/home/user/`, maksimal 300 karakter, tanpa `..` dan tanpa karakter `" < > | \` atau karakter kontrol.
### Pratinjau
Gambar, video, dan audio dibuka di panel pratinjau. Video diputar otomatis tanpa suara dan berulang; audio memakai kontrol biasa.

## Jenis berkas
Aplikasi mengenali 421 jenis berkas dalam 20 kategori. Tiap jenis punya ikon dan label di daftar berkas.
| Kategori | Jumlah |
|---|---|
| Bahasa pemrograman | 103 |
| Web dan markup | 41 |
| Data dan konfigurasi | 26 |
| Layanan dan DevOps | 36 |
| API, skema, dan protokol | 14 |
| Database dan query | 8 |
| Game dan engine | 39 |
| Grafis dan shader | 8 |
| WebAssembly dan blockchain | 7 |
| Sistem dan skrip | 8 |
| Dokumen | 2 |
| Office dan PDF | 19 |
| Audio dan musik | 14 |
| Video dan subtitle | 14 |
| Gambar dan desain | 24 |
| Arsip dan kompresi | 8 |
| Ebook dan email | 10 |
| Data biner | 8 |
| Font dan 3D/CAD | 17 |
| Paket dan sains | 15 |
Berkas biner tidak dibuka sebagai teks. Untuk gambar, video, audio, dan arsip, daftar berkas menampilkan thumbnail atau ikon.

## Editor
- Pengaturan di **Pengaturan > Editor**: lebar tab, bungkus baris, nomor baris, simpan otomatis ke disk; ukuran font kode di bagian Tampilan.
- Di editor: **Cari di berkas ini**, **Pergi ke baris**, **Periksa kode** (menandai antara lain indentasi campur tab dan spasi), **Layar penuh**, dan **Pratinjau**.
- Layar **Cari** mencari di berkas ini atau di semua berkas.
- Untuk Python, server menyediakan diagnostik, saran kode, hover, parameter, dan format kode lewat Pyright, Jedi, dan Black. Ketiganya opsional dan hanya aktif bila terpasang di server.
- Di ponsel tersedia tombol bantu **Esc**, **Tab**, dan **Ctrl**.
- Tema Terang atau Gelap dan bahasa antarmuka diatur di bagian **Tampilan**.
### Menjalankan kode
Tombol **Jalankan** menjalankan berkas aktif di browser. HTML tampil di panel Pratinjau, JavaScript berjalan di browser, dan Python berjalan memakai Pyodide v0.26.4 yang diunduh dari jsDelivr saat pertama kali dipakai. Kode berjalan di perangkatmu, bukan di server HKA.

## Mode Roblox
Mode Roblox dibuka dari tombol **Roblox** di navigasi dan menjalankan skrip Luau di browser. Ini simulasi, bukan mesin Roblox: fisika dan jaringan tidak berjalan seperti di Roblox sungguhan. Fitur ini butuh 2FA aktif (lihat [Keamanan akun](#keamanan-akun)).
- **Bahasa**: lexer, parser, dan evaluator Luau. Anotasi tipe dilewati saat dijalankan. Pustaka dasar mencakup pola Lua, `string`, `table`, `math`, `coroutine`, dan `task` dengan scheduler, juga metatable, `Signal`, dan `require`.
- **Model objek**: tipe data, `Enum`, dan `Instance` dengan metode umumnya. Service yang tersedia antara lain `Players`, `ReplicatedStorage`, `ServerScriptService`, `RunService`, `UserInputService`, `TweenService`, `CollectionService`, `ContextActionService`, `DataStoreService`, `HttpService`, `MarketplaceService`, `SoundService`, `MaterialService`, dan `TextChatService`.
- **Raycast** hanya mengenali kotak; bola dan silinder diperlakukan sebagai kotak. `Mouse` hanya berupa stub.
- **Antarmuka**: Explorer pohon objek, editor kode, panel Output, tombol jalankan, dan viewport 3D yang digambar dengan z-buffer perangkat lunak (tanpa WebGL).
- **Proyek**: DataModel dibangun dari pohon proyek. Proyek dapat diekspor dan diimpor, dan tersedia templat lobi untuk memulai.

## Terminal
**Terminal** di browser menjalankan perintah terkontrol terhadap berkas di ruang kerja. Ini bukan shell Linux penuh: tidak ada `apt` dan tidak ada akses root. Aplikasi menyampaikan hal ini di terminal. Terminal butuh 2FA aktif.
### Host (khusus administrator)
Tombol **Host** membuka terminal dan hosting latar belakang di server. Fitur ini hanya aktif bila pengelola mengisi daftar administrator (`HKA_ADMINS`) dan hanya dapat dipakai akun yang terdaftar di sana. Pengguna biasa tidak dapat memakainya. Batas sumber daya bawaan: memori 96 MB, CPU 80%, 32 proses, disk 100 MB, dan 2 aplikasi. Isolasi proses yang kuat hanya aktif bila `bwrap` tersedia di server. Tanpa itu, program berjalan sebagai pengguna OS yang sama dengan server, sehingga fitur ini hanya untuk administrator dan kode tepercaya.

## Integrasi GitHub
- **Masuk dengan GitHub**: GitHub dipakai sebagai penyedia identitas lewat Firebase Authentication. HKA tidak mendapat akses ke repositori.
- **GitHub Copilot sebagai penyedia AI**: khusus paket Pro. Bila modul Copilot aktif di server, kamu menghubungkan akun GitHub lewat alur perangkat di `github.com/login/device`. Token GitHub disimpan di server dan dihapus saat kamu memilih **Putuskan GitHub**. Pemakaian mengikuti kuota akun GitHub milikmu.
- HKA Fragment tidak memiliki klien Git bawaan (tidak ada fitur clone, commit, atau push di antarmuka).

## Asisten AI
Fitur AI khusus akun: kamu harus masuk terlebih dahulu dan 2FA akunmu harus aktif.
### Penyedia dan API key
Penyedia yang tersedia: HKA Code, GitHub Copilot, Kilo Code, ChatGPT (OpenAI), Claude (Anthropic), Gemini (Google), Groq, DeepSeek, Qwen (Alibaba Cloud), Grok, NVIDIA, Mistral, dan **Lainnya** untuk penyedia pihak ketiga yang kompatibel. Kamu mengisi API key dan model milikmu sendiri di **Atur**, lalu memilih model lewat pemilih model yang memiliki kolom **Cari model**. Biaya pemakaian ditagih penyedia ke akunmu. Daftar model OpenAI mencakup GPT-6.3 Astra, flagship terbaru yang dirilis 11 Desember 2026.
Untuk permintaan yang lewat server HKA, paket Free dibatasi pada ChatGPT, Claude, Gemini, DeepSeek, dan Qwen. Penyedia lain meminta paket Pro (lihat [Paket Free dan Pro](#paket-free-dan-pro)).
>! API key yang kamu isi disimpan di browser dan, saat kamu masuk, ikut disinkronkan ke server HKA bersama pengaturan AI lainnya agar tersedia di perangkat lain. Pahami konsekuensinya di [Kebijakan Privasi](/privacy) dan [Kebijakan Keamanan](/security) sebelum mengisi key.
### HKA Code
HKA Code memakai key yang disediakan pengelola, bukan key milikmu. Server memutar beberapa key secara bergiliran. Batas bawaan 20 permintaan per menit untuk tiap key dan 10 permintaan per menit untuk tiap akun; permintaan yang melebihi batas antre sampai 45 detik (`HKA_AGENT_RPM`, `HKA_AGENT_USER_RPM`, `HKA_AGENT_WAIT`).
### Trial GPT-6.2 Sol
Bila diaktifkan pengelola, setiap akun mendapat jatah pesan gratis seumur hidup (bawaan 5 pesan). Pesan dikirim lewat server HKA ke router model. Setelah jatah habis, aplikasi menampilkan peringatan bahwa pemakaian selanjutnya berbayar dan menyarankan model lain atau API key sendiri.
### Mode Agent
Asisten bekerja dalam mode Agent: ia dapat merencanakan, membaca berkas, membuat dan mengubah berkas, dan menjalankan perintah terminal secara bertahap. Di **Pengaturan AI > Agent** kamu memilih identitas **Agent** atau **Umum** (identitas dan gaya bawaan penyedia). Identitas Agent yang tersedia: Codex (OpenAI), Claude Code (Anthropic), AntiGravity (Google), Cline (Groq), DeepSeek Harness (DeepSeek), Qwen Code (Alibaba Cloud), dan HKA Code.
- **Konfirmasi sebelum menjalankan perintah terminal**: Ikut agent, Selalu, atau Tidak.
- **Ubah berkas** dan **Akses kode**: mengatur apakah AI boleh membaca atau mengubah berkas. **Yang boleh dibaca AI** membatasi konteks yang dikirim, mis. Berkas aktif atau Tidak ada.
- Saat agent bekerja, editor dikunci. Terminal dan sorotan perubahan berkas hanya tampil bila layar yang aktif adalah Editor; di layar lain agent tetap bekerja tanpa mengubah tampilan.
- Perintah berisiko (mis. `rm -rf`, `sudo`, `git push`, `git reset --hard`) diblokir atau meminta persetujuan.
- Opsi lain: instruksi tambahan, jumlah pesan riwayat yang dikirim, temperature, maksimum token keluaran, **Persona AI**, dan **Memori**.
- Panduan keahlian (debugging, pengujian, desain antarmuka, komentar kode) dimuat otomatis ke instruksi AI hanya bila relevan dengan permintaanmu.
### Lampiran
Lampiran disiapkan di browser sebelum dikirim ke AI:
| Jenis | Perlakuan |
|---|---|
| Teks dan dokumen | Teks diekstrak |
| Gambar | Diperkecil |
| Video | Dibuat lembar cuplikan (contact sheet) |
| Audio | Diubah ke WAV 16 kHz mono |
| PDF | Teks diekstrak |
| ZIP | Dibaca dengan pembaca ZIP bawaan |
### Pencarian web
Bila kamu memilih penyedia pencarian (mis. Tavily, Brave, Serper) atau fitur pencarian bawaan model, aplikasi memakai key milikmu. Fitur bawaan model ditagih penyedia ke akunmu.
### Latar belakang
Saklar **Lanjut walau pindah aplikasi** (Pengaturan AI) menjalankan permintaan ke penyedia lewat server HKA sehingga jawaban tetap berjalan saat kamu berpindah aplikasi. Saat aktif, permintaan dan API key kamu melewati server HKA. Hasil disimpan sementara di memori server sampai tidak diambil selama 30 menit. Tugas dapat dibatalkan. Langkah agent yang berjalan di browser tetap berhenti selama halaman dibekukan oleh perangkat.
### Saat terjadi kesalahan
Pesan kesalahan menampilkan satu tombol sesuai jenisnya: **Ganti model** (kuota atau saldo habis), **Lanjutkan** (koneksi terputus atau server penyedia sibuk; melanjutkan tanpa mengulang dari awal), atau **Kirim ulang**.

## Donasi
Halaman donasi dibuka dari tombol **Donasi** di navigasi. Halaman ini membuka Saweria dan menampilkan QR Code. Alamatnya dapat diubah pengelola. Donasi bersifat sukarela dan tidak mengubah paket akunmu.

## Alamat halaman
Aplikasi membaca alamat saat dibuka dan langsung menuju halaman yang sesuai.
| Halaman | Alamat yang dikenali |
|---|---|
| Beranda | `/dash`, `/home`, `/beranda` |
| Editor | `/editor`, `/files`, `/berkas`, `/explorer`, `/code` |
| Terminal | `/terminal` |
| Pencarian | `/search`, `/cari` |
| Asisten AI | `/ai`, `/assistant`, `/asisten` |
| Masuk dan daftar | `/login`, `/signin`, `/masuk`, `/signup`, `/register`, `/daftar` |
| Pengaturan | `/settings`, `/setting`, `/pengaturan`, `/account`, `/akun`, `/profile`, `/security`, `/keamanan` |
| Donasi | `/donate`, `/donasi` |
Tautan langsung di dalam Pengaturan: `/settings/security` atau `/settings/keamanan` membuka Keamanan akun, sedangkan `/settings/tier`, `/settings/plan`, atau `/settings/paket` membuka halaman paket.

## Referensi API
Semua jalur berada di bawah `/hka/api` pada server HKA. Alamat dasar dapat diubah lewat `window.HKA_API`. Jalur dengan autentikasi memakai header `Authorization: Bearer <token>` yang diperoleh dari `/google`, `/login`, `/login/2fa`, atau `/passkey/login`.
### Akun dan sesi
| Metode | Jalur | Autentikasi | Fungsi |
|---|---|---|---|
| GET | `/health` | Tidak | Status server dan jenis database |
| GET | `/config` | Tidak | Konfigurasi publik Firebase dan kuota |
| POST | `/google` | ID token Firebase | Menukar ID token Firebase dengan token sesi HKA |
| GET | `/discord/start`, `/discord/cb` | Tidak (alur OAuth Discord) | Memulai dan menyelesaikan login Discord; hasil dikirim ke jendela asal lewat `postMessage` |
| POST | `/login` | Tidak | Login username atau email dan kata sandi |
| POST | `/login/2fa` | Token verifikasi | Menyelesaikan login dengan kode 2FA atau kode pemulihan |
| POST | `/passkey/options`, `/passkey/login` | Tidak | Login dengan passkey |
| POST | `/logout` | Bearer | Keluar |
| GET | `/me` | Bearer | Profil akun saat ini |
| POST | `/profile` | Bearer | Ubah nama, foto, username, kata sandi |
| POST | `/password` | Bearer | Ganti kata sandi |
| POST | `/otp/send`, `/otp/verify` | Tidak | Kirim dan periksa kode sekali pakai lewat email |
| POST | `/password/reset` | Kode sekali pakai | Membuat kata sandi baru |
| POST | `/email/start`, `/email/confirm` | Bearer | Mengganti email dengan kode |
### Keamanan
| Metode | Jalur | Autentikasi | Fungsi |
|---|---|---|---|
| GET | `/security` | Bearer | Status 2FA, passkey, dan perangkat |
| POST | `/security/totp/start`, `/security/totp/confirm` | Bearer | Mengaktifkan 2FA |
| POST | `/security/recovery` | Bearer | Membuat ulang kode pemulihan |
| POST | `/security/device/revoke` | Bearer | Mencabut perangkat |
| POST | `/security/passkey/add`, `/security/passkey/save`, `/security/passkey/delete` | Bearer | Mengelola passkey |
### Berkas dan penyimpanan
| Metode | Jalur | Autentikasi | Fungsi |
|---|---|---|---|
| GET, PUT | `/files` | Bearer | Baca dan simpan berkas teks; PUT juga menghapus berkas |
| GET | `/zip` | Bearer | Unduh semua berkas sebagai ZIP |
| POST | `/dl-ticket` | Bearer | Tiket unduhan |
| GET | `/meta` | Bearer | Daftar berkas biner, folder, pemakaian, dan kuota |
| PUT, GET, DELETE | `/blob` | Bearer | Unggah per potongan, unduh, dan hapus berkas biner |
| POST | `/dir`, `/move` | Bearer | Buat folder; pindah atau ubah nama |
| POST | `/export/use` | Bearer | Mencatat pemakaian ekspor proyek |
### Paket dan fitur Pro
| Metode | Jalur | Autentikasi | Fungsi |
|---|---|---|---|
| GET | `/plans` | Tidak | Harga dan batas paket |
| GET | `/tier` | Bearer | Paket akun, pemakaian AI mingguan, dan batas ekspor |
| POST | `/pay/create` | Bearer | Membuat transaksi Midtrans |
| POST | `/pay/notify` | Midtrans | Pemberitahuan pembayaran dari Midtrans |
| GET | `/pay/check` | Bearer | Memeriksa status pembayaran |
| GET, POST | `/versions`, `/versions/restore` | Bearer (Pro) | Riwayat versi dan pemulihan |
| GET, POST, DELETE | `/backups`, `/backup`, `/backup/restore`, `/backup/download` | Bearer (Pro) | Daftar, membuat, memulihkan, mengunduh, dan menghapus backup |
| GET, PUT, DELETE | `/banner` | Bearer (Pro) | Banner akun; `/banner/pos` (POST) mengatur posisi |
| POST, GET | `/support` | Bearer | Mengirim dan membaca laporan; `/support/all` dan `/support/close` untuk admin |
### AI dan lainnya
| Metode | Jalur | Autentikasi | Fungsi |
|---|---|---|---|
| GET, PUT | `/ai-settings` | Bearer | Baca dan simpan pengaturan AI akun |
| POST | `/ai-proxy` | Bearer | Relay permintaan ke penyedia AI (HTTPS, host publik saja) |
| POST, GET | `/ai-job`, `/ai-job/<id>` | Bearer | Job AI latar belakang: mulai dan ambil hasil |
| POST | `/ai-job/<id>/cancel` | Bearer | Batalkan job AI |
| GET, POST | `/sol/status`, `/sol/chat` | Bearer | Sisa jatah dan percakapan trial GPT-6.2 Sol |
| GET, POST | `/hka/status`, `/hka/chat` | Bearer | Status dan percakapan HKA Code |
| POST | `/lsp/py` | Bearer | Diagnostik, saran, dan format kode Python |
| GET | `/donate/config` | Tidak | Konfigurasi halaman donasi |
Jalur Host (`/host/*`) hanya untuk administrator dan jalur Copilot (`/copilot/*`) hanya ada bila modulnya dipasang. Keduanya tidak dijelaskan lebih jauh di sini.
Batas permintaan: badan permintaan maksimal 64 MB; pengaturan AI maksimal 200.000 karakter; berkas teks maksimal 8 MB.

## Keamanan
Ringkasan: login lewat penyedia identitas terpercaya, 2FA dan passkey, kata sandi disimpan sebagai hash PBKDF2-HMAC-SHA256, token sesi bertanda tangan, dan semua data berkas dipisahkan per akun. Penjelasan lengkap serta batasannya ada di [Kebijakan Keamanan](/security). Pelaporan kerentanan dijelaskan di sana. Larangan penggunaan ada di [Kebijakan Penggunaan Wajar](/acceptable-use).

## Pemecahan masalah
| Gejala atau pesan | Penyebab dan tindakan |
|---|---|
| Firebase belum diatur di server | Pengelola belum mengisi `HKA_FB_API_KEY` dan konfigurasi Firebase. Hubungi pengelola. |
| Terlalu banyak percobaan | Batas percobaan login, kode, atau permintaan tercapai. Tunggu sesuai waktu yang tampil lalu coba lagi. |
| Aktifkan 2FA dulu | Fitur AI, Terminal, dan Roblox butuh 2FA. Aktifkan di Keamanan akun. |
| Kode 2FA salah | Kode kedaluwarsa atau salah ketik. Pastikan jam perangkat akurat, atau pakai kode pemulihan. |
| Sesi verifikasi habis. Masuk ulang. | Langkah 2FA melewati 5 menit. Ulangi login. |
| Maksimal 5 passkey | Hapus satu passkey sebelum menambah yang baru. |
| Passkey belum aktif di server | Paket `cryptography` belum terpasang di server. Hubungi pengelola. |
| Pengiriman email belum diatur di server | Kode email, reset kata sandi, dan ganti email butuh pengaturan email dari pengelola. |
| Layanan email sedang penuh | Batas kirim email server tercapai. Coba lagi nanti. |
| Penyimpanan penuh | Kuota akun habis. Hapus berkas atau ekspor ZIP, upgrade ke Pro, atau minta pengelola menaikkan kuota. |
| Berkas terlalu besar | Berkas teks melebihi 8 MB. Unggah sebagai berkas biner. |
| Jatah pesan AI minggu ini habis | Jatah mingguan terpakai. Tunggu reset Senin pukul 00.00 WIB atau upgrade ke Pro. |
| Provider ini khusus tier Pro | Penyedia tersebut tidak termasuk paket Free. Pilih ChatGPT, Claude, Gemini, DeepSeek, atau Qwen, atau upgrade. |
| Fitur ini khusus tier Pro | Riwayat versi, backup, dan banner butuh Pro. |
| Trial GPT-6.2 Sol habis | Jatah akun sudah terpakai. Pilih model lain atau isi API key sendiri. |
| Trial belum diaktifkan | Pengelola belum mengisi `HKA_SOL_KEY`. |
| Relay server tidak terjangkau | Server HKA tidak dapat dihubungi, belum di-deploy ulang, atau `HKA_ORIGIN` tidak mengizinkan domain ini. |
| Job di server hilang | Server restart atau job kedaluwarsa. Tekan Lanjutkan. |
| Server provider bermasalah (kode 503) | Penyedia AI sedang sibuk. Tekan Lanjutkan atau coba lagi nanti. |
| Discord belum diatur di server | Pengelola belum mengisi `HKA_DISCORD_ID` dan `HKA_DISCORD_SECRET`. |
| Sesi Discord tidak valid atau kedaluwarsa | Jendela login Discord terbuka lebih dari 10 menit. Tutup dan ulangi. |
| Origin tidak diizinkan. Atur HKA_ORIGIN. | Domain aplikasi belum ada di `HKA_ORIGIN` (diperlukan login Discord). |
| Kata sandi harus memuat angka, huruf besar, huruf kecil, dan karakter spesial | Kata sandi belum memenuhi persyaratan. |
| Fitur AI khusus akun | Masuk dulu. Mode tamu tidak dapat memakai AI. |
| `apt` tidak ada | Terminal browser bukan Linux penuh. Gunakan Host (administrator). |

## Batasan yang diketahui
- Belum ada hapus akun mandiri.
- Terminal browser bukan shell Linux; Host hanya untuk administrator.
- Mode Roblox adalah simulasi dan bukan pengganti Roblox Studio.
- Tidak ada klien Git bawaan.
- API key yang disinkronkan tidak dienkripsi tersendiri di aplikasi (lihat Kebijakan Privasi dan Keamanan).
- Tidak ada jaminan ketersediaan layanan (lihat Ketentuan Penggunaan).

## Kontak dan dokumen terkait
Pertanyaan umum: {EMAIL}. Pelindungan data pribadi: {EMAIL_PRIVACY}. Laporan keamanan: {EMAIL_SECURITY}.
Dokumen terkait: [Ketentuan Penggunaan](/terms), [Kebijakan Privasi](/privacy), [Kebijakan Keamanan](/security), dan [Kebijakan Penggunaan Wajar](/acceptable-use).
"""

TERMS_BODY = r"""
## Persetujuan dan ruang lingkup
Ketentuan Penggunaan ini mengatur penggunaan HKA Fragment, yaitu editor kode, terminal, penyimpanan berkas, dan Asisten AI berbasis browser, beserta layanan server pendukungnya (selanjutnya "Layanan"). Layanan dikelola oleh {ENTITY} (selanjutnya "Pengelola"). Alamat Pengelola: {ADDRESS}.
Dengan membuat akun, masuk, atau menggunakan fitur yang memerlukan server, kamu menyatakan telah membaca dan memahami Ketentuan ini, [Kebijakan Privasi](/privacy), [Kebijakan Keamanan](/security), dan [Kebijakan Penggunaan Wajar](/acceptable-use). Bila kamu tidak setuju, hentikan penggunaan Layanan. Memakai editor dalam mode tamu (tanpa masuk) tetap tunduk pada ketentuan yang relevan.
> Pengelola belum mencantumkan identitas hukum, alamat, dan kontak resmi pada dokumen ini bila penanda berwarna masih terlihat. Dokumen ini baru dapat dianggap resmi setelah penanda tersebut dilengkapi.

## Persyaratan akun
- Kamu harus cakap hukum untuk membuat perjanjian. Pengguna yang belum cakap hukum wajib didampingi atau mendapat persetujuan orang tua atau wali. Layanan tidak memverifikasi usia pengguna.
- Akun dibuat lewat akun Google, GitHub, Apple, atau Microsoft (melalui Firebase Authentication) atau akun Discord milikmu. Setelah mendaftar, kamu diminta membuat kata sandi untuk login dengan username.
- Informasi akun yang kamu berikan harus benar dan kamu wajib memperbaruinya bila berubah.
- Kamu bertanggung jawab menjaga kerahasiaan kredensial, perangkat, dan penyedia login yang terhubung ke akunmu, serta atas semua aktivitas yang dilakukan melalui akunmu.
- Satu akun dipakai oleh satu orang. Dilarang membuat banyak akun untuk menghindari batas pemakaian, termasuk jatah trial.
- Segera laporkan dugaan akses tidak sah ke {EMAIL_SECURITY}.

## Layanan yang disediakan
- **Tanpa akun**: editor, terminal browser, dan menjalankan kode di perangkatmu. Berkas tersimpan di browser.
- **Dengan akun**: sinkronisasi berkas ke server, ekspor ZIP, pengaturan AI lintas perangkat, dan fitur AI.
- **Opsional dan bergantung konfigurasi Pengelola**: trial GPT-6.2 Sol, Host (hanya administrator), dan GitHub Copilot.
Layanan masih dalam pengembangan (versi 0.2). Fitur dapat berubah, dibatasi, atau dihentikan sewaktu-waktu.

## Tanggung jawab pengguna
Kamu bertanggung jawab atas konten, kode, dan berkas yang kamu simpan atau jalankan; atas perintah yang kamu setujui untuk dijalankan Asisten AI; atas API key yang kamu masukkan; atas biaya yang ditagih penyedia pihak ketiga; dan atas kepatuhan pada hukum yang berlaku. Kamu juga wajib mematuhi [Kebijakan Penggunaan Wajar](/acceptable-use) dan menyimpan cadangan berkas pentingmu (mis. lewat ekspor ZIP).

## Kepemilikan konten
Kamu tetap memiliki hak atas konten yang kamu buat dan simpan. Pengelola tidak mengklaim kepemilikan atas konten tersebut. Kamu memberi Pengelola izin terbatas, non-eksklusif, dan hanya untuk menyimpan, memproses, mentransmisikan, dan menampilkan konten sebatas yang diperlukan untuk menjalankan fitur yang kamu pilih, termasuk mengirimkannya ke penyedia pihak ketiga yang kamu aktifkan. Kamu menjamin bahwa kamu berhak atas konten yang kamu unggah.

## Hak kekayaan intelektual
Perangkat lunak HKA Fragment, nama, logo, dan antarmukanya dilindungi hak kekayaan intelektual milik Pengelola atau pemegang haknya sesuai UU Nomor 28 Tahun 2014 tentang Hak Cipta dan peraturan lain yang berlaku. Ketentuan ini tidak memberikan lisensi atas hal tersebut selain hak terbatas untuk memakai Layanan. Komponen pihak ketiga (mis. Pyodide, xterm.js, Firebase SDK) tunduk pada lisensi masing-masing.
Output Asisten AI dihasilkan oleh model penyedia pihak ketiga. Hak atas output dan kemungkinan kemiripan dengan karya lain tunduk pada ketentuan penyedia terkait dan hukum yang berlaku. Kamu bertanggung jawab memeriksa output sebelum memakainya.

## Layanan pihak ketiga
Layanan berinteraksi dengan layanan pihak ketiga yang tunduk pada ketentuan dan kebijakan privasi masing-masing, antara lain: Firebase Authentication dan Google (login dan identitas), GitHub, Apple, Microsoft, dan Discord (login), GitHub Copilot, penyedia model AI pilihanmu (OpenAI, Anthropic, Google, Groq, DeepSeek, Alibaba Cloud, atau penyedia lain yang kamu isi), penyedia pencarian web pilihanmu, router model untuk trial GPT-6.2 Sol, jsDelivr dan Google (pengiriman skrip dan komponen), serta penyedia hosting {HOSTING}. Pengelola tidak mengendalikan layanan tersebut dan tidak bertanggung jawab atas ketersediaan, biaya, atau kebijakannya. Penggunaan API key milikmu tunduk pada perjanjianmu dengan penyedia.

## Fitur AI
- Output AI dapat salah, tidak lengkap, tidak aman, atau menyerupai karya lain. Verifikasi sebelum dipakai, terutama sebelum menjalankan perintah atau memasukkannya ke sistem produksi.
- Mode Agent dapat membaca, membuat, mengubah, dan menghapus berkas serta menjalankan perintah terminal atas namamu. Atur konfirmasi di Pengaturan AI dan simpan cadangan.
- Isi pesan, berkas yang kamu izinkan dibaca AI, dan API key dikirim ke penyedia yang kamu pilih. Jangan mengirim data yang tidak berhak kamu bagikan.
- Biaya pemakaian API ditagih penyedia ke akunmu. Trial GPT-6.2 Sol dibatasi per akun dan pemakaian setelah jatah habis bersifat berbayar menurut penyedia.

## Batasan layanan
- Kuota penyimpanan bawaan 100 MB per akun; berkas teks maksimal 8 MB; permintaan maksimal 64 MB.
- Percobaan login dan pendaftaran dibatasi 20 kali per 5 menit per alamat IP.
- Jatah trial GPT-6.2 Sol bawaan 5 pesan per akun seumur hidup (dapat diubah Pengelola).
- Layanan disediakan "sebagaimana adanya" dan "sebagaimana tersedia" tanpa jaminan ketersediaan, kecepatan, bebas gangguan, atau kecocokan untuk tujuan tertentu, sejauh diizinkan hukum. Tidak ada perjanjian tingkat layanan (SLA).
- Pengelola dapat melakukan pemeliharaan, pembaruan, atau menghentikan fitur.

## Pelanggaran
Pelanggaran terhadap Ketentuan ini atau [Kebijakan Penggunaan Wajar](/acceptable-use) termasuk penggunaan yang melanggar hukum, membahayakan keamanan Layanan atau pengguna lain, atau menyalahgunakan sumber daya. Pengelola dapat menyelidiki dugaan pelanggaran dan, bila perlu, bekerja sama dengan pihak berwenang sesuai hukum yang berlaku.

## Penangguhan dan pengakhiran akun
Pengelola dapat membatasi, menangguhkan, atau mengakhiri akses ke akun atau fitur bila ada pelanggaran, risiko keamanan, permintaan sah pihak berwenang, atau penyalahgunaan sumber daya. Bila memungkinkan dan aman, Pengelola akan memberi tahu alasan dan memberi kesempatan menanggapi. Kamu dapat berhenti memakai Layanan kapan saja dan keluar dari akun.

## Penghapusan akun dan data
Kamu dapat menghapus berkas, foto profil, dan memutuskan sambungan GitHub Copilot sendiri di aplikasi, serta menghapus data lokal di browser. Saat ini **belum ada fitur hapus akun mandiri**. Untuk menghapus akun beserta datanya, ajukan permintaan ke {EMAIL_PRIVACY}; Pengelola akan memverifikasi identitasmu dan memprosesnya sesuai [Kebijakan Privasi](/privacy). Ekspor berkasmu sebelum meminta penghapusan karena data yang dihapus tidak dapat dipulihkan.

## Pelindungan data pribadi
Pemrosesan data pribadi dijelaskan di [Kebijakan Privasi](/privacy) dan dilakukan dengan memperhatikan UU Nomor 27 Tahun 2022 tentang Pelindungan Data Pribadi dan peraturan pelaksanaannya.

## Batas tanggung jawab
Sejauh diizinkan hukum yang berlaku, Pengelola tidak bertanggung jawab atas kerugian tidak langsung, kehilangan keuntungan, kehilangan atau kerusakan data atau berkas, biaya API pihak ketiga, gangguan layanan pihak ketiga, atau kerugian akibat output atau tindakan Asisten AI, kecuali kerugian tersebut timbul dari kesengajaan atau kelalaian berat Pengelola. Ketentuan ini tidak membatasi hak pengguna yang menurut peraturan perundang-undangan tidak dapat dikesampingkan, termasuk hak subjek data pribadi.

## Perubahan ketentuan
Pengelola dapat memperbarui Ketentuan ini. Versi terbaru dan tanggal pembaruannya dipublikasikan di halaman ini. Untuk perubahan yang material, Pengelola akan memberi tahu pengguna melalui {NOTIFY}. Penggunaan Layanan setelah perubahan berlaku berarti kamu menerima perubahan tersebut, sejauh diizinkan hukum.

## Hukum yang berlaku dan penyelesaian perselisihan
Ketentuan ini tunduk pada hukum Republik Indonesia. Perselisihan diupayakan diselesaikan secara musyawarah. Bila tidak tercapai, perselisihan diselesaikan melalui {COURT}, tanpa mengurangi hak yang tidak dapat dikesampingkan menurut peraturan perundang-undangan.

## Rujukan peraturan
- Undang-Undang Nomor 27 Tahun 2022 tentang Pelindungan Data Pribadi (Lembaran Negara 2022 Nomor 196, Tambahan Lembaran Negara Nomor 6820) dan Peraturan Pemerintah Nomor 33 Tahun 2026 tentang Peraturan Pelaksanaan UU PDP.
- Undang-Undang Nomor 11 Tahun 2008 tentang Informasi dan Transaksi Elektronik sebagaimana telah diubah dengan UU Nomor 19 Tahun 2016 dan UU Nomor 1 Tahun 2024.
- Peraturan Pemerintah Nomor 71 Tahun 2019 tentang Penyelenggaraan Sistem dan Transaksi Elektronik.
- Peraturan Menteri Komunikasi dan Informatika Nomor 5 Tahun 2020 tentang Penyelenggara Sistem Elektronik Lingkup Privat, sebagaimana diubah dengan Peraturan Menteri Nomor 10 Tahun 2021.
- Undang-Undang Nomor 28 Tahun 2014 tentang Hak Cipta.
Teks resmi dapat diperiksa di [JDIH Komdigi](https://jdih.komdigi.go.id) dan [Peraturan BPK](https://peraturan.bpk.go.id). Nomor tanda daftar PSE Lingkup Privat: {PSE}.

## Kontak
{ENTITY}, {ADDRESS}. Email: {EMAIL}.
"""

PRIVACY_BODY = r"""
## Ruang lingkup dan pengendali data
Kebijakan Privasi ini menjelaskan bagaimana HKA Fragment memproses data pribadi pengguna. Pengendali data pribadi adalah {ENTITY} (alamat: {ADDRESS}). Kontak pelindungan data pribadi: {EMAIL_PRIVACY}. Pejabat atau petugas pelindungan data pribadi: {DPO}.
Kebijakan ini disusun dari audit kode sumber HKA Fragment versi 0.2. Hal yang tidak dapat dibuktikan dari kode (mis. praktik penyedia hosting) dinyatakan sebagai tidak diketahui atau berupa penanda yang harus dilengkapi Pengelola.

## Ringkasan
| Data | Tujuan | Tempat penyimpanan |
|---|---|---|
| Email, nama, foto, ID akun dari penyedia login (termasuk tautan akun) | Membuat dan mengelola akun | Database server |
| Username dan hash kata sandi (opsional) | Login dengan username | Database server |
| Berkas, folder, dan berkas biner | Menyimpan dan menyinkronkan pekerjaanmu | Browser; bila masuk, database dan disk server |
| Pengaturan AI, termasuk API key | Menyinkronkan pengaturan AI lintas perangkat | Browser dan database server |
| Isi percakapan AI | Mendapat jawaban dari penyedia AI | Dikirim ke penyedia; riwayat di browser |
| Token sesi | Menjaga kamu tetap masuk (30 hari) | Penyimpanan lokal browser |
| Alamat IP | Membatasi percobaan login | Memori server sementara; log hosting (lihat di bawah) |

## Data yang dikumpulkan
### Data akun dari penyedia login
Saat masuk dengan Google, GitHub, Apple, atau Microsoft lewat Firebase Authentication, server menerima ID token Firebase, memverifikasinya ke layanan Google, lalu menyimpan: ID akun Firebase, email, nama tampilan, dan foto profil (hanya bila berupa URL HTTPS). Server tidak menyimpan ID token maupun token OAuth penyedia.
Untuk Discord, server HKA menjalankan alur OAuth sendiri dengan cakupan `identify email` dan menerima ID Discord, nama pengguna, nama tampilan, avatar, dan email. Email disimpan hanya bila Discord menandainya terverifikasi. ID Discord disimpan dengan awalan `discord:` dan dicatat pada tabel tautan akun (`hka_links`) agar login berikutnya menuju akun yang sama. Token akses Discord dipakai sekali untuk membaca profil dan tidak disimpan.
### Data yang kamu berikan
- Nama tampilan, foto profil (diunggah sebagai gambar JPEG, PNG, atau WebP), username, dan kata sandi opsional. Kata sandi disimpan hanya sebagai hash PBKDF2-HMAC-SHA256 dengan salt acak.
- Berkas teks dan berkas biner, nama dan jalur berkas, folder, serta waktu pembaruan, saat kamu masuk dan menyinkronkan.
- Pengaturan AI, termasuk pilihan penyedia dan model, persona, memori, dan **API key**.
### Data teknis
- Alamat IP dipakai dalam memori server untuk membatasi percobaan login (20 per 5 menit) dan tidak ditulis ke database HKA. Server web, proxy, dan penyedia hosting dapat mencatat alamat IP dan informasi perangkat di log akses mereka; HKA tidak mengetahui praktik tersebut dan tidak menyimpan agen pengguna atau identitas perangkat di database.
- Penghitung pemakaian trial GPT-6.2 Sol per akun.
- Khusus fitur Host (administrator): log audit berisi waktu, ID pengguna, jenis tindakan, dan keterangan singkat; log program yang dijalankan.
### Data yang tidak dikumpulkan
Aplikasi tidak memasang cookie milik sendiri, tidak memakai pelacak iklan atau analitik, dan tidak mengirim email.

## Penggunaan data dan dasar pemrosesan
Data diproses untuk: menyediakan dan mengamankan akun dan sesi; menyimpan dan menyinkronkan berkas; menjalankan fitur AI sesuai pilihanmu; membatasi penyalahgunaan; menjaga keamanan Layanan; dan memenuhi kewajiban hukum.
Dasar pemrosesan mengacu pada Pasal 20 UU PDP, yaitu persetujuan yang sah secara eksplisit (mis. saat kamu memilih sinkronisasi pengaturan AI atau mengirim isi berkas ke penyedia AI), pemenuhan kewajiban perjanjian dalam penyediaan Layanan, pemenuhan kewajiban hukum, dan kepentingan yang sah (keamanan dan pencegahan penyalahgunaan). Pengelola menetapkan dasar pemrosesan yang tepat untuk setiap kegiatan: {BASIS}.

## Autentikasi pihak ketiga dan OAuth
Login Google, GitHub, Apple, dan Microsoft ditangani oleh Firebase Authentication (Google); login Discord ditangani server HKA lewat OAuth Discord. Masing-masing penyedia memproses data sesuai kebijakan privasinya. HKA hanya memakai identitas yang dikembalikan Firebase dan tidak meminta akses ke repositori, email, atau data lain milikmu di penyedia tersebut. Untuk GitHub Copilot (bila modulnya aktif), kamu menyetujui akses lewat alur perangkat GitHub; token GitHub disimpan di server dan dihapus saat kamu memilih Putuskan GitHub.

## Penyimpanan di browser
Aplikasi memakai penyimpanan lokal browser (localStorage) dengan kunci: `hka` (pengaturan antarmuka, berkas dan folder lokal, tab terbuka), `hka_tok` (token sesi), `hka_ai` (pengaturan AI termasuk API key dan memori), `hka_aic` (60 pesan percakapan AI aktif), `hka_aih` (arsip percakapan AI), `hka_hist` (300 perintah terminal terakhir), `hka_ws` dan `hka_open` (folder kerja dan folder terbuka), serta `hka_hh_auto` (pengaturan Host). Aplikasi tidak memakai cookie sendiri, IndexedDB, atau service worker. Menghapus data situs di browser atau memilih **Hapus semua data lokal** menghapus data ini dari perangkat. Skrip pihak ketiga yang dimuat aplikasi (lihat bagian pihak ketiga) dapat menetapkan penyimpanannya sendiri.

## API key dan data fitur AI
>! **API key yang kamu masukkan disimpan di browser dan, saat kamu masuk, juga disalin ke database server HKA** (kolom pengaturan AI) agar tersedia di perangkat lain. Salinan ini disimpan sebagai teks dalam data pengaturan dan tidak dienkripsi tersendiri oleh aplikasi. Teks di antarmuka yang menyebut key hanya disimpan di perangkat ini perlu diselaraskan oleh Pengelola dengan perilaku ini. Gunakan key dengan batas pemakaian dan hapus key dari Pengaturan AI bila tidak ingin tersimpan; perubahan akan menimpa salinan server pada sinkronisasi berikutnya.
- **Panggilan langsung**: secara bawaan browser mengirim pesan, berkas yang kamu izinkan dibaca AI, dan API key langsung ke penyedia pilihanmu (OpenAI, Anthropic, Google, Groq, DeepSeek, Alibaba Cloud, atau penyedia lain). Penyedia memproses data sesuai kebijakannya, termasuk kemungkinan lintas negara.
- **Relay server**: bila panggilan langsung gagal atau saklar **Lanjut walau pindah aplikasi** aktif, permintaan beserta header otorisasi diteruskan lewat server HKA ke penyedia. Server hanya meneruskan (HTTPS, host publik) dan tidak menyimpan isi permintaan ke database. Untuk job latar belakang, jawaban penyedia ditampung sementara di memori server dan dibuang bila tidak diambil selama 30 menit atau saat dibatalkan.
- **Trial GPT-6.2 Sol**: pesanmu dikirim ke router model pihak ketiga (alamat bawaan `router.bangunweb.com`, dapat diubah Pengelola) memakai key milik Pengelola. Kode HKA tidak menyimpan isi pesan, hanya hitungan jatah.
- **Pencarian web**: bila kamu mengaktifkan penyedia pencarian, kata kunci dikirim ke penyedia tersebut dengan key milikmu. Favicon situs pada sitasi dimuat dari layanan favicon Google sehingga nama domain situs dapat diketahui Google.
- **Riwayat percakapan** (percakapan aktif dan arsipnya) hanya disimpan di browser dan tidak disinkronkan ke server. **Persona AI** dan **Memori** (catatan yang disimpan asisten) ikut tersinkron bersama pengaturan AI.

## Pihak ketiga dan pemrosesan lintas negara
| Pihak | Peran | Data yang dapat diterima |
|---|---|---|
| Google (Firebase Authentication, identitytoolkit) | Verifikasi login | ID token, email, nama, foto, ID akun |
| GitHub, Apple, Microsoft | Penyedia login (dan GitHub Copilot) | Data login menurut kebijakan masing-masing |
| Discord | Penyedia login (OAuth lewat server HKA) | ID, nama, avatar, email terverifikasi; permintaan dari server HKA |
| CDN penyedia login (mis. Discord, Google, GitHub) | Menyajikan foto profil | Alamat IP dan data permintaan browser saat foto dimuat |
| Penyedia model AI pilihanmu | Memproses permintaan AI | Pesan, konteks berkas, API key |
| Router trial GPT-6.2 Sol | Memproses pesan trial | Isi pesan |
| Penyedia pencarian web pilihanmu | Pencarian | Kata kunci, API key |
| jsDelivr, Google (gstatic dan font) | Mengirim skrip dan komponen (Pyodide, xterm.js, Firebase SDK) | Alamat IP dan data permintaan browser |
| {HOSTING} | Hosting dan database | Seluruh data di server, di lokasi {REGION} |
Sebagian pihak ini berada di luar Indonesia. Transfer data pribadi ke luar wilayah Indonesia mengikuti Pasal 56 UU PDP dan peraturan pelaksanaannya. Pengelola wajib memastikan negara tujuan atau perjanjian yang menyertainya memenuhi syarat pelindungan: {TRANSFER}.

## Hosting, database, dan layanan email
Data disimpan di database SQLite (bawaan) atau PostgreSQL (bila `DATABASE_URL` diatur), dan berkas besar di disk server, di {HOSTING} lokasi {REGION}. Bila lokasi server berada di luar Indonesia (saat ini: {REGION}), penyimpanan data di server tersebut juga merupakan transfer data pribadi ke luar wilayah Indonesia. Aplikasi tidak memiliki integrasi pengiriman email; email dari penyedia login hanya dipakai sebagai identitas akun.

## Retensi dan penghapusan
- Tidak ada penghapusan otomatis akun atau berkas. Data akun dan berkas disimpan sampai kamu menghapusnya atau akunmu dihapus atas permintaan.
- Token sesi berlaku 30 hari; setelah itu kamu harus masuk lagi. Token tidak dapat dicabut dari sisi server dalam implementasi saat ini.
- Hasil job AI latar belakang di memori dibuang setelah 30 menit tanpa akses. Penghitung percobaan login hilang saat server restart.
- Berkas yang kamu hapus di aplikasi dihapus dari database; cadangan server (bila ada) disimpan selama {BACKUP}.
- **Belum ada fitur hapus akun mandiri.** Permintaan penghapusan akun diajukan ke {EMAIL_PRIVACY}.

## Keamanan data
Langkah teknis yang diterapkan dijelaskan di [Kebijakan Keamanan](/security), termasuk batasannya. Tidak ada sistem yang sepenuhnya bebas risiko dan Pengelola tidak menjamin keamanan mutlak.

## Hak subjek data pribadi
Sesuai Pasal 5 sampai dengan Pasal 15 UU PDP, kamu berhak antara lain: memperoleh informasi pemrosesan; melengkapi dan memperbarui data; mengakses dan memperoleh salinan; mengakhiri pemrosesan, menghapus, atau memusnahkan data; menarik persetujuan; mengajukan keberatan atas pemrosesan otomatis; menunda atau membatasi pemrosesan; menuntut ganti rugi atas pelanggaran; dan menggunakan serta mengirimkan datamu ke pihak lain.
Cara mengajukan: kirim permohonan ke {EMAIL_PRIVACY} dari email yang terkait akunmu dan jelaskan hak yang kamu gunakan. Pengelola dapat meminta verifikasi identitas dan menanggapi dalam jangka waktu yang ditetapkan peraturan yang berlaku. Sebagian hak dapat kamu laksanakan sendiri di aplikasi: mengubah nama, foto, dan username; mengunduh berkas sebagai ZIP; menghapus berkas dan foto; memutus GitHub; dan menghapus data lokal.

## Pemberitahuan kegagalan pelindungan data pribadi
Bila terjadi kegagalan pelindungan data pribadi, Pengelola akan memberi tahu subjek data terdampak dan pihak berwenang sesuai Pasal 46 UU PDP dan peraturan pelaksanaannya (batas waktu paling lambat 3 x 24 jam menurut UU), memuat data yang terungkap, waktu dan penyebab, serta langkah penanganan.

## Anak
Layanan tidak memverifikasi usia dan tidak ditujukan khusus untuk anak. Pemrosesan data pribadi anak memerlukan persetujuan orang tua atau wali sesuai UU PDP. Bila kamu mengetahui ada data anak yang tersimpan tanpa persetujuan yang sah, hubungi {EMAIL_PRIVACY}.

## Perubahan kebijakan
Pengelola dapat memperbarui Kebijakan Privasi ini. Versi terbaru dan tanggal pembaruannya dipublikasikan di halaman ini. Perubahan material diberitahukan melalui {NOTIFY}.

## Kontak dan pengaduan
Pertanyaan atau pengaduan: {EMAIL_PRIVACY}. Kontak umum: {EMAIL}. Pengelola: {ENTITY}, {ADDRESS}. Kamu juga dapat mengajukan pengaduan kepada otoritas pelindungan data pribadi yang berwenang sesuai peraturan yang berlaku.
Rujukan peraturan: lihat daftar pada [Ketentuan Penggunaan](/terms#rujukan-peraturan).
"""

SECURITY_BODY = r"""
## Komitmen dan batasan klaim
Dokumen ini menjelaskan langkah keamanan yang benar-benar ada di kode sumber HKA Fragment versi 0.2, berikut batasannya. HKA Fragment **belum memiliki** sertifikasi keamanan, audit keamanan independen, atau uji penetrasi yang dapat dirujuk. Pengelola tidak menjamin bahwa Layanan bebas dari celah.

## Keamanan akun dan autentikasi
- Pendaftaran dan login sosial memakai Firebase Authentication (Google, GitHub, Apple, Microsoft). Server memverifikasi ID token ke layanan Google, memastikan token ditujukan ke proyek Firebase yang dikonfigurasi (bila `HKA_FB_PROJECT_ID` diisi), dan hanya menerima akun dari keempat penyedia tersebut. Login Discord memakai alur OAuth yang dijalankan server HKA (lihat bagian OAuth).
- Kata sandi minimal 8 karakter dan wajib memuat angka, huruf besar, huruf kecil, dan karakter spesial (diperiksa di server). Kata sandi disimpan sebagai hash PBKDF2-HMAC-SHA256 dengan 200.000 iterasi dan salt acak 16 byte per akun. Pembandingan hash memakai perbandingan waktu-konstan. Server tidak memeriksa kata sandi terhadap daftar kata sandi yang pernah bocor. Layar Buat kata sandi di aplikasi wajib diisi oleh akun tanpa kata sandi, tetapi kewajiban itu hanya ditegakkan di sisi klien.
- Percobaan login dan pendaftaran dibatasi 20 kali per 5 menit per alamat IP. Pembatas disimpan di memori satu proses server dan berdasarkan alamat yang dilihat server; di belakang proxy, alamat itu bisa alamat proxy.
- HKA tidak menyediakan autentikasi dua faktor sendiri. Perlindungan tambahan bergantung pada pengaturan di penyedia login yang kamu pakai.

## Otorisasi dan pengendalian akses
- Semua jalur data (berkas, blob, folder, ZIP, pengaturan AI, relay, job, trial) mensyaratkan token sesi yang valid dan semua kueri dibatasi ke ID akun pemilik token.
- Jalur berkas harus berada di `/home/user/`, tanpa `..` dan tanpa karakter kontrol. Kuota per akun dan batas ukuran berkas diterapkan di server.
- Job AI latar belakang hanya dapat dibaca atau dibatalkan oleh akun pembuatnya dan maksimal 4 job aktif per akun.
- Fitur Host hanya untuk akun yang terdaftar di daftar administrator server. Tanpa daftar itu fitur mati. Di server tersedia tombol darurat (berkas `STOP`) untuk menghentikan semua program. Isolasi proses yang kuat hanya aktif bila `bwrap` tersedia; tanpa itu program Host berjalan sebagai pengguna OS yang sama dengan server, sehingga Host hanya untuk administrator dan kode tepercaya.

## Sesi
Token sesi adalah data bertanda tangan HMAC-SHA256 yang memuat ID akun dan waktu kedaluwarsa 30 hari. Token disimpan di penyimpanan lokal browser dan dikirim lewat header `Authorization`. Untuk unduhan tertentu, server juga menerima token lewat parameter `t` pada URL; token pada URL dapat tercatat di riwayat browser atau log server, jadi jangan membagikan tautan unduhan.
>! Keterbatasan: saat ini tidak ada daftar pencabutan token di server. **Keluar** hanya menghapus token dari perangkat. Token yang bocor tetap valid sampai kedaluwarsa atau sampai kunci penandatangan server (`HKA_SECRET`) diganti oleh Pengelola, yang membuat semua sesi tidak valid.

## OAuth
Alur OAuth Google, GitHub, Apple, dan Microsoft ditangani oleh Firebase Authentication. HKA hanya menerima ID token Firebase, memverifikasinya, dan tidak menyimpan token tersebut. Login Discord dijalankan server HKA: parameter `state` bertanda tangan HMAC dan berlaku 10 menit, alamat asal (origin) tujuan harus terdaftar di `HKA_ORIGIN` atau sama dengan host server, hasil dikirim ke jendela pembuka lewat `postMessage` hanya ke origin tersebut, dan percobaan callback ikut dibatasi pembatas laju. Penghubungan akun antar penyedia hanya dilakukan bila email sama dan berstatus terverifikasi. Untuk GitHub Copilot (bila modulnya aktif), token GitHub disimpan di server dan dapat dihapus lewat Putuskan GitHub; mekanisme penyimpanannya berada di modul Copilot yang tidak tercakup dalam dokumen ini.

## API key
- API key penyedia AI disimpan di penyimpanan lokal browser. Saat kamu masuk, key ikut disalin ke database server sebagai bagian dari pengaturan AI, **tanpa enkripsi tersendiri di tingkat aplikasi**. Akses ke salinan itu dibatasi oleh token sesi akunmu, dan bergantung pada keamanan database dan server.
- Saat relay atau job latar belakang dipakai, key diteruskan sebagai header ke penyedia dan tidak ditulis ke database. Hanya sebagian header yang diizinkan yang diteruskan.
- Rekomendasi: pakai key dengan batas pemakaian atau anggaran, jangan pakai key yang memiliki hak luas, putar key secara berkala, dan hapus key dari Pengaturan AI bila tidak diperlukan.
- Antarmuka memberi petunjuk bahwa key hanya tersimpan di perangkat; petunjuk itu perlu diselaraskan oleh Pengelola dengan perilaku sinkronisasi di atas.

## Perlindungan data dan backend
- Kueri database memakai parameter (bukan penggabungan string dari input pengguna). Database dapat SQLite atau PostgreSQL.
- Relay AI hanya menerima URL HTTPS ke host publik, menolak alamat privat atau lokal, tidak mengikuti pengalihan, dan membatasi ukuran badan (8 MB). Pemeriksaan host dilakukan dengan resolusi DNS sebelum koneksi dibuka, sehingga tidak menutup seluruh kemungkinan serangan DNS rebinding.
- Batas ukuran permintaan 64 MB, pengaturan AI 200.000 karakter, berkas teks 8 MB.
- Foto profil hanya diterima sebagai gambar JPEG, PNG, atau WebP dalam format data dengan ukuran terbatas.
- Kunci penandatangan sesi diambil dari `HKA_SECRET`; bila kosong server membuat berkas rahasia lokal dengan izin terbatas. Pengelola wajib mengisi `HKA_SECRET` di produksi.
- Pembatasan asal (CORS) diatur lewat `HKA_ORIGIN`. Nilai bawaan `*` mengizinkan semua asal; autentikasi memakai header token, bukan cookie. Pengelola sebaiknya membatasinya ke domain aplikasi.
- Enkripsi koneksi (HTTPS) bergantung pada penyedia hosting {HOSTING}. Enkripsi data saat disimpan (at rest) bergantung pada konfigurasi database dan disk di hosting, dan tidak dilakukan oleh aplikasi.
- Di sisi aplikasi, perintah terminal yang dijalankan Asisten AI melewati daftar blokir (mis. `rm -rf`, `sudo`, `git push`, `git reset --hard`) dan konfirmasi sesuai pengaturanmu.

## Hal yang belum tersedia
- Pencabutan token sesi dari server dan manajemen daftar perangkat.
- Autentikasi dua faktor dan pemberitahuan login oleh HKA.
- Enkripsi tersendiri untuk API key dan berkas di tingkat aplikasi.
- Log audit untuk pengguna biasa (log audit hanya ada untuk fitur Host).
- Sertifikasi, audit independen, atau program hadiah temuan kerentanan.

## Pelaporan kerentanan dan responsible disclosure
Kirim laporan ke {EMAIL_SECURITY}. Mohon sertakan: deskripsi dan dampak, langkah reproduksi, versi atau URL yang terdampak, serta bukti secukupnya. Praktik yang diharapkan:
- Jangan mengakses, mengubah, atau menghapus data pengguna lain; hentikan pengujian begitu kerentanan terbukti.
- Jangan melakukan serangan penolakan layanan, rekayasa sosial, atau pengujian fisik.
- Beri waktu wajar bagi Pengelola untuk memperbaiki sebelum mengungkap secara publik. Target waktu respons dan perbaikan: {SLA}.
Pengelola bermaksud menanggapi laporan beritikad baik secara konstruktif. Kebijakan ini bukan jaminan pembebasan dari tanggung jawab hukum, dan pengujian di luar ruang lingkup di atas tetap tunduk pada hukum yang berlaku, termasuk UU ITE.

## Penanganan insiden keamanan
Bila terjadi insiden, Pengelola akan: mengidentifikasi dan membatasi dampak (mis. mengganti `HKA_SECRET`, menonaktifkan fitur, merotasi kunci); menyelidiki penyebab; memulihkan layanan; dan memberi tahu pengguna dan pihak berwenang bila insiden termasuk kegagalan pelindungan data pribadi, sesuai Pasal 46 UU PDP dan peraturan pelaksanaannya. Pengguna yang terdampak sebaiknya mengganti kata sandi, memutar API key, dan memeriksa aktivitas di penyedia pihak ketiga.

## Rekomendasi bagi pengguna
- Aktifkan autentikasi dua faktor di penyedia login (Google, GitHub, Apple, Microsoft).
- Gunakan kata sandi unik dan panjang bila memakai login username.
- Batasi API key dan jangan menyimpan rahasia produksi di berkas yang dikirim ke AI. Atur **Yang boleh dibaca AI** ke Berkas aktif atau Tidak ada bila perlu.
- Biarkan konfirmasi perintah terminal aktif saat memakai mode Agent.
- Simpan cadangan lewat ekspor ZIP.
"""

AUP_BODY = r"""
## Tujuan
Kebijakan Penggunaan Wajar ini melengkapi [Ketentuan Penggunaan](/terms). Tujuannya menjaga Layanan tetap aman, adil, dan sah bagi semua pengguna. Kamu wajib mematuhinya saat memakai editor, terminal, penyimpanan, API, dan fitur AI HKA Fragment.

## Larangan umum
Kamu dilarang memakai Layanan untuk, atau membantu orang lain untuk:
### Akses tanpa izin
- Mengakses, mencoba mengakses, atau menguji sistem, akun, jaringan, atau data milik pihak lain tanpa izin tertulis, termasuk akun HKA orang lain.
- Menghindari autentikasi, batas pemakaian, kuota, atau kontrol akses, atau mengeksploitasi kerentanan di luar prosedur pelaporan di [Kebijakan Keamanan](/security).
### Phishing, penipuan, dan pencurian kredensial
- Membuat atau menghosting halaman, formulir, atau pesan yang menyamar sebagai pihak lain untuk mengelabui orang.
- Mengumpulkan, menyimpan, atau memakai kata sandi, token, API key, atau kredensial milik pihak lain tanpa hak.
### Malware dan kode berbahaya
- Membuat, menyimpan, menyebarkan, atau menjalankan malware, ransomware, spyware, keylogger, eksploit yang ditujukan untuk merugikan, atau alat serangan terhadap sistem yang bukan milikmu.
### Spam dan penyalahgunaan komunikasi
- Mengirim pesan massal yang tidak diminta, atau memakai Layanan untuk menyebar spam, penipuan, atau konten menyesatkan.
### Penyalahgunaan API dan sumber daya
- Memakai relay AI (`/ai-proxy`, `/ai-job`) sebagai proxy umum, untuk memindai atau menyerang host lain, atau untuk mengakses alamat privat atau internal.
- Membuat banyak akun atau cara lain untuk menghabiskan atau menghindari jatah trial GPT-6.2 Sol.
- Membuat permintaan otomatis berlebihan yang membebani server, atau memakai Layanan untuk penambangan kripto atau beban komputasi yang tidak wajar.
### Pengumpulan data tanpa izin
- Mengumpulkan (scraping, harvesting) data pribadi atau konten pengguna lain tanpa dasar hukum dan persetujuan yang sah.
- Menyimpan atau memproses data pribadi pihak ketiga di Layanan tanpa dasar yang sah menurut UU Nomor 27 Tahun 2022 tentang Pelindungan Data Pribadi.
### Gangguan layanan
- Melakukan serangan penolakan layanan, mengganggu stabilitas, atau merusak data dan fungsi Layanan atau pengguna lain.
- Mengunggah berkas yang dirancang untuk merusak server, browser, atau pengguna lain.
### Pelanggaran hak cipta dan kekayaan intelektual
- Menyimpan atau mendistribusikan konten yang melanggar hak cipta, merek, paten, atau rahasia dagang pihak lain (UU Nomor 28 Tahun 2014 tentang Hak Cipta).
- Menghapus atau memalsukan pemberitahuan hak atau lisensi.
### Aktivitas ilegal
- Menggunakan Layanan untuk kegiatan yang melanggar hukum Indonesia atau hukum lain yang berlaku, termasuk perbuatan yang dilarang dalam Bab VII UU Nomor 11 Tahun 2008 tentang Informasi dan Transaksi Elektronik beserta perubahannya, penipuan, dan perjudian.
- Menyimpan atau menyebarkan konten eksploitasi anak, konten yang mengancam atau melecehkan, atau menyebarkan ujaran kebencian yang dilarang hukum.

## Penyalahgunaan integrasi AI
- Memakai Asisten AI atau mode Agent untuk membuat malware, alat phishing, atau melakukan serangan.
- Menyuntikkan instruksi (prompt injection) pada berkas atau konten untuk membuat agent membocorkan data, menjalankan perintah merusak, atau mengakses sumber daya yang tidak diizinkan.
- Memakai API key atau akun milik orang lain tanpa izin, atau membagikan key pribadi ke pihak lain lewat Layanan.
- Mengirim data pribadi atau rahasia pihak ketiga ke penyedia AI tanpa hak atau dasar hukum yang sah.
- Melanggar ketentuan penggunaan penyedia AI atau penyedia pencarian yang kamu aktifkan (mis. membatasi konten terlarang menurut penyedia tersebut).
- Menjalankan perintah yang dihasilkan AI tanpa memeriksanya, sehingga merugikan sistem atau orang lain.
- Menyamar sebagai manusia atau menyebarkan keluaran AI sebagai fakta untuk menipu atau menyesatkan.
Kamu bertanggung jawab penuh atas tindakan yang dilakukan Asisten AI atas namamu.

## Fitur Host
Fitur Host hanya untuk administrator. Penggunaannya tidak boleh melampaui batas sumber daya, tidak boleh menjalankan program yang menyerang pihak lain, dan tidak boleh dipakai untuk layanan publik tanpa persetujuan Pengelola.

## Penegakan
Pengelola dapat, tanpa mengurangi hak lain: menghapus atau menonaktifkan konten dan job; membatasi fitur, kuota, atau kecepatan; menangguhkan atau mengakhiri akun (lihat Ketentuan Penggunaan); dan melaporkan kepada pihak berwenang atau bekerja sama dengan permintaan hukum yang sah. Tindakan dipilih sesuai tingkat keparahan dan risikonya. Pengelola tidak berkewajiban memantau seluruh konten dan tidak menjamin dapat mendeteksi semua pelanggaran.

## Melaporkan penyalahgunaan
Laporkan dugaan pelanggaran ke {EMAIL}. Untuk kerentanan keamanan, gunakan {EMAIL_SECURITY} sesuai [Kebijakan Keamanan](/security). Sertakan tautan atau identitas akun, waktu kejadian, dan bukti yang ada.

## Perubahan kebijakan
Kebijakan ini dapat diperbarui. Versi terbaru dan tanggal pembaruannya ada di halaman ini.
"""

DOCS = {
    'docs': {'title': 'Dokumentasi', 'desc': 'Panduan penggunaan HKA Fragment: akun, berkas, editor, terminal, integrasi GitHub, Asisten AI, API, keamanan, dan pemecahan masalah.', 'body': DOCS_BODY},
    'terms': {'title': 'Ketentuan Penggunaan', 'desc': 'Syarat dan ketentuan penggunaan HKA Fragment, termasuk akun, tanggung jawab pengguna, konten, layanan pihak ketiga, dan penyelesaian perselisihan.', 'body': TERMS_BODY},
    'privacy': {'title': 'Kebijakan Privasi', 'desc': 'Penjelasan data pribadi yang diproses HKA Fragment, tujuan, penyimpanan, pihak ketiga, retensi, dan hak pengguna menurut UU Pelindungan Data Pribadi.', 'body': PRIVACY_BODY},
    'security': {'title': 'Kebijakan Keamanan', 'desc': 'Langkah keamanan HKA Fragment, batasannya, tata cara pelaporan kerentanan, dan penanganan insiden.', 'body': SECURITY_BODY},
    'acceptable-use': {'title': 'Kebijakan Penggunaan Wajar', 'desc': 'Larangan dan aturan penggunaan HKA Fragment yang wajar, termasuk penyalahgunaan API dan integrasi AI.', 'body': AUP_BODY},
}
