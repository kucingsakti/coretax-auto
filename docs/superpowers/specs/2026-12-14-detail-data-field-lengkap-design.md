# Download Detail Data: field lengkap — Desain

Melanjutkan [2026-12-13-get-detail-data-api-design.md](2026-12-13-get-detail-data-api-design.md).

## Tujuan

User ingin hasil Download Detail Data memuat semua yang tampil di halaman faktur CoreTax, ditambah status fakturnya. Kegunaannya untuk rekonsiliasi dan arsip. Sekarang yang diambil hanya 23 kolom Faktur dan 15 kolom Barang pilihan.

## Temuan (dicek langsung 2026-12-14, 30 faktur sampel per menu, tahun 2026)

- Payload `view` punya ±90 field per faktur. Record daftar (hasil `_fetch_all_records`) punya ±60 field lagi, dan sudah ada di memori tanpa request tambahan.
- PK dan PM punya field `view` yang sama. Daftar PM punya tambahan `SP2DNumber`. RPK dan RPM juga punya field `view` yang sama.
- Kode baru (`BY.*` pada `IDDocument`, `TD.007xx` pada `PeriodCredit`) sudah tercakup tipe referensi yang dimuat (`E_INVOICE_IDENTIFICATION`, `MONTH`).
- Sekitar 20 field adalah ID dan versi internal CoreTax: `AggregateIdentifier`, `AggregateVersion`, `*AggregateIdentifier`, `IsDraft`, `IsMigrated`, `IsDelete`, `IsShowCancelInGrid`, `DisplayName`, `DocumentFormAggregateIdentifier`, `DownpaymentParentIdentifier`, `LastUpdatedBy`, `Valid`, dan lainnya.

## Pendekatan

Pilihan yang ditimbang:

- **Semua field form dan status (dipilih).** Field form halaman faktur dan field status dari daftar diambil, field internal tidak. Hasilnya bisa dibaca orang.
- **Semua field mentah.** Ditolak: menambah ±20 kolom ID internal yang tidak bermakna bagi pembaca.

Aturan yang diputuskan user:

- **Posisi kolom.** Kolom lama tetap di posisinya. Kolom baru ditambahkan setelahnya, supaya rumus atau makro yang membaca kolom lama tidak rusak.
- **Label kode.** Kode diganti label lewat data referensi, seperti kolom lama. Kode tanpa label ditulis apa adanya.
- **JSON.** Output JSON memakai kunci baru yang sama.
- **RecordId.** Ini satu-satunya ID internal yang ikut, sebagai penanda unik faktur.

## Kolom baru

Sumber: `doc` = `FormDataObj.TransactionDocumentData`, `buyer` = `FormDataObj.BuyerInformationData`, `footer` = `TransactionDetailsData.FooterRow`, `payload` = `Payload` dari `view`, `record` = record daftar. "a / b" berarti a, atau b bila a kosong.

**Faktur PK/PM** (setelah PPnBM):

