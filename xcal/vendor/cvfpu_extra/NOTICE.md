# Additional pinned CVFPU division/square-root sources

Upstream: https://github.com/openhwfoundation/cvfpu

Commit: `d50d385226d916ef7fc10c6c629591b5d4be32ef` (2026-12-08).

The Verilog and SystemVerilog files are unmodified. Their Git blob IDs are
recorded in `../../tools/cvfpu_extra_blobs.json`, and their SHA-256 hashes in
`manifest.json`. The wrapper and CPU integration live outside this directory.

`src/fpnew_divsqrt_th_64_multi.sv` retains its ETH Zurich / University of
Bologna authorship and Solderpad Hardware License 0.51 header. The license
text is in `../cvfpu/cvfpu/LICENSE.solderpad`.

The T-Head OpenC910/OpenE906 files retain their copyright and Apache-2.0
headers. Their complete licenses are included in `vendor/openc910/LICENSE`
and `vendor/opene906/LICENSE`.

`NOTICE.md` and `manifest.json` are Xcal packaging metadata, not upstream
arithmetic sources. Upstream FMA and common-cells dependencies remain in the
separate, previously pinned `../cvfpu` directory.