| Kunci | Header | Sumber |
|---|---|---|
| `id_tku_penjual` | ID TKU Penjual | `doc.PlaceOfBusinessActivity` |
| `dokumen_pendukung` | Dokumen Pendukung | `doc.CustomDocument` |
| `nomor_dokumen` | Nomor Dokumen | `doc.DocumentNumber` |
| `tanggal_dokumen` | Tanggal Dokumen | `doc.DocumentDate` (tanggal) |
| `nomor_sp2d` | Nomor SP2D | `doc.SP2DNumber` / `payload.Sp2dNumber` / `record.SP2DNumber` |
| `uang_muka` | Uang Muka | `doc.DownPayment` |
| `pelunasan` | Pelunasan | `doc.RestOfPayment` |
| `masa_pengkreditan` | Masa Pengkreditan | label `doc.PeriodCredit` / `record.PeriodCredit` |
| `tahun_pengkreditan` | Tahun Pengkreditan | `doc.YearCredit` / `record.YearCredit` |
| `jenis_id_pembeli` | Jenis ID Pembeli | label `buyer.IDDocument` / `record.IdDocument` |
| `negara_pembeli` | Negara Pembeli | `buyer.IDDocumentCountry` / `record.IdDocumentCountry` |
| `nomor_dokumen_pembeli` | Nomor Dokumen Pembeli | `buyer.IDDocumentNumber` / `record.IdDocumentNumber` |
| `email_pembeli` | Email Pembeli | `buyer.BuyerTaxpayerEmail` |
| `id_tku_pembeli` | ID TKU Pembeli | `buyer.BussinessCode` (ejaan CoreTax) |
| `status_pembeli` | Status Pembeli | `payload.BuyerStatus` / `record.BuyerStatus` |
| `status_esign` | Status e-Sign | `record.ESignStatus` |
| `penandatangan` | Penandatangan | `record.Signer` |
| `tanggal_dibuat` | Tanggal Dibuat | `record.CreationDate` (tanggal-jam) |
| `tanggal_diubah` | Tanggal Diubah | `payload.LastUpdatedDate` / `record.LastUpdatedDate` (tanggal-jam) |
| `saluran_input` | Saluran Input | `record.ChannelCode` |
| `metode_input` | Metode Input | `record.InputMethod` |
| `dilaporkan_penjual` | Dilaporkan Penjual | `record.ReportedBySeller` |
| `dilaporkan_pembeli` | Dilaporkan Pembeli | `record.ReportedByBuyer` / `payload.ReportedByBuyer` |
| `nomor_dokumen_amandemen` | Nomor Dokumen Amandemen | `record.AmendedDocumentFormNumber` |
| `nomor_dokumen_pembatalan` | Nomor Dokumen Pembatalan | `record.CanceledDocumentFormNumber` |
| `sisa_harga_jual` | Sisa Harga Jual | `record.SellingPriceRemainingAmount` |
| `sisa_dpp_nilai_lain` | Sisa DPP Nilai Lain | `record.OtherTaxBaseRemainingAmount` |
| `sisa_ppn` | Sisa PPN | `record.VATRemainingAmount` |
| `sisa_ppnbm` | Sisa PPnBM | `record.STLGRemainingAmount` |
| `record_id` | RecordId | `payload.RecordId` / `record.RecordId` |

**Faktur RPK/RPM** (setelah PPnBM Retur):

| Kunci | Header | Sumber |
|---|---|---|
| `total_diskon_retur` | Total Diskon Retur | `footer.ReturnDiscountTotal` |
| `dpp_faktur` | DPP Faktur Asal | `footer.TaxBaseTotal` |
| `dpp_nilai_lain_faktur` | DPP Nilai Lain Faktur Asal | `footer.OtherTaxBaseTotal` |
| `ppn_faktur` | PPN Faktur Asal | `footer.VATTotal` |
| `ppnbm_faktur` | PPnBM Faktur Asal | `footer.STLGTotal` |
| `batas_dpp_retur` | Batas DPP Retur | `doc.ReturnTaxBaseMax` |
| `batas_dpp_nilai_lain_retur` | Batas DPP Nilai Lain Retur | `doc.ReturnOtherTaxBaseMax` |
| `batas_ppn_retur` | Batas PPN Retur | `doc.ReturnVATMax` |
| `batas_ppnbm_retur` | Batas PPnBM Retur | `doc.ReturnSTLGMax` |
| `uang_muka`, `pelunasan` | Uang Muka, Pelunasan | `doc.DownPayment`, `doc.RestOfPayment` |
| `status_pembeli` | Status Pembeli | `payload.BuyerStatus` / `record.BuyerStatus` |
| `status_esign` | Status e-Sign | `record.ESignStatus` |
| `pencatat` | Pencatat | `record.Recorder` |
| `tanggal_persetujuan` | Tanggal Persetujuan | `record.ApprovalDate` (tanggal-jam) |
| `tanggal_dibuat`, `tanggal_diubah` | Tanggal Dibuat, Tanggal Diubah | `record.CreationDate`, `record.LastUpdatedDate` (tanggal-jam) |
| `saluran_input`, `metode_input` | Saluran Input, Metode Input | `record.ChannelCode`, `record.InputMethod` |
| `dilaporkan_penjual`, `dilaporkan_pembeli` | Dilaporkan Penjual, Dilaporkan Pembeli | `record.ReportedBySeller`, `record.ReportedByBuyer` |
| `nomor_dokumen_pembatalan` | Nomor Dokumen Pembatalan | `record.CanceledDocumentFormNumber` |
| `record_id` | RecordId | `payload.RecordId` / `record.RecordId` |

**Barang:**

- **PK/PM** (setelah PPnBM): `pakai_dpp_nilai_lain` "Pakai DPP Nilai Lain" ← `Rows[].OtherTaxBaseCheck`.
- **RPK/RPM** (setelah PPnBM Retur):
  - `jumlah_asal` "Jumlah Asal" ← `OriginalQuantity`
  - `pakai_dpp_nilai_lain` ← `OtherTaxBaseCheck`
  - `pakai_dpp_nilai_lain_retur` "Pakai DPP Nilai Lain Retur" ← `ReturnOtherTaxBaseCheck`

## Aturan nilai

- **Field ya/tidak** ditulis sebagai boolean: TRUE/FALSE di Excel, `true`/`false` di JSON. Bila tidak ada, sel dibiarkan kosong. Untuk fallback "a / b", yang dipakai adalah nilai pertama yang tidak `null`, termasuk `false`.
- **Tanggal-jam** diambil dari `YYYY-MM-DDTHH:MM:SS` apa adanya, tanpa konversi zona waktu, seperti tanggal di kolom lama.
  - Excel: tanggal-jam dengan format `dd-mm-yyyy hh:mm:ss`. JSON: `YYYY-MM-DDTHH:MM:SS`.
  - Tahun ≤ 1 (`0001-01-01`) dianggap kosong.
  - Teks yang tidak bisa dibaca sebagai tanggal-jam dibaca sebagai tanggal saja. Bila masih gagal, kosong.
- **Status mentah.** `ChannelCode`, `InputMethod`, `ESignStatus` dan `BuyerStatus` tidak punya tipe referensi yang diketahui, jadi ditulis apa adanya.
- **Record daftar** diteruskan ke pembuat baris. Tanpa record (`None`), kolom dari daftar kosong.

## Bukan sasaran

- `DownpaymentHistories` tetap tidak diurai. Semua sampel kosong.
- Field internal tidak diambil.
- Tidak ada request tambahan ke CoreTax.
- Kolom lama tidak diubah isi maupun urutannya.

## Pengujian

- **Payload sintetis.** Fixture mendapat field-field baru, dengan data karangan.
- **Pembuat baris.**
  - Urutan kolom: kolom lama di depan, persis seperti sebelumnya.
  - Isi kolom baru, termasuk label kode.
  - Fallback dari record daftar.
  - Boolean `false` tidak diganti fallback.
  - Tanggal-jam dibaca benar, `0001-01-01` kosong.
  - Tanpa record, kolom daftar kosong.
- **Action.** Record daftar ikut diteruskan.
- **Penulis XLSX.** Tanggal-jam ditulis dengan jam, tanggal tetap `dd-mm-yyyy`.

## Pembaruan 2026-12-15: barang retur hanya yang diretur

**Temuan data asli (tahun 2026).**
- View retur memuat semua barang faktur asal, termasuk yang tidak diretur.
- Di RPK, 109 dari 522 retur memuat barang yang tidak diretur, 1.231 dari 2.795 baris. Hampir semuanya retur input manual di portal. Semua baris RPM memang diretur.
- Baris yang tidak diretur punya `ReturnQuantity` 0, semua nilai retur 0 dan `TotalPrice` 0. `Quantity` berisi jumlah faktur asal.
- `Quantity` tidak bisa dipakai sebagai jumlah retur: di retur XML sering 0 atau berbeda dari `ReturnQuantity`.

**Aturan.**
- Sheet Barang retur (RPK dan RPM, XLSX dan JSON) hanya memuat barang yang diretur.
- Barang dianggap diretur bila salah satu dari `ReturnQuantity`, `ReturnDiscount`, `ReturnTaxBase`, `ReturnOtherTaxBase`, `ReturnVAT` atau `ReturnSTLG` terisi dan bukan 0. Nilai uang retur ikut diperiksa, supaya total retur tidak pernah kehilangan baris yang bernilai.
- Kolom No tetap nomor urut di Detail Transaksi CoreTax, jadi bisa ada loncatan.
- Baris Faktur tetap ditulis walaupun tidak ada barang yang diretur.
- Barang faktur PK/PM tidak disaring.

## Pembaruan 2026-12-15: DPP dan PPN retur setelah diskon

**Aturan pajak (dari pengguna).** PPN retur dihitung dari DPP retur setelah dikurangi diskon retur.

**Temuan data asli (tahun 2026).**
- Hampir semua baris berdiskon sudah mengikuti aturan ini: DPP Retur = Jumlah Retur × Harga Satuan − Diskon Retur, dan PPN Retur dihitung dari DPP itu (464 dari 474 baris RPK).
- Ada baris yang DPP Returnya masih kotor (= Jumlah Retur × Harga Satuan), dengan DPP Nilai Lain dan PPN Retur dihitung dari nilai kotor itu. Ini terjadi di RPM, 10 baris di 5 retur, dan di RPK, 4 baris di 3 retur. Semuanya retur dari XML.
- Untuk RPM, total retur CoreTax sudah mengurangi diskon. Untuk 3 retur RPK itu, total CoreTax ikut tidak mengurangi diskon.

**Aturan output.** Pilihan pengguna: koreksi semua baris yang belum dikurangi diskon.
- Baris barang retur dianggap kotor bila semua syarat ini terpenuhi:
  - Diskon Retur > 1;
  - DPP Retur > Diskon Retur;
  - DPP Retur sama dengan Jumlah Retur × Harga Satuan (toleransi 1 rupiah).
- Untuk baris kotor:
  - DPP Retur menjadi DPP Retur − Diskon Retur.
  - DPP Nilai Lain, PPN dan PPnBM Retur diskalakan dengan rasio DPP bersih / DPP kotor, dibulatkan 2 desimal. Rumus aslinya (11/12, 12%) tidak diasumsikan.
- Baris yang sudah bersih, nilai yang tidak berupa angka, dan barang faktur PK/PM tidak diubah. Total Harga dan Diskon Retur juga tetap.
- Sheet Faktur tetap memuat total resmi CoreTax. Akibatnya, untuk 3 retur RPK itu, jumlah Barang akan berbeda dari total CoreTax sebesar diskonnya. Perbedaan itu menandai data CoreTax yang perlu dicek.
- Baris yang dikoreksi ditandai di kolom terakhir Barang retur, "Dihitung Ulang Setelah Diskon" (kunci JSON `dihitung_ulang`): TRUE untuk baris yang dihitung ulang, FALSE untuk yang lain.
- Sebagai kolom bantu untuk pengguna, nilai asli CoreTax ditulis di akhir Barang retur, setelah kolom penanda, di semua baris: "DPP Retur (CoreTax)", "DPP Nilai Lain Retur (CoreTax)", "PPN Retur (CoreTax)" dan "PPnBM Retur (CoreTax)" (kunci JSON `*_coretax`). Di baris FALSE isinya sama dengan kolom utama.
